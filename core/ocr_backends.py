"""Modular offline OCR backends, PIL preprocessing, bbox table reconstruction, and Excel ingestion."""

from __future__ import annotations

import asyncio
import importlib.util
import io
import logging
import os
import shutil
import sys
import tempfile
import threading
import time
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

VALID_OCR_BACKENDS = ("auto", "ocria-nano", "vision", "windows_ocr", "tesseract", "none")

_OCR_MIN_IMAGE_WIDTH = 900
_OCR_MAX_UPSCALE_PIXELS = 12_000_000
_XLSX_MAX_ENTRIES = 500
_XLSX_MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_XLSX_MAX_COMPRESSION_RATIO = 100.0

_OCRIA_PARSERS: "OrderedDict[Tuple[Any, ...], Any]" = OrderedDict()
_OCRIA_CACHE_MAX = 4
_OCRIA_CACHE_LOCK = threading.Lock()
_TESS_PROBE_CACHE: Optional[Tuple[bool, Tuple[str, ...]]] = None

try:
    from PIL import Image, ImageChops, ImageFilter, ImageOps

    Image.MAX_IMAGE_PIXELS = 25_000_000
except Exception:  # pragma: no cover
    Image = None  # type: ignore
    ImageChops = None  # type: ignore
    ImageFilter = None  # type: ignore
    ImageOps = None  # type: ignore


@dataclass(frozen=True)
class OCRToken:
    """Single recognized word/line with normalized or pixel top-down coordinates."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float = -1.0


@dataclass
class OCRPageResult:
    """Structured OCR output for a single page or standalone image."""

    page_index: int
    text: str = ""
    tables: List[List[List[str]]] = field(default_factory=list)
    mean_confidence: float = -1.0
    backend: str = "none"
    rotation_deg: int = 0
    warning: str = ""


def pixmap_to_pil(pix: Any) -> Any:
    """Convert a PyMuPDF Pixmap directly to a PIL Image without PNG encode/decode churn."""
    if Image is None:
        raise ImportError("Pillow is not installed")
    mode = "RGBA" if getattr(pix, "alpha", False) else ("RGB" if pix.n >= 3 else "L")
    img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
    if mode == "RGBA":
        return img.convert("RGB")
    return img


def _suppress_colored_stamps(image: Any) -> Any:
    """Wash out high-chroma red/blue wet-stamp ink while preserving dark black text."""
    if Image is None or ImageChops is None:
        return image
    if not isinstance(image, Image.Image) or image.mode not in {"RGB", "RGBA"}:
        return image
    if image.width < 64 or image.height < 64:
        return image
    rgb = image.convert("RGB")
    r, g, b = rgb.split()
    max_c = ImageChops.lighter(ImageChops.lighter(r, g), b)
    min_c = ImageChops.darker(ImageChops.darker(r, g), b)
    chroma = ImageChops.subtract(max_c, min_c)
    chroma_mask = chroma.point(lambda p: 255 if p > 45 else 0)
    bright_mask = max_c.point(lambda p: 255 if p > 90 else 0)
    stamp_mask = ImageChops.darker(chroma_mask, bright_mask)
    gray = rgb.convert("L")
    white_bg = Image.new("L", gray.size, 245)
    return Image.composite(white_bg, gray, stamp_mask)


def _normalize_uneven_lighting(gray: Any) -> Any:
    if Image is None or ImageChops is None or ImageFilter is None:
        return gray
    if gray.width < 64 or gray.height < 64:
        return gray
    bg = gray.resize((max(16, gray.width // 8), max(16, gray.height // 8)), Image.Resampling.BILINEAR)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=3)).resize(gray.size, Image.Resampling.BILINEAR)
    bg_min, bg_max = bg.getextrema()
    if (bg_max - bg_min) < 60:
        return gray
    return ImageChops.invert(ImageChops.subtract(bg, gray))


def _row_projection_variance(gray_small: Any) -> float:
    w, h = gray_small.size
    if w <= 0 or h <= 1:
        return 0.0
    pixels = gray_small.tobytes()
    row_means = [sum(pixels[r * w : (r + 1) * w]) / w for r in range(h)]
    overall = sum(row_means) / h
    return sum((val - overall) ** 2 for val in row_means) / h


def _deskew_small_angle(gray: Any) -> Any:
    if Image is None or gray.width < 200 or gray.height < 200:
        return gray
    probe_w = min(240, gray.width)
    probe_h = max(32, int(round(gray.height * (probe_w / gray.width))))
    probe = gray.resize((probe_w, probe_h), Image.Resampling.BILINEAR)
    base_var = _row_projection_variance(probe)
    if base_var <= 0.0:
        return gray
    best_angle = 0.0
    best_var = base_var
    for angle in (-4.0, -3.0, -2.0, -1.0, 1.0, 2.0, 3.0, 4.0):
        var = _row_projection_variance(probe.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=255))
        if var > best_var:
            best_var = var
            best_angle = angle
    if best_angle != 0.0 and best_var > base_var * 1.12:
        return gray.rotate(best_angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    return gray


def _upscale_small_image_for_ocr(image: Any) -> Any:
    if Image is None or not isinstance(image, Image.Image):
        return image
    w, h = image.size
    should_scale = w < _OCR_MIN_IMAGE_WIDTH or (min(w, h) >= 200 and max(w, h) < 1400)
    if not should_scale or w <= 0 or h <= 0:
        return image
    target_max = min(2400, max(w, h) * 2)
    scale = min(2.0, target_max / float(max(w, h)))
    if scale <= 1.05:
        return image
    new_w, new_h = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    if new_w * new_h > _OCR_MAX_UPSCALE_PIXELS:
        return image
    return image.resize((new_w, new_h), Image.Resampling.LANCZOS)


def preprocess_image_for_ocr(image: Any) -> Any:
    """Apply stamp suppression, lighting normalization, small-angle deskew, contrast, and sharpen."""
    if Image is None or ImageOps is None or ImageFilter is None or not isinstance(image, Image.Image):
        return image
    img = ImageOps.exif_transpose(image)
    img = _upscale_small_image_for_ocr(img)
    desat = _suppress_colored_stamps(img)
    gray = desat.convert("L") if desat.mode != "L" else desat
    lit = _normalize_uneven_lighting(gray)
    aligned = _deskew_small_angle(lit)
    return ImageOps.autocontrast(aligned, cutoff=1).filter(ImageFilter.SHARPEN)


# ---------------------------------------------------------------------------
# OCRia-nano (LiteParse) local table & text OCR
# ---------------------------------------------------------------------------


def ocria_model_dir() -> Optional[Path]:
    """Locate installed ocria-nano model bundle (env, PyInstaller _MEIPASS, repo, LOCALAPPDATA, or ~/.cache)."""
    candidates: List[Path] = []
    env_dir = os.environ.get("LITEPARSE_MODEL_DIR", "").strip()
    if env_dir:
        p = Path(env_dir)
        candidates.extend([p / "ocria-nano", p])
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "models" / "ocria-nano")
    repo_root = Path(__file__).resolve().parent.parent
    candidates.append(repo_root / "models" / "ocria-nano")
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        candidates.append(Path(local_app_data) / "liteparse" / "models" / "ocria-nano")
    candidates.append(Path.home() / "AppData" / "Local" / "liteparse" / "models" / "ocria-nano")
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    if xdg_cache:
        candidates.append(Path(xdg_cache) / "liteparse" / "models" / "ocria-nano")
    candidates.append(Path.home() / ".cache" / "liteparse" / "models" / "ocria-nano")
    for cand in candidates:
        if (
            (cand / "det.onnx").is_file()
            and (cand / "tablenet.onnx").is_file()
            and ((cand / "rec_latin.onnx").is_file() or (cand / "rec_world.onnx").is_file())
        ):
            return cand
    return None


def _ensure_ocria_runtime_env() -> Optional[Path]:
    model_dir = ocria_model_dir()
    if model_dir is None:
        return None
    if not os.environ.get("LITEPARSE_MODEL_DIR"):
        os.environ["LITEPARSE_MODEL_DIR"] = str(model_dir.parent)
    if not os.environ.get("ORT_DYLIB_PATH"):
        for lib_name in ("libonnxruntime.dylib", "libonnxruntime.so", "onnxruntime.dll"):
            cand = model_dir / "runtime" / lib_name
            if not cand.is_file():
                cand_hit = next(model_dir.rglob(lib_name), None)
                if cand_hit is not None and cand_hit.is_file():
                    cand = cand_hit
            if cand.is_file():
                os.environ["ORT_DYLIB_PATH"] = str(cand)
                break
    return model_dir


def is_ocria_available() -> bool:
    return importlib.util.find_spec("liteparse") is not None and ocria_model_dir() is not None


def _get_ocria_parser(target_pages: Optional[str] = None, dpi: Optional[float] = 200.0) -> Any:
    from liteparse import LiteParse

    _ensure_ocria_runtime_env()
    key = (target_pages, dpi)
    with _OCRIA_CACHE_LOCK:
        parser = _OCRIA_PARSERS.get(key)
        if parser is not None:
            _OCRIA_PARSERS.move_to_end(key)
            return parser
        kwargs: Dict[str, Any] = {
            "ocr_backend": "ocria-nano",
            "extract_blocks": True,
            "ocr_despeckle_scans": True,
            "continue_on_page_error": True,
            "quiet": True,
        }
        if target_pages:
            kwargs["target_pages"] = target_pages
        if dpi is not None:
            kwargs["dpi"] = dpi
        parser = LiteParse(**kwargs)
        _OCRIA_PARSERS[key] = parser
        while len(_OCRIA_PARSERS) > _OCRIA_CACHE_MAX:
            _OCRIA_PARSERS.popitem(last=False)
        return parser


def _tables_from_liteparse_page(pg: Any) -> List[List[List[str]]]:
    tables: List[List[List[str]]] = []
    for blk in getattr(pg, "blocks", None) or []:
        if getattr(blk, "kind", "") not in ("table", "merged_table"):
            continue
        matrix: List[List[str]] = []
        hdr = getattr(blk, "header", None)
        if hdr:
            matrix.append([str(getattr(c, "text", "") or "").strip() for c in hdr])
        for row in getattr(blk, "rows", None) or []:
            matrix.append([str(getattr(c, "text", "") or "").strip() for c in row])
        if matrix and any(any(cell for cell in r) for r in matrix):
            tables.append(matrix)
    return tables


def _run_ocria_file(file_path: Path, target_pages: Optional[str] = None, timeout_s: float = 45.0) -> List[OCRPageResult]:
    parser = _get_ocria_parser(target_pages=target_pages, dpi=200.0)
    outcome: Dict[str, Any] = {}

    def _worker() -> None:
        try:
            outcome["parsed"] = parser.parse(str(file_path))
        except Exception as exc:
            outcome["err"] = exc

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    t.join(timeout=max(5.0, float(timeout_s)))
    if t.is_alive():
        raise TimeoutError(f"OCRia-nano timed out after {timeout_s:.1f}s")
    if "err" in outcome:
        raise outcome["err"]
    parsed = outcome.get("parsed")
    results: List[OCRPageResult] = []
    for idx, pg in enumerate(getattr(parsed, "pages", None) or []):
        p_num = int(getattr(pg, "page_num", idx + 1) or (idx + 1)) - 1
        txt = str(getattr(pg, "text", "") or "").strip()
        tables = _tables_from_liteparse_page(pg)
        results.append(
            OCRPageResult(
                page_index=max(0, p_num),
                text=txt,
                tables=tables,
                mean_confidence=78.0 if txt or tables else 0.0,
                backend="ocria-nano",
            )
        )
    if not results and str(getattr(parsed, "text", "") or "").strip():
        txt = str(parsed.text).strip()
        results.append(
            OCRPageResult(
                page_index=0,
                text=txt,
                tables=[],
                mean_confidence=78.0,
                backend="ocria-nano",
            )
        )
    return results


# ---------------------------------------------------------------------------
# OS-Native (macOS Vision / Windows WinRT) & Tesseract TSV backends
# ---------------------------------------------------------------------------


def is_vision_available() -> bool:
    if sys.platform != "darwin":
        return False
    return importlib.util.find_spec("ocrmac") is not None and importlib.util.find_spec("Vision") is not None


def _run_vision_tokens(image: Any) -> Tuple[str, List[OCRToken], float]:
    from ocrmac import ocrmac

    rgb = image.convert("RGB") if image.mode != "RGB" else image
    w, h = rgb.size
    annotations = ocrmac.OCR(rgb, recognition_level="accurate", language_preference=["tr-TR", "en-US"]).recognize()
    tokens: List[OCRToken] = []
    confs: List[float] = []
    lines: List[str] = []
    for item in annotations or []:
        if len(item) < 3:
            continue
        text, conf, bbox = str(item[0] or "").strip(), float(item[1] or 0.0), item[2]
        if not text:
            continue
        bx, by, bw, bh = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
        # Vision y-axis is bottom-up normalized [0..1]; flip to top-down pixels
        x0 = bx * w
        x1 = (bx + bw) * w
        y0 = (1.0 - (by + bh)) * h
        y1 = (1.0 - by) * h
        conf_pct = max(0.0, min(100.0, conf * 100.0))
        tokens.append(OCRToken(text=text, x0=x0, y0=y0, x1=x1, y1=y1, confidence=conf_pct))
        confs.append(conf_pct)
        lines.append(text)
    mean_conf = sum(confs) / len(confs) if confs else -1.0
    return "\n".join(lines), tokens, mean_conf


def is_windows_ocr_available() -> bool:
    if sys.platform != "win32":
        return False
    return (
        importlib.util.find_spec("winrt.windows.media.ocr") is not None
        and importlib.util.find_spec("winrt.windows.graphics.imaging") is not None
        and importlib.util.find_spec("winrt.windows.storage.streams") is not None
    )


def _run_windows_ocr_tokens(image: Any) -> Tuple[str, List[OCRToken], float]:  # pragma: no cover (win32 only)
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import Buffer, InMemoryRandomAccessStream

    rgb = image.convert("RGB") if image.mode != "RGB" else image
    png_buf = io.BytesIO()
    rgb.save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()

    async def _recognize():
        engine = None
        for tag in ("tr-TR", "en-US"):
            try:
                lang = Language(tag)
                if OcrEngine.is_language_supported(lang):
                    engine = OcrEngine.try_create_from_language(lang)
                    if engine is not None:
                        break
            except Exception:
                continue
        if engine is None:
            engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise RuntimeError("No Windows OCR language pack installed.")

        stream = InMemoryRandomAccessStream()
        buf = Buffer(len(png_bytes))
        buf.length = len(png_bytes)
        mv = memoryview(buf)
        mv[: len(png_bytes)] = png_bytes
        await stream.write_async(buf)
        stream.seek(0)
        decoder = await BitmapDecoder.create_async(stream)
        bmp = await decoder.get_software_bitmap_async()
        return await engine.recognize_async(bmp)

    res = asyncio.run(_recognize())
    tokens: List[OCRToken] = []
    lines: List[str] = []
    for line in getattr(res, "lines", []) or []:
        ltxt = str(getattr(line, "text", "") or "").strip()
        if ltxt:
            lines.append(ltxt)
        for word in getattr(line, "words", []) or []:
            wtxt = str(getattr(word, "text", "") or "").strip()
            rect = getattr(word, "bounding_rect", None)
            if wtxt and rect is not None:
                tokens.append(
                    OCRToken(
                        text=wtxt,
                        x0=float(rect.x),
                        y0=float(rect.y),
                        x1=float(rect.x + rect.width),
                        y1=float(rect.y + rect.height),
                        confidence=80.0,
                    )
                )
    return "\n".join(lines), tokens, (80.0 if tokens else -1.0)


def _probe_tesseract() -> Tuple[bool, Tuple[str, ...]]:
    global _TESS_PROBE_CACHE
    if _TESS_PROBE_CACHE is not None:
        return _TESS_PROBE_CACHE
    if importlib.util.find_spec("pytesseract") is None or shutil.which("tesseract") is None:
        _TESS_PROBE_CACHE = (False, ())
        return _TESS_PROBE_CACHE
    try:
        import pytesseract

        langs = tuple(pytesseract.get_languages(config=""))
        _TESS_PROBE_CACHE = (True, langs)
    except Exception:
        _TESS_PROBE_CACHE = (True, ("eng",))
    return _TESS_PROBE_CACHE


def is_tesseract_available() -> bool:
    return _probe_tesseract()[0]


def _run_tesseract_tokens(image: Any, *, lang: Optional[str] = None, timeout: int = 15) -> Tuple[str, List[OCRToken], float]:
    import pytesseract

    _, installed_langs = _probe_tesseract()
    eff_lang = lang or ("tur+eng" if ("tur" in installed_langs and "eng" in installed_langs) else ("tur" if "tur" in installed_langs else "eng"))
    data = pytesseract.image_to_data(image, lang=eff_lang, output_type=pytesseract.Output.DICT, timeout=timeout)
    tokens: List[OCRToken] = []
    confs: List[float] = []
    lines_by_key: Dict[Tuple[int, int, int], List[str]] = {}
    n = len(data.get("text", []))
    for i in range(n):
        txt = str(data["text"][i] or "").strip()
        if not txt:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        x = float(data["left"][i])
        y = float(data["top"][i])
        w = float(data["width"][i])
        h = float(data["height"][i])
        tokens.append(OCRToken(text=txt, x0=x, y0=y, x1=x + w, y1=y + h, confidence=conf))
        if conf >= 0:
            confs.append(conf)
        key = (int(data.get("block_num", [0])[i]), int(data.get("par_num", [0])[i]), int(data.get("line_num", [0])[i]))
        lines_by_key.setdefault(key, []).append(txt)
    text = "\n".join(" ".join(words) for words in lines_by_key.values())
    mean_conf = sum(confs) / len(confs) if confs else -1.0
    return text, tokens, mean_conf


# ---------------------------------------------------------------------------
# Spatial Bbox -> 2D Table Matrix Reconstructor & Orientation Retry
# ---------------------------------------------------------------------------


def reconstruct_tables_from_tokens(tokens: Sequence[OCRToken]) -> List[List[List[str]]]:
    """Group OCR tokens with bounding boxes into a 2D table matrix if >= 3 columns x >= 2 rows."""
    valid = [t for t in tokens if t.text.strip()]
    if len(valid) < 6:
        return []

    heights = sorted(max(4.0, t.y1 - t.y0) for t in valid)
    median_h = heights[len(heights) // 2]
    row_tol = max(6.0, median_h * 0.65)

    # 1. Cluster tokens into horizontal rows
    sorted_by_y = sorted(valid, key=lambda t: ((t.y0 + t.y1) / 2.0, t.x0))
    rows: List[List[OCRToken]] = []
    row_centers: List[float] = []
    for tok in sorted_by_y:
        cy = (tok.y0 + tok.y1) / 2.0
        if not rows or abs(cy - row_centers[-1]) > row_tol:
            rows.append([tok])
            row_centers.append(cy)
        else:
            rows[-1].append(tok)
            row_centers[-1] = sum((t.y0 + t.y1) / 2.0 for t in rows[-1]) / len(rows[-1])

    if len(rows) < 2:
        return []

    # 2. Estimate column anchors using X-interval gaps across multi-token rows
    # Merge adjacent tokens on the same row separated by small word spacing
    col_tol = max(14.0, median_h * 1.4)
    merged_cells_per_row: List[List[Tuple[float, str]]] = []
    for r in rows:
        r_sorted = sorted(r, key=lambda t: t.x0)
        row_cells: List[List[OCRToken]] = [[r_sorted[0]]]
        for tok in r_sorted[1:]:
            if tok.x0 - row_cells[-1][-1].x1 <= col_tol:
                row_cells[-1].append(tok)
            else:
                row_cells.append([tok])
        merged_cells_per_row.append([(grp[0].x0, " ".join(t.text for t in grp)) for grp in row_cells])

    # Cluster cell x0 coordinates into global column buckets
    all_x0 = sorted(x for r in merged_cells_per_row for x, _ in r)
    if not all_x0:
        return []
    col_anchors: List[float] = [all_x0[0]]
    anchor_tol = max(24.0, median_h * 2.2)
    for x in all_x0[1:]:
        if x - col_anchors[-1] > anchor_tol:
            col_anchors.append(x)

    if len(col_anchors) < 3:
        return []

    matrix: List[List[str]] = []
    for r_cells in merged_cells_per_row:
        if len(r_cells) == 0:
            continue
        grid_row = [""] * len(col_anchors)
        for x, txt in r_cells:
            c_idx = min(range(len(col_anchors)), key=lambda idx: abs(col_anchors[idx] - x))
            grid_row[c_idx] = (grid_row[c_idx] + " " + txt).strip() if grid_row[c_idx] else txt
        if any(grid_row):
            matrix.append(grid_row)

    return [matrix] if len(matrix) >= 2 else []


# ---------------------------------------------------------------------------
# Backend Selection, Status & Unified Extraction
# ---------------------------------------------------------------------------


def resolve_ocr_backend(preferred: Optional[str] = None) -> str:
    """Resolve active offline OCR backend: 'ocria-nano', 'vision', 'windows_ocr', 'tesseract', or ''."""
    pref = (preferred or os.environ.get("API5L_OCR_BACKEND") or "auto").strip().lower()
    if pref not in VALID_OCR_BACKENDS:
        pref = "auto"
    if pref == "none":
        return ""
    if pref == "ocria-nano":
        return "ocria-nano" if is_ocria_available() else ""
    if pref == "vision":
        return "vision" if is_vision_available() else ""
    if pref == "windows_ocr":
        return "windows_ocr" if is_windows_ocr_available() else ""
    if pref == "tesseract":
        return "tesseract" if is_tesseract_available() else ""

    # auto cascade: OCRia-nano (table-aware) -> OS native -> Tesseract
    if is_ocria_available():
        return "ocria-nano"
    if sys.platform == "darwin" and is_vision_available():
        return "vision"
    if sys.platform == "win32" and is_windows_ocr_available():
        return "windows_ocr"
    if is_tesseract_available():
        return "tesseract"
    return ""


def ocr_engine_details(preferred: Optional[str] = None) -> Dict[str, Any]:
    """Return normalized capability metadata for UI status pills and diagnostics."""
    ocria_dir = ocria_model_dir()
    ocria_ok = is_ocria_available()
    vision_ok = is_vision_available()
    winrt_ok = is_windows_ocr_available()
    tess_ok, tess_langs = _probe_tesseract()
    active = resolve_ocr_backend(preferred)
    label_map = {
        "ocria-nano": "OCRia-nano (Yerel Tablo OCR)",
        "vision": "macOS Vision OCR",
        "windows_ocr": "Windows WinRT OCR",
        "tesseract": f"Tesseract OCR ({'+'.join(tess_langs[:2]) or 'eng'})",
    }
    status_text = (
        f"Hazır: {label_map[active]}"
        if active in label_map
        else "Yerel OCR kurulu değil (Dijital PDF / Excel tam desteklenir)"
    )
    return {
        "available": bool(active),
        "active_backend": active or "none",
        "configured_backend": (preferred or "auto"),
        "backends": {
            "ocria_nano": ocria_ok,
            "vision": vision_ok,
            "windows_ocr": winrt_ok,
            "tesseract": tess_ok,
        },
        "model_dir": str(ocria_dir) if ocria_dir else None,
        "xlsx_supported": importlib.util.find_spec("openpyxl") is not None,
        "xls_supported": importlib.util.find_spec("xlrd") is not None,
        "status_text": status_text,
    }


def _ocr_single_pil_with_tokens(image: Any, backend: str) -> OCRPageResult:
    """Run Vision, WinRT, Tesseract TSV, or OCRia-nano on a preprocessed PIL image."""
    if backend == "ocria-nano":
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                tf.write(buf.getvalue())
                tmp_path = Path(tf.name)
            pages = _run_ocria_file(tmp_path)
            return pages[0] if pages else OCRPageResult(page_index=0, backend="ocria-nano")
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    token_fn: Callable[[Any], Tuple[str, List[OCRToken], float]]
    if backend == "vision":
        token_fn = _run_vision_tokens
    elif backend == "windows_ocr":
        token_fn = _run_windows_ocr_tokens
    else:
        token_fn = _run_tesseract_tokens

    text, tokens, mean_conf = token_fn(image)
    tables = reconstruct_tables_from_tokens(tokens)
    return OCRPageResult(
        page_index=0,
        text=text,
        tables=tables,
        mean_confidence=mean_conf,
        backend=backend,
    )


def extract_ocr_from_image(
    file_bytes: bytes,
    *,
    preferred_backend: Optional[str] = None,
) -> OCRPageResult:
    """Validate, preprocess, auto-orient (0/90/180/270), and OCR a standalone image."""
    if Image is None:
        raise RuntimeError("ocr_unavailable")
    with Image.open(io.BytesIO(file_bytes)) as probe:
        probe.verify()
    with Image.open(io.BytesIO(file_bytes)) as raw_img:
        raw_img.load()
        if raw_img.width <= 0 or raw_img.height <= 0:
            raise ValueError("Empty image dimensions")
        backend = resolve_ocr_backend(preferred_backend)
        if not backend:
            raise RuntimeError("ocr_unavailable")
        pre = preprocess_image_for_ocr(raw_img)
        best = _ocr_single_pil_with_tokens(pre, backend)
        best.rotation_deg = 0
        # 4-way auto-orientation retry if 0 deg yielded very little text/tables
        if not best.tables and len(best.text.strip()) < 30:
            best_score = len(best.text.strip()) + (50 if best.tables else 0)
            for deg in (90, 270, 180):
                rotated = pre.rotate(-deg, expand=True, fillcolor=255)
                cand = _ocr_single_pil_with_tokens(rotated, backend)
                cand_score = len(cand.text.strip()) + (50 if cand.tables else 0)
                if cand_score > best_score + 20:
                    best = cand
                    best.rotation_deg = deg
                    best_score = cand_score
                    if cand.tables:
                        break
        return best


def extract_ocr_from_pdf_pages(
    doc: Any,
    file_bytes: bytes,
    scanned_indices: Sequence[int],
    *,
    preferred_backend: Optional[str] = None,
    deadline_monotonic: Optional[float] = None,
) -> Tuple[List[OCRPageResult], Optional[str]]:
    """Run local OCR on scanned PDF page indices, preferring OCRia-nano PDF block extraction."""
    if not scanned_indices:
        return [], None
    backend = resolve_ocr_backend(preferred_backend)
    if not backend:
        return [], "ocr_unavailable"

    results: List[OCRPageResult] = []
    if backend == "ocria-nano":
        remaining = max(10.0, (deadline_monotonic - time.monotonic())) if deadline_monotonic else 45.0
        target_pages = ",".join(str(i + 1) for i in scanned_indices)
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
                tf.write(file_bytes)
                tmp_path = Path(tf.name)
            results = _run_ocria_file(tmp_path, target_pages=target_pages, timeout_s=remaining)
            return results, None
        except TimeoutError as exc:
            logger.warning("OCRia-nano PDF extraction timed out: %s", exc)
            return [], "ocr_timeout"
        except Exception as exc:
            logger.warning("OCRia-nano PDF extraction failed (%s), trying OS/Tesseract fallback", exc)
            # Fall back to OS/Tesseract if available
            fallback_backend = (
                "vision" if is_vision_available() else ("windows_ocr" if is_windows_ocr_available() else ("tesseract" if is_tesseract_available() else ""))
            )
            if not fallback_backend:
                return [], "ocr_timeout" if "timeout" in str(exc).lower() else "ocr_unavailable"
            backend = fallback_backend
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    import fitz

    for p_idx in scanned_indices:
        if deadline_monotonic and time.monotonic() >= deadline_monotonic:
            return results, "ocr_timeout"
        page = doc[p_idx]
        rect = page.rect
        max_dim = max(rect.width, rect.height, 1.0)
        scale = min(200.0 / 72.0, 2400.0 / max_dim)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        try:
            pil_img = pixmap_to_pil(pix)
        finally:
            del pix
        pre = preprocess_image_for_ocr(pil_img)
        page_res = _ocr_single_pil_with_tokens(pre, backend)
        page_res.page_index = p_idx
        if not page_res.tables and len(page_res.text.strip()) < 30:
            for deg in (90, 270):
                rot = pre.rotate(-deg, expand=True, fillcolor=255)
                cand = _ocr_single_pil_with_tokens(rot, backend)
                if len(cand.text.strip()) > len(page_res.text.strip()) + 20 or cand.tables:
                    cand.page_index = p_idx
                    cand.rotation_deg = deg
                    page_res = cand
                    break
        results.append(page_res)
    return results, None


# ---------------------------------------------------------------------------
# Direct Excel (.xlsx / .xls) Ingestion with ZIP-Bomb & XXE Guards
# ---------------------------------------------------------------------------


def _validate_xlsx_zip(file_bytes: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes), "r") as zf:
            infos = zf.infolist()
            if len(infos) > _XLSX_MAX_ENTRIES:
                raise ValueError("ZIP entry limit exceeded in .xlsx")
            total_uncompressed = 0
            for info in infos:
                name_low = info.filename.lower()
                if name_low.endswith(".bin") or "vbaproject" in name_low or "externallinks" in name_low:
                    raise ValueError("Unsafe macro or external link inside .xlsx")
                total_uncompressed += max(0, info.file_size)
                if total_uncompressed > _XLSX_MAX_UNCOMPRESSED_BYTES:
                    raise ValueError("Uncompressed .xlsx size limit exceeded")
                if info.file_size > 100_000 and info.compress_size > 0 and (info.file_size / info.compress_size) > _XLSX_MAX_COMPRESSION_RATIO:
                    raise ValueError("Suspicious ZIP compression ratio in .xlsx")
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid .xlsx archive") from exc


def extract_spreadsheet_tables(file_bytes: bytes, filename: str) -> Tuple[str, List[List[List[str]]]]:
    """Extract cell matrices from .xlsx or .xls directly with ZIP-bomb & macro protection."""
    fn_low = (filename or "").lower()
    matrices: List[List[List[str]]] = []
    text_lines: List[str] = []

    if fn_low.endswith(".xlsx"):
        _validate_xlsx_zip(file_bytes)
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
        try:
            for ws in wb.worksheets[:15]:
                sheet_matrix: List[List[str]] = []
                for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                    if r_idx >= 600:
                        break
                    cells = [str(c).strip() if c is not None else "" for c in row[:25]]
                    if any(cells):
                        sheet_matrix.append(cells)
                        text_lines.append(" | ".join(c for c in cells if c))
                if sheet_matrix:
                    matrices.append(sheet_matrix)
        finally:
            wb.close()
    elif fn_low.endswith(".xls"):
        import xlrd

        wb = xlrd.open_workbook(file_contents=file_bytes)
        for sheet in wb.sheets()[:15]:
            sheet_matrix = []
            for r_idx in range(min(sheet.nrows, 600)):
                cells = [str(sheet.cell_value(r_idx, c_idx)).strip() for c_idx in range(min(sheet.ncols, 25))]
                if any(cells):
                    sheet_matrix.append(cells)
                    text_lines.append(" | ".join(c for c in cells if c))
            if sheet_matrix:
                matrices.append(sheet_matrix)
    else:
        raise ValueError("Unsupported spreadsheet extension")

    return "\n".join(text_lines), matrices
