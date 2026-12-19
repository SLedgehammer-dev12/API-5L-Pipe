import io
import math
import sys
import unittest
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

ROOT_DIR = str(Path(__file__).resolve().parent.parent)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app import app  # noqa: E402
from core.coating_engine import CoatingEngine  # noqa: E402


class TestCoatingEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_diameter_thickness_tiers_across_standards(self):
        # 4" (114.3 mm): Normal 1.8 mm, Reinforced 2.5 mm
        self.assertEqual(CoatingEngine.get_standard_requirements(114.3, "DIN_30670_NN")["min_total_mm"], 1.8)
        self.assertEqual(CoatingEngine.get_standard_requirements(114.3, "BOTAS_5410")["min_total_mm"], 2.5)
        # 8" (219.1 mm): Normal 2.0 mm, Reinforced 2.7 mm
        self.assertEqual(CoatingEngine.get_standard_requirements(219.1, "ISO_21809_1_B2")["min_total_mm"], 2.0)
        self.assertEqual(CoatingEngine.get_standard_requirements(219.1, "ISO_21809_1_B3")["min_total_mm"], 2.7)
        # 16" (406.4 mm): Normal 2.2 mm, Reinforced 2.9 mm
        self.assertEqual(CoatingEngine.get_standard_requirements(406.4, "DIN_30670_NN")["min_total_mm"], 2.2)
        self.assertEqual(CoatingEngine.get_standard_requirements(406.4, "DIN_30670_SV")["min_total_mm"], 2.9)
        # 24" (609.6 mm): BOTAŞ 3.0 mm, ISO B2 2.5 mm, DIN SV 3.2 mm
        self.assertEqual(CoatingEngine.get_standard_requirements(609.6, "BOTAS_5410")["min_total_mm"], 3.0)
        self.assertEqual(CoatingEngine.get_standard_requirements(609.6, "ISO_21809_1_B2")["min_total_mm"], 2.5)
        self.assertEqual(CoatingEngine.get_standard_requirements(609.6, "DIN_30670_SV")["min_total_mm"], 3.2)
        # 48" (1219.0 mm): BOTAŞ 3.0 mm (weld 2.70), DIN NN 2.5, DIN SV 3.2, ISO B3 3.7 (weld 3.33)
        req_48 = CoatingEngine.get_standard_requirements(1219.0, "BOTAS_5410")
        self.assertEqual(req_48["min_total_mm"], 3.0)
        self.assertEqual(req_48["min_weld_crown_mm"], 2.70)
        self.assertEqual(req_48["required_holiday_kv"], 25.0)
        self.assertEqual(CoatingEngine.get_standard_requirements(1219.0, "DIN_30670_NN")["min_total_mm"], 2.5)
        self.assertEqual(CoatingEngine.get_standard_requirements(1219.0, "DIN_30670_SV")["min_total_mm"], 3.2)
        req_iso_b3 = CoatingEngine.get_standard_requirements(1219.0, "ISO_21809_1_B3")
        self.assertEqual(req_iso_b3["min_total_mm"], 3.7)
        self.assertEqual(req_iso_b3["min_weld_crown_mm"], 3.33)

        # ISO/DIN holiday formula 5 + 5*t capped at 25 kV
        req_small_din = CoatingEngine.get_standard_requirements(114.3, "DIN_30670_NN")
        self.assertEqual(req_small_din["required_holiday_kv"], 14.0)

    def test_consumption_weight_and_geometry_math(self):
        res = CoatingEngine.calculate_coating(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            pipe_length_m=12.0,
            coating_standard="BOTAS_5410",
            cutback_mm=90.0,
        )
        self.assertEqual(res["coated_od_mm"], 1225.0)
        self.assertAlmostEqual(res["coated_length_m"], 11.82, places=3)
        expected_area = math.pi * 1.219 * 11.82
        self.assertAlmostEqual(res["coated_surface_area_m2"], expected_area, places=1)
        self.assertEqual(res["design_total_mm"], 3.0)
        self.assertAlmostEqual(res["design_hdpe_mm"], 2.76, places=2)
        # Check total coating kg/pipe matches sum of layers
        layer_sum = res["fbe_kg_per_pipe"] + res["adhesive_kg_per_pipe"] + res["hdpe_kg_per_pipe"]
        self.assertAlmostEqual(res["total_coating_kg_per_pipe"], layer_sum, places=1)
        self.assertEqual(res["total_coated_pipe_weight_kg"], round(res["bare_pipe_weight_kg"] + res["total_coating_kg_per_pipe"], 1))
        self.assertEqual(res["required_impact_energy_j"], 15.0)

    def test_qc_pass_and_fail_verdicts(self):
        ok = CoatingEngine.calculate_coating(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            coating_standard="BOTAS_5410",
            actual_total_thickness_mm=3.20,
            actual_weld_thickness_mm=2.90,
            actual_fbe_um=135.0,
            actual_adhesive_um=140.0,
            actual_cutback_mm=90.0,
            actual_holiday_kv=25.0,
            actual_holiday_defects=0,
            actual_peel_23c_n_cm=185.0,
            actual_rz_um=75.0,
        )
        self.assertTrue(ok["is_compliant"])
        self.assertEqual(ok["verdict"], "PASS")
        self.assertEqual(len(ok["checks"]), 9)

        bad = CoatingEngine.calculate_coating(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            coating_standard="BOTAS_5410",
            actual_total_thickness_mm=2.60,
            actual_weld_thickness_mm=2.40,
            actual_fbe_um=90.0,
            actual_cutback_mm=130.0,
            actual_holiday_defects=2,
            actual_peel_23c_n_cm=110.0,
        )
        self.assertFalse(bad["is_compliant"])
        self.assertEqual(bad["verdict"], "FAIL")
        self.assertEqual(sum(1 for c in bad["checks"] if c["status"] == "FAIL"), 6)

    def test_api_routes_validation_excel_export_and_ui_card(self):
        # 1. Invalid inputs rejected cleanly
        r_bad_neg = self.client.post("/api/coating-calc", json={"diameter_mm": -10, "wall_thickness_mm": 12.0})
        self.assertEqual(r_bad_neg.status_code, 422)

        r_bad_cb = self.client.post("/api/coating-calc", json={"diameter_mm": 1219.0, "wall_thickness_mm": 14.3, "pipe_length_m": 1.0, "cutback_mm": 600.0})
        self.assertEqual(r_bad_cb.status_code, 400)

        # 2. Valid calculation endpoint
        r_ok = self.client.post(
            "/api/coating-calc",
            json={
                "diameter_inch": '48"',
                "wall_thickness_mm": 14.3,
                "coating_standard": "BOTAS_5410",
                "actual_total_thickness_mm": 3.8,
            },
        )
        self.assertEqual(r_ok.status_code, 200)
        body = r_ok.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["data"]["diameter_mm"], 1219.0)
        self.assertTrue(body["data"]["is_compliant"])

        # 3. Excel export + formula injection neutralization
        r_xlsx = self.client.post(
            "/api/export-coating-excel",
            json={
                "project_info": {"project_name": "=HYPERLINK(\"http://evil.example\")", "project_no": "P-5410"},
                "coating_data": {"coating_standard": "BOTAS_5410", "actual_total_thickness_mm": 3.8},
                "pipe_info": {"diameter_inch": '48"', "diameter_mm": 1219.0, "wall_thickness_mm": 14.3},
            },
        )
        self.assertEqual(r_xlsx.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content), data_only=False)
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for cell in row:
                    self.assertNotEqual(cell.data_type, "f")

        # 4. Dashboard HTML includes #coating-card
        r_html = self.client.get("/")
        self.assertEqual(r_html.status_code, 200)
        self.assertIn('id="coating-card"', r_html.text)
        self.assertIn('id="coat-std"', r_html.text)


if __name__ == "__main__":
    unittest.main()
