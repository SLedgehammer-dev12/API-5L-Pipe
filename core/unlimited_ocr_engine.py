"""
Unlimited-OCR Document Parsing & ITP Ingestion Engine.

Designed for Baidu's Unlimited-OCR (R-SWA Long-Horizon Parsing) model.
Processes both digital (searchable) and scanned PDFs in a single forward pipeline,
extracting structured Inspection & Test Plan (ITP) tables containing:
    - Test Name (Muayene / Test Adı)
    - Test Frequency (Test / Numune Alma Frekansı)
    - Sampling Location (Numune Yeri & Yönü)
    - Specimen Type / Dimensions (Numune Tipi / Boyutu)
    - Test Standard (Test Standardı / Metodu)
    - Acceptance Criteria (Kabul Kriteri / Limit Değerler)
    - Clause Reference (Şartname Maddesi)
"""

import ipaddress
import logging
import os
import re
import socket
import time
import urllib.parse
from typing import Any, Dict, List, Optional

import httpx
from pydantic import ValidationError

from core.database import get_pipe_size_by_mm
from core.itp_criteria_parser import norm_tr
from core.ocr_backends import (
    extract_ocr_from_image,
    extract_ocr_from_pdf_pages,
    extract_spreadsheet_tables,
)
from core.ocr_llm_fallback import (
    extract_itp_with_llm,
    get_ocr_runtime_config,
    is_llm_fallback_active,
)
from core.schemas import ExtractedITPItem

logger = logging.getLogger(__name__)

MAX_PDF_PAGES = 100
MAX_OCR_PAGES = 20
OCR_TOTAL_TIMEOUT_S = 60.0
MAX_REMOTE_OCR_BYTES = 5 * 1024 * 1024

try:
    from PIL import Image as _PILImage

    _PILImage.MAX_IMAGE_PIXELS = 25_000_000
except Exception:
    pass


def _is_forbidden_remote_host(hostname: str) -> bool:
    """Reject link-local / cloud-metadata / unspecified IP targets for SSRF defense."""
    if not hostname:
        return True
    try:
        infos = socket.getaddrinfo(hostname, None)
    except OSError:
        # Allow DNS failure to fail normally on request unless clearly IP literal
        try:
            ip = ipaddress.ip_address(hostname.strip("[]"))
            ip = getattr(ip, "ipv4_mapped", None) or ip
            return ip.is_link_local or ip.is_multicast or ip.is_unspecified
        except ValueError:
            return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
            ip = getattr(ip, "ipv4_mapped", None) or ip
            if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
                return True
        except ValueError:
            continue
    return False



class UnlimitedOCREngine:
    """
    Core document reading engine powered by Unlimited-OCR architecture.
    Handles digital/scanned PDFs and converts them into structured ITP JSON.
    """

    SYSTEM_PROMPT = (
        "Sen uzman bir Boru Kalite Güvence ve Muayene Denetçisisin (API 5L / BOTAŞ ITP Specialist). "
        "Aşağıdaki ITP (Inspection & Test Plan) dokümanındaki tüm testleri, numune frekanslarını ve "
        "kabul kriterlerini eksiksiz oku ve aşağıdaki JSON şemasına dönüştür:\n"
        "[\n"
        "  {\n"
        "    \"test_name\": \"Test veya Muayene Adı\",\n"
        "    \"test_frequency\": \"Test / Numune Alma Sıklığı\",\n"
        "    \"sampling_location\": \"Numune Yeri / Yönü\",\n"
        "    \"specimen_type\": \"Numune Tipi / Boyutu\",\n"
        "    \"test_standard\": \"Uygulanan Standart (ISO / ASTM / API)\",\n"
        "    \"acceptance_criteria\": \"Kabul Kriteri / Limit Değerler\",\n"
        "    \"clause_reference\": \"Şartname Maddesi\"\n"
        "  }\n"
        "]"
    )

    @classmethod
    def classify_document_type(cls, text: str, filename: str) -> Dict[str, Any]:
        """
        Pre-flight gatekeeper to classify uploaded document before auditing.
        Distinguishes ITP Quality Plans from Delivery Schedules and Technical Specifications.
        """
        t = norm_tr(text, ascii_fold=True)
        f = norm_tr(filename, ascii_fold=True)
        comb = f"{t} {f}"

        # 1. Delivery / Shipping schedule
        if any(k in comb for k in ("termin programi", "teslim programi", "teslimat takvimi", "termin plani", "mal alim isi icin nihai teslim", "delivery schedule", "shipping schedule", "sevk takvimi")):
            return {
                "document_type": "DELIVERY_SCHEDULE",
                "is_itp": False,
                "warning_message": "⚠️ DİKKAT: Yüklenen doküman bir 'Teslimat / Termin Programı'dır; Kalite Kontrol ve Muayene Test Planı (ITP) içermemektedir."
            }

        # 2. Technical Specification / Standard document
        is_spec_fn = any(k in f for k in ("5120", "sartname", "spesifikasyon", "specification"))
        is_spec_text = "celik boru sartnamesi" in t or "teknik sartname" in t[:2000] or "sartname hazirlama komisyonu" in t[:2000]
        has_itp_title = "muayene ve test plani" in t[:1000] or "inspection and test plan" in t[:1000] or "itp" in f
        if (is_spec_fn or is_spec_text) and not has_itp_title:
            return {
                "document_type": "TECHNICAL_SPECIFICATION",
                "is_itp": False,
                "warning_message": "⚠️ DİKKAT: Yüklenen doküman bir 'Teknik Şartname' metnidir; imalatçı Muayene ve Test Planı (ITP) tablosu değildir."
            }

        return {
            "document_type": "ITP_DOCUMENT",
            "is_itp": True,
            "warning_message": None
        }

    @classmethod
    def parse_pdf_or_image(
        cls,
        file_bytes: bytes,
        filename: str = "itp_document.pdf",
        api_endpoint: Optional[str] = None,
        ocr_backend: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Parses a PDF, spreadsheet, or image file into structured ITP records.
        Uses native PyMuPDF find_tables() per digital page, local OCR for scanned pages/images,
        optional remote/LLM fallback if configured, or fails closed with structured error codes.
        """
        start_ts = time.monotonic()
        filename_lower = (filename or "itp_document.pdf").lower()
        extracted_text = ""
        tables_found: List[Dict[str, Any]] = []
        warning_msg: Optional[str] = None
        error_code: Optional[str] = None
        diag: Dict[str, Any] = {
            "backend": "none",
            "mean_confidence": None,
            "pages_total": 0,
            "pages_digital": 0,
            "pages_ocred": 0,
            "llm_used": None,
            "elapsed_ms": 0,
            "truncated": False,
        }

        if not file_bytes:
            return cls._build_error_result(
                filename=filename,
                error_code="empty_file",
                warning_message="Yüklenen dosya boş.",
                diag=diag,
                start_ts=start_ts,
            )

        # Resolve API endpoint and runtime OCR backend preference
        endpoint = api_endpoint or os.getenv("UNLIMITED_OCR_API_URL")
        if ocr_backend is None:
            ocr_backend = get_ocr_runtime_config().get("ocr_backend", "auto")

        # 1. Attempt PDF Native Table Extraction, Direct Spreadsheet, or Image OCR
        if filename_lower.endswith(".pdf"):
            pdf_res = cls._extract_pdf_layers(file_bytes, ocr_backend=ocr_backend)
            extracted_text = pdf_res["text"]
            tables_found.extend(pdf_res["tables"])
            error_code = pdf_res.get("error_code")
            warning_msg = pdf_res.get("warning_message")
            diag.update(pdf_res.get("diag", {}))
        elif filename_lower.endswith((".xlsx", ".xls")):
            try:
                sheet_text, matrices = extract_spreadsheet_tables(file_bytes, filename)
                extracted_text = sheet_text
                seen_rows: set = set()
                table_state: Optional[Dict[str, Any]] = None
                for raw_df in matrices:
                    parsed, table_state = cls._parse_table_matrix_into_itp(raw_df, table_state)
                    for item in parsed:
                        row_key = (item["test_name"], item["test_frequency"], item["acceptance_criteria"])
                        if row_key not in seen_rows:
                            seen_rows.add(row_key)
                            item["reading_confidence"] = "HIGH"
                            tables_found.append(item)
                diag.update(
                    {
                        "backend": "spreadsheet",
                        "mean_confidence": 100.0 if tables_found else None,
                        "pages_total": len(matrices),
                        "pages_digital": len(matrices),
                        "pages_ocred": 0,
                    }
                )
            except Exception as e_xls:
                logger.debug(f"Spreadsheet extraction failed ({filename_lower}): {e_xls}")
                error_code = "corrupt_spreadsheet"
                warning_msg = f"Excel dosyası okunamadı veya güvenlik sınırlarını aşıyor: {e_xls}"
        elif any(filename_lower.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp")):
            img_res = cls._extract_image_ocr(file_bytes, filename_lower, ocr_backend=ocr_backend)
            extracted_text = img_res["text"]
            tables_found.extend(img_res["tables"])
            error_code = img_res.get("error_code")
            warning_msg = img_res.get("warning_message")
            diag.update(img_res.get("diag", {}))

        # Fatal structural/security errors (encrypted PDF, corrupt PDF/image/spreadsheet) fail closed immediately
        if error_code in ("encrypted_pdf", "corrupt_pdf", "corrupt_image", "corrupt_spreadsheet"):
            return cls._build_error_result(
                filename=filename,
                error_code=error_code,
                warning_message=warning_msg or "Doküman okunamadı.",
                diag=diag,
                start_ts=start_ts,
                raw_text=extracted_text,
            )

        # 1b. Document Type Pre-flight Classification (only when readable text exists)
        if extracted_text.strip():
            doc_class = cls.classify_document_type(extracted_text, filename)
            if not doc_class["is_itp"]:
                detected_metadata = cls.detect_itp_metadata(extracted_text, [], filename)
                detected_metadata["document_type"] = doc_class["document_type"]
                detected_metadata["is_itp"] = False
                diag["elapsed_ms"] = int((time.monotonic() - start_ts) * 1000)
                return {
                    "status": "warning",
                    "is_fallback": False,
                    "error_code": None,
                    "needs_human_review": True,
                    "warning_message": doc_class["warning_message"],
                    "document_type": doc_class["document_type"],
                    "filename": filename,
                    "engine": "Unlimited-OCR Table & Multi-Column Parser (PyMuPDF 1.23+)",
                    "total_items_found": 0,
                    "raw_text_snippet": extracted_text[:500],
                    "items": [],
                    "detected_metadata": detected_metadata,
                    "ocr_diagnostics": diag,
                }
        else:
            doc_class = {"document_type": "ITP_DOCUMENT", "is_itp": True, "warning_message": None}

        # 2. If Unlimited-OCR remote/local worker endpoint is provided, query it
        if endpoint and not tables_found:
            try:
                ocr_res = cls._call_unlimited_ocr_api(file_bytes, filename, endpoint)
                if ocr_res and isinstance(ocr_res.get("items"), list) and ocr_res["items"]:
                    ocr_res.setdefault("is_fallback", False)
                    ocr_res.setdefault("error_code", None)
                    ocr_res.setdefault("needs_human_review", True)
                    if "detected_metadata" not in ocr_res:
                        ocr_res["detected_metadata"] = cls.detect_itp_metadata(extracted_text, ocr_res["items"], filename)
                    diag["backend"] = "remote_ocr_api"
                    diag["elapsed_ms"] = int((time.monotonic() - start_ts) * 1000)
                    ocr_res.setdefault("ocr_diagnostics", diag)
                    return ocr_res
            except Exception as e:
                logger.warning(f"Unlimited-OCR API call failed, continuing local pipeline: {e}")

        # 3. Structure extracted text into standardized ITP rows if native tables were not detected
        if not tables_found and extracted_text.strip():
            tables_found = cls._parse_text_into_itp_rows(extracted_text)

        # 3b. Layer-3 Optional Hybrid LLM Fallback (only when explicitly enabled & local layers weak)
        mean_c = diag.get("mean_confidence")
        if (
            diag.get("backend") != "spreadsheet"
            and is_llm_fallback_active()
            and (len(tables_found) < 3 or (mean_c is not None and mean_c < 60.0))
        ):
            llm_items, llm_provider = extract_itp_with_llm(
                file_bytes,
                filename,
                system_prompt=cls.SYSTEM_PROMPT,
                ocr_text=extracted_text,
            )
            if llm_items and len(llm_items) >= len(tables_found):
                tables_found = llm_items
                diag["llm_used"] = llm_provider
                error_code = None
                warning_msg = (
                    f"Tablo çıkarımı opsiyonel LLM ({llm_provider}) ile desteklendi; "
                    "onay öncesi lütfen orijinal dokümanla karşılaştırın."
                )

        # 4. Fail closed (NO silent fake demo fallback) if no items were extracted
        if not tables_found:
            if not error_code:
                error_code = "empty_text" if not extracted_text.strip() else "empty_text"
            if not warning_msg:
                if error_code == "ocr_unavailable":
                    warning_msg = "Taranmış doküman için yerel OCR motoru kullanılamıyor. Lütfen OCR ayarlarını kontrol edin veya dijital PDF/Excel yükleyin."
                elif error_code == "ocr_timeout":
                    warning_msg = "OCR işlemi zaman aşımına uğradı; lütfen sayfa sayısını azaltın veya daha net bir dosya yükleyin."
                elif not extracted_text.strip():
                    warning_msg = "Dokümandan okunabilir metin veya ITP tablosu çıkarılamadı."
                else:
                    warning_msg = "Doküman okundu ancak geçerli bir ITP test tablosu bulunamadı."
            return cls._build_error_result(
                filename=filename,
                error_code=error_code,
                warning_message=warning_msg,
                diag=diag,
                start_ts=start_ts,
                raw_text=extracted_text,
            )

        # 5. Automatically detect Project, Standard, Scope and Pipe Geometry Metadata
        detected_metadata = cls.detect_itp_metadata(
            extracted_text,
            tables_found,
            filename,
            ocr_mean_confidence=diag.get("mean_confidence"),
        )
        detected_metadata["document_type"] = doc_class["document_type"]
        detected_metadata["is_itp"] = doc_class["is_itp"]

        used_ocr = diag.get("pages_ocred", 0) > 0 or bool(diag.get("llm_used"))
        has_low_conf = any(str(it.get("reading_confidence", "HIGH")).upper() != "HIGH" for it in tables_found)
        needs_review = bool(used_ocr or has_low_conf or diag.get("truncated"))
        diag["elapsed_ms"] = int((time.monotonic() - start_ts) * 1000)

        return {
            "status": "warning" if warning_msg else "success",
            "is_fallback": False,
            "error_code": None,
            "needs_human_review": needs_review,
            "warning_message": warning_msg,
            "document_type": doc_class["document_type"],
            "filename": filename,
            "engine": cls._format_engine_label(diag),
            "total_items_found": len(tables_found),
            "raw_text_snippet": extracted_text[:500] if extracted_text else "",
            "items": tables_found,
            "detected_metadata": detected_metadata,
            "ocr_diagnostics": diag,
        }

    @classmethod
    def _format_engine_label(cls, diag: Dict[str, Any]) -> str:
        backend = diag.get("backend", "none")
        llm = diag.get("llm_used")
        base = {
            "digital_pdf": "Digital PDF Table Parser (PyMuPDF)",
            "spreadsheet": "Direct Spreadsheet Parser (openpyxl/xlrd)",
            "ocria-nano": "OCRia-nano (LiteParse Local Table OCR)",
            "vision": "macOS Vision OCR",
            "windows_ocr": "Windows WinRT OCR",
            "tesseract": "Tesseract OCR",
            "pymupdf_text": "PyMuPDF Text Parser",
        }.get(backend, "Unlimited-OCR Table & Multi-Column Parser (PyMuPDF 1.23+)")
        if llm:
            return f"{base} + LLM Fallback ({llm})"
        return base

    @classmethod
    def _build_error_result(
        cls,
        *,
        filename: str,
        error_code: str,
        warning_message: str,
        diag: Dict[str, Any],
        start_ts: float,
        raw_text: str = "",
    ) -> Dict[str, Any]:
        diag["elapsed_ms"] = int((time.monotonic() - start_ts) * 1000)
        meta = cls.detect_itp_metadata(raw_text, [], filename)
        meta["document_type"] = "ITP_DOCUMENT"
        meta["is_itp"] = True
        return {
            "status": "error",
            "is_fallback": False,
            "error_code": error_code,
            "needs_human_review": True,
            "warning_message": warning_message,
            "document_type": "ITP_DOCUMENT",
            "filename": filename,
            "engine": cls._format_engine_label(diag),
            "total_items_found": 0,
            "raw_text_snippet": raw_text[:500] if raw_text else "",
            "items": [],
            "detected_metadata": meta,
            "ocr_diagnostics": diag,
        }

    @classmethod
    def _extract_image_ocr(
        cls,
        file_bytes: bytes,
        filename_lower: str,
        ocr_backend: Optional[str] = None,
    ) -> Dict[str, Any]:
        diag: Dict[str, Any] = {
            "backend": "none",
            "mean_confidence": None,
            "pages_total": 1,
            "pages_digital": 0,
            "pages_ocred": 0,
        }
        try:
            page_res = extract_ocr_from_image(file_bytes, preferred_backend=ocr_backend)
        except RuntimeError as e_rt:
            code = str(e_rt)
            if "timeout" in code.lower():
                return {
                    "text": "",
                    "tables": [],
                    "error_code": "ocr_timeout",
                    "warning_message": "Görsel OCR zaman aşımına uğradı.",
                    "diag": diag,
                }
            if "ocr_unavailable" in code.lower():
                return {
                    "text": "",
                    "tables": [],
                    "error_code": "ocr_unavailable",
                    "warning_message": "Görsel OCR için yerel OCR motoru bulunamadı.",
                    "diag": diag,
                }
            return {
                "text": "",
                "tables": [],
                "error_code": "corrupt_image",
                "warning_message": f"Görsel OCR çalıştırılamadı: {e_rt}",
                "diag": diag,
            }
        except Exception as e_img:
            logger.debug(f"Image validation/OCR failed ({filename_lower}): {e_img}")
            return {
                "text": "",
                "tables": [],
                "error_code": "corrupt_image",
                "warning_message": "Yüklenen görsel bozuk, geçersiz veya güvenlik sınırlarını aşıyor.",
                "diag": diag,
            }

        items: List[Dict[str, Any]] = []
        seen_rows: set = set()
        table_state: Optional[Dict[str, Any]] = None
        conf_label = "MEDIUM" if page_res.mean_confidence >= 75.0 else "LOW"
        for raw_df in page_res.tables:
            parsed, table_state = cls._parse_table_matrix_into_itp(raw_df, table_state)
            for item in parsed:
                row_key = (item["test_name"], item["test_frequency"], item["acceptance_criteria"])
                if row_key not in seen_rows:
                    seen_rows.add(row_key)
                    item["reading_confidence"] = conf_label
                    items.append(item)

        diag["backend"] = page_res.backend
        diag["mean_confidence"] = round(page_res.mean_confidence, 1) if page_res.mean_confidence >= 0 else None
        diag["pages_ocred"] = 1
        return {
            "text": page_res.text,
            "tables": items,
            "error_code": None,
            "warning_message": page_res.warning or None,
            "diag": diag,
        }

    @classmethod
    def _extract_pdf_layers(cls, file_bytes: bytes, ocr_backend: Optional[str] = None) -> Dict[str, Any]:
        """
        Extracts structured tables and text layers per page from PDF using PyMuPDF (fitz) find_tables().
        Digital pages (>= 40 chars) use native extraction; scanned pages are routed to core.ocr_backends
        (OCRia-nano / Vision / WinRT / Tesseract) up to MAX_OCR_PAGES and OCR_TOTAL_TIMEOUT_S.
        """
        text_parts: List[str] = []
        extracted_rows: List[Dict[str, Any]] = []
        seen_rows: set = set()
        table_state: Optional[Dict[str, Any]] = None
        scanned_page_indices: List[int] = []
        pages_total = 0
        pages_digital = 0
        pages_ocred = 0
        ocr_confs: List[float] = []
        truncated = False
        warning_message: Optional[str] = None
        error_code: Optional[str] = None
        backend_used = "digital_pdf"

        try:
            import fitz

            with fitz.open(stream=file_bytes, filetype="pdf") as doc:
                if getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", False):
                    return {
                        "text": "",
                        "tables": [],
                        "error_code": "encrypted_pdf",
                        "warning_message": "Şifre korumalı PDF dosyaları şifre olmadan okunamaz.",
                        "diag": {"backend": "none", "pages_total": 0, "pages_digital": 0, "pages_ocred": 0},
                    }
                pages_total = len(doc)
                for p_idx, page in enumerate(doc):
                    if p_idx >= MAX_PDF_PAGES:
                        truncated = True
                        break
                    page_text = page.get_text() or ""
                    if len(page_text.strip()) >= 40:
                        pages_digital += 1
                        text_parts.append(page_text)
                        try:
                            tabs = page.find_tables()
                            if tabs and tabs.tables:
                                for tab in tabs.tables:
                                    raw_df = tab.extract()
                                    if raw_df and len(raw_df) >= 1:
                                        parsed, table_state = cls._parse_table_matrix_into_itp(raw_df, table_state)
                                        for item in parsed:
                                            row_key = (item["test_name"], item["test_frequency"], item["acceptance_criteria"])
                                            if row_key not in seen_rows:
                                                seen_rows.add(row_key)
                                                extracted_rows.append(item)
                        except Exception as e_tab:
                            logger.debug(f"fitz find_tables error on page {p_idx + 1}: {e_tab}")
                    else:
                        if page_text.strip():
                            text_parts.append(page_text)
                        scanned_page_indices.append(p_idx)

                if scanned_page_indices:
                    deadline = time.monotonic() + OCR_TOTAL_TIMEOUT_S
                    if len(scanned_page_indices) > MAX_OCR_PAGES:
                        truncated = True
                        scanned_page_indices = scanned_page_indices[:MAX_OCR_PAGES]
                    ocr_pages, ocr_err = extract_ocr_from_pdf_pages(
                        doc,
                        file_bytes,
                        scanned_page_indices,
                        preferred_backend=ocr_backend,
                        deadline_monotonic=deadline,
                    )
                    if ocr_err and pages_digital == 0 and not ocr_pages:
                        error_code = ocr_err
                    elif ocr_err == "ocr_timeout":
                        truncated = True
                        warning_message = "OCR toplam zaman aşımı (60s) doldu; kısmi sonuçlar döndürüldü."
                    for page_res in ocr_pages:
                        pages_ocred += 1
                        if page_res.backend and page_res.backend != "none":
                            backend_used = page_res.backend
                        if page_res.mean_confidence >= 0:
                            ocr_confs.append(page_res.mean_confidence)
                        if page_res.text:
                            text_parts.append(page_res.text)
                        conf_label = "MEDIUM" if page_res.mean_confidence >= 75.0 else "LOW"
                        for raw_df in page_res.tables:
                            parsed, table_state = cls._parse_table_matrix_into_itp(raw_df, table_state)
                            for item in parsed:
                                row_key = (item["test_name"], item["test_frequency"], item["acceptance_criteria"])
                                if row_key not in seen_rows:
                                    seen_rows.add(row_key)
                                    item["reading_confidence"] = conf_label
                                    extracted_rows.append(item)

        except Exception as e_fitz:
            try:
                import io
                import pypdf

                reader = pypdf.PdfReader(io.BytesIO(file_bytes))
                if getattr(reader, "is_encrypted", False):
                    return {
                        "text": "",
                        "tables": [],
                        "error_code": "encrypted_pdf",
                        "warning_message": "Şifre korumalı PDF dosyaları şifre olmadan okunamaz.",
                        "diag": {"backend": "none", "pages_total": 0, "pages_digital": 0, "pages_ocred": 0},
                    }
                pages_total = len(reader.pages)
                for p_idx, page in enumerate(reader.pages):
                    if p_idx >= MAX_PDF_PAGES:
                        truncated = True
                        break
                    p_txt = page.extract_text() or ""
                    if p_txt.strip():
                        pages_digital += 1
                        text_parts.append(p_txt)
            except Exception as e_pypdf:
                logger.debug(f"PDF text extraction exception: {e_fitz} / {e_pypdf}")
                return {
                    "text": "",
                    "tables": [],
                    "error_code": "corrupt_pdf",
                    "warning_message": "PDF dosyası bozuk veya okunamıyor.",
                    "diag": {"backend": "none", "pages_total": 0, "pages_digital": 0, "pages_ocred": 0},
                }

        mean_conf = round(sum(ocr_confs) / len(ocr_confs), 1) if ocr_confs else None
        return {
            "text": "\n".join(text_parts),
            "tables": extracted_rows,
            "error_code": error_code,
            "warning_message": warning_message,
            "diag": {
                "backend": backend_used if (pages_digital > 0 or pages_ocred > 0) else "none",
                "mean_confidence": mean_conf,
                "pages_total": pages_total,
                "pages_digital": pages_digital,
                "pages_ocred": pages_ocred,
                "truncated": truncated,
            },
        }

    @classmethod
    def _parse_table_matrix_into_itp(
        cls,
        table_data: List[List[Optional[str]]],
        last_state: Optional[Dict[str, Any]] = None
    ) -> tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """
        Dynamically analyzes multi-column table headers (e.g. Borusan / Tosçelik / BOTAŞ formats)
        and extracts structured ITP rows with column isolation, parent cell forward-fill,
        and cross-page multi-table continuation.
        """
        if not table_data or len(table_data) < 1:
            return [], last_state

        # Check first 2 rows for header keywords (Kapsam table spans 2 rows)
        first_two_headers = norm_tr(" ".join(" ".join(str(c or "") for c in r) for r in table_data[:2]))
        # Skip document title blocks, Kapsam scope table, and signature/abbreviation footers + Kısaltma Listesi 2-col table
        if any(norm_tr(k) in first_two_headers for k in ("kısaltmalar", "hazırlayan", "onaylayan", "temsilcisi", "sayfa no", "revizyon no", "sipariş bilgileri", "kısaltma listesi")):
            return [], last_state
        # Kapsam scope table (Sıra | Çap | Kalınlık | Çelik Kalitesi) - scope, not ITP test
        if norm_tr("sıra") in first_two_headers and "çap" in first_two_headers and norm_tr("kalınlık") in first_two_headers:
            return [], last_state
        # 2-col abbreviation table (AUT | Otomatik Ultrasonik Test) - skip
        if len(table_data[0]) == 2 and any(str(c or "").strip().upper() in ("AUT","DWT","HAZ","HRC","HT","MUT","MPQT","MTC","NDT","RT","SAWH","SMYS","TDC","UT","W.T.","OD","NA") for c in [r[0] for r in table_data[1:5] if r and r[0]]):
            return [], last_state

        # 1. Scan first 5 rows for header definition
        header_row = []
        header_row_idx = -1
        idx_activity = -1
        idx_feature = -1
        idx_freq = -1
        idx_loc = -1
        idx_std = -1
        idx_crit = -1
        idx_clause = -1
        idx_mfg = -1
        idx_tpi = -1
        idx_client = -1

        for r_i, r in enumerate(table_data[:5]):
            cand_row = [norm_tr(str(c or "")).strip() for c in r]
            if not cand_row or not any(cand_row):
                continue
            # If the first cell is a pure numeric row index (e.g. '1.0', '6.0', '12'), it is a data row, not a header!
            if re.match(r'^\d+(?:\.\d+)*$', cand_row[0].strip()):
                continue

            cand_act = -1
            cand_feat = -1
            cand_freq = -1
            cand_loc = -1
            cand_std = -1
            cand_crit = -1
            cand_clause = -1
            cand_mfg = -1
            cand_tpi = -1
            cand_client = -1

            for col_i, col_text in enumerate(cand_row):
                # Independent Column Identification (No elif masking)
                if cand_feat == -1 and any(norm_tr(k) in col_text for k in ("ürün özelli", "özellik", "gereksinim", "parametre", "test adı", "muayene türü", "özelliği", "kontrolü", "muayene / test", "test parametre")):
                    cand_feat = col_i
                if cand_act == -1 and any(norm_tr(k) in col_text for k in ("faaliyet", "aktivite", "activity", "proses", "tanım", "aşama", "proses aşaması", "operasyon")):
                    cand_act = col_i
                elif cand_act == -1 and any(norm_tr(k) in col_text for k in ("test", "inspection", "muayene", "deney", "scope")) and cand_feat != col_i:
                    cand_act = col_i
                
                if cand_freq == -1 and any(norm_tr(k) in col_text for k in ("freq", "extent", "frekans", "sıklık", "adet", "rate", "aralık", "frequency", "sıklığı", "numune alma", "numune boyutu")):
                    cand_freq = col_i
                if cand_loc == -1 and any(norm_tr(k) in col_text for k in ("location", "specimen", "yer", "numune", "yön", "örnek", "position", "gerçekleştiren", "sorumlu")):
                    cand_loc = col_i
                has_crit_kw = any(norm_tr(k) in col_text for k in ("kabul", "kriter", "acceptance", "criteria", "limit", "tolerans", "requirement", "kabul şartı", "onay kriteri"))
                has_crit_excl = any(norm_tr(k) in col_text for k in ("kabul", "kriter", "acceptance", "criteria"))
                has_std_kw = any(norm_tr(k) in col_text for k in ("kontrol eden", "kontrol doküman", "standard", "method", "metot", "prosedür", "code", "standart", "doküman", "dokümanı", "şartname", "şartnamesi")) or bool(re.search(r"\bspec(?:ification)?s?\b", col_text))
                if cand_std == -1 and cand_act != col_i and not has_crit_excl and has_std_kw:
                    cand_std = col_i
                if cand_crit == -1 and has_crit_kw:
                    cand_crit = col_i
                if cand_clause == -1 and any(norm_tr(k) in col_text for k in ("clause", "madde", "ref", "section", "referans")):
                    cand_clause = col_i

                # Witness / Hold Point Columns (C / H / W / I / R)
                if cand_mfg == -1 and any(norm_tr(k) in col_text for k in ("imalatçı", "üretici", "mfg", "manufacturer", "borusan", "tosçelik", "toscelik", "erciyas", "yapımcı")):
                    cand_mfg = col_i
                if cand_tpi == -1 and any(norm_tr(k) in col_text for k in ("tpi", "gözetim", "3rd party", "üçüncü taraf", "denetim kurumu", "mümessil", "tüv", "lloyd", "sgs", "bv")):
                    cand_tpi = col_i
                if cand_client == -1 and any(norm_tr(k) in col_text for k in ("müşteri", "botaş", "botas", "işveren", "client", "idare", "owner", "alıcı")):
                    cand_client = col_i

            matched = sum(1 for idx in (cand_act, cand_feat, cand_freq, cand_std, cand_crit, cand_clause) if idx != -1)
            if matched >= 1 and (cand_act != -1 or cand_feat != -1 or (cand_std != -1 and cand_crit != -1)):
                header_row = cand_row
                header_row_idx = r_i
                idx_activity, idx_feature, idx_freq, idx_loc, idx_std, idx_crit, idx_clause = (
                    cand_act, cand_feat, cand_freq, cand_loc, cand_std, cand_crit, cand_clause
                )
                idx_mfg, idx_tpi, idx_client = cand_mfg, cand_tpi, cand_client
                break

        start_row = 1
        confidence_level = "HIGH"
        if header_row_idx != -1:
            if idx_feature == -1 and idx_activity != -1 and len(header_row) > 3:
                used_cols = {idx_activity, idx_freq, idx_loc, idx_std, idx_crit, idx_clause, idx_mfg, idx_tpi, idx_client}
                for cand_idx in (2, 3, 1):
                    if cand_idx < len(header_row) and cand_idx not in used_cols:
                        idx_feature = cand_idx
                        break

            current_state = {
                "indices": (idx_activity, idx_feature, idx_freq, idx_loc, idx_std, idx_crit, idx_clause, idx_mfg, idx_tpi, idx_client),
                "num_cols": len(header_row),
                "last_parent_activity": last_state.get("last_parent_activity", "") if last_state else ""
            }
            start_row = header_row_idx + 1
        elif last_state and (abs(len(table_data[0]) - last_state["num_cols"]) <= 4 or len(table_data[0]) >= 6):
            # Continuation table on next page without repeated header
            current_state = last_state
            confidence_level = "MEDIUM"
            idx_activity, idx_feature, idx_freq, idx_loc, idx_std, idx_crit, idx_clause, idx_mfg, idx_tpi, idx_client = current_state["indices"]
            ncols = len(table_data[0])
            idx_activity = min(idx_activity, ncols - 1) if idx_activity >= 0 else 1
            idx_feature = min(idx_feature, ncols - 1) if idx_feature >= 0 else -1
            idx_freq = min(idx_freq, ncols - 1) if idx_freq >= 0 else -1
            idx_loc = min(idx_loc, ncols - 1) if idx_loc >= 0 else -1
            idx_std = min(idx_std, ncols - 1) if idx_std >= 0 else -1
            idx_crit = min(idx_crit, ncols - 1) if idx_crit >= 0 else -1
            idx_clause = min(idx_clause, ncols - 1) if idx_clause >= 0 else -1
            idx_mfg = min(idx_mfg, ncols - 1) if idx_mfg >= 0 else -1
            idx_tpi = min(idx_tpi, ncols - 1) if idx_tpi >= 0 else -1
            idx_client = min(idx_client, ncols - 1) if idx_client >= 0 else -1
            start_row = 0
        else:
            return [], last_state

        items: List[Dict[str, Any]] = []
        last_parent_activity = current_state.get("last_parent_activity", "")

        # 2. Extract Data Rows
        for r_idx in range(start_row, len(table_data)):
            row = table_data[r_idx]
            if not row or not any(row):
                continue

            activity_val = str(row[idx_activity] or "").strip() if 0 <= idx_activity < len(row) else ""
            feature_val = str(row[idx_feature] or "").strip() if 0 <= idx_feature < len(row) else ""

            if activity_val and len(activity_val) > 2 and norm_tr(activity_val) not in ("no", "item", "test", "faaliyet", "aktivite"):
                last_parent_activity = activity_val
            else:
                activity_val = last_parent_activity

            # Choose the most specific and descriptive test name
            test_name = ""
            if feature_val and len(feature_val) > 2 and norm_tr(feature_val) not in ("no", "item", "test", "faaliyet"):
                act_clean = norm_tr(activity_val.strip())
                feat_clean = norm_tr(feature_val.strip())
                if act_clean and act_clean != feat_clean and feat_clean not in act_clean and not any(norm_tr(k) in act_clean for k in ("ölçüsel", "laboratuvar", "muayene ve test", "doğrulama", "genel", "kaplama öncesi", "üretim")):
                    test_name = f"{activity_val} - {feature_val}"
                else:
                    test_name = feature_val
            elif activity_val and len(activity_val) > 2:
                test_name = activity_val

            # Filter out non-test metadata lines (e.g. document code, dates, revision numbers, Kapsam header fragments)
            tn_norm = norm_tr(test_name).strip()
            if not test_name or len(test_name) < 2 or tn_norm in ("no", "item", "test", "faaliyet", "aktivite", "tarih", "imza", "isim", "isim :"):
                continue
            if re.match(r"^[\d\s,.\-/%]+$", test_name):
                continue
            if any(norm_tr(k) in tn_norm for k in ("tos-itp", "gbb-itp", "rev.", "sayfa no", "müşteri", "sipariş no", "çap (mm)", "kalınlık (mm)", "kabul kriterleri kontrol yöntemi", "genel proje bilgileri")):
                continue
            if tn_norm in ("kapsam", norm_tr("sıra"), "çap", norm_tr("kalınlık"), norm_tr("çelik kalitesi")):
                continue

            freq = str(row[idx_freq] or "").strip() if 0 <= idx_freq < len(row) else ""
            loc = str(row[idx_loc] or "").strip() if 0 <= idx_loc < len(row) else "Boru gövdesi / kaynak dikişi / kaplama"
            std = str(row[idx_std] or "").strip() if 0 <= idx_std < len(row) else "—"
            crit = str(row[idx_crit] or "").strip() if 0 <= idx_crit < len(row) else ""
            clause = str(row[idx_clause] or "").strip() if 0 <= idx_clause < len(row) else "—"

            # Extract Witness / Hold Points (C, H, W, I, R)
            mfg_val = str(row[idx_mfg] or "").strip().upper() if 0 <= idx_mfg < len(row) else "—"
            tpi_val = str(row[idx_tpi] or "").strip().upper() if 0 <= idx_tpi < len(row) else "—"
            client_val = str(row[idx_client] or "").strip().upper() if 0 <= idx_client < len(row) else "—"

            if not freq:
                freq = cls._extract_frequency_from_text(f"{test_name} {crit}") or "— (Tablodan Okunamadı)"
            if not crit:
                crit = cls._extract_criteria_from_text(f"{test_name} {freq}") or "— (Tablodan Okunamadı)"

            items.append({
                "test_name": test_name.replace("\n", " ").strip(),
                "test_frequency": freq.replace("\n", " ").strip(),
                "sampling_location": loc.replace("\n", " ").strip(),
                "specimen_type": "Standart numune",
                "test_standard": std.replace("\n", " ").strip(),
                "acceptance_criteria": crit.replace("\n", " ").strip(),
                "clause_reference": clause.replace("\n", " ").strip(),
                "inspection_points": {
                    "mfg": mfg_val,
                    "tpi": tpi_val,
                    "client": client_val
                },
                "reading_confidence": confidence_level,
                "raw_text": " | ".join(str(c or "").replace("\n", " ").strip() for c in row)
            })

        current_state["last_parent_activity"] = last_parent_activity
        return items, current_state

    @classmethod
    def _parse_text_into_itp_rows(cls, text: str) -> List[Dict[str, Any]]:
        """Parses document text into structured ITP item dicts using semantic pattern matching."""
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        items: List[Dict[str, Any]] = []
        
        # Fine-grained test category patterns (tolerant of Turkish and ASCII encoding variations)
        test_patterns = [
            (r"(ladle\s*heat|ıs[ıiI]\s*analiz|d[öo]k[üu]m\s*analiz|heat\s*analysis)", "Isı Analizi (Heat Analysis)"),
            (r"(product\s*analysis|[üu]r[üu]n\s*analiz|check\s*analysis|product\s*chemical)", "Ürün Analizi (Product Analysis)"),
            (r"(body\s*tensile|g[öo]vde\s*[çc]ekme|transverse\s*tensile|pipe\s*body\s*tensile)", "Gövde Çekme Testi (Body Tensile)"),
            (r"(weld\s*tensile|kaynak\s*[çc]ekme|weld\s*seam\s*tensile)", "Kaynak Çekme Testi (Weld Tensile)"),
            (r"(cvn\s*body|g[öo]vde\s*[çc]entik|g[öo]vde\s*darbe|body\s*impact|charpy.*body)", "Gövde Çentik Darbe Testi (CVN Body Impact)"),
            (r"(cvn\s*weld|kaynak\s*darbe|itab\s*darbe|weld\s*impact|charpy.*weld|weld.*haz)", "Kaynak & ITAB Çentik Darbe (CVN Weld & HAZ)"),
            (r"(dwtt|drop\s*weight|y[ıiI]rt[ıiI]lma\s*testi|d[üu][şs]en\s*a[ğgI]r[ıiI]k)", "DWTT (Düşen Ağırlık Yırtılma Testi)"),
            (r"(k[ıiI]lavuzlu\s*b[üu]kme|guided[- ]*bend|k[öo]k\s*b[üu]kme|kapak\s*b[üu]kme|root\s*bend|face\s*bend|bend\s*test)", "Kılavuzlu Bükme Testi (Guided-Bend)"),
            (r"(d[üu]zle[şs]tir|flattening|yass[ıiI]lt|ezme)", "Düzleştirme Testi (Flattening)"),
            (r"(metalograf|martenzit|mikro\s*yap[ıiI]|tavlama|normalizasyon)", "Metalografik İnceleme & Mikro Yapı"),
            (r"([çc]apak|flash\s*trim|oyuk\s*derinlik)", "İç ve Dış Çapak Alma & Geometri"),
            (r"(sertlik|hardness|hv10|hrc|hbw)", "Sertlik Testi (Hardness Testing)"),
            (r"(art[ıiI]k\s*stres|residual\s*stress|halka\s*kesme|stres\s*kontrol|ring\s*test)", "Artık Stres Testi (Residual Stress)"),
            (r"(hidrostatik|hydrostatic|water\s*test|bas[ıiI]n[çc]\s*deney|hydro\s*test|mill\s*hydro)", "Fabrika Hidrostatik Basınç Testi"),
            (r"((?:weld|kaynak).*(?:ut|rt|ndt|ultrasonic|radiographic)|(?:ut|rt|ndt|ultrasonic|radiographic).*(?:weld|kaynak))", "Kaynak Dikişi %100 NDT (UT / RT)"),
            (r"(body\s*laminar|g[öo]vde.*(?:laminas|laminar)|sac\s*laminas|plaka\s*laminas)", "Boru Gövdesi UT Laminasyon"),
            (r"(pipe\s*ends.*(?:ut|ndt|laminar)|u[çc].*(?:laminas|ndt|ut)|ends\s*ut)", "Boru Uçları Laminasyon NDT (UT)"),
            (r"(kaynak\s*a[ğgI]z.*(?:mt|manyetik)|manyetik\s*par[çc]ac[ıiI]k|magnetic\s*particle|mpi|bevel.*mt)", "Kaynak Ağzı ve Tamir Yüzeyi MT"),
            (r"(kumlama|y[üu]zey\s*haz[ıiI]rl[ıiI]|sa\s*2\.5|profil.*p[üu]r[üu]zl[üu]|rz|toz\s*testi|tuz\s*testi)", "Yüzey Hazırlığı ve Kumlama"),
            (r"((?:3lpe|3l\s*hdpe|fbe|kaplama).*(?:kal[ıiI]nl[ıiI]k|thickness)|(?:kal[ıiI]nl[ıiI]k|thickness).*(?:kaplama|3lpe|fbe))", "3LPE / HDPE Kaplama Kalınlığı"),
            (r"(holiday|elektrik.*porozite|k[ıiI]v[ıiI]lc[ıiI]m|25\s*kv|25000\s*volt)", "Elektrik Porozite (Holiday) Testi"),
            (r"(soyulma|yap[ıiI][şs]ma|peel|adhesion|150\s*n/cm)", "Soyulma Mukavemeti / Yapışma Testi"),
            (r"(kaplama.*darbe|darbe\s*diren[çc]|impact\s*resist|5\s*j/mm)", "Kaplama Darbe Direnci Testi"),
            (r"(delici\s*u[çc]|indentation|batma\s*diren[çc])", "Delici Uca Batma Direnci (Indentation)"),
            (r"(katodik\s*soyulma|cd\s*test|cathodic\s*disbond)", "Katodik Soyulma Testi (CD Test)"),
            (r"(cutback|cut[- ]*back|kaplamas[ıiI]z\s*b[öo]lge|boru\s*ucu\s*geri\s*kesme)", "Kaplamasız Bölge (Cutback) Hazırlığı"),
            (r"(kaplama.*tamir|heatshrink|yama\s*malzeme|tamir\s*metod)", "Kaplama Kusur Tamir Kuralları"),
            (r"(tamir|repair|re-repair|[öo]n\s*[ıiI]s[ıiI]tma|preheat)", "Kaynak ve Gövde Tamir Kuralları"),
            (r"(radyal\s*ka[çc][ıiI]kl[ıiI]k|radial\s*offset|basamaklanma)", "Sac Kenarları Radyal Kaçıklık"),
            (r"(tepele[şs]me|peaking)", "Boru Ucu Tepeleşme"),
            (r"(kaynak\s*y[üu]ksek|reinforcement|kaynak\s*diki[şs]\s*y[üu]ksek)", "Kaynak Dikiş Yüksekliği"),
            (r"((?:u[çc]|pipe\s*ends).*(?:[çc]evre|circumference)|(?:[çc]evre|circumference).*(?:u[çc]|ends))", "Boru Ucu Çevre Toleransı"),
            (r"((?:g[öo]vde|body).*(?:[çc]evre|circumference)|(?:[çc]evre|circumference).*(?:g[öo]vde|body))", "Boru Gövdesi Çevre Toleransı"),
            (r"((?:u[çc]|pipe\s*ends).*(?:ovallik|ovality|roundness)|(?:ovallik|ovality|roundness).*(?:u[çc]|ends))", "Ovalite - Boru Ucu"),
            (r"((?:g[öo]vde|body).*(?:ovallik|ovality|roundness)|(?:ovallik|ovality|roundness).*(?:g[öo]vde|body))", "Ovalite - Boru Gövdesi"),
            (r"((?:u[çc]|pipe\s*ends).*(?:d[ıiI][şs]\s*[çc]ap|diameter)|(?:d[ıiI][şs]\s*[çc]ap|diameter).*(?:u[çc]|ends))", "Boru Ucu Dış Çap Toleransı"),
            (r"((?:g[öo]vde|body).*(?:d[ıiI][şs]\s*[çc]ap|diameter)|(?:d[ıiI][şs]\s*[çc]ap|diameter).*(?:g[öo]vde|body))", "Boru Gövdesi Dış Çap Toleransı"),
            (r"(out[- ]*of[- ]*roundness|ovallik|d[ıiI][şs]\s*[çc]ap|diameter|dia\s*tolerans)", "Dış Çap ve Ovallik Kontrolü"),
            (r"(wall\s*thickness|et\s*kal|cidar\s*kal|thickness\s*verification)", "Et Kalınlığı Ölçümü ve Toleransı"),
            (r"(a[ğgI]r[ıiI]k|weight|kg/m|kantar|tart[ıiI]m|mass)", "Boru Birim Ağırlığı ve Toleransı"),
            (r"(straightness|do[ğgI]rusall[ıiI]k)", "Boru Toplam Doğrusallığı"),
            (r"(bevel|kaynak\s*a[ğgI]z|a[ğgI]z\s*a[çc][ıiI]s[ıiI]|k[öo]k\s*y[üu]zey)", "Alın Kaynak Ağzı Açısı ve Kök Yüzeyi"),
            (r"(diklik|squareness)", "Boru Ucu Diklikten Sapma"),
            (r"(g[öo]rsel|visual|y[üu]zey|surface)", "Görsel Yüzey Muayenesi"),
            (r"(manyetizma|magnetism|gauss)", "Kalıntı Manyetizma Ölçümü"),
            (r"(markalama|stenciling|[şs]ablonlama|en\s*10204|mtc|sertifika|certificate)", "Proje Markalaması ve Kalite Sertifikası"),
            (r"(tahribats[ıiI]z|ndt|ut|ultrasonic|radiographic|rt)", "Tahribatsız Muayene (NDT)"),
            (r"([çc]ekme|tensile|yield\s*strength)", "Çekme Testi (Tensile Test)"),
            (r"(darbe|[çc]entik|charpy|cvn|impact)", "Çentik Darbe Testi (CVN Impact)"),
        ]

        # Scan text lines
        for i, line in enumerate(lines):
            for pat, name in test_patterns:
                if re.search(pat, line, re.IGNORECASE):
                    neighbor_text = " ".join(lines[max(0, i - 1):min(len(lines), i + 4)])
                    freq = cls._extract_frequency_from_text(neighbor_text)
                    crit = cls._extract_criteria_from_text(neighbor_text)
                    
                    if not any(it["test_name"] == name for it in items):
                        items.append({
                            "test_name": name,
                            "test_frequency": freq or "— (Tablodan Okunamadı)",
                            "sampling_location": "Boru gövdesi / kaynak dikişi",
                            "specimen_type": "Standart numune",
                            "test_standard": "—",
                            "acceptance_criteria": crit or "— (Tablodan Okunamadı)",
                            "clause_reference": "—",
                            "inspection_points": {
                                "mfg": "—",
                                "tpi": "—",
                                "client": "—"
                            },
                            "reading_confidence": "LOW",
                            "raw_text": line
                        })
                    break

        return items

    @classmethod
    def _extract_frequency_from_text(cls, text: str) -> Optional[str]:
        """Finds sampling frequency expressions in text in English and Turkish."""
        freq_matches = [
            r"(her\s*boru(?:\s*\(?%100\)?)?|100%\s*(?:tüm\s*borular|all\s*pipes|full\s*length)?|each\s*pipe(?:\s*\(?100%\)?)?|all\s*pipes)",
            r"(\d+\s*boruda\s*1|1\s*per\s*\d+\s*pipes|100\s*boruda\s*1)",
            r"(her\s*d[öo]k[üu]m(?:de)?|d[öo]k[üu]m\s*ba[şs][ıiI]na|heat\s*ba[şs][ıiI]na|per\s*heat|every\s*heat|once\s*per\s*heat|one\s*analysis\s*per\s*heat|two\s*analyses\s*per\s*heat|ısı\s*başına\s*\d+)",
            r"(once\s*per\s*test\s*unit|lot\s*başına|test\s*ünitesi\s*başına|per\s*test\s*unit|per\s*lot|lot\s*ba[şs][ıiI]na|test\s*[üu]nitesi\s*ba[şs][ıiI]na)",
            r"(1\s*set\s*\(\d+\s*numune\)|1\s*set\s*\(\d+\s*specimens?\)|1\s*root\s*\+\s*1\s*face|1\s*kök\s*\+\s*1\s*kapak)",
            r"(vardiyada?\s*\d*\s*saatte\s*bir|her\s*\d+\s*saatte|per\s*shift|once\s*per\s*\d+\s*hours|at\s*least\s*once\s*per\s*\d+\s*hours|en\s*az\s*[ıiİi]ki\s*defa)",
            r"(rulo\s*başı\s*ve\s*sonu|crop\s*ends)",
        ]
        for fm in freq_matches:
            m = re.search(fm, text, re.IGNORECASE)
            if m:
                return m.group(0).strip()
        return None

    @classmethod
    def _extract_criteria_from_text(cls, text: str) -> Optional[str]:
        """Extracts numerical limits or criteria statements from text."""
        crit_matches = [
            r"(min\s*(?:avg|individual|ort\.?|tek\.?)?\s*\d+\.?\d*\s*(?:j(?:oules?)?|mpa|bar|sn|saniye|sec|seconds?|hv\d*|hrc))",
            r"(max\s*\d+\.?\d*\s*(?:%|mm|mpa|mt|gauss))",
            r"(rt0\.5\s*[≥>=]\s*\d+)",
            r"(rm\s*[≥>=:]\s*\d+(?:\s*-\s*\d+)?\s*mpa)",
            r"(af\s*[≥>=]\s*\d+\.?\d*%)",
            r"(y/t\s*[≤<=]\s*\d+\.?\d*)",
            r"(c\s*[≤<=]\s*0\.\d+)",
            r"(p\s*[≤<=]\s*0\.\d+)",
            r"(s\s*[≤<=]\s*0\.\d+)",
            r"(tolerance:\s*[-+]\d+\.?\d*%\s*/\s*[-+]\d+\.?\d*%)",
            r"(\d+\.?\d*\s*-\s*\d+\.?\d*\s*mpa)",
        ]
        found = []
        for cm in crit_matches:
            m = re.findall(cm, text, re.IGNORECASE)
            if m:
                found.extend(m)
        return ", ".join(found) if found else None

    @classmethod
    def _call_unlimited_ocr_api(cls, file_bytes: bytes, filename: str, endpoint: str) -> Dict[str, Any]:
        """Sends document to an explicitly configured Unlimited-OCR inference microservice with SSRF & schema guards."""
        parsed_url = urllib.parse.urlparse((endpoint or "").strip())
        if parsed_url.scheme not in ("http", "https") or not parsed_url.hostname:
            raise ValueError("Invalid remote OCR URL scheme or host.")
        if _is_forbidden_remote_host(parsed_url.hostname):
            raise ValueError("Forbidden remote OCR host address.")

        safe_fn = re.sub(r"[^a-zA-Z0-9._-]", "_", os.path.basename(filename or "doc.pdf"))[:120] or "doc.pdf"
        content_type = "application/pdf" if safe_fn.lower().endswith(".pdf") else "application/octet-stream"

        with httpx.Client(follow_redirects=False, timeout=30.0) as client:
            resp = client.post(
                endpoint,
                content=file_bytes,
                headers={"Content-Type": content_type, "X-Filename": safe_fn},
            )
            resp.raise_for_status()
            if len(resp.content) > MAX_REMOTE_OCR_BYTES:
                raise ValueError("Remote OCR response exceeds 5 MB safety limit.")
            data = resp.json()

        if not isinstance(data, dict):
            raise ValueError("Remote OCR response must be a JSON object.")
        raw_items = data.get("items")
        if isinstance(raw_items, list):
            validated = []
            for row in raw_items[:200]:
                if isinstance(row, dict):
                    try:
                        validated.append(ExtractedITPItem.model_validate(row).model_dump())
                    except ValidationError:
                        continue
            data["items"] = validated
        return data

    @classmethod
    def _heuristic_extract_fallback(cls, context: str) -> List[Dict[str, Any]]:
        """Provides realistic default ITP template rows for demonstration and baseline comparison."""
        return [
            {
                "test_name": "Isı Analizi (Heat Analysis)",
                "test_frequency": "Isı (Döküm) başına 1 analiz",
                "sampling_location": "Döküm potası",
                "specimen_type": "Spektrometre numunesi",
                "test_standard": "ASTM A751 / ISO 14284",
                "acceptance_criteria": "C ≤ 0.16%, P ≤ 0.020%, S ≤ 0.010%, CE_IIW ≤ 0.43",
                "clause_reference": "API 5L Madde 9.2",
            },
            {
                "test_name": "Ürün Analizi (Product Analysis)",
                "test_frequency": "Isı başına 2 analiz (farklı borulardan)",
                "sampling_location": "Boru ucu talaşı",
                "specimen_type": "Talaş / spektrometre",
                "test_standard": "ASTM A751",
                "acceptance_criteria": "C ≤ 0.16%, P ≤ 0.020%, S ≤ 0.010%, CE_IIW ≤ 0.43",
                "clause_reference": "API 5L Madde 9.2 & Tablo 5",
            },
            {
                "test_name": "Gövde Çekme Testi (Body Tensile)",
                "test_frequency": "Test ünitesi (lot) başına 1 set",
                "sampling_location": "Gövde enine",
                "specimen_type": "Şerit 38.1 mm x tam cidar",
                "test_standard": "ISO 6892-1 / ASTM A370",
                "acceptance_criteria": "Rt0.5 ≥ 450 MPa, Rm: 535-760 MPa, Af ≥ 19.5%, Y/T ≤ 0.93",
                "clause_reference": "API 5L Madde 9.3 & Tablo 7",
            },
            {
                "test_name": "Kaynak Çekme Testi (Weld Tensile)",
                "test_frequency": "Test ünitesi (lot) başına 1 set",
                "sampling_location": "Kaynak dikişi enine",
                "specimen_type": "Tam cidar şerit",
                "test_standard": "ISO 6892-1 / ASTM A370",
                "acceptance_criteria": "Rm ≥ 535 MPa (Ana metal dayanımını karşılamalıdır)",
                "clause_reference": "API 5L Madde 9.3.2",
            },
            {
                "test_name": "Gövde Çentik Darbe Testi (CVN Body Impact)",
                "test_frequency": "Test ünitesi başına 1 set (3 numune)",
                "sampling_location": "Gövde enine (0 °C)",
                "specimen_type": "10x10x55 mm Charpy V-Notch",
                "test_standard": "ISO 148-1 / ASTM A370",
                "acceptance_criteria": "Min Ort. 41 J, Min Tek 31 J (0 °C)",
                "clause_reference": "API 5L Madde 9.8 & Tablo 8",
            },
            {
                "test_name": "Kaynak & ITAB Çentik Darbe (CVN Weld & HAZ)",
                "test_frequency": "Test ünitesi başına 1 set kaynak + 1 set ITAB (3+3 numune)",
                "sampling_location": "Kaynak merkez hattı & ITAB",
                "specimen_type": "10x10x55 mm Charpy V-Notch",
                "test_standard": "ISO 148-1 / ASTM A370",
                "acceptance_criteria": "Min Ort. 27 J, Min Tek 20 J (0 °C)",
                "clause_reference": "API 5L Madde 9.8.3",
            },
            {
                "test_name": "DWTT (Düşen Ağırlık Yırtılma Testi)",
                "test_frequency": "Isı / test ünitesi başına 1 test (2 numune)",
                "sampling_location": "Gövde enine",
                "specimen_type": "Tam cidar press-notch",
                "test_standard": "API RP 5L3 / ASTM E436",
                "acceptance_criteria": "Ortalama sünek kırılma alanı ≥ %85 (0 °C)",
                "clause_reference": "API 5L Madde 9.9",
            },
            {
                "test_name": "Kılavuzlu Bükme Testi (Guided-Bend)",
                "test_frequency": "Test ünitesi (lot) başına 1 set (1 kök + 1 kapak)",
                "sampling_location": "Kaynak dikişi enine",
                "specimen_type": "Tam cidar şerit",
                "test_standard": "ISO 5173 / ASTM A370",
                "acceptance_criteria": "Kaynak veya ITAB'da > 3.2 mm çatlak/kusur oluşmayacak",
                "clause_reference": "API 5L Madde 9.7",
            },
            {
                "test_name": "Fabrika Hidrostatik Basınç Testi",
                "test_frequency": "Her boru (%100 tüm borular)",
                "sampling_location": "Boru tam boyu",
                "specimen_type": "Boru kendisi",
                "test_standard": "API 5L Madde 10.2.6",
                "acceptance_criteria": "Min 109.8 bar, Min Tutma Süresi: 10 saniye, Kaçak/Sızıntı yok",
                "clause_reference": "API 5L Madde 9.4 & 10.2.6",
            },
            {
                "test_name": "Kaynak Dikişi %100 NDT (UT / RT)",
                "test_frequency": "Her boru tam boy kaynak dikişi (%100)",
                "sampling_location": "Helisel / boyuna kaynak dikişi",
                "specimen_type": "Boru dikişi",
                "test_standard": "API 5L Ek E / ISO 10893-11",
                "acceptance_criteria": "Kabul edilemez çatlak, füzyon noksanlığı ve gözenek yok",
                "clause_reference": "API 5L Madde 9.13 & Ek E",
            },
            {
                "test_name": "Boru Uçları Laminasyon NDT (UT)",
                "test_frequency": "Her boru (%100) uç kısımları (min 100 mm çevre)",
                "sampling_location": "Boru uçları (100 mm band)",
                "specimen_type": "Boru ucu",
                "test_standard": "API 5L Ek E.8 / ISO 10893-8",
                "acceptance_criteria": "> 6.0 mm veya > 100 mm² laminasyon hatası bulunmayacaktır",
                "clause_reference": "API 5L Ek E.8",
            },
            {
                "test_name": "Dış Çap, Ovallik ve Et Kalınlığı",
                "test_frequency": "Her boru (%100)",
                "sampling_location": "Gövde ve boru uçları",
                "specimen_type": "Ölçüm aletleri / Ultrasonik",
                "test_standard": "API 5L Madde 10.2.8",
                "acceptance_criteria": "Çap: ±0.5% (Max ±4.0 mm), Ovallik ≤ 15.0 mm, Et Kalınlığı: -%8.0 / +%15.0",
                "clause_reference": "API 5L Tablo 10 & 11",
            },
            {
                "test_name": "Görsel Yüzey Muayenesi",
                "test_frequency": "Her boru (%100 iç ve dış yüzey)",
                "sampling_location": "Tüm yüzeyler",
                "specimen_type": "Görsel / lamba muayenesi",
                "test_standard": "API 5L Madde 10.2.7",
                "acceptance_criteria": "Çatlak, katmer, kabuk, > %12.5t çizik ve kusur yok",
                "clause_reference": "API 5L Madde 9.10.1",
            },
            {
                "test_name": "Kalıntı Manyetizma Ölçümü",
                "test_frequency": "Vardiyada 4 saatte bir ve sevkiyat öncesi her boru",
                "sampling_location": "Boru uçları",
                "specimen_type": "Manyetometre (Gaussmetre)",
                "test_standard": "API 5L Madde 10.2.10",
                "acceptance_criteria": "Ortalama ≤ 3.0 mT (30 Gauss), münferit ≤ 3.5 mT (35 Gauss)",
                "clause_reference": "API 5L Madde 9.14",
            },
        ]

    @classmethod
    def detect_itp_metadata(
        cls,
        extracted_text: str,
        items: List[Dict[str, Any]],
        filename: str = "",
        ocr_mean_confidence: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Automatically detects pipe manufacturing & coating standards, scope discipline,
        geometry, grade, and project metadata from extracted text and structured ITP items.
        """
        text_lower = norm_tr(extracted_text)
        fn_lower = norm_tr(filename)
        _placeholders = ("tablodan okunamadi", "api 5l / botas sartname limitlerine uygun")
        items_parts = []
        for it in items:
            t_part = norm_tr(it.get("test_name", ""))
            c_part = norm_tr(it.get("acceptance_criteria", ""))
            if any(p in norm_tr(c_part, ascii_fold=True) for p in _placeholders):
                c_part = ""
            items_parts.append(f"{t_part} {c_part}".strip())
        items_text = " ".join(items_parts)
        combined_text = f"{text_lower} {fn_lower} {items_text}"

        # 1. Standard Detection
        has_botas = bool(re.search(r"\b(?:bota[sş]|4-ngtl-0-gn-p-002|(?:5120|5410|5140)\s*r(?:ev)?\.?\s*\d)\b", combined_text))
        has_api5l = any(k in combined_text for k in ("api 5l", "api spec 5l", "46th", "47th"))
        has_din30670 = "din 30670" in combined_text
        has_iso21809 = any(k in combined_text for k in ("iso 21809", "en 21809", "21809"))

        std_type = "BOTAŞ" if has_botas else "API"
        std_label = "BOTAŞ (5120 R7 + 5410 R1)" if has_botas else ("API Spec 5L (47th / 46th Edition)" if has_api5l else "API Spec 5L")

        from core.coating_engine import CoatingEngine

        reinforced_cues = (
            "b3", "class b3", "sinif b3", "s-v", "n-v", "tip v",
            "reinforced", "yukseltilmis", "guclendirilmis", "heavy duty", "7 j/mm",
        )
        combined_folded = norm_tr(combined_text, ascii_fold=True)
        is_reinf = any(c in combined_folded for c in reinforced_cues)
        if has_botas:
            coating_std = "BOTAS_5410"
        elif has_iso21809:
            coating_std = "ISO_21809_1_B3" if is_reinf else "ISO_21809_1_B2"
        elif has_din30670:
            coating_std = "DIN_30670_SV" if is_reinf else "DIN_30670_NN"
        else:
            coating_std = "ISO_21809_1_B2"
        coating_std_label = CoatingEngine.STANDARD_PROFILES[coating_std]["label"]

        # 2. Scope / Discipline Detection
        coating_kw = tuple(norm_tr(k) for k in ("kaplama", "kumlama", "holiday", "peel", "soyulma", "darbe", "indentation", "katodik", "cutback", "cut back", "fbe", "3lpe", "hdpe", "boyasız", "yama"))
        bare_kw = tuple(norm_tr(k) for k in ("çekme", "akma", "tensile", "yield", "cvn", "çentik", "dwtt", "flattening", "yassıltma", "ezme", "hidrostatik", "hydrostatic", "laminasyon", "çapak", "normalizasyon"))

        coating_hits = sum(1 for k in coating_kw if k in combined_text)
        bare_hits = sum(1 for k in bare_kw if k in combined_text)

        def _has_any(keys, txt):
            return any(norm_tr(k) in txt for k in keys)

        coating_title_cues = ("hdpe kaplama", "dış kaplama", "coating only", "sadece kaplama", "din 30670", "iso 21809", "3lpe coating", "coating and painting", "tos-itp-şrk-002")
        if _has_any(("combined", "bütünsel", "tam kapsam", "full combined", "imalat ve kaplama"), fn_lower) or _has_any(("combined", "bütünsel", "tam kapsam", "full combined", "imalat ve kaplama"), text_lower[:500]):
            scope_mode = "COMBINED"
            scope_label = "Bütünsel (İmalat + 3LPE Dış Kaplama)"
        elif _has_any(coating_title_cues, fn_lower) or (
            _has_any((*coating_title_cues, "3lpe", "hdpe", "coating", "5410"), f"{fn_lower} {text_lower[:500]}") and bare_hits < 4
        ):
            scope_mode = "COATING_ONLY"
            scope_label = "Sadece 3LPE Dış Kaplama (DIN 30670 / BOTAŞ 5410 R1)"
        elif _has_any(("siyah boru", "çıplak boru", "bare pipe", "tos-itp-şrk-001", "bare_pipe"), fn_lower) or _has_any(("siyah boru", "çıplak boru", "bare pipe", "tos-itp-şrk-001", "bare_pipe"), text_lower[:500]):
            scope_mode = "BARE_PIPE_ONLY"
            scope_label = "Sadece Çıplak Boru İmalatı (API 5L / BOTAŞ 5120 R7)"
        elif coating_hits >= 4 and bare_hits >= 4:
            scope_mode = "COMBINED"
            scope_label = "Bütünsel (İmalat + 3LPE Dış Kaplama)"
        elif coating_hits >= 4 and bare_hits < 4:
            scope_mode = "COATING_ONLY"
            scope_label = "Sadece 3LPE Dış Kaplama (DIN 30670 / BOTAŞ 5410 R1)"
        elif bare_hits >= 4 and coating_hits < 4:
            scope_mode = "BARE_PIPE_ONLY"
            scope_label = "Sadece Çıplak Boru İmalatı (API 5L / BOTAŞ 5120 R7)"
        else:
            scope_mode = "COMBINED"
            scope_label = "Bütünsel Kalite Planı"

        # 3. Process Detection
        process = "SAWH"
        if any(norm_tr(k) in combined_text for k in ("smls", "dikişsiz", "dikissiz", "seamless")):
            process = "SMLS"
        elif re.search(r"\b(?:erw|hfw)\b", combined_text) or any(norm_tr(k) in combined_text for k in ("yüksek frekans", "high frequency")):
            process = "ERW"
        elif any(norm_tr(k) in combined_text for k in ("lsaw", "sawl", "boyuna tozaltı", "boyuna kaynak", "longitudinal submerged", "longitudinal saw", "longitudinal weld")):
            process = "LSAW"
        elif any(norm_tr(k) in combined_text for k in ("sawh", "hsaw", "spiral", "helical")):
            process = "SAWH"

        # 4. PSL Level
        if "psl1" in combined_text or "psl 1" in combined_text or "psl-1" in combined_text:
            psl = "PSL1"
        else:
            psl = "PSL2"

        # 5. Delivery Condition Detection (M, N, Q, R)
        delivery_condition = "M"
        delivery_patterns = [
            r"delivery\s*condition\s*[:\s]*([MNQR])\b",
            r"teslim\s*koşulu\s*[:\s]*([MNQR])\b",
            r"delivery\s*cond\.?\s*[:\s]*([MNQR])\b",
            r"\b([MNQR])\s*(?:teslim|delivery|cond)\b",
        ]
        for pattern in delivery_patterns:
            m = re.search(pattern, text_lower, re.IGNORECASE)
            if m:
                delivery_condition = m.group(1).upper()
                break
        if delivery_condition == "M":
            m_del = re.search(r"(?:delivery|teslim|cond)\s*[:\s]*([MNQR])\b", text_lower, re.IGNORECASE)
            if m_del:
                delivery_condition = m_del.group(1).upper()

        # 6. Grade Detection with Delivery Suffix (e.g., X65M, X70M, X52M, X65Q, X65N, X70MO, X65MS, Grade B)
        grade = "X65"
        delivery_condition_for_grade = delivery_condition
        grades = [
            ("X80", "X80"), ("X70", "X70"), ("X65", "X65"), ("X60", "X60"),
            ("X56", "X56"), ("X52", "X52"), ("X46", "X46"), ("X42", "X42"),
            ("GRADE B", "Grade B"), ("GR.B", "Grade B"), ("GRB", "Grade B"), ("L485", "X70"),
            ("L450", "X65"), ("L415", "X60"), ("L360", "X52"), ("L290", "X42"), ("L245", "Grade B")
        ]
        grade_with_delivery = None
        for code, clean_name in grades:
            # Check with delivery suffix (e.g. X70M, X70MO, X65MS, X52Q, X65N)
            m_suf = re.search(r"\b" + code.lower() + r"([mnqr][osl]?)\b", combined_text)
            if m_suf:
                grade_with_delivery = clean_name
                delivery_condition_for_grade = m_suf.group(1)[0].upper()
                break
            if re.search(r"\b" + code.lower() + r"\b", combined_text):
                grade_with_delivery = clean_name
                break
        
        if grade_with_delivery:
            grade = grade_with_delivery
            if delivery_condition == "M" and delivery_condition_for_grade != "M":
                delivery_condition = delivery_condition_for_grade

        # 7. Diameter & Geometry Detection
        d_mm = 1219.0
        d_inch = '48"'
        t_mm = 14.30

        known_diameters = [
            (1422.4, '56"', [r"(?<![a-zA-Z0-9])1422(?:[.,][0-4])?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])56\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (1219.0, '48"', [r"(?<![a-zA-Z0-9])1219(?:[.,]0)?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])48\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (1066.8, '42"', [r"(?<![a-zA-Z0-9])1066(?:[.,][0-8])?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])42\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (1016.0, '40"', [r"(?<![a-zA-Z0-9])1016(?:[.,]0)?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])40\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (914.4, '36"', [r"(?<![a-zA-Z0-9])914[.,]4(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])36\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (762.0, '30"', [r"(?<![a-zA-Z0-9])762(?:[.,]0)?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])30\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (711.2, '28"', [r"(?<![a-zA-Z0-9])711(?:[.,][0-2])?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])28\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (610.0, '24"', [r"(?<![a-zA-Z0-9])610(?:[.,]0)?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])24\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (508.0, '20"', [r"(?<![a-zA-Z0-9])508(?:[.,]0)?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])20\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (406.4, '16"', [r"(?<![a-zA-Z0-9])406[.,]4(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])16\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (355.6, '14"', [r"(?<![a-zA-Z0-9])355(?:[.,]6)?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])14\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (323.9, '12"', [r"(?<![a-zA-Z0-9])323[.,]9(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])12(?:\.75)?\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (273.0, '10"', [r"(?<![a-zA-Z0-9])273(?:[.,]0)?(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])10\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (219.1, '8"', [r"(?<![a-zA-Z0-9])219[.,]1(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])8\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (168.3, '6"', [r"(?<![a-zA-Z0-9])168[.,]3(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])6\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"]),
            (114.3, '4"', [r"(?<![a-zA-Z0-9])114[.,]3(?![a-zA-Z0-9])", r"(?<![a-zA-Z0-9])4\s*(?:\"|inç|inch|in)(?![a-zA-Z0-9])"])
        ]

        for mm_val, in_val, patterns in known_diameters:
            if any(re.search(p, combined_text) for p in patterns):
                d_mm = mm_val
                d_inch = in_val
                break

# Check scope table row matches e.g. "1 219,1 6,40 PSL 2 X42M" - collect ALL variants (Kapsam table, 4 variants)
        # Only consider rows near Kapsam header to avoid weight tables
        kaps_idx = text_lower.find("kapsam")
        kaps_text = text_lower[kaps_idx:kaps_idx+3000] if kaps_idx != -1 else text_lower
        scope_rows = re.findall(r"(\d+)\s+([\d.,]+)\s+([\d.,]+)\s+([a-zA-Z0-9\-]+)", kaps_text if kaps_idx != -1 else text_lower)
        scope_variants: List[Dict[str, Any]] = []
        # Known diameter set for strict filtering (avoid weight table false positives like 226.09)
        known_d_set = {mm for mm, _, _ in known_diameters}
        if scope_rows:
            for _, d_raw, t_raw, _ in scope_rows:
                try:
                    d_parsed = float(d_raw.replace(",", "."))
                    t_parsed = float(t_raw.replace(",", "."))
                    # Strict: diameter must be a known pipe size, thickness plausible
                    if any(abs(d_parsed - kd) < 0.5 for kd in known_d_set) and 2.0 <= t_parsed <= 60.0:
                        # Deduplicate
                        if not any(abs(v["diameter_mm"] - d_parsed) < 0.5 and abs(v["wall_thickness_mm"] - t_parsed) < 0.1 for v in scope_variants):
                            scope_variants.append({"diameter_mm": d_parsed, "wall_thickness_mm": t_parsed})
                except Exception:
                    continue

        # 2. Fallback: Try to find hydrostatic test pressure table (e.g., "Dış Çap 914,4 Et Kalınlık 11,10 Basınç 109")
        if not scope_variants:
            hydro_rows = re.findall(r"(\d{3,4}[.,]\d)\s+(\d{1,2}[.,]\d{1,2})\s+(\d{2,4})", text_lower)
            for d_raw, t_raw, p_raw in hydro_rows:
                try:
                    d_parsed = float(d_raw.replace(",", "."))
                    t_parsed = float(t_raw.replace(",", "."))
                    p_parsed = float(p_raw)
                    # Validate: diameter is known pipe size, pressure is realistic (50-250 bar)
                    if any(abs(d_parsed - kd) < 0.5 for kd in known_d_set) and 2.0 <= t_parsed <= 60.0 and 50 <= p_parsed <= 250:
                        if not any(abs(v["diameter_mm"] - d_parsed) < 0.5 and abs(v["wall_thickness_mm"] - t_parsed) < 0.1 for v in scope_variants):
                            scope_variants.append({"diameter_mm": d_parsed, "wall_thickness_mm": t_parsed})
                except Exception:
                    continue

        def _to_inch_str(mm_val: float) -> str:
            for mm_c, in_c, _ in known_diameters:
                if abs(mm_c - mm_val) < 0.5:
                    return in_c
            return f'{mm_val:.1f} mm'

        # Select first variant as default
        if scope_variants:
            d_mm = scope_variants[0]["diameter_mm"]
            t_mm = scope_variants[0]["wall_thickness_mm"]
            d_inch = _to_inch_str(d_mm)

        # Final fallback: known wall thicknesses
        if not scope_variants:
            # Use BOTAŞ standard thicknesses for the detected diameter instead of ASME B36.10 schedules
            pipe_size = get_pipe_size_by_mm(d_mm) if d_mm else None
            known_wts = list(pipe_size['botas_thk'].values()) if pipe_size and pipe_size.get('botas_thk') else [14.3, 12.7, 9.53, 8.0, 6.4]
            known_wts = sorted(set(round(w, 2) for w in known_wts if w > 0), reverse=True)
            for w in known_wts:
                w_str = str(w).replace(".", "[.,]")
                if re.search(r"(?:et kalinliği|kalinlik|wt|t)[\s:=]*" + w_str, text_lower) or re.search(r"\b" + w_str + r"\s*mm\b", text_lower):
                    t_mm = w
                    break

        customer = "BOTAŞ" if has_botas else "Genel Müşteri"
        proj_m = re.search(r"proje(?: ismi)?\s*[:\n]\s*([^\n\r]+)", text_lower)
        project_name = proj_m.group(1).strip() if proj_m else ("BOTAŞ Doğal Gaz Boru Hattı Projesi" if has_botas else "Çelik Boru İmalat & Test Projesi")

        confidence = 0
        if (extracted_text or "").strip() or items:
            confidence = 40
            if has_botas or has_api5l or has_din30670 or has_iso21809:
                confidence += 20
            if scope_variants or any(re.search(p, combined_text) for _, _, patterns in known_diameters for p in patterns):
                confidence += 20
            if items:
                confidence += 20
            if ocr_mean_confidence is not None and ocr_mean_confidence >= 0:
                confidence = min(confidence, max(20, int(round(ocr_mean_confidence))))

        for v in scope_variants:
            v["diameter_inch"] = _to_inch_str(v["diameter_mm"])
            v["material_grade"] = grade
            v["manufacturing_process"] = process
            v["psl_level"] = psl
            v["standard_type"] = std_type
            v["coating_standard"] = coating_std

        return {
            "customer": customer,
            "project_name": project_name.title(),
            "detected_standard": std_type,
            "detected_standard_label": std_label,
            "detected_coating_standard": coating_std,
            "detected_coating_standard_label": coating_std_label,
            "detected_scope_mode": scope_mode,
            "detected_scope_label": scope_label,
            "detected_process": process,
            "detected_grade": grade,
            "detected_psl": psl,
            "detected_delivery_condition": delivery_condition,
            "detected_diameter_mm": d_mm,
            "detected_diameter_inch": d_inch,
            "detected_wall_thickness_mm": t_mm,
            "scope_variants": scope_variants if 'scope_variants' in locals() else [],
            "spec_references": {
                "botas_pipe_5120": has_botas,
                "botas_coating_5410": has_botas or has_din30670,
                "botas_transport_5140": "5140" in combined_text,
                "api_5l": has_api5l,
                "din_30670": has_din30670,
                "iso_21809": has_iso21809
            },
            "confidence_score": min(confidence, 100)
        }
