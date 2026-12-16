"""Lightweight CPU-only OCR fallback for scanned financial PDFs (rapidocr-onnxruntime).

Invoked ONLY when normal PyMuPDF text extraction yields empty/near-empty text (<40 chars).
Validates extracted financial figures to flag suspicious OCR numeric confusions without
fabricating values.
"""
import re
import threading

_LOCK = threading.Lock()
_ENGINE = {"loaded": False, "ocr": None}


def available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except ImportError:
        return False


def _get_engine():
    with _LOCK:
        if _ENGINE["loaded"]:
            return _ENGINE["ocr"]
        try:
            from rapidocr_onnxruntime import RapidOCR
            _ENGINE["ocr"] = RapidOCR()
        except Exception:
            _ENGINE["ocr"] = None
        _ENGINE["loaded"] = True
        return _ENGINE["ocr"]


def ocr_pdf_page(pdf_page, *, dpi: int = 150) -> tuple[str, dict]:
    """Run CPU RapidOCR on a single PyMuPDF page object. Returns (text, metadata)."""
    engine = _get_engine()
    if engine is None:
        return "", {"ocr_used": False, "reason": "ocr_engine_unavailable"}
    try:
        pix = pdf_page.get_pixmap(dpi=dpi)
        png_bytes = pix.tobytes("png")
        result, elapse = engine(png_bytes)
        if not result:
            return "", {"ocr_used": True, "lines": 0, "mean_confidence": 0.0}
        lines = []
        confs = []
        for item in result:
            if len(item) >= 3 and item[1]:
                lines.append(str(item[1]).strip())
                try:
                    confs.append(float(item[2]))
                except (TypeError, ValueError):
                    pass
        text = "\n".join(lines)
        mean_conf = round(sum(confs) / len(confs), 4) if confs else 0.0
        warnings = validate_ocr_financial_figures(text)
        return text, {
            "ocr_used": True,
            "lines": len(lines),
            "mean_confidence": mean_conf,
            "numeric_warnings": warnings,
        }
    except Exception as exc:
        return "", {"ocr_used": False, "reason": f"ocr_failed:{type(exc).__name__}"}


def validate_ocr_financial_figures(text: str) -> list[str]:
    """Flag common OCR digit/letter confusions next to currency/crore/lakh units."""
    warnings = []
    # Suspicious letter-in-number tokens next to INR/Rs/crore/lakh (e.g. 'Rs. 1,O50 crore' or 'INR l20 crore')
    for m in re.finditer(r"(?:₹|Rs\.?|INR)\s*([0-9,.\s]*[OlIS][0-9,.OlIS]*)\s*(?:crores?|cr\b|lakhs?|lacs?|million|billion)?", text or "", re.I):
        warnings.append(f"Suspicious OCR numeric token near currency: {m.group(0)[:45]}")
        if len(warnings) >= 5:
            break
    return warnings
