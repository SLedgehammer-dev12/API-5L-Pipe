import io
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz
import openpyxl
from fastapi.testclient import TestClient
from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT_DIR = str(Path(__file__).resolve().parent.parent)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import app as app_module  # noqa: E402
from app import app  # noqa: E402
from core.excel_exporter import ExcelExporter  # noqa: E402
from core.itp_audit_engine import FrequencyCanonical, FrequencyNormalizer, ITPAuditEngine  # noqa: E402
from core.itp_criteria_parser import ITPCriteriaParser  # noqa: E402
from core.pdf_exporter import PDFExporter  # noqa: E402
from core.pipe_qaqc_engine import PipeQAQCEngine  # noqa: E402
from core.test_plan import get_comprehensive_itp_specification  # noqa: E402
from core.unlimited_ocr_engine import UnlimitedOCREngine  # noqa: E402


def _build_pdf_with_table(title_lines, table_rows) -> bytes:
    PDFExporter._init_fonts()
    font_name = PDFExporter._font_regular
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=20, rightMargin=20, topMargin=20, bottomMargin=20)
    style = ParagraphStyle("TestP", fontName=font_name, fontSize=8, leading=10)
    cell_style = ParagraphStyle("CellP", fontName=font_name, fontSize=7, leading=8.5)
    story = [Paragraph(line, style) for line in title_lines]
    if table_rows:
        story.append(Spacer(1, 8))
        wrapped = [[Paragraph(str(c), cell_style) for c in row] for row in table_rows]
        col_w = 780.0 / len(table_rows[0])
        tbl = Table(wrapped, colWidths=[col_w] * len(table_rows[0]))
        tbl.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(tbl)
    doc.build(story)
    return buf.getvalue()


class TestITPPipelineStep1A(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_all_caps_turkish_header_pdf_extraction(self):
        pdf_bytes = _build_pdf_with_table(
            [
                "BOTAŞ DOĞAL GAZ BORU HATTI PROJESİ",
                "MUAYENE VE TEST PLANI (ITP) - 48\" X65 SAWH PSL2",
            ],
            [
                ["NO", "PROSES / FAALİYET", "KONTROL PARAMETRESİ", "NUMUNE SIKLIĞI", "ŞARTNAME / KABUL KRİTERLERİ", "İMALATÇI", "TPI", "BOTAŞ"],
                ["1", "Hammadde", "Isı Kimyasal Analizi", "Her dökümde 1 analiz", "C <= 0.12%, P <= 0.020%, S <= 0.010%, CE_IIW <= 0.40", "C", "W", "H"],
                ["2", "Fabrika Testi", "Hidrostatik Basınç Testi", "Her boruda (%100)", "Min 168.0 bar, 20 saniye tutma süresi", "C", "W", "H"],
            ],
        )
        res = UnlimitedOCREngine.parse_pdf_or_image(pdf_bytes, "ALL_CAPS_ITP.pdf")
        self.assertEqual(res["status"], "success")
        self.assertFalse(res["is_fallback"])
        self.assertEqual(len(res["items"]), 2)

        hydro = next(it for it in res["items"] if "Hidrostatik" in it["test_name"])
        self.assertEqual(hydro["reading_confidence"], "HIGH")
        self.assertIn("%100", hydro["test_frequency"])
        self.assertIn("168.0 bar", hydro["acceptance_criteria"])
        self.assertEqual(hydro["inspection_points"], {"mfg": "C", "tpi": "W", "client": "H"})

    def test_unread_cells_never_pass_as_compliant(self):
        cfg = {
            "diameter_mm": 914.4,
            "diameter_inch": '36"',
            "wall_thickness_mm": 11.1,
            "material_grade": "X65",
            "manufacturing_process": "SAWH",
            "standard_type": "BOTAŞ",
            "psl_level": "PSL2",
            "scope_mode": "COATING_ONLY",
        }
        items = [
            {
                "test_name": "Elektrik Porozite (Holiday) Testi",
                "test_frequency": "— (Tablodan Okunamadı)",
                "acceptance_criteria": "— (Tablodan Okunamadı)",
            },
            {
                "test_name": "3LPE Kaplama Kalınlığı",
                "test_frequency": "",
                "acceptance_criteria": "—",
            },
        ]
        audit = ITPAuditEngine.audit_itp(items, cfg)
        self.assertEqual(audit["kpi"]["overall_verdict"], "REJECTED")
        holiday = next(r for r in audit["audit_rows"] if r["test_key"] == "coating_holiday_test")
        thick = next(r for r in audit["audit_rows"] if r["test_key"] == "coating_thickness_3lpe")
        self.assertEqual(holiday["status"], "NON_COMPLIANT")
        self.assertEqual(holiday["issue_type"], "UNREAD_CRITERIA")
        self.assertEqual(thick["status"], "NON_COMPLIANT")
        self.assertEqual(thick["issue_type"], "UNREAD_CRITERIA")

    def test_non_compliant_frequency_not_overwritten_by_high_cvn(self):
        cfg = {
            "diameter_mm": 1219.0,
            "diameter_inch": '48"',
            "wall_thickness_mm": 14.3,
            "material_grade": "X65",
            "manufacturing_process": "SAWH",
            "standard_type": "BOTAŞ",
            "psl_level": "PSL2",
        }
        items = [
            {
                "test_name": "Gövde Çentik Darbe Testi (CVN Body)",
                "test_frequency": "1/200 boru",
                "acceptance_criteria": "Min Ort. 80 J, Min Tekil 60 J (-20 °C)",
            }
        ]
        audit = ITPAuditEngine.audit_itp(items, cfg)
        cvn = next(r for r in audit["audit_rows"] if r["test_key"] == "cvn_body")
        self.assertEqual(cvn["status"], "NON_COMPLIANT")
        self.assertEqual(cvn["issue_type"], "INADEQUATE_SAMPLING_FREQUENCY")

    def test_non_itp_gatekeeper_blocks_audit(self):
        spec_pdf = _build_pdf_with_table(
            ["ÇELİK BORU TEKNİK ŞARTNAMESİ", "Genel Hükümler ve Kapsam"],
            [],
        )
        sched_pdf = _build_pdf_with_table(
            ["DOĞALGAZ BORU HATTI TERMİN PROGRAMI", "Sevkiyat Takvimi"],
            [],
        )

        spec_res = UnlimitedOCREngine.parse_pdf_or_image(spec_pdf, "TEKNİK_ŞARTNAME.pdf")
        self.assertEqual(spec_res["document_type"], "TECHNICAL_SPECIFICATION")
        self.assertEqual(spec_res["items"], [])

        resp = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("TESLIM_PROGRAMI.pdf", sched_pdf, "application/pdf")},
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "warning")
        self.assertEqual(body["document_type"], "DELIVERY_SCHEDULE")
        self.assertEqual(body["extracted_items"], [])
        self.assertEqual(body["audit_result"]["kpi"]["overall_verdict"], "NON_ITP_DOCUMENT")

    def test_metadata_anti_poisoning_delivery_and_variant_inch_sync(self):
        api_text = (
            "API Spec 5L 47th Edition Line Pipe ITP\n"
            "Delivery Condition: N\n"
            "Kapsam: 1 914,4 11,10 PSL2 X65\n"
            "2 914,4 12,70 PSL2 X65\n"
            "Unless otherwise specified, submerged arc helical welded (SAWH) pipes apply."
        )
        unread_items = [
            {
                "test_name": "Hydrostatic Test",
                "test_frequency": "— (Tablodan Okunamadı)",
                "acceptance_criteria": "— (Tablodan Okunamadı)",
            }
        ]
        meta = UnlimitedOCREngine.detect_itp_metadata(api_text, unread_items, "API_5L_SAWH_ITP.pdf")
        self.assertEqual(meta["detected_standard"], "API")
        self.assertEqual(meta["detected_process"], "SAWH")
        self.assertEqual(meta["detected_delivery_condition"], "N")
        self.assertEqual(meta["detected_diameter_mm"], 914.4)
        self.assertEqual(meta["detected_diameter_inch"], '36"')

    def test_upload_and_audit_adopts_detected_config_and_keeps_english_coating_rows(self):
        erw_pdf = _build_pdf_with_table(
            [
                "BOTAŞ MANİSA DOĞALGAZ BORU HATTI PROJESİ - MUAYENE VE TEST PLANI (ITP)",
                "Standart: API 5L / BOTAŞ 4-NGTL-0-GN-P-002-5120 R7",
                "Kapsam: 1 219,1 6,40 PSL2 X42M ERW",
            ],
            [
                ["No", "Faaliyet", "Parametre", "Sıklık", "Kabul Kriteri"],
                ["1", "Test", "Fabrika Hidrostatik Testi", "Her boru (%100)", "Min 145 bar, 20 saniye"],
            ],
        )
        resp_erw = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("BOTAS_8in_X42_ERW_ITP.pdf", erw_pdf, "application/pdf")},
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(resp_erw.status_code, 200)
        erw_json = resp_erw.json()
        eff = erw_json["effective_config"]
        self.assertEqual(eff["diameter_mm"], 219.1)
        self.assertEqual(eff["wall_thickness_mm"], 6.4)
        self.assertEqual(eff["material_grade"], "X42")
        self.assertEqual(eff["manufacturing_process"], "ERW")
        self.assertEqual(eff["standard_type"], "BOTAŞ")

        coating_pdf = _build_pdf_with_table(
            [
                "EXTERNAL 3LPE COATING INSPECTION AND TEST PLAN (ITP)",
                "Standard: DIN 30670 / ISO 21809-1 | Pipe: 42\" (1066.8 mm) x 14.3 mm X70 LSAW",
            ],
            [
                ["Item", "Inspection Activity", "Frequency", "Acceptance Criteria"],
                ["1", "Abrasive Blast Cleaning", "100% of pipes", "Sa 2.5, Rz 60-100 um"],
                ["2", "3LPE Coating Thickness", "100% of pipes", "Min 3.0 mm total thickness"],
                ["3", "High Voltage Holiday Detection", "100% of surface", "25 kV zero pinholes"],
                ["4", "Cathodic Disbondment", "1 per batch", "Max 7.0 mm radius"],
            ],
        )
        resp_coat = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("42in_3LPE_Coating_Only_ITP.pdf", coating_pdf, "application/pdf")},
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(resp_coat.status_code, 200)
        coat_json = resp_coat.json()
        self.assertEqual(coat_json["effective_config"]["scope_mode"], "COATING_ONLY")
        extracted_names = [it["test_name"] for it in coat_json["extracted_items"]]
        self.assertEqual(len(extracted_names), 4)
        self.assertIn("Abrasive Blast Cleaning", extracted_names)
        self.assertIn("Cathodic Disbondment", extracted_names)

        bad_cfg = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("test.pdf", erw_pdf, "application/pdf")},
            data={"pipe_config_json": "[]"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(bad_cfg.status_code, 400)

    def test_pdf_export_populates_target_and_standard_criteria_handles_approved_with_comments_and_escapes_xml(self):
        self.assertEqual(rl_config.trustedSchemes, [])
        self.assertEqual(rl_config.trustedHosts, [])

        audit = {
            "customer": 'ACME <script> & "Partner" <img src="/etc/passwd"/>',
            "project_name": "Pipeline <Phase 1 & 2>",
            "source_filename": "Vendor_ITP_&_Notes.pdf",
            "pipe_summary": {
                "diameter_mm": 1219.0,
                "diameter_inch": '48"',
                "wall_thickness_mm": 14.3,
                "material_grade": "X65",
                "manufacturing_process": "SAWH",
                "psl_level": "PSL2",
                "standard_edition": "API Spec 5L 47. Baskı & BOTAŞ",
            },
            "kpi": {
                "total_tests_audited": 1,
                "compliant_count": 0,
                "more_stringent_count": 1,
                "non_compliant_count": 0,
                "compliance_score_percent": 100.0,
                "bare_pipe_score_percent": 100.0,
                "coating_score_percent": None,
                "overall_verdict": "APPROVED_WITH_COMMENTS",
            },
            "findings": [
                {
                    "test_name": "CVN <Impact> & Check",
                    "severity": "INFO",
                    "message": "Energy >= 80 J & temp < -20 C <img src='http://169.254.169.254/'>",
                    "clause_ref": "BOTAŞ <3.3.5>",
                }
            ],
            "audit_rows": [
                {
                    "test_name": "Gövde Çentik Darbe & CVN",
                    "calculated_target": "TARGET_MIN_60J_AT_MINUS20C",
                    "uploaded_frequency": "1 / Lot",
                    "standard_frequency": "Lot başına 1 set",
                    "uploaded_criteria": "Min 80 J < 0°C & 100% pass",
                    "standard_criteria": "STD_CRIT_BOTAS_TABLO_3",
                    "status": "MORE_STRINGENT",
                    "audit_remarks": "Daha sıkı enerji taahhüdü <OK>",
                }
            ],
        }

        pdf_bytes = PDFExporter.export_itp_audit_pdf(audit, lang="tr").getvalue()
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            full_text = " ".join(" ".join(p.get_text() for p in doc).split())

        self.assertIn("TARGET_MIN_60J_AT_MINUS20C", full_text)
        self.assertIn("STD_CRIT_BOTAS_TABLO_3", full_text)
        self.assertIn("APPROVED WITH COMMENTS", full_text)
        self.assertNotIn("REJECTED", full_text)

    def test_excel_export_neutralizes_formulas_and_strips_control_chars(self):
        audit = {
            "pipe_summary": {
                "diameter_mm": 1219.0,
                "diameter_inch": '48"',
                "wall_thickness_mm": 14.3,
                "material_grade": "X65",
                "manufacturing_process": "SAWH",
                "psl_level": "PSL2",
                "standard_edition": "API Spec 5L 47. Baskı",
            },
            "kpi": {
                "compliance_score_percent": 50.0,
                "overall_verdict": "REJECTED",
            },
            "audit_rows": [
                {
                    "test_name": "=HYPERLINK(\"http://evil.example\",\"Click\")\x00\x07",
                    "category": "+SUM(1,1)",
                    "calculated_target": "-100",
                    "ndt_method_standard": "@cmd|' /C calc'!A0",
                    "uploaded_frequency": "\t=1+1",
                    "standard_frequency": "Her boru",
                    "uploaded_criteria": "  =IMPORTXML(\"http://x\",\"//a\")",
                    "standard_criteria": "Min 100 bar",
                    "inspection_points": {},
                    "status": "NON_COMPLIANT",
                    "audit_remarks": "-Test\x0b remark",
                }
            ],
            "findings": [
                {
                    "severity": "CRITICAL",
                    "test_name": "=1+2",
                    "issue_type": "CRITERIA_VIOLATION",
                    "clause_ref": "@REF",
                    "message": "+Bad\x0c formula",
                }
            ],
        }

        xlsx_buf = ExcelExporter.export_itp_audit_report(audit, lang="tr")
        wb = openpyxl.load_workbook(xlsx_buf, data_only=False)
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for cell in row:
                    self.assertNotEqual(cell.data_type, "f")

        ws_main = wb.active
        self.assertEqual(ws_main.cell(5, 1).value, "'=HYPERLINK(\"http://evil.example\",\"Click\")")
        self.assertEqual(ws_main.cell(5, 2).value, "'+SUM(1,1)")
        self.assertEqual(ws_main.cell(5, 3).value, "'-100")
        self.assertEqual(ws_main.cell(5, 4).value, "'@cmd|' /C calc'!A0")
        self.assertEqual(ws_main.cell(5, 7).value, "'  =IMPORTXML(\"http://x\",\"//a\")")

    def test_upload_security_magic_bytes_oversized_and_export_header_sanitization(self):
        r_bad_pdf = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("fake.pdf", b"NOT A PDF CONTENT", "application/pdf")},
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(r_bad_pdf.status_code, 400)

        r_bad_png = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("fake.png", b"<html>alert(1)</html>", "image/png")},
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(r_bad_png.status_code, 400)

        with patch.object(app_module, "MAX_ITP_UPLOAD_SIZE", 256):
            r_big = self.client.post(
                "/api/itp/upload-and-audit",
                files={"file": ("big.pdf", b"%PDF-1.4\n" + b"A" * 512, "application/pdf")},
                data={"pipe_config_json": "{}"},
                headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
            )
            self.assertEqual(r_big.status_code, 413)

        malicious_audit = {
            "pipe_summary": {
                "diameter_inch": '1/2"',
                "material_grade": 'X65"; filename="evil.exe\r\nX-Evil: 1',
            },
            "kpi": {"compliance_score_percent": 100.0, "overall_verdict": "APPROVED"},
            "audit_rows": [],
            "findings": [],
        }
        for ep in ("/api/itp/export-audit-report", "/api/itp/export-audit-pdf"):
            resp = self.client.post(ep, json={"audit_result": malicious_audit, "lang": "tr"})
            self.assertEqual(resp.status_code, 200)
            cd = resp.headers["content-disposition"]
            self.assertNotIn("\r", cd)
            self.assertNotIn("\n", cd)
            self.assertNotIn(";", cd.split('filename="', 1)[1])
            self.assertNotIn("X-Evil", cd)
            self.assertEqual(cd.count("filename="), 1)
            self.assertNotIn("1/2", cd)

        r_wt0 = self.client.get("/api/itp/reference-frequencies?wall_thickness_mm=0")
        self.assertEqual(r_wt0.status_code, 400)

        r_bad_manual = self.client.post(
            "/api/itp/audit-manual",
            json={"items": "not-a-list", "pipe_config": {}},
        )
        self.assertEqual(r_bad_manual.status_code, 400)

    def test_step1c_criteria_parser_fixes_and_redos(self):
        dim_range = ITPCriteriaParser.parse_dimensional_criteria("1217.40 - 1220.60 mm")
        self.assertIsNone(dim_range["minus_mm"])
        self.assertIsNone(dim_range["plus_mm"])

        dim_asym = ITPCriteriaParser.parse_dimensional_criteria("-0.5 / +2.0 mm")
        self.assertEqual(dim_asym["minus_mm"], 0.5)
        self.assertEqual(dim_asym["plus_mm"], 2.0)

        chem = ITPCriteriaParser.parse_chemical_criteria(
            "C ≤ %0.12, P ≤ %0.15, S ≤ %0.12, N ≤ %0.10, CE_Pcm ≤ %0.22, CE_IIW ≤ %0.40"
        )
        self.assertEqual(chem["C_max"], 0.12)
        self.assertEqual(chem["P_max"], 0.15)
        self.assertEqual(chem["S_max"], 0.12)
        self.assertEqual(chem["N_max"], 0.10)
        self.assertEqual(chem["CE_Pcm_max"], 0.22)
        self.assertEqual(chem["CE_IIW_max"], 0.40)

        tens = ITPCriteriaParser.parse_tensile_criteria(
            "Rt0.5/Rm <= 0.90, Rt0.5: 450 - 570 MPa, Rm: 535 - 760 MPa, Kopma uzaması >= %19.5"
        )
        self.assertEqual(tens["ratio_max"], 0.90)
        self.assertEqual(tens["yield_min"], 450.0)
        self.assertEqual(tens["tensile_min"], 535.0)
        self.assertEqual(tens["elongation_min"], 19.5)

        hydro = ITPCriteriaParser.parse_hydrostatic_criteria("168.0 bar, 20.0 s")
        self.assertEqual(hydro["holding_time_sec"], 20.0)

        coat = ITPCriteriaParser.parse_coating_criteria(
            "FBE min 0.15 mm, Yapıştırıcı 0.20 mm, Toplam 3LPE min 3.0 mm, 5 kV/mm (25 kV)"
        )
        self.assertEqual(coat["fbe_um"], 150.0)
        self.assertEqual(coat["total_pe_mm"], 3.0)
        self.assertEqual(coat["holiday_kv"], 25.0)
        self.assertEqual(coat["holiday_kv_per_mm"], 5.0)
        self.assertIsNone(ITPCriteriaParser.parse_coating_criteria("5 kV/mm")["holiday_kv"])

        start = time.monotonic()
        ITPCriteriaParser.parse_chemical_criteria("c" + (" " * 20000) + "x")
        ITPCriteriaParser.parse_cvn_criteria("ort" + (" " * 20000) + "x")
        ITPCriteriaParser.parse_dimensional_criteria("+" + (" " * 20000) + "x")
        self.assertLess(time.monotonic() - start, 0.2)

    def test_step1c_audit_engine_matching_and_evaluation_fixes(self):
        cfg_sawh = {
            "diameter_mm": 1219.0,
            "diameter_inch": '48"',
            "wall_thickness_mm": 14.3,
            "material_grade": "X65",
            "manufacturing_process": "SAWH",
            "standard_type": "BOTAŞ",
            "psl_level": "PSL2",
        }

        audit_mis_ok = ITPAuditEngine.audit_itp(
            [{
                "test_name": "Kaynak Hiza Kaçıklığı (Weld Misalignment)",
                "test_frequency": "Vardiyada 2 kez",
                "acceptance_criteria": "Eksenel kaçıklık ≤ 2.25 mm",
            }],
            cfg_sawh,
        )
        mis_ok = next(r for r in audit_mis_ok["audit_rows"] if r["test_key"] == "weld_misalignment")
        self.assertEqual(mis_ok["status"], "COMPLIANT")

        audit_mis_bad = ITPAuditEngine.audit_itp(
            [{
                "test_name": "Kaynak Hiza Kaçıklığı (Weld Misalignment)",
                "test_frequency": "Vardiyada 2 kez",
                "acceptance_criteria": "Eksenel kaçıklık ≤ 4.0 mm",
            }],
            cfg_sawh,
        )
        mis_bad = next(r for r in audit_mis_bad["audit_rows"] if r["test_key"] == "weld_misalignment")
        self.assertEqual(mis_bad["status"], "NON_COMPLIANT")

        audit_hijack = ITPAuditEngine.audit_itp(
            [
                {"test_name": "Etiketleme %100", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Okunaklı etiket"},
                {"test_name": "Gövde Çentik Darbe Testi", "test_frequency": "Lot başına 1 set", "acceptance_criteria": "-20 °C Min Ort. 60 J, Tekil 45 J"},
                {"test_name": "Kaynak ve Gövde Tamir Kuralları", "test_frequency": "Tamir oldukça", "acceptance_criteria": "Gövdeye kaynak yasak, tek tamir <= 150 mm"},
                {"test_name": "Gövde Boya Kontrolü", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Üniform yüzey"},
            ],
            cfg_sawh,
        )
        matched_map = {r["test_key"]: r for r in audit_hijack["audit_rows"]}
        self.assertEqual(matched_map["ndt_weld_seam"]["issue_type"], "MISSING_MANDATORY_TEST")
        self.assertEqual(matched_map["coating_impact_resistance"]["issue_type"], "MISSING_MANDATORY_TEST")
        self.assertEqual(matched_map["coating_repair_rules"]["issue_type"], "MISSING_MANDATORY_TEST")
        self.assertEqual(matched_map["tensile_body"]["issue_type"], "MISSING_MANDATORY_TEST")
        self.assertEqual(matched_map["dimensional_diameter_body"]["issue_type"], "MISSING_MANDATORY_TEST")

        cfg_x42_botas = dict(cfg_sawh, diameter_mm=219.1, diameter_inch='8"', wall_thickness_mm=6.4, material_grade="X42", manufacturing_process="ERW")
        audit_x42_085 = ITPAuditEngine.audit_itp(
            [{"test_name": "Gövde Çekme Testi", "test_frequency": "Lot başına 2 set", "acceptance_criteria": "Y/T <= 0.85"}],
            cfg_x42_botas,
        )
        self.assertEqual(next(r for r in audit_x42_085["audit_rows"] if r["test_key"] == "tensile_body")["status"], "COMPLIANT")

        audit_x42_090 = ITPAuditEngine.audit_itp(
            [{"test_name": "Gövde Çekme Testi", "test_frequency": "Lot başına 2 set", "acceptance_criteria": "Y/T <= 0.90"}],
            cfg_x42_botas,
        )
        self.assertEqual(next(r for r in audit_x42_090["audit_rows"] if r["test_key"] == "tensile_body")["status"], "NON_COMPLIANT")

        cfg_api_x65 = dict(cfg_sawh, standard_type="API 5L")
        audit_api_x65 = ITPAuditEngine.audit_itp(
            [{"test_name": "Gövde Çekme Testi", "test_frequency": "Lot başına 1 set", "acceptance_criteria": "Y/T <= 0.93"}],
            cfg_api_x65,
        )
        self.assertEqual(next(r for r in audit_api_x65["audit_rows"] if r["test_key"] == "tensile_body")["status"], "COMPLIANT")

        audit_x65_botas = ITPAuditEngine.audit_itp(
            [{"test_name": "Gövde Çekme Testi", "test_frequency": "Lot başına 2 set", "acceptance_criteria": "Y/T <= 0.93"}],
            cfg_sawh,
        )
        self.assertEqual(next(r for r in audit_x65_botas["audit_rows"] if r["test_key"] == "tensile_body")["status"], "NON_COMPLIANT")

        audit_vis = ITPAuditEngine.audit_itp(
            [{"test_name": "Görsel Yüzey Muayenesi", "test_frequency": "Her boru (%100)", "acceptance_criteria": "EN 10163-2 Sınıf A"}],
            cfg_sawh,
        )
        self.assertEqual(next(r for r in audit_vis["audit_rows"] if r["test_key"] == "visual_surface")["status"], "NON_COMPLIANT")

        cfg_coat = dict(cfg_sawh, scope_mode="COATING_ONLY")
        audit_coat_bad_sa = ITPAuditEngine.audit_itp(
            [{"test_name": "Kumlama ve Yüzey Hazırlığı", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Sa 2, Rz 60-100 µm"}],
            cfg_coat,
        )
        self.assertEqual(
            next(r for r in audit_coat_bad_sa["audit_rows"] if r["test_key"] == "coating_surface_prep_blasting")["status"],
            "NON_COMPLIANT",
        )

        audit_coat_ok = ITPAuditEngine.audit_itp(
            [
                {"test_name": "Kumlama ve Yüzey Hazırlığı", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Sa 2.5, Rz 60-100 µm"},
                {"test_name": "Holiday Testi", "test_frequency": "Her boru (%100)", "acceptance_criteria": "5 kV/mm (25 kV)"},
                {"test_name": "Doküman Kontrolü EN 10204 3.1", "test_frequency": "Her lot", "acceptance_criteria": "3.1 sertifika"},
            ],
            cfg_coat,
        )
        coat_rows = {r["test_key"]: r for r in audit_coat_ok["audit_rows"]}
        self.assertEqual(coat_rows["coating_surface_prep_blasting"]["status"], "COMPLIANT")
        self.assertEqual(coat_rows["coating_holiday_test"]["status"], "COMPLIANT")
        self.assertIsNone(audit_coat_ok["kpi"]["bare_pipe_score_percent"])

        audit_rz_periodic = ITPAuditEngine.audit_itp(
            [{"test_name": "Yüzey Profili (Rz) ve Tuz Testi", "test_frequency": "4 saatte 1", "acceptance_criteria": "Rz 60-100 µm, Tuz ≤ 20 mg/m²"}],
            cfg_coat,
        )
        self.assertEqual(
            next(r for r in audit_rz_periodic["audit_rows"] if r["test_key"] == "coating_surface_prep_blasting")["status"],
            "COMPLIANT",
        )

        audit_cvn_cold = ITPAuditEngine.audit_itp(
            [{"test_name": "Gövde Çentik Darbe Testi", "test_frequency": "Lot başına 1 set", "acceptance_criteria": "-40 °C'de Min Ort. 60 J, Tekil 45 J"}],
            cfg_sawh,
        )
        self.assertEqual(
            next(r for r in audit_cvn_cold["audit_rows"] if r["test_key"] == "cvn_body")["status"],
            "MORE_STRINGENT",
        )

        audit_cvn_warm = ITPAuditEngine.audit_itp(
            [{"test_name": "Gövde Çentik Darbe Testi", "test_frequency": "Lot başına 1 set", "acceptance_criteria": "-10 °C'de Min Ort. 60 J, Tekil 45 J"}],
            cfg_sawh,
        )
        self.assertEqual(
            next(r for r in audit_cvn_warm["audit_rows"] if r["test_key"] == "cvn_body")["status"],
            "NON_COMPLIANT",
        )

        self.assertEqual(FrequencyNormalizer.normalize("1 in 50 pipes"), FrequencyCanonical.INADEQUATE_SAMPLING)
        self.assertEqual(FrequencyNormalizer.normalize("1 set per 100 pipes"), FrequencyCanonical.INADEQUATE_SAMPLING)
        self.assertEqual(FrequencyNormalizer.normalize("Hard spot 100%"), FrequencyCanonical.EVERY_PIPE_100)

        audit_hydro_heat = ITPAuditEngine.audit_itp(
            [{"test_name": "Fabrika Hidrostatik Basınç Testi", "test_frequency": "Her dökümde 1", "acceptance_criteria": "Min 168.0 bar, 20 s"}],
            cfg_sawh,
        )
        hydro_row = next(r for r in audit_hydro_heat["audit_rows"] if r["test_key"] == "hydrostatic")
        self.assertEqual(hydro_row["status"], "NON_COMPLIANT")
        self.assertEqual(hydro_row["issue_type"], "INADEQUATE_FREQUENCY")

    def test_step1c_test_plan_botas_wall_tol_and_peel_unit(self):
        cfg = {
            "diameter_mm": 1219.0,
            "diameter_inch": '48"',
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "manufacturing_process": "SAWH",
            "standard_type": "BOTAŞ",
            "psl_level": "PSL2",
        }
        qc = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"',
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            material_grade="X65",
            manufacturing_process="SAWH",
            standard_type="BOTAŞ",
            psl_level="PSL2",
        )
        spec = {it["test_key"]: it for it in get_comprehensive_itp_specification(cfg)}
        self.assertEqual(
            spec["dimensional_wall_thickness"]["calculated_targets"]["min_mm"],
            qc["wall_thickness_tolerance"]["min_mm"],
        )
        self.assertEqual(spec["dimensional_wall_thickness"]["calculated_targets"]["min_mm"], 14.15)
        self.assertIn("yt_max", spec["tensile_body"]["calculated_targets"])
        self.assertIn("yt_ratio_max", spec["tensile_body"]["calculated_targets"])
        self.assertIn("15 N/mm", spec["coating_peel_adhesion"]["standard_acceptance_criteria"])
        self.assertNotIn("18 N/mm", spec["coating_peel_adhesion"]["standard_acceptance_criteria"])

    def test_phase1_fail_closed_security_and_hybrid_pdf(self):
        # 1. file is None without use_demo=True -> 400 empty_file
        r_missing = self.client.post(
            "/api/itp/upload-and-audit",
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(r_missing.status_code, 400)
        self.assertEqual(r_missing.json()["error_code"], "empty_file")

        # 2. Corrupt image with valid PNG magic bytes -> corrupt_image fail-closed
        fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        r_corrupt_img = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("corrupt.png", fake_png, "image/png")},
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(r_corrupt_img.status_code, 200)
        body_img = r_corrupt_img.json()
        self.assertEqual(body_img["status"], "error")
        self.assertEqual(body_img["error_code"], "corrupt_image")
        self.assertFalse(body_img["is_fallback"])
        self.assertEqual(body_img["extracted_items"], [])
        self.assertIsNone(body_img["audit_result"])

        # 3. Encrypted PDF -> encrypted_pdf fail-closed
        with fitz.open() as d_plain:
            p = d_plain.new_page()
            p.insert_text((72, 72), "Secret BOTAŞ ITP")
            enc_bytes = d_plain.tobytes(
                encryption=fitz.PDF_ENCRYPT_AES_256,
                user_pw="secret123",
                owner_pw="owner123",
            )
        r_enc = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("locked.pdf", enc_bytes, "application/pdf")},
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(r_enc.status_code, 200)
        body_enc = r_enc.json()
        self.assertEqual(body_enc["status"], "error")
        self.assertEqual(body_enc["error_code"], "encrypted_pdf")
        self.assertIsNone(body_enc["audit_result"])

        # 4. Empty metadata gets 0 confidence (not synthetic 80)
        empty_meta = UnlimitedOCREngine.detect_itp_metadata("", [], "blank.pdf")
        self.assertEqual(empty_meta["confidence_score"], 0)

        # 5. SSRF protection in _call_unlimited_ocr_api (including IPv6-mapped IPv4 metadata)
        with self.assertRaises(ValueError):
            UnlimitedOCREngine._call_unlimited_ocr_api(b"%PDF-1.4", "test.pdf", "file:///etc/passwd")
        with self.assertRaises(ValueError):
            UnlimitedOCREngine._call_unlimited_ocr_api(b"%PDF-1.4", "test.pdf", "http://169.254.169.254/latest/meta-data/")
        with self.assertRaises(ValueError):
            UnlimitedOCREngine._call_unlimited_ocr_api(b"%PDF-1.4", "test.pdf", "http://[::ffff:169.254.169.254]/latest/")

        # 6. Hybrid PDF (page 1 digital cover >= 40 chars, page 2 scanned image with < 40 chars text layer)
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (600, 180), "white")
        draw = ImageDraw.Draw(img)
        draw.text((20, 40), "Hydrostatic Test 100% each pipe", fill="black")
        img_buf = io.BytesIO()
        img.save(img_buf, format="PNG")
        with fitz.open() as d_hyb:
            p1 = d_hyb.new_page()
            p1.insert_text((72, 72), "BOTAŞ MUAYENE VE TEST PLANI (ITP) KAPAK SAYFASI VE GENEL KAPSAM METNİ")
            p2 = d_hyb.new_page()
            p2.insert_image(fitz.Rect(20, 20, 580, 160), stream=img_buf.getvalue())
            hyb_bytes = d_hyb.tobytes()

        with (
            patch("core.ocr_backends.is_tesseract_available", return_value=True),
            patch("core.ocr_backends._probe_tesseract", return_value=(True, ("tur", "eng"))),
            patch(
                "pytesseract.image_to_data",
                return_value={
                    "text": ["Fabrika", "Hidrostatik", "Basınç", "Testi", "Her", "boruda", "(%100)", "Min", "168", "bar"],
                    "conf": ["90", "88", "87", "92", "85", "86", "91", "89", "90", "88"],
                    "left": [20, 90, 180, 250, 20, 60, 120, 20, 60, 100],
                    "top": [20, 20, 20, 20, 50, 50, 50, 80, 80, 80],
                    "width": [60, 80, 60, 50, 30, 50, 60, 30, 30, 30],
                    "height": [15, 15, 15, 15, 15, 15, 15, 15, 15, 15],
                    "block_num": [1] * 10,
                    "par_num": [1] * 10,
                    "line_num": [1, 1, 1, 1, 2, 2, 2, 3, 3, 3],
                },
            ) as mock_tess,
        ):
            res_hyb = UnlimitedOCREngine.parse_pdf_or_image(hyb_bytes, "hybrid.pdf", ocr_backend="tesseract")
            mock_tess.assert_called_once()
            self.assertEqual(res_hyb["ocr_diagnostics"]["pages_digital"], 1)
            self.assertEqual(res_hyb["ocr_diagnostics"]["pages_ocred"], 1)
            self.assertTrue(res_hyb["needs_human_review"])

    def test_phase2_excel_upload_preprocessing_bbox_and_ocr_status(self):
        import zipfile
        from PIL import Image, ImageDraw
        from core.ocr_backends import (
            OCRToken,
            _suppress_colored_stamps,
            is_ocria_available,
            reconstruct_tables_from_tokens,
        )

        # 1. GET /api/ocr/status
        r_status = self.client.get("/api/ocr/status")
        self.assertEqual(r_status.status_code, 200)
        ocr_info = r_status.json()["ocr"]
        self.assertIn("active_backend", ocr_info)
        self.assertTrue(ocr_info["xlsx_supported"])

        # 2. Direct .xlsx multi-sheet ITP upload
        wb = openpyxl.Workbook()
        ws_scope = wb.active
        ws_scope.title = "Kapsam"
        ws_scope.append(["Sıra", "Çap", "Kalınlık", "Çelik Kalitesi"])
        ws_scope.append(["1", "1219.0", "14.3", "X65"])
        ws_itp = wb.create_sheet("ITP")
        ws_itp.append(["No", "Proses / Faaliyet", "Test Adı", "Numune Sıklığı", "Kabul Kriteri", "İmalatçı", "TPI", "BOTAŞ"])
        ws_itp.append(["1", "Fabrika", "Fabrika Hidrostatik Basınç Testi", "Her boruda (%100)", "Min 168.0 bar, 20 s", "C", "W", "H"])
        ws_itp.append(["2", "NDT", "Kaynak Dikişi %100 NDT (UT)", "Her boru (%100)", "ISO 10893-11 U2", "C", "W", "H"])
        xls_buf = io.BytesIO()
        wb.save(xls_buf)

        r_xlsx = self.client.post(
            "/api/itp/upload-and-audit",
            files={
                "file": (
                    "BOTAS_48in_X65_SAWH_ITP.xlsx",
                    xls_buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(r_xlsx.status_code, 200)
        body_xlsx = r_xlsx.json()
        self.assertEqual(body_xlsx["status"], "success")
        self.assertEqual(body_xlsx["ocr_diagnostics"]["backend"], "spreadsheet")
        self.assertEqual(len(body_xlsx["extracted_items"]), 2)
        self.assertEqual(body_xlsx["extracted_items"][0]["reading_confidence"], "HIGH")
        self.assertIsNotNone(body_xlsx["audit_result"])

        # 3. Reject unsafe .xlsx containing vbaProject.bin
        bad_zip_buf = io.BytesIO()
        with zipfile.ZipFile(bad_zip_buf, "w") as zf:
            zf.writestr("xl/vbaProject.bin", b"macro-payload")
        r_bad_xlsx = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("macro.xlsx", bad_zip_buf.getvalue(), "application/zip")},
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
        )
        self.assertEqual(r_bad_xlsx.status_code, 200)
        self.assertEqual(r_bad_xlsx.json()["error_code"], "corrupt_spreadsheet")

        # 4. Stamp suppression removes red ink while keeping dark text
        img = Image.new("RGB", (200, 100), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle([10, 10, 50, 50], fill=(220, 20, 20))  # red stamp
        draw.rectangle([100, 10, 140, 50], fill=(10, 10, 10))  # black ink
        suppressed = _suppress_colored_stamps(img)
        self.assertGreater(suppressed.getpixel((30, 30)), 220)
        self.assertLess(suppressed.getpixel((120, 30)), 40)

        # 5. Spatial bbox table reconstruction
        tokens = [
            OCRToken("NO", 10, 10, 30, 25, 95),
            OCRToken("TEST ADI", 80, 10, 160, 25, 95),
            OCRToken("SIKLIK", 240, 10, 310, 25, 95),
            OCRToken("KRİTER", 380, 10, 450, 25, 95),
            OCRToken("1", 10, 45, 22, 60, 92),
            OCRToken("Hidrostatik Test", 80, 45, 190, 60, 92),
            OCRToken("%100", 240, 45, 285, 60, 92),
            OCRToken("168 bar", 380, 45, 440, 60, 92),
        ]
        matrices = reconstruct_tables_from_tokens(tokens)
        self.assertEqual(len(matrices), 1)
        self.assertEqual(len(matrices[0]), 2)
        self.assertEqual(len(matrices[0][0]), 4)

        # 6. Live OCRia-nano end-to-end test on rasterized (zero text layer) Turkish ITP PDF
        if is_ocria_available():
            PDFExporter._init_fonts()
            dig_pdf = _build_pdf_with_table(
                ["BOTAŞ 48\" X65 SAWH MUAYENE VE TEST PLANI (ITP)"],
                [
                    ["NO", "PROSES", "TEST ADI", "SIKLIK", "KABUL KRİTERİ"],
                    ["1", "Fabrika", "Hidrostatik Basınç Testi", "Her boruda (%100)", "Min 168.0 bar, 20 s"],
                    ["2", "NDT", "Kaynak Dikişi UT", "Her boru (%100)", "ISO 10893-11 Seviye U2"],
                ],
            )
            with fitz.open(stream=dig_pdf, filetype="pdf") as d_src, fitz.open() as d_img:
                pix = d_src[0].get_pixmap(dpi=200)
                pg = d_img.new_page(width=d_src[0].rect.width, height=d_src[0].rect.height)
                pg.insert_image(pg.rect, stream=pix.tobytes("png"))
                scanned_pdf = d_img.tobytes()

            res_ocria = UnlimitedOCREngine.parse_pdf_or_image(scanned_pdf, "scanned_ocria_itp.pdf", ocr_backend="ocria-nano")
            self.assertEqual(res_ocria["status"], "success")
            self.assertEqual(res_ocria["ocr_diagnostics"]["backend"], "ocria-nano")
            self.assertGreaterEqual(len(res_ocria["items"]), 2)
            self.assertTrue(res_ocria["needs_human_review"])

    def test_phase3_llm_fallback_secret_isolation_and_csrf(self):
        import json
        import os
        import stat
        import tempfile
        from core.ocr_llm_fallback import extract_itp_with_llm

        class _FakeResp:
            def __init__(self, body):
                self._body = body
                self.status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return self._body

        with tempfile.TemporaryDirectory() as tmp_dir, patch.dict(
            os.environ, {"API5L_CONFIG_DIR": tmp_dir, "GEMINI_API_KEY": ""}, clear=False
        ):
            # 1. CSRF guard checks
            r_no_tok = self.client.patch("/api/ocr/settings", json={"llm_enabled": True})
            self.assertEqual(r_no_tok.status_code, 403)

            r_bad_tok = self.client.patch(
                "/api/ocr/settings",
                json={"llm_enabled": True},
                headers={"X-CSRF-Token": "wrong-token"},
            )
            self.assertEqual(r_bad_tok.status_code, 403)

            r_bad_origin = self.client.patch(
                "/api/ocr/settings",
                json={"llm_enabled": True},
                headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN, "Origin": "https://evil.example"},
            )
            self.assertEqual(r_bad_origin.status_code, 403)

            # 2. Save Gemini key and verify 0o600 secret isolation
            secret_key = "AIzaSyTESTSECRET9999"
            r_save = self.client.patch(
                "/api/ocr/settings",
                json={
                    "llm_enabled": True,
                    "llm_provider": "gemini",
                    "gemini_api_key": secret_key,
                },
                headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
            )
            self.assertEqual(r_save.status_code, 200)

            r_status = self.client.get("/api/ocr/status")
            self.assertEqual(r_status.status_code, 200)
            status_json = r_status.json()
            self.assertNotIn(secret_key, json.dumps(status_json))
            self.assertTrue(status_json["llm"]["gemini_api_key_configured"])
            self.assertEqual(status_json["llm"]["gemini_api_key_hint"], "...9999")
            self.assertTrue(status_json["llm"]["cloud_privacy_warning"])

            cfg_file = Path(tmp_dir) / "ocr_settings.json"
            sec_file = Path(tmp_dir) / "ocr_secrets.json"
            self.assertTrue(cfg_file.is_file())
            self.assertNotIn(secret_key, cfg_file.read_text(encoding="utf-8"))
            self.assertTrue(sec_file.is_file())
            self.assertIn(secret_key, sec_file.read_text(encoding="utf-8"))
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(sec_file.stat().st_mode), 0o600)

            # 3. Mocked Gemini & Ollama extraction + anti-hallucination verification (including skipping 1 malformed row)
            llm_reply = json.dumps({
                "items": [
                    {
                        "test_name": "",
                        "test_frequency": "Should be skipped",
                    },
                    {
                        "test_name": "Hidrostatik Basınç Testi",
                        "test_frequency": "Her boru (%100)",
                        "acceptance_criteria": "",
                        "reading_confidence": "HIGH",
                    },
                    {
                        "test_name": "CVN Darbe Testi",
                        "test_frequency": "Lot başına 1 set",
                        "acceptance_criteria": "Min 60 J @ -20 C",
                        "reading_confidence": "HIGH",
                    },
                ]
            })

            gemini_body = {"candidates": [{"content": {"parts": [{"text": llm_reply}]}}]}
            with patch("core.ocr_llm_fallback.httpx.Client.post", return_value=_FakeResp(gemini_body)):
                g_items, g_prov = extract_itp_with_llm(
                    b"not-an-image",
                    "scan.png",
                    system_prompt="Extract ITP rows.",
                    ocr_text="Hidrostatik Test 100%",
                )
            self.assertEqual(g_prov, "gemini")
            self.assertEqual(len(g_items), 2)
            self.assertTrue(all(it["reading_confidence"] == "MEDIUM" for it in g_items))
            self.assertEqual(g_items[0]["acceptance_criteria"], "— (Tablodan Okunamadı)")

            # Switch to Ollama
            self.client.patch(
                "/api/ocr/settings",
                json={"llm_enabled": True, "llm_provider": "ollama"},
                headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
            )
            ollama_body = {"message": {"content": llm_reply}}
            with (
                patch("core.ocr_llm_fallback._probe_ollama", return_value=True),
                patch("core.ocr_llm_fallback.httpx.Client.post", return_value=_FakeResp(ollama_body)),
            ):
                o_items, o_prov = extract_itp_with_llm(
                    b"not-an-image",
                    "scan.png",
                    system_prompt="Extract ITP rows.",
                    ocr_text="Hidrostatik Test 100%",
                )
            self.assertEqual(o_prov, "ollama")
            self.assertEqual(len(o_items), 2)
            self.assertTrue(all(it["reading_confidence"] == "MEDIUM" for it in o_items))

            # 4. Clear Gemini key removes secrets file
            r_clr = self.client.patch(
                "/api/ocr/settings",
                json={"clear_gemini_api_key": True},
                headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN},
            )
            self.assertEqual(r_clr.status_code, 200)
            self.assertFalse(sec_file.exists())
            self.assertFalse(r_clr.json()["llm"]["gemini_api_key_configured"])

    def test_phase4_frontend_markup_and_i18n_parity(self):
        from core.i18n import TRANSLATIONS

        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.text
        self.assertIn('<meta name="csrf-token"', html)
        self.assertIn('id="ocr-settings-modal"', html)
        self.assertIn('id="itp-ocr-status-pill"', html)
        self.assertIn('id="filter-btn-review"', html)
        self.assertIn('id="itp-extraction-banner"', html)
        self.assertIn('id="itp-ocr-progress"', html)
        self.assertIn('accept=".pdf,.xlsx,.xls,.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp"', html)
        self.assertEqual(html.count('tabId === "itp-audit-tab"'), 1)

        r_ocr = self.client.get("/api/ocr/status")
        self.assertEqual(r_ocr.status_code, 200)
        backends = r_ocr.json()["ocr"]["backends"]
        for expected_key in ("ocria_nano", "vision", "windows_ocr", "tesseract"):
            self.assertIn(expected_key, backends)

        tr_keys = {k for k in TRANSLATIONS["tr"] if k.startswith(("itp_", "ocr_"))}
        en_keys = {k for k in TRANSLATIONS["en"] if k.startswith(("itp_", "ocr_"))}
        self.assertTrue(len(tr_keys) >= 20)
        self.assertEqual(tr_keys, en_keys)

    def test_phase6_itp_coating_standard_selection_and_numeric_checks(self):
        # 1. Diameter & standard differentiation on 48" pipe with "Min 3.0 mm total 3LPE"
        cfg_48 = {
            "diameter_mm": 1219.0,
            "diameter_inch": '48"',
            "wall_thickness_mm": 14.3,
            "material_grade": "X65",
            "manufacturing_process": "SAWH",
            "psl_level": "PSL2",
            "scope_mode": "COATING_ONLY",
        }
        thk_30 = [{"test_name": "3LPE Kaplama Kalınlığı", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Min 3.0 mm toplam 3LPE, FBE ≥ 120 µm, Yapıştırıcı ≥ 120 µm"}]
        thk_25 = [{"test_name": "3LPE Kaplama Kalınlığı", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Min 2.5 mm toplam 3LPE"}]

        a_botas_30 = ITPAuditEngine.audit_itp(thk_30, dict(cfg_48, coating_standard="BOTAS_5410"))
        self.assertEqual(next(r for r in a_botas_30["audit_rows"] if r["test_key"] == "coating_thickness_3lpe")["status"], "COMPLIANT")

        a_din_sv_30 = ITPAuditEngine.audit_itp(thk_30, dict(cfg_48, coating_standard="DIN_30670_SV"))
        self.assertEqual(next(r for r in a_din_sv_30["audit_rows"] if r["test_key"] == "coating_thickness_3lpe")["status"], "NON_COMPLIANT")

        a_iso_b3_30 = ITPAuditEngine.audit_itp(thk_30, dict(cfg_48, coating_standard="ISO_21809_1_B3"))
        self.assertEqual(next(r for r in a_iso_b3_30["audit_rows"] if r["test_key"] == "coating_thickness_3lpe")["status"], "NON_COMPLIANT")

        a_din_nn_25 = ITPAuditEngine.audit_itp(thk_25, dict(cfg_48, coating_standard="DIN_30670_NN"))
        self.assertEqual(next(r for r in a_din_nn_25["audit_rows"] if r["test_key"] == "coating_thickness_3lpe")["status"], "COMPLIANT")
        a_botas_25 = ITPAuditEngine.audit_itp(thk_25, dict(cfg_48, coating_standard="BOTAS_5410"))
        self.assertEqual(next(r for r in a_botas_25["audit_rows"] if r["test_key"] == "coating_thickness_3lpe")["status"], "NON_COMPLIANT")

        # 2. Small-diameter (8") Holiday voltage: 15 kV passes ISO B2 (5 + 5*2.0 = 15 kV), fails BOTAS_5410 (25 kV)
        cfg_8 = dict(cfg_48, diameter_mm=219.1, diameter_inch='8"', wall_thickness_mm=6.4)
        hol_15 = [{"test_name": "Holiday Testi", "test_frequency": "Her boru (%100)", "acceptance_criteria": "15 kV sıfır kıvılcım"}]
        self.assertEqual(
            next(r for r in ITPAuditEngine.audit_itp(hol_15, dict(cfg_8, coating_standard="BOTAS_5410"))["audit_rows"] if r["test_key"] == "coating_holiday_test")["status"],
            "NON_COMPLIANT",
        )
        self.assertEqual(
            next(r for r in ITPAuditEngine.audit_itp(hol_15, dict(cfg_8, coating_standard="ISO_21809_1_B2"))["audit_rows"] if r["test_key"] == "coating_holiday_test")["status"],
            "COMPLIANT",
        )

        # 3. Adhesive, CD (8 mm), Indentation (0.25 mm @ 23°C), Cutback (140 mm), Repair, Salt & Rz
        bad_rows = [
            {"test_name": "3LPE Kaplama Kalınlığı", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Toplam 3.2 mm, FBE 130 µm, Yapıştırıcı 90 µm"},
            {"test_name": "Katodik Soyulma (CD Test)", "test_frequency": "1 / sipariş", "acceptance_criteria": "20°C 28 gün max 8.0 mm"},
            {"test_name": "Delici Uca Batma (Indentation)", "test_frequency": "1 / PE partisi", "acceptance_criteria": "23°C max 0.25 mm"},
            {"test_name": "Cutback Mesafesi", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Cutback 140 mm, PE pah 25°"},
            {"test_name": "Kaplama Kusur Tamiri", "test_frequency": "Her tamir", "acceptance_criteria": "Max 5 tamir/boru, tekil 40 cm2, toplam 250 cm2, bindirme 30 mm"},
            {"test_name": "Kumlama Yüzey Hazırlığı", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Sa 2.5, Rz 30-125 µm, Tuz 30 mg/m2"},
        ]
        botas_audit = {r["test_key"]: r["status"] for r in ITPAuditEngine.audit_itp(bad_rows, dict(cfg_48, coating_standard="BOTAS_5410"))["audit_rows"]}
        for key in (
            "coating_thickness_3lpe",
            "coating_cathodic_disbondment",
            "coating_indentation",
            "coating_cutback_bevel",
            "coating_repair_rules",
            "coating_surface_prep_blasting",
        ):
            self.assertEqual(botas_audit[key], "NON_COMPLIANT", msg=f"Expected {key} NON_COMPLIANT under BOTAS_5410")

        # Cutback 140 mm is within DIN 30670 N-n range (100-150 mm)
        din_cb = ITPAuditEngine.audit_itp(
            [{"test_name": "Cutback Mesafesi", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Cutback 140 mm, PE pah 25°"}],
            dict(cfg_48, coating_standard="DIN_30670_NN"),
        )
        self.assertEqual(next(r for r in din_cb["audit_rows"] if r["test_key"] == "coating_cutback_bevel")["status"], "COMPLIANT")

        # 4. Metadata auto-detection & upload route override + UI selectors
        m_botas = UnlimitedOCREngine.detect_itp_metadata("BOTAŞ 5410 Rev 1 3LPE ITP", [], "botas.pdf")
        m_iso = UnlimitedOCREngine.detect_itp_metadata("ISO 21809-1 Class B3 3LPE Coating ITP", [], "iso.pdf")
        m_din = UnlimitedOCREngine.detect_itp_metadata("DIN 30670 External PE Coating ITP", [], "din.pdf")
        self.assertEqual(m_botas["detected_coating_standard"], "BOTAS_5410")
        self.assertEqual(m_iso["detected_coating_standard"], "ISO_21809_1_B3")
        self.assertEqual(m_din["detected_coating_standard"], "DIN_30670_NN")

        html = self.client.get("/").text
        self.assertIn('id="itp-coating-standard-select"', html)
        self.assertIn('id="itp-override-coating-standard"', html)

    def test_phase7_weld_height_peaking_and_erw_flash_false_rejections(self):
        from core.itp_audit_engine import ITPAuditEngine

        sawh_cfg = {
            "diameter_inch": '48"',
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "manufacturing_process": "SAWH",
            "psl_level": "PSL2",
            "standard_type": "BOTAŞ",
        }
        res_ok = {
            r["test_key"]: r["status"]
            for r in ITPAuditEngine.audit_itp([
                {"test_name": "Kaynak Dikiş Yüksekliği", "test_frequency": "Her boru (%100)", "acceptance_criteria": "t > 13 mm için İç ≤ 2.625 mm, Dış ≤ 3.375 mm"},
                {"test_name": "Boru Ucu Tepeleşme (Peaking)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "200 mm mastar ile tepeleşme ≤ 3.2 mm"},
            ], sawh_cfg)["audit_rows"]
        }
        self.assertIn(res_ok["weld_geometry_offset_height"], ("COMPLIANT", "MORE_STRINGENT"))
        self.assertIn(res_ok["dimensional_peaking_offset"], ("COMPLIANT", "MORE_STRINGENT"))

        res_bad = {
            r["test_key"]: r["status"]
            for r in ITPAuditEngine.audit_itp([
                {"test_name": "Kaynak Dikiş Yüksekliği", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Dış ≤ 5.0 mm"},
                {"test_name": "Boru Ucu Tepeleşme (Peaking)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "tepeleşme ≤ 4.5 mm"},
            ], sawh_cfg)["audit_rows"]
        }
        self.assertEqual(res_bad["weld_geometry_offset_height"], "NON_COMPLIANT")
        self.assertEqual(res_bad["dimensional_peaking_offset"], "NON_COMPLIANT")

        erw_cfg = {
            "diameter_inch": '16"',
            "diameter_mm": 406.4,
            "wall_thickness_mm": 10.0,
            "material_grade": "X65",
            "manufacturing_process": "ERW",
            "psl_level": "PSL2",
            "standard_type": "API 5L",
        }
        erw_ok = {
            r["test_key"]: r["status"]
            for r in ITPAuditEngine.audit_itp([
                {"test_name": "ERW Çapak Alma (Flash Trim)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "İç çapak ≤ 0.5 mm, oyuk ≤ 0.15 mm"},
            ], erw_cfg)["audit_rows"]
        }
        self.assertIn(erw_ok["erw_flash_trim_weld"], ("COMPLIANT", "MORE_STRINGENT"))

        erw_bad_flash = {
            r["test_key"]: r["status"]
            for r in ITPAuditEngine.audit_itp([
                {"test_name": "ERW Çapak Alma (Flash Trim)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "İç çapak ≤ 1.5 mm"},
            ], erw_cfg)["audit_rows"]
        }
        self.assertEqual(erw_bad_flash["erw_flash_trim_weld"], "NON_COMPLIANT")

        erw_bad_groove = {
            r["test_key"]: r["status"]
            for r in ITPAuditEngine.audit_itp([
                {"test_name": "ERW Çapak Alma (Flash Trim)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "İç çapak ≤ 0.5 mm, oyuk ≤ 0.5 mm"},
            ], erw_cfg)["audit_rows"]
        }
        self.assertEqual(erw_bad_groove["erw_flash_trim_weld"], "NON_COMPLIANT")

    def test_upload_csrf_and_excel_formula_injection_protection(self):
        from core.excel_exporter import ExcelExporter
        from core.pipe_qaqc_engine import PipeQAQCEngine

        r_no_csrf = self.client.post("/api/itp/upload-and-audit", data={"use_demo": "true"})
        self.assertEqual(r_no_csrf.status_code, 403)

        r_bad_origin = self.client.post(
            "/api/itp/upload-and-audit",
            data={"use_demo": "true"},
            headers={"X-CSRF-Token": app_module._APP_CSRF_TOKEN, "Origin": "https://evil.example"},
        )
        self.assertEqual(r_bad_origin.status_code, 403)

        pipe_res = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"',
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            material_grade="X65",
            manufacturing_process="SAWH",
            standard_type="BOTAŞ",
        )
        pipe_res["input_summary"]["diameter_inch"] = "=CMD|' /C calc'!A0"
        pipe_res["input_summary"]["manufacturing_process"] = "+1+1"
        matrix_buf = ExcelExporter.export_matrix_to_excel(
            project_info={"project_name": "Safe", "project_no": "P-1"},
            pipes_data=[pipe_res],
        )
        wb_m = openpyxl.load_workbook(matrix_buf, data_only=False)
        flat_m = [c.value for ws in wb_m.worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
        self.assertIn("'=CMD|' /C calc'!A0", flat_m)
        self.assertIn("'+1+1", flat_m)
        self.assertFalse(any(v.startswith(("=", "+1+1")) for v in flat_m))

        ver_buf = ExcelExporter.export_verification_report(
            project_info={"project_name": "Safe"},
            verification_data={
                "pipe_summary": {"diameter_inch": '48"', "material_grade": "X65"},
                "overall_status": "ACCEPTED",
                "passed_count": 1,
                "total_applicable": 1,
                "checks_count": 1,
                "failed_count": 0,
                "checks": [
                    {
                        "category": "Kimyasal",
                        "parameter": "Not",
                        "actual_value": "@SUM(A1:A2)",
                        "required_limit": "=1+2",
                        "status": "PASS",
                        "notes": "+cmd",
                    }
                ],
            },
        )
        wb_v = openpyxl.load_workbook(ver_buf, data_only=False)
        flat_v = [c.value for ws in wb_v.worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
        self.assertIn("'@SUM(A1:A2)", flat_v)
        self.assertIn("'=1+2", flat_v)
        self.assertIn("'+cmd", flat_v)


if __name__ == "__main__":
    unittest.main()
