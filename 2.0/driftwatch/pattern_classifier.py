"""Lightweight LightGBM contextual chart-pattern classifier vs deterministic baseline.

Evaluates strictly chronologically out-of-sample on human-reviewed chart examples
(including difficult negatives like sideways chop & fake spikes).
Promotes LightGBM over the deterministic baseline ONLY when held-out human-label
F1 improves without increasing false positives on >= 30 reviewed charts.
"""
from __future__ import annotations

import json
import pickle
import time
from collections import Counter
from pathlib import Path

import numpy as np

from . import pattern_features as pf, pattern_review as pr

DW_ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = DW_ROOT / 'runtime' / 'models' / 'contextual-patterns'
MODEL_FILE = MODEL_DIR / 'lgbm_pattern_model.pkl'
EVAL_FILE = MODEL_DIR / 'evaluation.json'


def per_class_metrics(y_true: list[str], y_pred: list[str]) -> dict:
    classes = sorted(set(y_true) | set(y_pred))
    out = {}
    f1s = []
    for cls in classes:
        tp = sum(t == cls and p == cls for t, p in zip(y_true, y_pred))
        fp = sum(t != cls and p == cls for t, p in zip(y_true, y_pred))
        fn = sum(t == cls and p != cls for t, p in zip(y_true, y_pred))
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        out[cls] = {
            'support': sum(t == cls for t in y_true),
            'tp': tp, 'fp': fp, 'fn': fn,
            'precision': round(prec, 3), 'recall': round(rec, 3), 'f1': round(f1, 3),
        }
        if out[cls]['support'] > 0:
            f1s.append(f1)
    # False positives on true non_pattern examples (difficult negatives!)
    neg_total = sum(t == 'non_pattern' for t in y_true)
    neg_fp = sum(t == 'non_pattern' and p != 'non_pattern' for t, p in zip(y_true, y_pred))
    acc = sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true) if y_true else 0.0
    return {
        'accuracy': round(acc, 3),
        'macro_f1': round(float(np.mean(f1s)) if f1s else 0.0, 3),
        'non_pattern_total': neg_total,
        'non_pattern_false_positives': neg_fp,
        'non_pattern_fpr': round(neg_fp / neg_total, 3) if neg_total else None,
        'by_pattern': out,
    }


def train_and_evaluate(*, min_human_examples_for_promotion: int = 40, min_negatives_for_promotion: int = 10) -> dict:
    """Train lightweight LightGBM on reviewed human labels and benchmark chronologically vs deterministic."""
    import lightgbm as lgb

    examples = pr.load_human_labeled_examples()
    if len(examples) < 10:
        return {
            'status': 'insufficient_human_labels',
            'labelled_count': len(examples),
            'active_mode': 'deterministic_only',
            'message': 'Label more blind charts in 2.0/runtime/pattern-review/ before training LightGBM.',
        }

    # Strict chronological split: earliest 65% train, latest 35% holdout (never shuffled!)
    examples = sorted(examples, key=lambda x: str(x.get('cutoff') or ''))
    split_idx = max(6, int(len(examples) * 0.65))
    train_ex = examples[:split_idx]
    test_ex = examples[split_idx:]

    # Build label encoding from training classes
    classes = sorted({e['human_pattern'] for e in train_ex})
    cls_to_id = {c: i for i, c in enumerate(classes)}
    X_train = np.vstack([pf.feature_vector(e['features']) for e in train_ex])
    y_train = np.array([cls_to_id[e['human_pattern']] for e in train_ex], dtype=int)
    X_test = np.vstack([pf.feature_vector(e['features']) for e in test_ex])
    y_test_str = [e['human_pattern'] for e in test_ex]

    # 1. Evaluate deterministic baseline on exact same chronological holdout
    det_preds = []
    det_lat_ms = []
    for e in test_ex:
        t0 = time.perf_counter()
        d = pf.classify_deterministic(e['extracted'])
        det_lat_ms.append((time.perf_counter() - t0) * 1000.0)
        det_preds.append(d['pattern'])
    det_metrics = per_class_metrics(y_test_str, det_preds)
    det_metrics['median_inference_ms'] = round(float(np.median(det_lat_ms)), 3)

    # 2. Train lightweight LightGBM (shallow trees, strong regularization for small reviewed set)
    t_fit = time.perf_counter()
    if len(classes) == 2:
        clf = lgb.LGBMClassifier(
            objective='binary', n_estimators=45, learning_rate=0.06,
            num_leaves=6, max_depth=3, min_child_samples=3,
            subsample=0.85, colsample_bytree=0.8, class_weight='balanced',
            random_state=42, verbosity=-1, n_jobs=1,
        )
    else:
        clf = lgb.LGBMClassifier(
            objective='multiclass', num_class=len(classes), n_estimators=45, learning_rate=0.06,
            num_leaves=6, max_depth=3, min_child_samples=3,
            subsample=0.85, colsample_bytree=0.8, class_weight='balanced',
            random_state=42, verbosity=-1, n_jobs=1,
        )
    clf.fit(X_train, y_train)
    fit_ms = round((time.perf_counter() - t_fit) * 1000.0, 1)

    lgb_preds = []
    lgb_lat_ms = []
    for i in range(len(X_test)):
        t0 = time.perf_counter()
        probs = clf.predict_proba(X_test[i:i + 1])[0]
        pred_cls = classes[int(np.argmax(probs))]
        lgb_lat_ms.append((time.perf_counter() - t0) * 1000.0)
        lgb_preds.append(pred_cls)
    lgb_metrics = per_class_metrics(y_test_str, lgb_preds)
    lgb_metrics['median_inference_ms'] = round(float(np.median(lgb_lat_ms)), 3)
    lgb_metrics['train_fit_ms'] = fit_ms

    # Strict promotion gate: require >=40 human examples (>=10 negatives), macro_f1 >= 0.45 beating deterministic,
    # AND controlled non-pattern false-positive rate (<= 0.35 and <= deterministic FP count).
    neg_count = sum(e['human_pattern'] == 'non_pattern' for e in examples)
    beats_f1 = lgb_metrics['macro_f1'] > det_metrics['macro_f1'] and lgb_metrics['macro_f1'] >= 0.45
    fpr = lgb_metrics.get('non_pattern_fpr')
    fp_ok = (
        lgb_metrics['non_pattern_false_positives'] <= det_metrics['non_pattern_false_positives']
        and (fpr is not None and fpr <= 0.35)
    )
    promoted = bool(
        len(examples) >= min_human_examples_for_promotion
        and neg_count >= min_negatives_for_promotion
        and beats_f1 and fp_ok
    )
    active_mode = 'lightgbm_assisted' if promoted else 'deterministic_only'

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with MODEL_FILE.open('wb') as f:
        pickle.dump({'model': clf, 'classes': classes, 'feature_names': list(pf.FEATURE_NAMES),
                     'promoted': promoted, 'active_mode': active_mode}, f)

    report = {
        'evaluated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'total_human_examples': len(examples),
        'train_count': len(train_ex),
        'holdout_count': len(test_ex),
        'label_distribution': dict(Counter(e['human_pattern'] for e in examples)),
        'sources': dict(Counter(e['source'] for e in examples)),
        'deterministic_holdout': det_metrics,
        'lightgbm_holdout': lgb_metrics,
        'promotion_gate': {
            'min_examples_required': min_human_examples_for_promotion,
            'min_negatives_required': min_negatives_for_promotion,
            'observed_negatives': neg_count,
            'beats_deterministic_macro_f1_ge_045': beats_f1,
            'false_positives_controlled_fpr_le_035': fp_ok,
            'promoted': promoted,
            'active_mode': active_mode,
        },
        'note': 'Pattern-recognition confidence measures visual/structural match only — never market-direction probability.',
    }
    EVAL_FILE.write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report


_CACHED_MODEL = None


def predict_contextual_pattern(extracted: dict) -> dict:
    """Predict contextual pattern using deterministic recognizer + LightGBM (only if promoted)."""
    global _CACHED_MODEL
    det = pf.classify_deterministic(extracted)
    if _CACHED_MODEL is None and MODEL_FILE.exists():
        try:
            with MODEL_FILE.open('rb') as f:
                _CACHED_MODEL = pickle.load(f)
        except Exception:
            _CACHED_MODEL = False

    if isinstance(_CACHED_MODEL, dict) and _CACHED_MODEL.get('promoted'):
        x = pf.feature_vector(extracted).reshape(1, -1)
        probs = _CACHED_MODEL['model'].predict_proba(x)[0]
        idx = int(np.argmax(probs))
        lgb_pat = _CACHED_MODEL['classes'][idx]
        lgb_conf = round(float(probs[idx]), 3)
        # Never override rollover discontinuity guard
        if extracted.get('discontinuity_guard'):
            return {**det, 'recognizer': 'deterministic_rollover_guard'}
        # Keep deterministic pattern when LightGBM only knows a subset of classes (e.g. legacy 3-class set)
        if det['pattern'] in ('breakout', 'breakdown', 'retest', 'resistance_rejection', 'support_rejection') and det['pattern'] not in _CACHED_MODEL['classes']:
            return {**det, 'recognizer': 'deterministic_specialized', 'lgbm_shadow': {'pattern': lgb_pat, 'confidence': lgb_conf}}
        direction = det['direction'] if det['pattern'] == lgb_pat else (
            'non_pattern' if lgb_pat == 'non_pattern' else
            ('bullish' if extracted['features']['trend_slope_atr'] > 0 else 'bearish')
        )
        return {
            'pattern': lgb_pat,
            'direction': direction,
            'stage': det['stage'] if det['pattern'] == lgb_pat else ('initial_signal' if lgb_pat != 'non_pattern' else 'none'),
            'pattern_confidence': lgb_conf,
            'market_direction_probability': None,
            'recognizer': 'lightgbm_promoted',
            'deterministic_shadow': {'pattern': det['pattern'], 'confidence': det['pattern_confidence']},
            'reasons': det['reasons'],
        }
    return {**det, 'recognizer': 'deterministic_only'}
