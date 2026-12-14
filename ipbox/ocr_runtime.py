from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
_RAPID_ENGINE: Any = None
_RAPID_KIND = ""
_RAPID_INIT = False
_RAPID_LOCK = threading.RLock()


def _existing(paths: Iterable[Path]) -> Optional[Path]:
    for p in paths:
        try:
            if p and p.is_file():
                return p
        except Exception:
            pass
    return None


def find_tesseract() -> str:
    """Return a usable tesseract executable, including common Windows installs.

    The previous build relied only on PATH. On Windows the UB Mannheim installer
    is frequently installed in Program Files without being visible to the Python
    process that started the app, so we resolve standard locations explicitly.
    """
    env = (os.environ.get("TESSERACT_CMD") or "").strip().strip('"')
    if env and Path(env).is_file():
        return str(Path(env))
    found = shutil.which("tesseract")
    if found:
        return found
    if os.name != "nt":
        return ""

    candidates = []
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(key)
        if not base:
            continue
        b = Path(base)
        candidates.extend([
            b / "Tesseract-OCR" / "tesseract.exe",
            b / "Programs" / "Tesseract-OCR" / "tesseract.exe",
            b / "Programs" / "Tesseract OCR" / "tesseract.exe",
        ])
    user = os.environ.get("USERPROFILE")
    if user:
        u = Path(user)
        candidates.extend([
            u / "scoop" / "apps" / "tesseract" / "current" / "tesseract.exe",
            u / "AppData" / "Local" / "Programs" / "Tesseract-OCR" / "tesseract.exe",
        ])
    p = _existing(candidates)
    return str(p) if p else ""


def tesseract_languages(cmd: str = "") -> Tuple[str, ...]:
    cmd = cmd or find_tesseract()
    if not cmd:
        return tuple()
    try:
        cp = subprocess.run([cmd, "--list-langs"], capture_output=True, text=True,
                            timeout=8, encoding="utf-8", errors="replace")
        txt = (cp.stdout or "") + "\n" + (cp.stderr or "")
        langs = []
        for line in txt.splitlines():
            s = line.strip()
            if not s or s.lower().startswith("list of available languages"):
                continue
            if " " not in s and len(s) <= 32:
                langs.append(s)
        return tuple(dict.fromkeys(langs))
    except Exception:
        return tuple()


def preferred_tesseract_lang(cmd: str = "") -> str:
    langs = set(tesseract_languages(cmd))
    if "fra" in langs and "eng" in langs:
        return "fra+eng"
    if "fra" in langs:
        return "fra"
    if "eng" in langs:
        return "eng"
    # Tesseract can still have a configured default even when --list-langs fails.
    return "eng"


def configure_pytesseract() -> Tuple[Any, str, str]:
    """Return (pytesseract module, executable, language) or raise."""
    import pytesseract  # type: ignore
    cmd = find_tesseract()
    if not cmd:
        raise RuntimeError("Tesseract executable introuvable")
    pytesseract.pytesseract.tesseract_cmd = cmd
    # Real executable check instead of merely trusting shutil.which().
    cp = subprocess.run([cmd, "--version"], capture_output=True, text=True, timeout=8,
                        encoding="utf-8", errors="replace")
    if cp.returncode != 0:
        raise RuntimeError("Tesseract détecté mais inexécutable")
    return pytesseract, cmd, preferred_tesseract_lang(cmd)


def get_rapid_ocr() -> Tuple[str, Any]:
    """Prefer the maintained RapidOCR package; support legacy installs as fallback."""
    global _RAPID_ENGINE, _RAPID_KIND, _RAPID_INIT
    if _RAPID_INIT:
        return _RAPID_KIND, _RAPID_ENGINE
    with _RAPID_LOCK:
        if _RAPID_INIT:
            return _RAPID_KIND, _RAPID_ENGINE
        # Current RapidOCR (3.x). The old rapidocr_onnxruntime package is retired.
        try:
            from rapidocr import RapidOCR  # type: ignore
            try:
                _RAPID_ENGINE = RapidOCR(params={"Global.log_level": "critical"})
            except Exception:
                _RAPID_ENGINE = RapidOCR()
            _RAPID_KIND = "rapidocr"
        except Exception:
            try:
                from rapidocr_onnxruntime import RapidOCR  # type: ignore
                _RAPID_ENGINE = RapidOCR()
                _RAPID_KIND = "rapidocr_onnxruntime_legacy"
            except Exception:
                _RAPID_ENGINE = None
                _RAPID_KIND = ""
        _RAPID_INIT = True
    return _RAPID_KIND, _RAPID_ENGINE


def rapidocr_text(image_bytes: bytes) -> Tuple[str, Optional[float]]:
    kind, engine = get_rapid_ocr()
    if not engine:
        return "", 0.0
    start = time.perf_counter()
    with _RAPID_LOCK:
        if kind == "rapidocr":
            # Modern RapidOCR returns a dataclass with .txts/.scores.
            try:
                result = engine(image_bytes)
            except Exception:
                # Some versions prefer a numpy image.
                from PIL import Image  # type: ignore
                import numpy as np  # type: ignore
                arr = np.asarray(Image.open(io.BytesIO(image_bytes)).convert("RGB"))
                result = engine(arr)
            txts = getattr(result, "txts", None)
            scores = getattr(result, "scores", None)
            txts = list(txts) if txts is not None else []
            scores = list(scores) if scores is not None else []
            text = "\n".join(str(x) for x in txts if x)
            conf = float(sum(float(x) for x in scores) / max(1, len(scores))) if scores else None
            return text, conf
        # Legacy API returns (result, elapsed) where result rows contain text at index 1.
        result, _elapsed = engine(image_bytes)
        rows = result or []
        text = "\n".join(str(x[1]) for x in rows if len(x) > 1 and x[1])
        confs = [float(x[2]) for x in rows if len(x) > 2 and isinstance(x[2], (int, float))]
        conf = sum(confs) / max(1, len(confs)) if confs else None
        return text, conf


def _text_quality(text: str) -> float:
    import re
    if not text:
        return 0.0
    tokens = re.findall(r"[A-Za-zÀ-ÿ0-9€%]{2,}", text)
    useful = sum(1 for x in tokens if any(c.isalpha() for c in x) or any(c.isdigit() for c in x))
    low = text.lower()
    domain = sum(low.count(k) for k in (
        "impôt", "fiscal", "réclamation", "rectification", "tribunal", "article",
        "société", "ip box", "délai", "montant", "exercice", "service",
    ))
    weird = sum(1 for c in text if ord(c) < 32 and c not in "\n\r\t")
    return len(text) + useful * 4 + domain * 180 - weird * 50


def tesseract_text(image_bytes: bytes, psm: int = 6, want_confidence: bool = False) -> Tuple[str, Optional[float], str]:
    """Run Tesseract with a real executable check and report mean confidence."""
    pyt, cmd, lang = configure_pytesseract()
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps  # type: ignore
    im = Image.open(io.BytesIO(image_bytes)).convert("L")
    im = ImageOps.autocontrast(im)
    # Mild sharpening/contrast is intentionally conservative for administrative scans.
    im = ImageEnhance.Contrast(im).enhance(1.18)
    im = im.filter(ImageFilter.SHARPEN)
    config = f"--oem 1 --psm {int(psm)} -c preserve_interword_spaces=1"
    if want_confidence:
        try:
            data = pyt.image_to_data(im, lang=lang, config=config, output_type=pyt.Output.DICT, timeout=90)
            lines = {}; vals = []
            for index, word in enumerate(data.get('text', [])):
                word = str(word or '').strip()
                if not word:continue
                key = tuple((data.get(field) or [0]*len(data['text']))[index] for field in ('block_num','par_num','line_num'))
                lines.setdefault(key, []).append(word)
                try:
                    value = float(data['conf'][index])
                    if value >= 0:vals.append((value,len(word)))
                except (ValueError,TypeError,IndexError,KeyError):pass
            text = '\n'.join(' '.join(words) for words in lines.values())
            conf = sum(value*weight for value,weight in vals)/sum(weight for _,weight in vals) if vals else None
            return text, conf, f"{Path(cmd).name}:{lang}:psm{psm}"
        except Exception:
            pass
    text = pyt.image_to_string(im, lang=lang, config=config, timeout=90)
    return text, None, f"{Path(cmd).name}:{lang}:psm{psm}"


def engine_status(deep: bool = False) -> Dict[str, Any]:
    """OCR capability report. deep=True performs actual inference, not just imports."""
    out: Dict[str, Any] = {
        "ok": False,
        "tesseract": {"available": False},
        "rapidocr": {"available": False},
        "pymupdf": {"available": False},
        "deep_test": None,
    }
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore
        out["pymupdf"] = {"available": True, "version": getattr(fitz, "__version__", "")}
    except Exception as e:
        out["pymupdf"] = {"available": False, "error": str(e)}

    try:
        pyt, cmd, lang = configure_pytesseract()
        version = str(pyt.get_tesseract_version()).splitlines()[0]
        out["tesseract"] = {
            "available": True,
            "path": cmd,
            "version": version,
            "language": lang,
            "languages": list(tesseract_languages(cmd)),
        }
    except Exception as e:
        out["tesseract"] = {"available": False, "error": str(e), "path": find_tesseract()}

    try:
        kind, engine = get_rapid_ocr()
        out["rapidocr"] = {"available": bool(engine), "kind": kind or "not_installed"}
    except Exception as e:
        out["rapidocr"] = {"available": False, "error": str(e)}

    out["ok"] = bool(out["pymupdf"].get("available") and (
        out["tesseract"].get("available") or out["rapidocr"].get("available")
    ))

    if deep:
        test: Dict[str, Any] = {"ok": False, "engines": {}}
        try:
            from PIL import Image, ImageDraw, ImageFont  # type: ignore
            im = Image.new("RGB", (1400, 300), "white")
            draw = ImageDraw.Draw(im)
            font = None
            for fp in (
                Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf",
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            ):
                try:
                    if fp.is_file():
                        font = ImageFont.truetype(str(fp), 54)
                        break
                except Exception:
                    pass
            text_expected = "TEST OCR IP BOX 2026 RECLAMATION FISCALE"
            draw.text((40, 95), text_expected, fill="black", font=font)
            buf = io.BytesIO(); im.save(buf, format="PNG", dpi=(300, 300)); b = buf.getvalue()
            if out["tesseract"].get("available"):
                try:
                    t0 = time.perf_counter(); txt, conf, desc = tesseract_text(b, psm=6, want_confidence=True)
                    ok = "OCR" in txt.upper() and "2026" in txt
                    test["engines"]["tesseract"] = {"ok": ok, "chars": len(txt), "confidence": round(conf, 1) if conf is not None else None, "seconds": round(time.perf_counter()-t0, 2), "detail": desc}
                except Exception as e:
                    test["engines"]["tesseract"] = {"ok": False, "error": str(e)}
            if out["rapidocr"].get("available"):
                try:
                    t0 = time.perf_counter(); txt, conf = rapidocr_text(b)
                    ok = "OCR" in txt.upper() and "2026" in txt
                    test["engines"]["rapidocr"] = {"ok": ok, "chars": len(txt), "confidence": round(conf, 3) if conf is not None else None, "seconds": round(time.perf_counter()-t0, 2)}
                except Exception as e:
                    test["engines"]["rapidocr"] = {"ok": False, "error": str(e)}
            test["ok"] = any(v.get("ok") for v in test["engines"].values())
        except Exception as e:
            test["error"] = str(e)
        out["deep_test"] = test
        out["ok"] = bool(out["ok"] and test.get("ok"))
    return out


def quality_score(text: str) -> float:
    return _text_quality(text)
