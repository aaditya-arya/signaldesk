"""Supplementary local financial sentiment feature (ONNX FinBERT if present, plus
fast CPU Loughran-McDonald / Indian corporate disclosure polarity scorer).

Strictly supplementary: sentiment NEVER overrides fundamental context, verified numbers,
or source-grounded materiality rules.
"""
import math
import json
import re
import threading
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FINBERT_DIR = ROOT / "runtime/models/finbert-onnx"
_LOCK = threading.Lock()
_FINBERT = {"loaded": False, "tok": None, "sess": None, "inputs": [], "labels": ["positive", "negative", "neutral"]}

_POS_TERMS = {
    "awarded", "award", "bagged", "secured", "won", "growth", "grew", "expansion", "expanded",
    "surged", "jumped", "increase", "increased", "profit", "profitable", "outperform", "upgrade",
    "upgraded", "repaid", "commissioned", "commenced", "commercial operations", "approval",
    "approved", "strong", "record", "milestone", "dividend", "buyback", "rebound", "recovery",
}
_NEG_TERMS = {
    "cancelled", "cancellation", "terminated", "termination", "default", "defaulted", "insolvency",
    "cirp", "nclt", "penalty", "fine", "debarred", "revoked", "prohibited", "cease", "desist",
    "import alert", "warning letter", "loss", "losses", "decline", "declined", "fell", "dropped",
    "downgrade", "downgraded", "outage", "shutdown", "fire", "explosion", "disruption", "delay",
    "unable to pay", "impairment", "write-off", "cash burn", "unprofitable", "closure",
}
_NEGATION = re.compile(r"\b(?:no|not|never|without|neither|nor|nil|lifted|withdrawn)\b", re.I)


def finbert_available() -> bool:
    return all((FINBERT_DIR / name).exists() for name in ('model_quantized.onnx','tokenizer.json','config.json','PROVENANCE.json'))


def _load_finbert():
    with _LOCK:
        if _FINBERT["loaded"]:
            return _FINBERT["tok"], _FINBERT["sess"], _FINBERT["inputs"]
        if not finbert_available():
            return None, None, []
        import onnxruntime as ort
        from tokenizers import Tokenizer
        tok = Tokenizer.from_file(str(FINBERT_DIR / "tokenizer.json"))
        tok.enable_truncation(max_length=256)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        sess = ort.InferenceSession(str(FINBERT_DIR / "model_quantized.onnx"), sess_options=opts, providers=["CPUExecutionProvider"])
        in_names = [i.name for i in sess.get_inputs()]
        config=json.loads((FINBERT_DIR/'config.json').read_text(encoding='utf-8'))
        labels=[config['id2label'][str(i)].lower() for i in range(3)]
        if set(labels)!={'positive','negative','neutral'}:raise ValueError('Unexpected FinBERT label mapping')
        _FINBERT.update(loaded=True, tok=tok, sess=sess, inputs=in_names,labels=labels)
        return tok, sess, in_names


def score_sentiment(text: str) -> dict:
    """Return supplementary financial sentiment polarity in [-1, +1] + label."""
    cleaned = " ".join((text or "").split())[:2000]
    if not cleaned:
        return {"label": "neutral", "polarity": 0.0, "positive": 0.0, "negative": 0.0, "engine": "lexicon_v1", "supplementary_only": True}

    tok, sess, in_names = _load_finbert()
    if tok is not None and sess is not None:
        enc = tok.encode(cleaned)
        ids = np.asarray([enc.ids], dtype=np.int64)
        mask = np.asarray([enc.attention_mask], dtype=np.int64)
        tt = np.zeros_like(ids, dtype=np.int64)
        feed = {k: v for k, v in [("input_ids", ids), ("attention_mask", mask), ("token_type_ids", tt)] if k in in_names}
        logits = sess.run(None, feed)[0][0]
        shifted = logits - np.max(logits)
        probs = np.exp(shifted) / np.sum(np.exp(shifted))
        mapped=dict(zip(_FINBERT['labels'],map(float,probs)))
        p_pos,p_neg,p_neu=mapped['positive'],mapped['negative'],mapped['neutral']
        pol = round(p_pos - p_neg, 4)
        lbl = "positive" if p_pos >= max(p_neg, p_neu) else "negative" if p_neg >= max(p_pos, p_neu) else "neutral"
        return {"label": lbl, "polarity": pol, "positive": round(p_pos, 4), "negative": round(p_neg, 4),
                "neutral": round(p_neu, 4), "engine": "finbert_onnx_int8", "supplementary_only": True}

    # Fast CPU financial-lexicon polarity with local negation window
    low = cleaned.lower()
    pos_hits = 0.0
    neg_hits = 0.0
    for term in _POS_TERMS:
        for m in re.finditer(r"\b" + re.escape(term) + r"\b", low):
            win = low[max(0, m.start() - 32):m.start()]
            if _NEGATION.search(win):
                neg_hits += 0.5
            else:
                pos_hits += 1.0
    for term in _NEG_TERMS:
        for m in re.finditer(r"\b" + re.escape(term) + r"\b", low):
            win = low[max(0, m.start() - 32):m.start()]
            if _NEGATION.search(win):
                pos_hits += 0.3
            else:
                neg_hits += 1.0
    total = pos_hits + neg_hits
    if total == 0:
        return {"label": "neutral", "polarity": 0.0, "positive": 0.0, "negative": 0.0, "engine": "financial_lexicon_v1", "supplementary_only": True}
    pol = round((pos_hits - neg_hits) / (total + 1.5), 4)
    lbl = "positive" if pol >= 0.15 else "negative" if pol <= -0.15 else "neutral"
    return {"label": lbl, "polarity": pol, "positive": round(pos_hits / total, 4), "negative": round(neg_hits / total, 4),
            "engine": "financial_lexicon_v1", "supplementary_only": True}
