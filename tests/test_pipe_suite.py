"""
Comprehensive Automated Test Suite for API 5L PSL2 & BOTAŞ Pipe QA/QC & Design Suite.
Evaluates 10+ BOTAŞ pipes, 10+ API 5L pipes, ASME B31.3 / B31.8 wall thickness,
stainless steel ASME B36.19M selection, and 40+ parameter factory verification.
"""

import unittest

from fastapi.testclient import TestClient

from app import _APP_CSRF_TOKEN, app
from core.excel_exporter import ExcelExporter
from core.pipe_qaqc_engine import PipeQAQCEngine
from core.project_manager import ProjectManager
from core.verification_engine import PipeVerificationEngine
from core.wall_thickness_engine import WallThicknessEngine


class TestPipeQAQCSuite(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app)

    def test_01_nominal_pipe_size_and_actual_od_mapping(self):
        """Verifies Nominal Pipe Size (NPS) is distinct from Outside Diameter (OD mm) and correctly resolved."""
        # 1/2" NPS -> 21.3 mm OD
        res_half = PipeQAQCEngine.calculate_pipe_qc(diameter_inch='1/2"', standard_type='BOTAŞ')
        self.assertEqual(res_half['input_summary']['diameter_mm'], 21.3)
        self.assertEqual(res_half['input_summary']['diameter_inch'], '1/2"')

        # 2" NPS -> 60.3 mm OD
        res_2 = PipeQAQCEngine.calculate_pipe_qc(diameter_inch='2"', standard_type='BOTAŞ')
        self.assertEqual(res_2['input_summary']['diameter_mm'], 60.3)

        # 4" NPS -> 114.3 mm OD
        res_4 = PipeQAQCEngine.calculate_pipe_qc(diameter_inch='4"', standard_type='BOTAŞ')
        self.assertEqual(res_4['input_summary']['diameter_mm'], 114.3)

        # 48" NPS -> 1219.0 mm OD
        res_48 = PipeQAQCEngine.calculate_pipe_qc(diameter_inch='48"', standard_type='BOTAŞ')
        self.assertEqual(res_48['input_summary']['diameter_mm'], 1219.0)

    def test_02_ten_botas_pipes_preset_evaluation(self):
        """Evaluates 10 distinct BOTAŞ standard pipes from preset."""
        preset = ProjectManager.get_10_botas_pipes_preset()
        pipes = preset['pipes']
        self.assertEqual(len(pipes), 10)

        for p in pipes:
            res = PipeQAQCEngine.calculate_pipe_qc(
                diameter_inch=p['diameter_inch'],
                wall_thickness_mm=p['wall_thickness_mm'],
                material_grade=p['material_grade'],
                design_factor_str=p['design_factor_str'],
                manufacturing_process=p['manufacturing_process'],
                standard_type='BOTAŞ'
            )
            self.assertIsNotNone(res)
            self.assertGreater(res['hydrostatic_test']['hydro_test_max_bar'], 0)
            self.assertGreater(res['weights_and_safety']['weight_nominal_kg_m'], 0)

    def test_03_ten_api_5l_pipes_preset_evaluation(self):
        """Evaluates 10 distinct API 5L PSL2 pipes from preset."""
        preset = ProjectManager.get_10_api_5l_pipes_preset()
        pipes = preset['pipes']
        self.assertEqual(len(pipes), 10)

        for p in pipes:
            res = PipeQAQCEngine.calculate_pipe_qc(
                diameter_inch=p['diameter_inch'],
                wall_thickness_mm=p['wall_thickness_mm'],
                material_grade=p['material_grade'],
                design_factor_str=p['design_factor_str'],
                manufacturing_process=p['manufacturing_process'],
                standard_type='API 5L'
            )
            self.assertIsNotNone(res)
            self.assertGreater(res['hydrostatic_test']['hydro_test_max_bar'], 0)
            self.assertGreater(res['chemical_analysis']['C_max'], 0)

    def test_04_engineering_remarks_and_standard_explanations(self):
        """Verifies that engineering explanations and standard references exist for every row."""
        res = PipeQAQCEngine.calculate_pipe_qc(diameter_inch='48"', wall_thickness_mm=14.30, material_grade='X65')
        self.assertIn('explanations', res)
        exp = res['explanations']

        self.assertIn('diameter', exp)
        self.assertIn('hydro_test', exp)
        self.assertIn('residual_stress', exp)
        self.assertIn('elongation', exp)
        self.assertIn('dwtt', exp)
        self.assertIn('weld_repair', exp)

    def test_05_botas_lookup_api_endpoint(self):
        """Tests the /api/botas-lookup endpoint for automatic form filling."""
        # 48" F=0.72 Hat -> X65, 14.30 mm
        r1 = self.client.get('/api/botas-lookup?diameter_inch=48"&factor=0,72 (Hat)')
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()
        self.assertEqual(d1['material'], 'X65')
        self.assertEqual(d1['thickness'], 14.30)

        # 48" F=0.50 İstasyon 75 Bar -> 22.20 mm
        r_ist75 = self.client.get('/api/botas-lookup?diameter_inch=48"&factor=0,5 (İstasyon - 75 Bar)&pressure=75.0')
        self.assertEqual(r_ist75.status_code, 200)
        self.assertEqual(r_ist75.json()['thickness'], 22.20)

        # 48" F=0.50 İstasyon 82.5 Bar -> 23.80 mm
        r_ist825 = self.client.get('/api/botas-lookup?diameter_inch=48"&factor=0,5 (İstasyon - 82,5 Bar)&pressure=82.5')
        self.assertEqual(r_ist825.status_code, 200)
        self.assertEqual(r_ist825.json()['thickness'], 23.80)

        # 48" F=0.50 Hat -> 20.60 mm
        r_hat50 = self.client.get('/api/botas-lookup?diameter_inch=48"&factor=0,5 (Hat)')
        self.assertEqual(r_hat50.status_code, 200)
        self.assertEqual(r_hat50.json()['thickness'], 20.60)

        # 12" F=0.72 Hat -> X52, 5.20 mm
        r2 = self.client.get('/api/botas-lookup?diameter_inch=12"&factor=0,72 (Hat)')
        self.assertEqual(r2.status_code, 200)
        d2 = r2.json()
        self.assertEqual(d2['material'], 'X52')
        self.assertEqual(d2['thickness'], 5.20)

    def test_06_excel_export_with_10_botas_and_10_api5l(self):
        """Tests Excel exporter with both 10 BOTAŞ and 10 API 5L datasets."""
        p_botas = ProjectManager.get_10_botas_pipes_preset()
        calc_botas = [PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch=p['diameter_inch'],
            wall_thickness_mm=p['wall_thickness_mm'],
            material_grade=p['material_grade'],
            design_factor_str=p['design_factor_str'],
            manufacturing_process=p['manufacturing_process'],
            standard_type='BOTAŞ'
        ) for p in p_botas['pipes']]

        s_botas = ExcelExporter.export_matrix_to_excel(p_botas['project_info'], calc_botas)
        self.assertGreater(len(s_botas.getvalue()), 8000)

    def test_07_check_update_endpoint_and_semver_logic(self):
        """Verifies /api/check-update endpoint and semver comparison."""
        from core.updater import is_newer_version, parse_semver
        
        self.assertEqual(parse_semver('v1.1.0'), (1, 1, 0))
        self.assertTrue(is_newer_version('1.0.3', '1.1.0'))
        self.assertFalse(is_newer_version('1.1.0', '1.1.0'))
        
        resp = self.client.get('/api/check-update')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn('current_version', data)

    def test_08_backward_compatibility_project_migration(self):
        """Verifies that projects created in older versions can be cleanly loaded and evaluated."""
        old_project = {
            "project_info": {"project_name": "Eski Proje v1.0.0"},
            "pipes": [{"diameter_inch": "48\"", "wall_thickness_mm": 14.30, "material_grade": "X65"}]
        }
        pipe = old_project['pipes'][0]
        res = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch=pipe['diameter_inch'],
            wall_thickness_mm=pipe['wall_thickness_mm'],
            material_grade=pipe['material_grade']
        )
        self.assertIsNotNone(res)
        self.assertEqual(res['input_summary']['material_grade'], 'X65')
        self.assertAlmostEqual(res['hydrostatic_test']['hydro_test_max_bar'], 105.61, delta=0.5)

    def test_09_multi_standard_wall_thickness_and_stainless_selection(self):
        """Verifies wall thickness calculation across BOTAŞ, ASME B31.8, ASME B31.3 and ASME B36.19M Stainless."""
        # 1a. BOTAŞ Standard: 48" X65 F=0.72 P=75 bar (Hat Borusu)
        res_botas_hat = WallThicknessEngine.calculate_wall_thickness('48"', 'X65', design_pressure_bar=75.0, design_factor_f=0.72, location_type='Pipeline', standard_code='BOTAŞ')
        self.assertEqual(res_botas_hat['calculation_results']['t_required_asme_b31_8_mm'], 14.11)
        self.assertEqual(res_botas_hat['calculation_results']['selected_nominal_thickness_asme_b36_10_mm'], 14.27)
        self.assertEqual(res_botas_hat['calculation_results']['schedule_standard_used'], 'ASME B36.10M (Karbon Çeliği)')
        self.assertEqual(res_botas_hat['calculation_results']['botas_standard_thickness_mm'], 14.30)
        self.assertEqual(res_botas_hat['calculation_results']['botas_standard_label'], 'BOTAŞ Şartnamesi (Hat F=0.72)')

        # 1b. BOTAŞ Standard: 48" X65 F=0.50 P=75 bar (İstasyon Borusu 75 Bar - BOTAŞ Matrix standard)
        res_botas_ist_75 = WallThicknessEngine.calculate_wall_thickness('48"', 'X65', design_pressure_bar=75.0, design_factor_f=0.50, location_type='Station', standard_code='BOTAŞ')
        self.assertEqual(res_botas_ist_75['calculation_results']['t_required_asme_b31_8_mm'], 20.32)
        self.assertEqual(res_botas_ist_75['calculation_results']['selected_nominal_thickness_asme_b36_10_mm'], 20.62)
        self.assertEqual(res_botas_ist_75['calculation_results']['tolerance_percent_used'], 0.0)
        self.assertEqual(res_botas_ist_75['calculation_results']['botas_standard_thickness_mm'], 22.20)
        self.assertEqual(res_botas_ist_75['calculation_results']['botas_standard_label'], 'BOTAŞ Şartnamesi (İstasyon - 75 Bar)')

        # 1c. BOTAŞ Standard: 48" X65 F=0.50 P=82.5 bar (İstasyon Borusu 82.5 Bar)
        res_botas_ist_825 = WallThicknessEngine.calculate_wall_thickness('48"', 'X65', design_pressure_bar=82.5, design_factor_f=0.50, location_type='Station', standard_code='BOTAŞ')
        self.assertEqual(res_botas_ist_825['calculation_results']['botas_standard_thickness_mm'], 23.80)
        self.assertEqual(res_botas_ist_825['calculation_results']['botas_standard_label'], 'BOTAŞ Şartnamesi (İstasyon - 82.5 Bar)')

        # 1d. BOTAŞ Standard: 48" X65 F=0.50 P=75 bar (Hat Borusu F=0.50)
        res_botas_hat_050 = WallThicknessEngine.calculate_wall_thickness('48"', 'X65', design_pressure_bar=75.0, design_factor_f=0.50, location_type='Pipeline', standard_code='BOTAŞ')
        self.assertEqual(res_botas_hat_050['calculation_results']['botas_standard_thickness_mm'], 20.60)
        self.assertEqual(res_botas_hat_050['calculation_results']['botas_standard_label'], 'BOTAŞ Şartnamesi (Hat F=0.50)')

        # 1e. BOTAŞ Standard: 24" X65 Station 75 bar and 82.5 bar
        res_botas_24_75 = WallThicknessEngine.calculate_wall_thickness('24"', 'X65', design_pressure_bar=75.0, design_factor_f=0.50, location_type='Station', standard_code='BOTAŞ')
        self.assertEqual(res_botas_24_75['calculation_results']['botas_standard_thickness_mm'], 11.90)
        res_botas_24_825 = WallThicknessEngine.calculate_wall_thickness('24"', 'X65', design_pressure_bar=82.5, design_factor_f=0.50, location_type='Station', standard_code='BOTAŞ')
        self.assertEqual(res_botas_24_825['calculation_results']['botas_standard_thickness_mm'], 12.70)

        # 2. ASME B31.3 Process Piping: 4" SS 316 / 316L P=50 bar
        res_b313 = WallThicknessEngine.calculate_wall_thickness('4"', 'SS 316 / 316L', design_pressure_bar=50.0, standard_code='ASME B31.3')
        self.assertEqual(res_b313['calculation_results']['schedule_standard_used'], 'ASME B36.19M (Paslanmaz Çelik)')
        self.assertEqual(res_b313['calculation_results']['t_required_asme_b31_8_mm'], 2.44)
        self.assertEqual(res_b313['calculation_results']['selected_nominal_thickness_asme_b36_10_mm'], 3.05)

        # 3. ASME B31.8 Pipeline: 24" X70 F=0.60 P=80 bar with SAWH (Table 11 welded: 5<t<15 -> -10%)
        res_b318_sawh = WallThicknessEngine.calculate_wall_thickness(
            '24"', 'X70', design_pressure_bar=80.0, design_factor_f=0.60,
            standard_code='ASME B31.8 / ASME B31.4', manufacturing_process='SAWH'
        )
        self.assertGreater(res_b318_sawh['calculation_results']['t_required_asme_b31_8_mm'], 0)
        self.assertEqual(res_b318_sawh['calculation_results']['tolerance_percent_used'], 10.0)

        # 3b. ASME B31.8 SAWH with explicit 0% tolerance (Must NOT fallback to 8% or Table 11)
        res_b318_0pct = WallThicknessEngine.calculate_wall_thickness(
            '24"', 'X70', design_pressure_bar=80.0, design_factor_f=0.60,
            standard_code='ASME B31.8 / ASME B31.4', manufacturing_process='SAWH',
            manual_negative_tolerance_percent=0.0
        )
        self.assertEqual(res_b318_0pct['calculation_results']['tolerance_percent_used'], 0.0)
        self.assertFalse(res_b318_0pct['input_parameters']['apply_negative_tolerance'])

        # 4. ASME B31.8 Pipeline: 8" X46 F=0.72 P=75 bar with ERW (Table 11 welded: t<=5 -> -0.5 mm)
        res_b318_erw = WallThicknessEngine.calculate_wall_thickness(
            '8"', 'X46', design_pressure_bar=75.0, design_factor_f=0.72,
            standard_code='ASME B31.8 / ASME B31.4', manufacturing_process='ERW HFW'
        )
        # t_req = 7.5*219.1/(2*320*0.72) = 3.57 mm <= 5.0 -> -0.5 mm -> 14.02 %
        self.assertAlmostEqual(res_b318_erw['calculation_results']['tolerance_percent_used'], 14.02, delta=0.01)
        self.assertEqual(res_b318_erw['input_parameters']['material_grade'], 'X46')
        self.assertEqual(res_b318_erw['input_parameters']['smys_mpa'], 320.0)

        # 5. ASME B31.8 Pipeline: 4" Grade B with SMLS (Table 11 SMLS: t<=4 -> -0.5 mm)
        res_b318_smls = WallThicknessEngine.calculate_wall_thickness(
            '4"', 'GRADE B', design_pressure_bar=75.0, design_factor_f=0.50,
            standard_code='ASME B31.8 / ASME B31.4', manufacturing_process='SMLS'
        )
        # t_req = 7.5*114.3/(2*245*0.5) = 3.50 mm <= 4.0 -> -0.5 mm -> 14.29 %
        self.assertAlmostEqual(res_b318_smls['calculation_results']['tolerance_percent_used'], 14.29, delta=0.01)

        # 6. ASME B31.3: 24" X65 P=75 bar (610.0 mm OD) with custom 10% tolerance
        res_b313_24_custom = WallThicknessEngine.calculate_wall_thickness(
            '24"', 'X65', design_pressure_bar=75.0, standard_code='ASME B31.3',
            manual_negative_tolerance_percent=10.0
        )
        self.assertEqual(res_b313_24_custom['calculation_results']['t_required_asme_b31_8_mm'], 7.55)
        self.assertEqual(res_b313_24_custom['calculation_results']['tolerance_percent_used'], 10.0)
        self.assertEqual(res_b313_24_custom['calculation_results']['selected_nominal_thickness_asme_b36_10_mm'], 8.74)
        self.assertAlmostEqual(res_b313_24_custom['calculation_results']['negative_tolerance_min_mm'], 7.87, places=2)

        # 7. BOTAŞ with Custom Corrosion Allowance (c=2.0 mm)
        res_botas_custom = WallThicknessEngine.calculate_wall_thickness(
            '48"', 'X65', design_pressure_bar=75.0, design_factor_f=0.72,
            location_type='Pipeline', standard_code='BOTAŞ',
            corrosion_allowance_mm=2.0
        )
        self.assertEqual(res_botas_custom['calculation_results']['t_theoretical_mm'], 14.11)
        self.assertEqual(res_botas_custom['calculation_results']['corrosion_allowance_mm'], 2.0)
        self.assertEqual(res_botas_custom['calculation_results']['t_required_asme_b31_8_mm'], 16.11)
        self.assertEqual(res_botas_custom['calculation_results']['tolerance_percent_used'], 0.0)
        self.assertEqual(res_botas_custom['calculation_results']['selected_nominal_thickness_asme_b36_10_mm'], 17.48)
        self.assertEqual(res_botas_custom['calculation_results']['negative_tolerance_min_mm'], 17.48)
        self.assertEqual(res_botas_custom['calculation_results']['t_min_standard_mm'], 17.33)
        self.assertIn("BOTAŞ 5120_R7 Madde 5.5", res_botas_custom['calculation_results']['standard_tolerance_rule'])

        # 8. BOTAŞ & API 5L Standard Minimum Wall Thickness Unit Checks
        botas_tols_thin = WallThicknessEngine.get_botas_wall_negative_tolerance(8.0)
        self.assertEqual(botas_tols_thin['tolerance_mm'], 0.04)
        self.assertEqual(botas_tols_thin['t_min_mm'], 7.96)

        botas_tols_mid = WallThicknessEngine.get_botas_wall_negative_tolerance(10.0)
        self.assertEqual(botas_tols_mid['tolerance_mm'], 0.10)
        self.assertEqual(botas_tols_mid['t_min_mm'], 9.90)

        botas_tols_thick = WallThicknessEngine.get_botas_wall_negative_tolerance(14.30)
        self.assertEqual(botas_tols_thick['tolerance_mm'], 0.15)
        self.assertEqual(botas_tols_thick['t_min_mm'], 14.15)

        api_welded_thick = WallThicknessEngine.compute_standard_min_wall_thickness(18.0, standard_code='API 5L', manufacturing_process='SAWH')
        self.assertEqual(api_welded_thick['tolerance_mm'], 1.5)
        self.assertEqual(api_welded_thick['t_min_mm'], 16.5)

    def test_09b_wall_thickness_tolerance_safety_flag(self):
        """Guards that fallback nominal thickness satisfies t_req even after negative mill tolerance."""
        # High pressure pushes t_req beyond the schedule table; the dynamically
        # synthesized fallback step must satisfy t_req AFTER mill under-tolerance.
        res_high = WallThicknessEngine.calculate_wall_thickness(
            '48"', 'X70', design_pressure_bar=200.0, design_factor_f=0.72,
            standard_code='ASME B31.8 / ASME B31.4', manufacturing_process='SAWL',
            location_type='Pipeline'
        )
        calc = res_high['calculation_results']
        self.assertGreater(calc['tolerance_percent_used'], 0.0)
        self.assertGreater(calc['selected_nominal_thickness_asme_b36_10_mm'], calc['t_required_asme_b31_8_mm'])
        self.assertGreaterEqual(calc['negative_tolerance_min_mm'], calc['t_required_asme_b31_8_mm'])
        self.assertTrue(calc['is_nominal_sufficient'])

        # Sane scenario: tolerance-adjusted minimum still covers t_req -> flag stays True.
        res_safe = WallThicknessEngine.calculate_wall_thickness(
            '48"', 'X65', design_pressure_bar=150.0, design_factor_f=0.72,
            standard_code='ASME B31.8 / ASME B31.4', manufacturing_process='SAWL',
            location_type='Pipeline'
        )
        calc_safe = res_safe['calculation_results']
        self.assertGreaterEqual(calc_safe['negative_tolerance_min_mm'], calc_safe['t_required_asme_b31_8_mm'])
        self.assertTrue(calc_safe['is_nominal_sufficient'])

    def test_09c_wall_thickness_input_domain_enforcement(self):
        """Out-of-domain design inputs must fail fast instead of producing a 'sufficient' design."""
        bad_kwargs = [
            {"design_factor_f": 72.0},
            {"design_factor_f": 0.0},
            {"design_pressure_bar": -75.0},
            {"design_pressure_bar": 0.0},
            {"longitudinal_joint_factor_e": 5.0},
            {"temperature_derating_factor_t": 0.0},
            {"corrosion_allowance_mm": -1.0},
            {"manual_negative_tolerance_percent": 150.0},
        ]
        for kw in bad_kwargs:
            with self.assertRaises(ValueError, msg=str(kw)):
                WallThicknessEngine.calculate_wall_thickness(
                    '48"', 'X65',
                    standard_code='ASME B31.8 / ASME B31.4', manufacturing_process='SAWL',
                    location_type='Pipeline', **kw
                )

        # API layer must reject the same inputs with 422 (Pydantic bounds).
        base_payload = {
            'diameter_inch': '48"',
            'material_grade': 'X65',
            'standard_code': 'ASME B31.8 / ASME B31.4',
            'manufacturing_process': 'SAWL',
            'design_pressure_bar': 75.0,
            'design_factor_f': 0.72,
            'longitudinal_joint_factor_e': 1.0,
            'temperature_derating_factor_t': 1.0,
            'corrosion_allowance_mm': 0.0,
            'location_type': 'Pipeline',
            'psl_level': 'PSL2',
        }
        for key, bad in (("design_factor_f", 72.0), ("design_pressure_bar", -75.0),
                         ("longitudinal_joint_factor_e", 5.0), ("temperature_derating_factor_t", 0.0)):
            payload = dict(base_payload, **{key: bad})
            r = self.client.post('/api/wall-thickness', json=payload)
            self.assertEqual(r.status_code, 422, msg=key)
        r_ok = self.client.post('/api/wall-thickness', json=base_payload)
        self.assertEqual(r_ok.status_code, 200)

    def test_10_comprehensive_40_parameter_verification(self):
        """Verifies PipeVerificationEngine evaluates chemical, mechanical, dimensional, weld, and test data."""
        pipe_cfg = {
            'diameter_inch': '48"',
            'diameter_mm': 1219.0,
            'wall_thickness_mm': 14.30,
            'material_grade': 'X65',
            'manufacturing_process': 'SAWH',
            'standard_type': 'BOTAŞ'
        }
        actual_test_data = {
            'C': 0.10,
            'Mn': 1.45,
            'P': 0.012,
            'S': 0.003,
            'Nb': 0.035,
            'V': 0.030,
            'Ti': 0.020,
            'N': 0.006,
            'CE_IIW': 0.38,
            'wall_thickness_actual': 14.35,
            'diameter_end_actual': 1219.2,
            'diameter_body_actual': 1219.5,
            'ovality_end_actual': 3.2,
            'ovality_body_actual': 4.1,
            'pipe_end_peaking_actual': 1.8,
            'pipe_end_squareness_actual': 1.2,
            'yield_strength_actual': 480.0,
            'tensile_strength_actual': 560.0,
            'elongation_actual': 24.5,
            'radial_offset_actual': 0.95,
            'weld_height_inside_actual': 1.8,
            'weld_height_outside_actual': 2.1,
            'misalignment_actual': 1.1,
            'cvn_mat_actual': 85.0,
            'cvn_weld_actual': 65.0,
            'residual_stress_actual': 12.0,
            'hardness_actual': 220.0,
            'weight_actual_kg_m': 425.0,
            'hydro_test_actual_bar': 106.0
        }
        ver_res = PipeVerificationEngine.verify_pipe_test_results(pipe_cfg, actual_test_data)
        self.assertEqual(ver_res['overall_status'], 'ACCEPTED')
        self.assertGreaterEqual(ver_res['passed_count'], 20)
        self.assertEqual(ver_res['failed_count'], 0)
        # Total applicable parameter count is exposed (fixes "0 / 0 Parametre Uygun").
        self.assertGreater(ver_res['total_applicable'], 0)
        self.assertEqual(ver_res['unchecked_count'],
                         ver_res['total_applicable'] - ver_res['checks_count'])

    def test_26_verification_total_applicable(self):
        """Empty verification form -> 0 checks but a non-zero applicable parameter count."""
        from core.verification_engine import PipeVerificationEngine
        cfg = {'diameter_inch': '48"', 'diameter_mm': 1219.0, 'wall_thickness_mm': 14.3,
               'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ'}
        # No measurement data entered -> no checks, but the total parameter count is still shown.
        ver = PipeVerificationEngine.verify_pipe_test_results(cfg, {})
        self.assertEqual(ver['checks_count'], 0)
        self.assertGreater(ver['total_applicable'], 20)
        self.assertEqual(ver['unchecked_count'], ver['total_applicable'])
        # PSL1 skips CVN / Y-T / CE -> fewer applicable parameters than the PSL2 equivalent.
        cfg_psl1 = dict(cfg, standard_type='API 5L', psl_level='PSL1')
        ver_psl1 = PipeVerificationEngine.verify_pipe_test_results(cfg_psl1, {})
        cfg_psl2 = dict(cfg, standard_type='API 5L', psl_level='PSL2', delivery_condition='M')
        ver_psl2 = PipeVerificationEngine.verify_pipe_test_results(cfg_psl2, {})
        self.assertLess(ver_psl1['total_applicable'], ver_psl2['total_applicable'])

    def test_27_tensile_dual_rows(self):
        """Welded D>=219.1 mm -> two tensile rows (strip + round bar); otherwise a single row."""
        from core.test_plan import get_test_plan
        # 48" SAWH -> dual rows
        plan = get_test_plan({'diameter_mm': 1219.0, 'wall_thickness_mm': 14.3,
                              'material_grade': 'X65', 'manufacturing_process': 'SAWH'})
        names = [t['test'] for t in plan]
        self.assertIn('Çekme Testi (Şerit)', names)
        self.assertIn('Çekme Testi (Yuvarlak Çubuk)', names)
        strip = next(t for t in plan if t['test'] == 'Çekme Testi (Şerit)')
        rnd = next(t for t in plan if t['test'] == 'Çekme Testi (Yuvarlak Çubuk)')
        self.assertEqual(strip['specimen_figure'], 'tensile_strip')
        self.assertEqual(rnd['specimen_figure'], 'tensile_round')
        # 4" ERW (D<219.1) -> single strip row
        plan4 = get_test_plan({'diameter_mm': 114.3, 'wall_thickness_mm': 6.02,
                               'material_grade': 'X42', 'manufacturing_process': 'ERW HFW'})
        names4 = [t['test'] for t in plan4]
        self.assertIn('Çekme Testi (Tensile)', names4)
        self.assertNotIn('Çekme Testi (Yuvarlak Çubuk)', names4)
        # SMLS t >= 19 mm -> mandatory 12.7 mm round bar
        plan_smls = get_test_plan({'diameter_mm': 508.0, 'wall_thickness_mm': 22.0,
                                   'material_grade': 'X65', 'manufacturing_process': 'SMLS'})
        names_smls = [t['test'] for t in plan_smls]
        self.assertIn('Çekme Testi (Yuvarlak Çubuk)', names_smls)
        self.assertNotIn('Çekme Testi (Şerit)', names_smls)

    def test_28_elongation_dual_values(self):
        """Both elongation minima are exposed when strip and round bar are both permitted."""
        res = PipeQAQCEngine.calculate_pipe_qc('48"', wall_thickness_mm=14.3, material_grade='X65',
                                               manufacturing_process='SAWH', standard_type='API 5L',
                                               psl_level='PSL2', delivery_condition='M')
        tt = res['toughness_and_tests']
        self.assertTrue(tt['tensile_dual_option'])
        # Strip (Axc=485) requires more elongation than the 6.4 mm round bar (Axc=65).
        self.assertGreater(tt['elongation_strip_percent'], tt['elongation_round_percent'])
        # Non-dual pipe: flag is False and the primary value equals the applicable one.
        res4 = PipeQAQCEngine.calculate_pipe_qc('4"', wall_thickness_mm=6.02, material_grade='X42',
                                                manufacturing_process='ERW HFW', standard_type='API 5L',
                                                psl_level='PSL2', delivery_condition='M')
        self.assertFalse(res4['toughness_and_tests']['tensile_dual_option'])

    def test_29_sawh_strip_roundtrip(self):
        """B(alpha) followed by alpha(B) returns the original angle (48\" X65 t=14.3)."""
        from core.sawh_engine import compute_helix_angle, compute_strip_width
        d, t, alpha = 1219.0, 14.3, 55.0
        B = compute_strip_width(d, alpha, t)
        self.assertAlmostEqual(compute_helix_angle(d, B, t), alpha, delta=0.01)
        # B = pi * (D - t) * cos(55)
        self.assertAlmostEqual(B, 3.141592653589793 * (d - t) * 0.573576436, delta=1.0)

    def test_30_sawh_boundaries(self):
        """Boundary conditions: alpha=0 -> pi*D_mid; B=pi*D_mid -> alpha=0; small B -> ~90 deg."""
        from core.sawh_engine import compute_helix_angle, compute_strip_width
        d, t = 1219.0, 14.3
        piD = 3.141592653589793 * (d - t)
        # alpha = 0 -> B = pi * D_mid
        self.assertAlmostEqual(compute_strip_width(d, 0.0, t), piD, delta=1e-6)
        # B = pi * D_mid -> alpha = 0
        self.assertAlmostEqual(compute_helix_angle(d, piD, t), 0.0, delta=1e-6)
        # tiny B -> alpha -> 90 deg
        self.assertAlmostEqual(compute_helix_angle(d, 1.0, t), 90.0, delta=0.05)
        # over-wide B (larger than pi*D_mid) is clamped to alpha = 0
        self.assertAlmostEqual(compute_helix_angle(d, piD * 1.5, t), 0.0, delta=1e-6)

    def test_31_sawh_practical_range(self):
        """Practical SAWH range: alpha in [30,65] -> B in [pi*D_mid*cos65, pi*D_mid*cos30]."""
        from core.sawh_engine import compute_sawh_calc
        d, t = 1219.0, 14.3
        piD = 3.141592653589793 * (d - t)
        res = compute_sawh_calc(d, t)  # default alpha = 55
        self.assertAlmostEqual(res['helix_angle_deg'], 55.0, delta=1e-6)
        self.assertTrue(res['valid'])
        self.assertAlmostEqual(res['b_min_mm'], piD * 0.422618262, delta=1.0)
        self.assertAlmostEqual(res['b_max_mm'], piD * 0.866025404, delta=1.0)
        # at the lower bound (30 deg) valid, beyond (25 deg) invalid
        self.assertTrue(compute_sawh_calc(d, t, helix_angle_deg=30.0)['valid'])
        self.assertFalse(compute_sawh_calc(d, t, helix_angle_deg=25.0)['valid'])

    def test_32_sawh_endpoint(self):
        """POST /api/sawh-strip returns strip width + helix angle + ranges."""
        r = self.client.post('/api/sawh-strip', json={'diameter_mm': 1219.0, 'wall_thickness_mm': 14.3})
        self.assertEqual(r.status_code, 200)
        data = r.json()['data']
        self.assertAlmostEqual(data['helix_angle_deg'], 55.0, delta=1e-6)
        self.assertGreater(data['strip_width_mm'], 0)
        r2 = self.client.post('/api/sawh-strip', json={'diameter_mm': 1219.0, 'wall_thickness_mm': 14.3, 'strip_width_mm': data['strip_width_mm']})
        self.assertEqual(r2.status_code, 200)
        self.assertAlmostEqual(r2.json()['data']['helix_angle_deg'], 55.0, delta=0.5)

    def test_11_unknown_diameter_nameerror_safety(self):
        """P0-1 Regression Test: Ensures unknown diameter does not raise NameError in WallThicknessEngine."""
        res_unknown = WallThicknessEngine.calculate_wall_thickness('999"', 'X65')
        self.assertIsNotNone(res_unknown)
        self.assertGreater(res_unknown['calculation_results']['selected_nominal_thickness_asme_b36_10_mm'], 0)

    def test_12_design_factor_comma_dot_parsing(self):
        """A1 Regression: comma vs dot decimal design factors must parse to the same numeric F."""
        from core.database import parse_design_factor
        self.assertEqual(parse_design_factor('0,6 (Hat)'), ('0.60_hat', 0.60))
        self.assertEqual(parse_design_factor('0.6 (Hat)'), ('0.60_hat', 0.60))
        self.assertEqual(parse_design_factor('0,5 (İst.)'), ('0.50_ist1', 0.50))
        self.assertEqual(parse_design_factor('0,5 (İst. 2)'), ('0.50_ist2', 0.50))
        self.assertEqual(parse_design_factor('0,5 (Hat)'), ('0.50_hat', 0.50))
        self.assertEqual(parse_design_factor('0,72 (Hat)'), ('0.72_hat', 0.72))
        self.assertEqual(parse_design_factor('0,4'), ('0.40_hat', 0.40))
        # End-to-end: a comma factor must yield f=0.6, not 0.72
        r = PipeQAQCEngine.calculate_pipe_qc('48"', wall_thickness_mm=17.5, design_factor_str='0,6 (Hat)', material_grade='X65')
        self.assertEqual(r['input_summary']['design_factor_num'], 0.60)

    def test_13_dual_source_cvn_and_chemistry(self):
        """CVN and chemistry must follow the standard the column was created with."""
        b = PipeQAQCEngine.calculate_pipe_qc('48"', wall_thickness_mm=14.3, material_grade='X65', standard_type='BOTAŞ')
        a = PipeQAQCEngine.calculate_pipe_qc('48"', wall_thickness_mm=14.3, material_grade='X65', standard_type='API 5L')
        # BOTAŞ CVN (from Excel) is stricter than API 5L Table 8 draft
        self.assertEqual(b['toughness_and_tests']['notch_impact_mat_j'], 60.0)
        self.assertEqual(a['toughness_and_tests']['notch_impact_mat_j'], 40.0)
        # Chemistry S limit: BOTAŞ 0.010, API 5L 0.015
        self.assertEqual(b['chemical_analysis']['S_max'], 0.01)
        self.assertEqual(a['chemical_analysis']['S_max'], 0.015)

    def test_14_barlow_constant_precision(self):
        """A2: hydrostatic test uses the correct psi->bar constant (14.5037738)."""
        r = PipeQAQCEngine.calculate_pipe_qc('48"', wall_thickness_mm=14.3, material_grade='X65')
        expected = 2.0 * 65300.0 * 14.3 / (1219.0 * 14.5037738)
        self.assertAlmostEqual(r['hydrostatic_test']['hydro_test_max_bar'], expected, delta=0.01)
        # BOTAŞ minimum test pressure rule: min = max - 2.0 bar
        self.assertAlmostEqual(r['hydrostatic_test']['hydro_test_min_bar'], expected - 2.0, delta=0.01)

    def test_15_test_plan_specimen_info(self):
        """ITP must expose sampling frequency, location, specimen dimensions, clause_ref & figure."""
        from core.test_plan import get_test_plan, VALID_FIGURES
        plan = get_test_plan({'diameter_mm': 1219.0, 'wall_thickness_mm': 14.3, 'material_grade': 'X65', 'manufacturing_process': 'SAWH'})
        names = [t['test'] for t in plan]
        self.assertIn('Çentik Darbe (CVN)', names)
        self.assertIn('DWTT (Drop Weight Tear Test)', names)
        # Every entry must carry the required fields
        for t in plan:
            self.assertTrue(t.get('frequency'))
            self.assertTrue(t.get('location'))
            self.assertTrue(t.get('specimen'))
            # clause_ref (original standard text) must be present & non-empty
            self.assertTrue(t.get('clause_ref'), f"clause_ref missing for {t['test']}")
            # specimen_figure must be None or a valid figure key
            fig = t.get('specimen_figure')
            if fig is not None:
                self.assertIn(fig, VALID_FIGURES, f"invalid specimen_figure {fig} for {t['test']}")
        # Specimen-bearing tests must have a figure; chemical/hydrostatic must not
        for t in plan:
            if t['test'] in ('Kimyasal Analiz (Heat & Product)', 'Hidrostatik Test'):
                self.assertIsNone(t['specimen_figure'])
        # API endpoint
        resp = self.client.post('/api/test-plan', json={'pipe_config': {'diameter_mm': 1219.0, 'wall_thickness_mm': 14.3, 'material_grade': 'X65', 'manufacturing_process': 'SAWH'}})
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(len(resp.json()['test_plan']), 6)
        for tp in resp.json()['test_plan']:
            self.assertTrue(tp.get('clause_ref'))
            if tp.get('specimen_figure'):
                self.assertIn(tp['specimen_figure'], VALID_FIGURES)

    def test_16_wall_thickness_tolerance_api5l_vs_botas(self):
        """API 5L uses Table 11 negative tolerance; BOTAŞ keeps the Excel formula."""
        b = PipeQAQCEngine.calculate_pipe_qc('18"', wall_thickness_mm=16.66, manufacturing_process='SAWH', material_grade='X65', standard_type='BOTAŞ')
        a = PipeQAQCEngine.calculate_pipe_qc('18"', wall_thickness_mm=16.66, manufacturing_process='SAWH', material_grade='X65', standard_type='API 5L')
        # BOTAŞ: t - 0.15 = 16.51 ; API 5L welded t>=15: t - 1.5 = 15.16
        self.assertEqual(b['wall_thickness_tolerance']['min_mm'], 16.51)
        self.assertEqual(a['wall_thickness_tolerance']['min_mm'], 15.16)
        # Positive tolerance unchanged for both
        self.assertEqual(b['wall_thickness_tolerance']['max_mm'], 18.16)
        self.assertEqual(a['wall_thickness_tolerance']['max_mm'], 18.16)

    def test_17_weld_parameters_api5l_vs_botas(self):
        """API 5L weld seam values are base Table 14/16/9.13.3; BOTAŞ applies 0.75 factor."""
        b = PipeQAQCEngine.calculate_pipe_qc('18"', wall_thickness_mm=16.66, manufacturing_process='SAWH', material_grade='X65', standard_type='BOTAŞ')
        a = PipeQAQCEngine.calculate_pipe_qc('18"', wall_thickness_mm=16.66, manufacturing_process='SAWH', material_grade='X65', standard_type='API 5L')
        self.assertAlmostEqual(b['weld_and_geometry']['radial_offset_max_mm'], 1.25, delta=0.01)
        self.assertAlmostEqual(a['weld_and_geometry']['radial_offset_max_mm'], 1.67, delta=0.01)
        self.assertEqual(b['weld_and_geometry']['weld_height_inside_mm'], 2.62)
        self.assertEqual(a['weld_and_geometry']['weld_height_inside_mm'], 3.5)
        self.assertEqual(a['weld_and_geometry']['misalignment_max_mm'], 3.0)

    def test_18_api5l_diameter_ovality_table10(self):
        """API 5L Table 10 (47th Ed.) diameter & out-of-roundness with welded-pipe caps."""
        from core.database import compute_api5l_tolerances
        # 18" welded: body = ±0.0075D but max ±3.2 -> 460.2 / 453.8
        tol = compute_api5l_tolerances(457.0, 16.66, 'SAWH')
        self.assertAlmostEqual(tol['body_max'], 460.2, delta=0.01)
        self.assertAlmostEqual(tol['body_min'], 453.8, delta=0.01)
        # ovality end = 0.015D = 6.855 ; body = 0.020D = 9.14
        self.assertAlmostEqual(tol['ovality_end'], 0.015 * 457, delta=0.01)
        self.assertAlmostEqual(tol['ovality_body'], 0.020 * 457, delta=0.01)
        # 48" welded: body = ±0.005D max 4.0 -> 1223.0 / 1215.0 (NOT ±0.01D)
        tol48 = compute_api5l_tolerances(1219.0, 14.3, 'SAWH')
        self.assertAlmostEqual(tol48['body_max'], 1223.0, delta=0.01)
        self.assertAlmostEqual(tol48['body_min'], 1215.0, delta=0.01)
        # 48" SMLS: body = ±0.01D -> 1231.19 / 1206.81
        tol48s = compute_api5l_tolerances(1219.0, 14.3, 'SMLS')
        self.assertAlmostEqual(tol48s['body_max'], 1219 * 1.01, delta=0.01)
        self.assertAlmostEqual(tol48s['body_min'], 1219 * 0.99, delta=0.01)

    def test_19_hydrostatic_factor_no_smys_condition(self):
        """Table 26 (47th Ed.): 18in X65 (D<508) standard test = 0.85, capped at 20.5 MPa (205 bar)."""
        a = PipeQAQCEngine.calculate_pipe_qc('18"', wall_thickness_mm=16.66, manufacturing_process='SAWH', material_grade='X65', standard_type='API 5L')
        expected = min(a['hydrostatic_test']['hydro_test_max_bar'] * 0.85, 205.0)
        self.assertAlmostEqual(a['hydrostatic_test']['api_5l_std_test_bar'], expected, delta=0.01)
        # 4" X42 (D <= 141.3) -> 0.60 factor per Table 26
        x42 = PipeQAQCEngine.calculate_pipe_qc('4"', wall_thickness_mm=6.02, manufacturing_process='SAWH', material_grade='X42', standard_type='API 5L')
        self.assertAlmostEqual(x42['hydrostatic_test']['api_5l_std_test_bar'],
                               min(x42['hydrostatic_test']['hydro_test_max_bar'] * 0.60, 205.0), delta=0.01)

    def test_20_pydantic_input_validation(self):
        """Malformed inputs must be rejected with 422 instead of crashing (Pydantic)."""
        # Unknown material grade
        r = self.client.post('/api/calculate', json={'pipes': [{'diameter_inch': '48"', 'material_grade': 'X999'}]})
        self.assertEqual(r.status_code, 422)
        # Negative design pressure
        r2 = self.client.post('/api/calculate', json={'pipes': [{'diameter_inch': '48"', 'material_grade': 'X65', 'design_pressure_bar': -5}]})
        self.assertEqual(r2.status_code, 422)
        # Empty grade (auto-detect in BOTAŞ mode) must be accepted
        r3 = self.client.post('/api/calculate', json={'pipes': [{'diameter_inch': '6"', 'material_grade': '', 'standard_type': 'BOTAŞ'}]})
        self.assertEqual(r3.status_code, 200)
        # Valid API 5L pipe accepted
        r4 = self.client.post('/api/calculate', json={'pipes': [{'diameter_inch': '48"', 'material_grade': 'X65', 'wall_thickness_mm': 14.3, 'standard_type': 'API 5L'}]})
        self.assertEqual(r4.status_code, 200)
        # Invalid delivery condition rejected
        r5 = self.client.post('/api/calculate', json={'pipes': [{'diameter_inch': '48"', 'material_grade': 'X65', 'standard_type': 'API 5L', 'delivery_condition': 'X'}]})
        self.assertEqual(r5.status_code, 422)

    def test_21_psl1_preset_and_psl1_rules(self):
        """PSL 1 pipes: no CVN / Y-T / CE; Table 4 & 6 values; no SAW."""
        preset = ProjectManager.get_10_api_5l_psl1_pipes_preset()
        self.assertEqual(len(preset['pipes']), 10)
        for p in preset['pipes']:
            self.assertNotIn('SAWH', p['manufacturing_process'])
            res = PipeQAQCEngine.calculate_pipe_qc(
                diameter_inch=p['diameter_inch'], wall_thickness_mm=p['wall_thickness_mm'],
                material_grade=p['material_grade'], manufacturing_process=p['manufacturing_process'],
                standard_type='API 5L', psl_level='PSL1')
            # PSL 1: no CE, no Y/T max, no CVN
            self.assertIsNone(res['chemical_analysis']['CE_IIW_max'])
            self.assertEqual(res['mechanical_properties']['yield_to_tensile_ratio_max'], 0.0)
            self.assertFalse(res['toughness_and_tests']['cvn_required'])
            self.assertEqual(res['toughness_and_tests']['dwtt_test'], 'TEST YOK (PSL1)')
            # X70 welded PSL1: C 0.26, Mn 1.65 (Table 4)
        x70 = PipeQAQCEngine.calculate_pipe_qc('36"', wall_thickness_mm=17.48, material_grade='X70',
                                               manufacturing_process='SMLS', standard_type='API 5L', psl_level='PSL1')
        self.assertAlmostEqual(x70['chemical_analysis']['C_max'], 0.28, delta=0.001)  # seamless
        self.assertAlmostEqual(x70['mechanical_properties']['yield_min_mpa'], 485.0, delta=0.01)
        self.assertAlmostEqual(x70['mechanical_properties']['tensile_min_mpa'], 570.0, delta=0.01)

    def test_22_psl2_delivery_chemistry_table5(self):
        """Table 5 (47th Ed.) chemistry depends on delivery condition (R/N/Q/M)."""
        n = PipeQAQCEngine.calculate_pipe_qc('12"', wall_thickness_mm=9.53, material_grade='X52',
                                             manufacturing_process='SMLS', standard_type='API 5L',
                                             psl_level='PSL2', delivery_condition='N')
        m = PipeQAQCEngine.calculate_pipe_qc('12"', wall_thickness_mm=9.53, material_grade='X52',
                                             manufacturing_process='ERW HFW', standard_type='API 5L',
                                             psl_level='PSL2', delivery_condition='M')
        q = PipeQAQCEngine.calculate_pipe_qc('12"', wall_thickness_mm=9.53, material_grade='X52',
                                             manufacturing_process='SMLS', standard_type='API 5L',
                                             psl_level='PSL2', delivery_condition='Q')
        self.assertAlmostEqual(n['chemical_analysis']['C_max'], 0.24, delta=0.001)
        self.assertAlmostEqual(m['chemical_analysis']['C_max'], 0.22, delta=0.001)
        self.assertAlmostEqual(q['chemical_analysis']['C_max'], 0.18, delta=0.001)
        # X65 M: C 0.12, Mn 1.60, CE 0.43/0.25
        x65m = PipeQAQCEngine.calculate_pipe_qc('48"', wall_thickness_mm=14.3, material_grade='X65',
                                                manufacturing_process='SAWH', standard_type='API 5L',
                                                psl_level='PSL2', delivery_condition='M')
        self.assertAlmostEqual(x65m['chemical_analysis']['C_max'], 0.12, delta=0.001)
        self.assertAlmostEqual(x65m['chemical_analysis']['Mn_max'], 1.60, delta=0.001)
        self.assertAlmostEqual(x65m['chemical_analysis']['CE_IIW_max'], 0.43, delta=0.001)
        # Y/T ratio = 0.93 for PSL2 (Table 7)
        self.assertAlmostEqual(x65m['mechanical_properties']['yield_to_tensile_ratio_max'], 0.93, delta=0.001)

    def test_23_chemistry_as_agreed_t_gt_25(self):
        """t > 25.0 mm -> chemistry 'as agreed' (API 5L 9.2.3)."""
        res = PipeQAQCEngine.calculate_pipe_qc('48"', wall_thickness_mm=30.0, material_grade='X65',
                                               manufacturing_process='SAWH', standard_type='API 5L',
                                               psl_level='PSL2', delivery_condition='M')
        self.assertTrue(res['chemical_analysis']['as_agreed'])
        self.assertIsNone(res['chemical_analysis']['C_max'])
        # PSL2 SMLS t > 20 mm -> CE as agreed (Table 5 footnote a)
        res2 = PipeQAQCEngine.calculate_pipe_qc('24"', wall_thickness_mm=22.0, material_grade='X65',
                                                manufacturing_process='SMLS', standard_type='API 5L',
                                                psl_level='PSL2', delivery_condition='Q')
        self.assertFalse(res2['chemical_analysis']['as_agreed'])
        self.assertIsNone(res2['chemical_analysis']['CE_IIW_max'])

    def test_24_carbon_equivalent_calculation(self):
        """CE_IIW and CE_Pcm formulas (API 5L 47th Ed. Eq. 2/3)."""
        from core.database import compute_ce_iww, compute_ce_pcm
        a = {'C': 0.10, 'Si': 0.25, 'Mn': 1.45, 'Cr': 0.05, 'Mo': 0.02, 'V': 0.03,
             'Ni': 0.05, 'Cu': 0.05, 'B': 0.0003}
        # CE_Pcm = 0.10 + 0.25/30 + (1.45+0.05+0.05)/20 + 0.05/60 + 0.02/15 + 0.03/10 + 5*0.0003
        expected_pcm = (0.10 + 0.25/30 + (1.45+0.05+0.05)/20 + 0.05/60 + 0.02/15 + 0.03/10 + 5*0.0003)
        self.assertAlmostEqual(compute_ce_pcm(a), expected_pcm, delta=1e-9)
        # CE_IIW = C + Mn/6 + (Cr+Mo+V)/5 + (Ni+Cu)/15
        expected_iww = 0.10 + 1.45/6 + (0.05+0.02+0.03)/5 + (0.05+0.05)/15
        self.assertAlmostEqual(compute_ce_iww(a), expected_iww, delta=1e-9)

    def test_25_psl1_verification_skips_cvn_yt_ce(self):
        """Verification for PSL 1 must not emit CVN / Y-T / CE checks."""
        from core.verification_engine import PipeVerificationEngine
        cfg = {'diameter_inch': '48"', 'diameter_mm': 1219.0, 'wall_thickness_mm': 14.3,
               'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'API 5L',
               'psl_level': 'PSL1'}
        data = {'C': 0.10, 'Mn': 1.45, 'yield_strength_actual': 480.0, 'tensile_strength_actual': 560.0,
                'cvn_mat_actual': 45.0, 'cvn_weld_actual': 30.0}
        ver = PipeVerificationEngine.verify_pipe_test_results(cfg, data)
        names = [c['parameter'] for c in ver['checks']]
        self.assertNotIn('Akma/Çekme Oranı (Y/T)', names)
        self.assertNotIn('Çentik Darbe - Gövde (CVN J)', names)
        self.assertNotIn('Karbon Eşdeğeri (CE IIW)', names)

    def test_26_comprehensive_itp_specification_frequencies(self):
        """API 5L 47th Ed. Table 17/18/19/20 comprehensive inspection matrix rules."""
        from core.test_plan import get_comprehensive_itp_specification

        # 48" X65 PSL2 SAWH (Welded D >= 508 mm - API 5L)
        spec_48 = get_comprehensive_itp_specification({
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.3,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'psl_level': 'PSL2'
        })
        self.assertGreaterEqual(len(spec_48), 28)
        dwtt_48 = next(s for s in spec_48 if s['test_key'] == 'dwtt')
        self.assertTrue(dwtt_48['is_mandatory'])
        self.assertIn("Table 18", dwtt_48['table_ref'])

        hydro_48 = next(s for s in spec_48 if s['test_key'] == 'hydrostatic')
        self.assertIn("10 saniye", hydro_48['standard_acceptance_criteria'])

        # 48" X65 BOTAŞ Specification (BOTAŞ 4-NGTL-0-GN-P-002-5120 R7)
        spec_botas_48 = get_comprehensive_itp_specification({
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.3,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ'
        })
        self.assertGreaterEqual(len(spec_botas_48), 30)
        hydro_botas = next(s for s in spec_botas_48 if s['test_key'] == 'hydrostatic')
        self.assertIn("20 saniye", hydro_botas['standard_acceptance_criteria'])
        cvn_botas = next(s for s in spec_botas_48 if s['test_key'] == 'cvn_body')
        self.assertIn("-20 °C", cvn_botas['standard_acceptance_criteria'])
        self.assertIn("60 J", cvn_botas['standard_acceptance_criteria'])
        res_stress_botas = next(s for s in spec_botas_48 if s['test_key'] == 'residual_stress')
        self.assertTrue(res_stress_botas['is_mandatory'])
        self.assertIn("BOTAŞ", res_stress_botas['clause_ref'])

        # 12" X52 PSL2 SMLS (Seamless D < 508 mm)
        spec_12_smls = get_comprehensive_itp_specification({
            'diameter_mm': 323.9, 'diameter_inch': '12"', 'wall_thickness_mm': 9.53,
            'material_grade': 'X52', 'manufacturing_process': 'SMLS', 'psl_level': 'PSL2'
        })
        self.assertFalse(any(s['test_key'] == 'dwtt' for s in spec_12_smls))
        hydro_12 = next(s for s in spec_12_smls if s['test_key'] == 'hydrostatic')
        self.assertIn("5 saniye", hydro_12['standard_acceptance_criteria'])

    def test_27_unlimited_ocr_parser_fallback(self):
        """UnlimitedOCREngine parses text and produces standardized ITP dictionary items."""
        from core.unlimited_ocr_engine import UnlimitedOCREngine

        sample_text = (
            "KIMYASAL ANALIZ DOKUM: Isı başına 1 analiz, C max 0.16%, P max 0.020%\n"
            "GOVDE CEKME TESTI: Her test unitesi basina 1 set, Rt0.5 >= 450 MPa\n"
            "HIDROSTATIK TEST: Her boru 100%, Min 110 bar, 10 saniye tutma\n"
            "DWTT DENEYI: Isı başına 1 test, Ortalama sünek kırılma >= 85%"
        )
        parsed = UnlimitedOCREngine._parse_text_into_itp_rows(sample_text)
        self.assertGreaterEqual(len(parsed), 3)

        fallback = UnlimitedOCREngine._heuristic_extract_fallback("demo")
        self.assertGreaterEqual(len(fallback), 10)
        self.assertTrue(any(it['test_name'].startswith('Fabrika Hidrostatik') for it in fallback))

    def test_28_itp_audit_engine_compliance_and_discrepancies(self):
        """ITPAuditEngine audits manufacturer ITP items against API 5L 47th Ed. limits."""
        from core.itp_audit_engine import ITPAuditEngine

        pipe_cfg = {
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.3,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'psl_level': 'PSL2'
        }

        # 1. Non-compliant: 5 seconds hydro holding time instead of 10s & insufficient CVN energy (27 J instead of 40 J)
        flawed_items = [
            {
                'test_name': 'Fabrika Hidrostatik Basınç Testi',
                'test_frequency': 'Her boru (%100)',
                'acceptance_criteria': 'Min 100 bar, 5 saniye tutma süresi'
            },
            {
                'test_name': 'Gövde Çentik Darbe Testi (CVN Body)',
                'test_frequency': 'Lot başına 1 set',
                'acceptance_criteria': 'Min Ort. 27 J (0 °C)'
            }
        ]
        audit_res = ITPAuditEngine.audit_itp(flawed_items, pipe_cfg)
        self.assertGreater(audit_res['kpi']['non_compliant_count'], 0)
        self.assertEqual(audit_res['kpi']['overall_verdict'], 'REJECTED')
        
        # Verify specific critical findings
        findings_msgs = [f['message'] for f in audit_res['findings']]
        self.assertTrue(any("YETERSİZ TEST SÜRESİ" in m for m in findings_msgs))
        self.assertTrue(any("YETERSİZ DARBE ENERJİSİ" in m for m in findings_msgs))

    def test_29_itp_excel_report_export(self):
        """ExcelExporter.export_itp_audit_report creates a valid Excel spreadsheet."""
        from core.excel_exporter import ExcelExporter
        from core.itp_audit_engine import ITPAuditEngine
        from core.unlimited_ocr_engine import UnlimitedOCREngine

        pipe_cfg = {
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.3,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'psl_level': 'PSL2'
        }
        demo_items = UnlimitedOCREngine._heuristic_extract_fallback("demo")
        audit_res = ITPAuditEngine.audit_itp(demo_items, pipe_cfg)

        stream = ExcelExporter.export_itp_audit_report(audit_res, lang='tr')
        self.assertGreater(len(stream.getvalue()), 1000)

    def test_30_itp_fastapi_endpoints(self):
        """FastAPI endpoints for ITP upload, manual audit, reference frequencies, and export."""
        # 1. Reference Frequencies GET
        r_freq = self.client.get('/api/itp/reference-frequencies?diameter_mm=1219.0&material_grade=X65&psl_level=PSL2')
        self.assertEqual(r_freq.status_code, 200)
        self.assertGreaterEqual(len(r_freq.json()['master_specification']), 20)

        # 2. Upload & Audit POST (Demo Mode)
        r_demo = self.client.post(
            '/api/itp/upload-and-audit',
            data={'use_demo': 'true'},
            headers={'X-CSRF-Token': _APP_CSRF_TOKEN},
        )
        self.assertEqual(r_demo.status_code, 200)
        res_data = r_demo.json()
        self.assertEqual(res_data['status'], 'success')
        self.assertIn('audit_result', res_data)

        # 3. Export Audit Report POST
        audit_res = res_data['audit_result']
        r_exp = self.client.post('/api/itp/export-audit-report', json={'audit_result': audit_res, 'lang': 'tr'})
        self.assertEqual(r_exp.status_code, 200)
        self.assertIn('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', r_exp.headers['content-type'])

    def test_31_botas_and_asme_negative_tolerance_zero_percent(self):
        """Ensures BOTAŞ does not apply double tolerance and ASME strictly respects 0% tolerance without falling back to 8%."""
        # 1. BOTAŞ Standard calculation -> tolerance must be strictly 0%
        res_botas = WallThicknessEngine.calculate_wall_thickness(
            '48"', 'X65', design_pressure_bar=75.0, design_factor_f=0.72,
            location_type='Pipeline', standard_code='BOTAŞ'
        )
        self.assertEqual(res_botas['calculation_results']['tolerance_percent_used'], 0.0)
        self.assertFalse(res_botas['input_parameters']['apply_negative_tolerance'])
        self.assertIn("BOTAŞ Şartnamesi Standart Et Kalınlığı Matrisi", res_botas['calculation_results']['tolerance_rule_description'])

        # 2. ASME B31.8 SAWH D > 20" with explicit manual_negative_tolerance_percent = 0.0
        res_asme_0 = WallThicknessEngine.calculate_wall_thickness(
            '48"', 'X65', design_pressure_bar=75.0, design_factor_f=0.72,
            standard_code='ASME B31.8 / ASME B31.4', manufacturing_process='SAWH',
            manual_negative_tolerance_percent=0.0
        )
        self.assertEqual(res_asme_0['calculation_results']['tolerance_percent_used'], 0.0)
        self.assertFalse(res_asme_0['input_parameters']['apply_negative_tolerance'])
        self.assertEqual(res_asme_0['calculation_results']['selected_nominal_thickness_asme_b36_10_mm'], 14.27)

        # 3. ASME B31.8 SAWH D > 20" with manual_negative_tolerance_percent = 8.0
        res_asme_8 = WallThicknessEngine.calculate_wall_thickness(
            '48"', 'X65', design_pressure_bar=75.0, design_factor_f=0.72,
            standard_code='ASME B31.8 / ASME B31.4', manufacturing_process='SAWH',
            manual_negative_tolerance_percent=8.0
        )
        self.assertEqual(res_asme_8['calculation_results']['tolerance_percent_used'], 8.0)
        self.assertTrue(res_asme_8['input_parameters']['apply_negative_tolerance'])
        self.assertEqual(res_asme_8['calculation_results']['selected_nominal_thickness_asme_b36_10_mm'], 15.88)

        # 4. API endpoint /api/wall-thickness with 0% tolerance
        r_api = self.client.post('/api/wall-thickness', json={
            'diameter_inch': '48"',
            'material_grade': 'X65',
            'standard_code': 'ASME B31.8 / ASME B31.4',
            'manufacturing_process': 'SAWH',
            'manual_negative_tolerance_percent': 0.0,
            'design_pressure_bar': 75.0,
            'design_factor_f': 0.72,
            'longitudinal_joint_factor_e': 1.0,
            'temperature_derating_factor_t': 1.0
        })
        self.assertEqual(r_api.status_code, 200)
        self.assertEqual(r_api.json()['data']['calculation_results']['tolerance_percent_used'], 0.0)

    def test_32_botas_itp_audit_frequencies_and_criteria(self):
        """ITPAuditEngine properly evaluates BOTAŞ-specific specifications (20s hydro, -20C CVN, residual stress)."""
        from core.itp_audit_engine import ITPAuditEngine

        botas_cfg = {
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.3,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ'
        }

        # 1. Test with 10s hydro (Passes API 5L, but Fails BOTAŞ 20s requirement)
        itp_items = [
            {
                'test_name': 'Fabrika Hidrostatik Basınç Testi',
                'test_frequency': 'Her boru (%100)',
                'acceptance_criteria': 'Min 110 bar, 10 saniye tutma süresi'
            },
            {
                'test_name': 'Gövde Çentik Darbe Testi',
                'test_frequency': 'Lot başına 1 set',
                'acceptance_criteria': 'Min Ort. 45 J (-20 °C)'
            }
        ]
        audit_res = ITPAuditEngine.audit_itp(itp_items, botas_cfg)
        self.assertEqual(audit_res['kpi']['overall_verdict'], 'REJECTED')
        findings_msgs = [f['message'] for f in audit_res['findings']]
        self.assertTrue(any("20 SANİYE" in m for m in findings_msgs))
        self.assertTrue(any("60 J" in m for m in findings_msgs))

        # Check missing mandatory residual stress test
        self.assertTrue(any(f['issue_type'] == 'MISSING_MANDATORY_TEST' and 'Artık Stres' in f['test_name'] for f in audit_res['findings']))

    def test_33_dynamic_pipe_column_itp_audit_calculations(self):
        """Verifies that all 40+ pipe column outputs are populated with calculated targets and checked."""
        from core.test_plan import get_comprehensive_itp_specification
        from core.itp_audit_engine import ITPAuditEngine

        cfg = {
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.30,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }

        master_items = get_comprehensive_itp_specification(cfg)
        self.assertGreaterEqual(len(master_items), 22)

        # Check specific calculated targets
        keys_found = {it['test_key']: it for it in master_items}
        self.assertIn('guided_bend', keys_found)
        self.assertIn('dimensional_weight', keys_found)
        self.assertIn('weld_repair_rules', keys_found)
        self.assertIn('weld_geometry_offset_height', keys_found)
        self.assertIn('ndt_weld_seam', keys_found)

        # Mandrel & Jaw
        gb = keys_found['guided_bend']
        self.assertIn('mandrel_dia_mm', gb['calculated_targets'])
        self.assertIn('jaw_opening_mm', gb['calculated_targets'])

        # Weight
        wt = keys_found['dimensional_weight']
        self.assertAlmostEqual(wt['calculated_targets']['nominal_kg_m'], 424.87, delta=1.0)

        # Audit with insufficient hydrostatic pressure and body repair permission
        bad_items = [
            {
                'test_name': 'Fabrika Hidrostatik Basınç Testi',
                'test_frequency': 'Her boru (%100)',
                'acceptance_criteria': 'Min 80.0 bar, 20 saniye'
            },
            {
                'test_name': 'Kaynak ve Gövde Tamir Kuralları',
                'test_frequency': 'Tamir oldukça',
                'acceptance_criteria': 'Gövde tamiri serbesttir'
            }
        ]
        audit_res = ITPAuditEngine.audit_itp(bad_items, cfg)
        self.assertEqual(audit_res['kpi']['overall_verdict'], 'REJECTED')
        msgs = [f['message'] for f in audit_res['findings']]
        self.assertTrue(any("DÜŞÜK HİDROSTATİK BASINÇ" in m for m in msgs))
        self.assertTrue(any("GÖVDE TAMİRİ YASAKTIR" in m for m in msgs))

    def test_34_sample_itps_ocr_and_audit_all_clean(self):
        """Verifies that all 12 generated authentic ITP PDFs in itp_sample_library can be read and audited."""
        import os
        from core.unlimited_ocr_engine import UnlimitedOCREngine
        from core.itp_audit_engine import ITPAuditEngine

        lib_dir = os.path.join(os.path.dirname(__file__), '..', 'itp_sample_library')
        if not os.path.exists(lib_dir):
            return

        pdf_files = [f for f in os.listdir(lib_dir) if f.endswith('.pdf')]
        self.assertGreaterEqual(len(pdf_files), 12)

        botas_cfg = {
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.30,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }

        for pdf in pdf_files:
            pdf_path = os.path.join(lib_dir, pdf)
            with open(pdf_path, 'rb') as f:
                content = f.read()
            parse_res = UnlimitedOCREngine.parse_pdf_or_image(content, pdf)
            self.assertIn(parse_res['status'], ('success', 'warning'))
            parsed_items = parse_res['items']
            self.assertGreaterEqual(len(parsed_items), 1)

            audit_res = ITPAuditEngine.audit_itp(parsed_items, botas_cfg)
            self.assertIn('kpi', audit_res)
            self.assertIn('compliance_score_percent', audit_res['kpi'])

    def test_35_bipartite_matcher_and_comprehensive_criteria_rules(self):
        """Verifies maximum-weight bipartite matcher and comprehensive criteria evaluation across all disciplines."""
        from core.itp_audit_engine import ITPAuditEngine

        cfg = {
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.30,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }

        # Items with multiple deliberate criteria violations:
        # - DWTT shear area only 70% (< 85%)
        # - Yield Rt0.5 420 MPa (< 450 MPa)
        # - Y/T ratio 0.95 (> 0.90)
        # - High Carbon 0.18% (> 0.12%)
        # - Body lamination only 20% scan (< 40%)
        # - Preheat omitted for t=14.3mm
        flawed_itp = [
            {
                'test_name': 'DWTT (Düşen Ağırlık Yırtılma Testi)',
                'test_frequency': 'Isı başına 1 test',
                'acceptance_criteria': 'Ortalama sünek kırılma alanı min %70 (0 °C)'
            },
            {
                'test_name': 'Gövde Çekme Testi (Body Tensile)',
                'test_frequency': 'Lot başına 1 set',
                'acceptance_criteria': 'Rt0.5 >= 420 MPa, Y/T <= 0.95'
            },
            {
                'test_name': 'Döküm Analizi (Heat Chemical)',
                'test_frequency': 'Her dökümde 1 analiz',
                'acceptance_criteria': 'C <= 0.18%, P <= 0.030%, S <= 0.015%'
            },
            {
                'test_name': 'Boru Gövdesi UT Laminasyon',
                'test_frequency': 'Boru gövde yüzeyi',
                'acceptance_criteria': 'Gövde yüzeyinin %20 si taranacak'
            },
            {
                'test_name': 'Kaynak ve Gövde Tamir Kuralları',
                'test_frequency': 'Tamir oldukça',
                'acceptance_criteria': 'Ön ısıtmasız kaynak tamiri yapılabilir, tek tamir 250 mm'
            }
        ]

        audit_res = ITPAuditEngine.audit_itp(flawed_itp, cfg)
        self.assertEqual(audit_res['kpi']['overall_verdict'], 'REJECTED')
        msgs = [f['message'] for f in audit_res['findings']]

        self.assertTrue(any("YETERSİZ DWTT SÜNEK KIRILMA" in m for m in msgs))
        self.assertTrue(any("DÜŞÜK AKMA MUKAVEMETİ" in m for m in msgs))
        self.assertTrue(any("YÜKSEK Y/T ORANI" in m for m in msgs))
        self.assertTrue(any("YÜKSEK KARBON LİMİTİ" in m for m in msgs))
        self.assertTrue(any("YETERSİZ GÖVDE TARAMA ORANI" in m for m in msgs))
        self.assertTrue(any("ÖN ISITMA ZORUNLU" in m for m in msgs))

    def test_36_upload_validation_and_fallback_warning(self):
        """Verifies file validation, MIME check, and fail-closed error handling on empty/corrupt PDF."""
        from core.unlimited_ocr_engine import UnlimitedOCREngine

        # 1. Non-table / corrupt blank payload fails closed (no fake demo fallback)
        blank_pdf_bytes = b"%PDF-1.4\n%EOF\n"
        parse_res = UnlimitedOCREngine.parse_pdf_or_image(blank_pdf_bytes, "empty.pdf")
        self.assertEqual(parse_res["status"], "error")
        self.assertFalse(parse_res["is_fallback"])
        self.assertEqual(parse_res["items"], [])
        self.assertIn(parse_res["error_code"], ("corrupt_pdf", "empty_text", "ocr_unavailable"))
        self.assertTrue(parse_res["needs_human_review"])

        # 2. Upload endpoint rejects invalid extensions
        r_bad_ext = self.client.post(
            '/api/itp/upload-and-audit',
            files={'file': ('document.exe', b'bad content', 'application/octet-stream')},
            headers={'X-CSRF-Token': _APP_CSRF_TOKEN},
        )
        self.assertEqual(r_bad_ext.status_code, 400)
        self.assertIn("Geçersiz dosya formatı", r_bad_ext.json()['message'])


    def test_37_granular_negative_audit_scenarios_proof(self):
        """Verifies all granular negative branches: repair > 150mm, weight +15%, weld height > 2.625mm, hardness > 300HV, residual stress > 45MPa, and NDT level."""
        from core.itp_audit_engine import ITPAuditEngine, FrequencyNormalizer, FrequencyCanonical

        # 1. FrequencyNormalizer Tests
        self.assertEqual(FrequencyNormalizer.normalize("İstisnasız her boruda (%100)"), FrequencyCanonical.EVERY_PIPE_100)
        self.assertEqual(FrequencyNormalizer.normalize("Her dökümde (per heat) 1 analiz"), FrequencyCanonical.PER_HEAT)
        self.assertEqual(FrequencyNormalizer.normalize("1 per 5 heats sample"), FrequencyCanonical.INADEQUATE_SAMPLING)
        self.assertEqual(FrequencyNormalizer.normalize("10 boruda 1 adet numune"), FrequencyCanonical.INADEQUATE_SAMPLING)
        self.assertEqual(FrequencyNormalizer.normalize("Vardiyada 2 kez ölçüm"), FrequencyCanonical.PERIODIC_SHIFT)

        botas_cfg = {
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.30,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }

        negative_items = [
            {
                'test_name': 'Kaynak ve Gövde Tamir Kuralları',
                'test_frequency': 'Tamir oldukça',
                'acceptance_criteria': 'Tek tamir boyu azami 250 mm tamir yapılabilir'
            },
            {
                'test_name': 'Boru Birim Ağırlığı ve Toleransı',
                'test_frequency': 'Her boruda (%100)',
                'acceptance_criteria': 'Birim ağırlık toleransı -%5.0 / +%15.0'
            },
            {
                'test_name': 'Kaynak Geometrisi ve Kaçıklık',
                'test_frequency': 'Her boruda',
                'acceptance_criteria': 'Kaynak dikiş yüksekliği azami 3.5 mm'
            },
            {
                'test_name': 'Sertlik Testi (Hardness)',
                'test_frequency': 'Lot başına 1 adet',
                'acceptance_criteria': 'Azami 340 HV10 sertlik'
            },
            {
                'test_name': 'Artık Stres Testi (Residual Stress)',
                'test_frequency': 'Her dökümde 1 test',
                'acceptance_criteria': 'Azami artık stres 58.0 MPa'
            },
            {
                'test_name': 'Kaynak Dikişi %100 NDT',
                'test_frequency': 'Her boruda %100',
                'acceptance_criteria': 'AUT Seviye U3 ve Class A film çekimi'
            }
        ]

        audit_res = ITPAuditEngine.audit_itp(negative_items, botas_cfg)
        self.assertEqual(audit_res['kpi']['overall_verdict'], 'REJECTED')
        msgs = [f['message'] for f in audit_res['findings']]

        self.assertTrue(any("TAMİR BOY LİMİTİ AŞILDI" in m for m in msgs))
        self.assertTrue(any("AĞIRLIK TOLERANSI AŞILDI" in m for m in msgs))
        self.assertTrue(any("KAYNAK YÜKSEKLİK LİMİTİ" in m for m in msgs))
        self.assertTrue(any("YÜKSEK SERTLİK LİMİTİ" in m for m in msgs))
        self.assertTrue(any("ARTIK GERİLME LİMİTİ AŞILDI" in m for m in msgs))
        self.assertTrue(any("YETERSİZ NDT KABUL SEVİYESİ" in m for m in msgs))

    def test_38_database_sentinel_and_get_pipe_size_safety(self):
        """Verifies Grade A tensile values, unrecognized grade fallback flag, and pipe size distance cutoff."""
        from core.database import get_smys_info, get_pipe_size_by_mm

        # 1. GRADE A tensile values
        gr_a = get_smys_info("GRADE A")
        self.assertGreater(gr_a['tensile_min_mpa'], 300.0)
        self.assertGreater(gr_a['yield_min_mpa'], 200.0)

        # 2. Unknown grade fallback
        unk = get_smys_info("NON_EXISTENT_GRADE_XYZ")
        self.assertTrue(unk.get('is_unrecognized_fallback'))
        self.assertEqual(unk.get('requested_grade'), "NON_EXISTENT_GRADE_XYZ")

        # 3. get_pipe_size_by_mm cutoff
        self.assertIsNone(get_pipe_size_by_mm(1.0))
        p48 = get_pipe_size_by_mm(1219.0)
        self.assertIsNotNone(p48)
        self.assertEqual(p48['inch'], '48"')

    def test_39_verification_engine_empty_actual_data_and_limits(self):
        """Verifies NO_DATA status on empty input, 300 HV10 hardness ceiling, and exact hydro gauge limits."""
        from core.verification_engine import PipeVerificationEngine

        pipe_cfg = {
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.30,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ',
            'design_pressure_bar': 75.0, 'psl_level': 'PSL2'
        }

        # 1. Empty actual data must return NO_DATA rather than ACCEPTED
        res_empty = PipeVerificationEngine.verify_pipe_test_results(pipe_cfg, {})
        self.assertEqual(res_empty['overall_status'], 'NO_DATA')
        self.assertEqual(res_empty['checks_count'], 0)

        # 2. Hardness exceeding 300 HV10 on standard pipe fails
        res_hard = PipeVerificationEngine.verify_pipe_test_results(pipe_cfg, {'hardness_actual': 325.0})
        self.assertEqual(res_hard['overall_status'], 'REJECTED')
        self.assertEqual(res_hard['failed_count'], 1)

        # 3. Hydro test exceeding max pressure fails
        res_hydro = PipeVerificationEngine.verify_pipe_test_results(pipe_cfg, {'hydro_test_actual_bar': 160.0})
        self.assertEqual(res_hydro['overall_status'], 'REJECTED')

    def test_40_sawh_geometry_validation_and_wall_thickness_large_diameters(self):
        """Verifies sawh geometry physical validation and wall thickness selection for large custom diameters."""
        from core.sawh_engine import mean_diameter
        from core.wall_thickness_engine import WallThicknessEngine

        # 1. Geometry validation
        with self.assertRaises(ValueError):
            mean_diameter(1219.0, 1300.0)

        with self.assertRaises(ValueError):
            mean_diameter(-50.0, 10.0)

        # 2. Wall thickness calculation on large custom pipe
        res = WallThicknessEngine.calculate_wall_thickness(
            diameter_inch='56"',
            material_grade='X70',
            design_pressure_bar=100.0,
            design_factor_f=0.72,
            standard_code='B31.8'
        )
        res_calc = res['calculation_results']
        self.assertGreaterEqual(
            res_calc['selected_nominal_thickness_asme_b36_10_mm'],
            res_calc['t_required_asme_b31_8_mm']
        )

    def test_41_all_granular_dimensional_and_geometric_tolerances_audited_in_itp(self):
        """Verifies that all pipe dimensional and geometric tolerances are verified in the ITP audit."""
        from core.test_plan import get_comprehensive_itp_specification
        from core.itp_audit_engine import ITPAuditEngine

        cfg = {
            'diameter_mm': 1219.0, 'diameter_inch': '48"', 'wall_thickness_mm': 14.30,
            'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }
        master_items = get_comprehensive_itp_specification(cfg)
        keys_map = {it['test_key']: it for it in master_items}

        # Check that every single column dimensional parameter has its own granular ITP check
        required_dim_keys = [
            'dimensional_diameter_ends',
            'dimensional_diameter_body',
            'dimensional_circumference_ends',
            'dimensional_circumference_body',
            'dimensional_ovality_ends',
            'dimensional_ovality_body',
            'dimensional_wall_thickness',
            'dimensional_weight',
            'dimensional_straightness',
            'dimensional_bevel_ends',
            'dimensional_squareness_ends',
            'dimensional_peaking_offset',
            'weld_radial_offset',
            'weld_geometry_offset_height',
        ]
        for k in required_dim_keys:
            self.assertIn(k, keys_map, f"Missing required dimensional key: {k}")

        # Check values
        d_ends = keys_map['dimensional_diameter_ends']
        self.assertIn('d_end_min_mm', d_ends['calculated_targets'])
        self.assertIn('d_end_max_mm', d_ends['calculated_targets'])

        circ_ends = keys_map['dimensional_circumference_ends']
        self.assertIn('circ_end_min_mm', circ_ends['calculated_targets'])
        self.assertIn('circ_end_max_mm', circ_ends['calculated_targets'])

        ov_ends = keys_map['dimensional_ovality_ends']
        self.assertIn('ovality_end_max_mm', ov_ends['calculated_targets'])

        # Test audit discrepancy on diameter and ovality
        bad_dim_itp = [
            {
                'test_name': 'Boru Ucu Dış Çap Toleransı',
                'test_frequency': 'Her boru (%100)',
                'acceptance_criteria': '±5.0 mm'
            },
            {
                'test_name': 'Boru Ucu Ovalite Toleransı',
                'test_frequency': 'Her boru (%100)',
                'acceptance_criteria': 'Azami 15 mm'
            },
            {
                'test_name': 'Alın Kaynak Ağzı Açısı',
                'test_frequency': 'Her boru (%100)',
                'acceptance_criteria': '50° açı'
            }
        ]
        audit_res = ITPAuditEngine.audit_itp(bad_dim_itp, cfg)
        msgs = [f['message'] for f in audit_res['findings']]
        self.assertTrue(any("BORU UCU ÇAP TOLERANSI AŞILDI" in m for m in msgs))
        self.assertTrue(any("BORU UCU OVALİTE LİMİTİ AŞILDI" in m for m in msgs))
        self.assertTrue(any("KAYNAK AĞZI AÇISI HATALI" in m for m in msgs))

    def test_42_erw_and_3lpe_coating_itp_audit_comprehensive(self):
        """Verifies full audit capabilities on ERW processes and 3LPE external coating ITP items (Borusan & Tosçelik formats)."""
        from core.test_plan import get_comprehensive_itp_specification
        from core.itp_audit_engine import ITPAuditEngine

        erw_cfg = {
            'diameter_mm': 219.1, 'diameter_inch': '8"', 'wall_thickness_mm': 6.40,
            'material_grade': 'X42', 'manufacturing_process': 'ERW', 'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }
        master_erw = get_comprehensive_itp_specification(erw_cfg)
        keys = {it['test_key'] for it in master_erw}

        # Verify presence of ERW and 3LPE coating keys
        self.assertIn('erw_metallographic_seam', keys)
        self.assertIn('erw_flash_trim_weld', keys)
        self.assertIn('coating_surface_prep_blasting', keys)
        self.assertIn('coating_thickness_3lpe', keys)
        self.assertIn('coating_holiday_test', keys)
        self.assertIn('coating_peel_adhesion', keys)
        self.assertIn('coating_impact_resistance', keys)
        self.assertIn('coating_indentation', keys)
        self.assertIn('coating_cathodic_disbondment', keys)
        self.assertIn('coating_cutback_bevel', keys)
        self.assertIn('coating_repair_rules', keys)
        self.assertIn('personnel_qualification_ndt', keys)

        # Audit a non-compliant 3LPE & ERW ITP
        bad_coating_itp = [
            {
                'test_name': '3LPE Kaplama Kalınlığı',
                'test_frequency': 'Her boru (%100)',
                'acceptance_criteria': 'Toplam kalınlık min 1.8 mm'
            },
            {
                'test_name': 'Elektrik Porozite (Holiday) Testi',
                'test_frequency': 'Her boru (%100)',
                'acceptance_criteria': '15 kV test gerilimi'
            },
            {
                'test_name': 'Soyulma Mukavemeti (Yapışma) Testi',
                'test_frequency': 'Her vardiya',
                'acceptance_criteria': '50 N/cm soyulma direnci'
            },
            {
                'test_name': 'Katodik Soyulma Testi (CD Test)',
                'test_frequency': '1 / Sipariş',
                'acceptance_criteria': 'Azami 15 mm soyulma yarıçapı'
            },
            {
                'test_name': 'İç ve Dış Çapak Alma',
                'test_frequency': 'Her boru (%100)',
                'acceptance_criteria': 'İç çapak max 2.0 mm'
            }
        ]
        res = ITPAuditEngine.audit_itp(bad_coating_itp, erw_cfg)
        self.assertEqual(res['kpi']['overall_verdict'], 'REJECTED')
        msgs = [f['message'] for f in res['findings']]
        self.assertTrue(any("KAPLAMA KALINLIĞI YETERSİZ" in m for m in msgs))
        self.assertTrue(any("HOLIDAY TEST GERİLİMİ HATALI" in m for m in msgs))
        self.assertTrue(any("SOYULMA MUKAVEMETİ YETERSİZ" in m for m in msgs))
        self.assertTrue(any("KATODİK SOYULMA LİMİTİ AŞILDI" in m for m in msgs))
        self.assertTrue(any("ERW ÇAPAK LİMİTİ AŞILDI" in m for m in msgs))

    def test_43_smart_metadata_detection_and_scope_isolation(self):
        """
        Validates automatic metadata detection (BOTAŞ vs API 5L, scope discipline, diameter, WT, grade)
        and discipline-isolated auditing (COATING_ONLY vs BARE_PIPE_ONLY vs COMBINED).
        """
        from core.unlimited_ocr_engine import UnlimitedOCREngine
        from core.test_plan import get_comprehensive_itp_specification
        from core.itp_audit_engine import ITPAuditEngine

        # 1. Test Metadata Detection on Synthetic Text
        coating_text = """
        Müşteri: BOTAŞ BORU HATLARI İLE PETROL TAŞIMA A.Ş
        Proje: Şarköy Doğalgaz Boru Hattı
        Standart: DIN 30670, 4-NGTL-0-GN-P-002-5410 Rev 1, 5120 Rev 7
        Kapsam: 1 914,4 14,30 X65M-PSL2 PE Kaplama
        Muayene ve Test Planı - 3LPE Dış Kaplama
        Holiday Testi 25 kV, Soyulma Mukavemeti, Darbe Testi, Katodik Soyulma
        """
        meta_coating = UnlimitedOCREngine.detect_itp_metadata(coating_text, [], "TOS-ITP-ŞRK-002.pdf")
        self.assertEqual(meta_coating["detected_standard"], "BOTAŞ")
        self.assertEqual(meta_coating["detected_scope_mode"], "COATING_ONLY")
        self.assertEqual(meta_coating["detected_diameter_mm"], 914.4)
        self.assertEqual(meta_coating["detected_diameter_inch"], '36"')
        self.assertEqual(meta_coating["detected_grade"], "X65")
        self.assertEqual(meta_coating["detected_psl"], "PSL2")

        erw_text = """
        Proje: BOTAŞ Manisa Doğalgaz Boru Hattı
        İmalatçı: Borusan Boru
        Standart: API Spec 5L 46th Edition, 4-NGTL-0-GN-P-002-5120 R7
        Sipariş: 1 219,1 6,40 PSL 2 X42M 3LPE
        ERW Yüksek Frekans Kaynaklı Borular, Normalizasyon Tavlaması, İç Çapak Alma
        Gövde Çekme, CVN -20C Darbe Testi, Ezme Testi, Kumlama Sa 2.5, 3LPE Kaplama
        """
        meta_erw = UnlimitedOCREngine.detect_itp_metadata(erw_text, [], "GBB-ITP-ERW-BOT-2620.pdf")
        self.assertEqual(meta_erw["detected_standard"], "BOTAŞ")
        self.assertEqual(meta_erw["detected_scope_mode"], "COMBINED")
        self.assertEqual(meta_erw["detected_process"], "ERW")
        self.assertEqual(meta_erw["detected_diameter_mm"], 219.1)
        self.assertEqual(meta_erw["detected_diameter_inch"], '8"')
        self.assertEqual(meta_erw["detected_wall_thickness_mm"], 6.40)
        self.assertEqual(meta_erw["detected_grade"], "X42")

        # 2. Test Scope Isolation in Master Plan
        base_cfg = {
            "diameter_mm": 914.4, "diameter_inch": '36"', "wall_thickness_mm": 14.30,
            "material_grade": "X65", "manufacturing_process": "LSAW", "standard_type": "BOTAŞ",
            "psl_level": "PSL2"
        }
        plan_all = get_comprehensive_itp_specification(dict(base_cfg, scope_mode="COMBINED"))
        plan_coating = get_comprehensive_itp_specification(dict(base_cfg, scope_mode="COATING_ONLY"))
        plan_bare = get_comprehensive_itp_specification(dict(base_cfg, scope_mode="BARE_PIPE_ONLY"))

        self.assertGreater(len(plan_all), len(plan_coating))
        self.assertGreater(len(plan_all), len(plan_bare))
        self.assertTrue(all("Kaplama" in it.get("category", "") or it["test_key"].startswith("coating_") for it in plan_coating))
        self.assertTrue(all("Kaplama" not in it.get("category", "") and not it["test_key"].startswith("coating_") for it in plan_bare))

        # 3. Test Pure Coating ITP Audit without Bare Pipe False Positives
        pure_coating_items = [
            {"test_name": "Kumlama ve Yüzey Temizliği", "test_frequency": "Her boru", "acceptance_criteria": "Sa 2.5, Rz 60-100 µm, Tuz ≤ 20 mg/m2"},
            {"test_name": "3LPE Kaplama Kalınlığı", "test_frequency": "Her boru", "acceptance_criteria": "Min. 3000 µm (3.0 mm), FBE ≥ 120 µm, Yapıştırıcı ≥ 120 µm"},
            {"test_name": "Elektrik Porozite (Holiday) Testi", "test_frequency": "100%", "acceptance_criteria": "25 kV kıvılcımsız hatasız"},
            {"test_name": "Soyulma Mukavemeti (Peel Adhesion)", "test_frequency": "Her vardiya", "acceptance_criteria": "23°C min 150 N/cm, 50°C min 15 N/cm"},
            {"test_name": "Kaplama Darbe Testi", "test_frequency": "1 / PE partisi", "acceptance_criteria": "≥ 5 J/mm, 25 kV holiday hatasız"},
            {"test_name": "Delici Uca Direnç (Indentation)", "test_frequency": "1 / PE partisi", "acceptance_criteria": "23°C max 0.20 mm, 50°C max 0.30 mm"},
            {"test_name": "Katodik Soyulma Testi (CD Test)", "test_frequency": "1 / sipariş", "acceptance_criteria": "20°C 28 gün max 7.0 mm, 65°C 24 saat max 7.0 mm"},
            {"test_name": "Kaplamasız Uç Bölgesi (Cutback)", "test_frequency": "Her boru", "acceptance_criteria": "80-100 mm mesafe, PE pah açısı 20°-30°"},
            {"test_name": "Kaplama Kusur Tamiri", "test_frequency": "Her tamir", "acceptance_criteria": "Max 3 tamir/boru, tekil ≤ 25 cm2, toplam ≤ 200 cm2"}
        ]
        res_coating = ITPAuditEngine.audit_itp(pure_coating_items, dict(base_cfg, scope_mode="COATING_ONLY"))
        self.assertIn(res_coating["kpi"]["overall_verdict"], ("APPROVED", "APPROVED_WITH_COMMENTS"))
        self.assertEqual(res_coating["kpi"]["non_compliant_count"], 0)
        self.assertEqual(res_coating["kpi"]["compliance_score_percent"], 100.0)

        response = self.client.post("/api/itp/audit-manual", json={
            "items": pure_coating_items,
            "pipe_config": dict(base_cfg, scope_mode="COATING_ONLY")
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["audit_result"]["kpi"]["overall_verdict"], "APPROVED")

    def test_44_itp_pdf_report_export_and_endpoint(self):
        """
        Validates publication-grade PDF ITP report generation with ReportLab,
        verifying layout, Turkish character support, findings, matrix table, and endpoint streaming.
        """
        import fitz
        from core.pdf_exporter import PDFExporter
        from core.itp_audit_engine import ITPAuditEngine

        cfg = {
            "diameter_mm": 914.4, "diameter_inch": '36"', "wall_thickness_mm": 14.30,
            "material_grade": "X65", "manufacturing_process": "LSAW", "standard_type": "BOTAŞ",
            "psl_level": "PSL2", "scope_mode": "COATING_ONLY"
        }
        items = [
            {"test_name": "Kumlama ve Yüzey Temizliği", "test_frequency": "Her boru", "acceptance_criteria": "Sa 2.5, Rz 60-100 µm, Tuz ≤ 20 mg/m2"},
            {"test_name": "3LPE Kaplama Kalınlığı", "test_frequency": "Her boru", "acceptance_criteria": "Min. 3000 µm (3.0 mm), FBE ≥ 120 µm, Yapıştırıcı ≥ 120 µm"},
            {"test_name": "Elektrik Porozite (Holiday) Testi", "test_frequency": "100%", "acceptance_criteria": "25 kV kıvılcımsız hatasız"},
            {"test_name": "Soyulma Mukavemeti (Peel Adhesion)", "test_frequency": "Her vardiya", "acceptance_criteria": "23°C min 150 N/cm, 50°C min 15 N/cm"},
        ]
        audit = ITPAuditEngine.audit_itp(items, cfg)
        audit["customer"] = "BOTAŞ"
        audit["project_name"] = "LV Yülüce-Pig Şarköy DGBH Projesi"
        audit["source_filename"] = "TOS-ITP-ŞRK-002.pdf"

        # 1. Direct PDFExporter Stream Test
        pdf_stream = PDFExporter.export_itp_audit_pdf(audit, lang="tr")
        pdf_bytes = pdf_stream.getvalue()
        self.assertGreater(len(pdf_bytes), 10000)

        # Inspect PDF with PyMuPDF
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        self.assertGreaterEqual(len(doc), 1)
        full_text = "".join([p.get_text() for p in doc])
        self.assertIn("ITP UYGUNLUK VE SAPMA DENETİM RAPORU", full_text)
        self.assertIn("BOTAŞ", full_text)
        self.assertIn("Şarköy", full_text)
        self.assertIn("914.4", full_text)
        self.assertIn("Holiday", full_text)

        # 2. Test FastAPI Streaming Endpoint
        resp = self.client.post("/api/itp/export-audit-pdf", json={
            "audit_result": audit,
            "lang": "tr"
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["content-type"], "application/pdf")
        self.assertIn("attachment; filename=", resp.headers["content-disposition"])
        self.assertGreater(len(resp.content), 10000)

    def test_45_comprehensive_pdf_export_matrix_and_findings_edge_cases(self):
        """
        Validates PDF generation with critical and warning findings, multi-page matrices,
        bare-pipe-only and combined scopes, ensuring correct layout, styling and page counts.
        """
        import fitz
        from core.pdf_exporter import PDFExporter
        from core.itp_audit_engine import ITPAuditEngine

        cfg = {
            "diameter_mm": 1219.0, "diameter_inch": '48"', "wall_thickness_mm": 18.40,
            "material_grade": "X70", "manufacturing_process": "SAWH", "standard_type": "BOTAŞ",
            "psl_level": "PSL2", "scope_mode": "COMBINED"
        }
        # Intentionally non-compliant items to produce findings
        bad_items = [
            {"test_name": "Gövde Çekme Testi", "test_frequency": "1 / 500 boru", "acceptance_criteria": "Rt0.5 ≥ 400 MPa, Rm ≥ 500 MPa"},
            {"test_name": "Charpy V-Çentik Darbe Testi", "test_frequency": "1 / 1000 boru", "acceptance_criteria": "0°C'de min 27 J"},
            {"test_name": "Hidrostatik Basınç Testi", "test_frequency": "Örnekleme (%10)", "acceptance_criteria": "5 saniye süreyle %80 SMYS"},
            {"test_name": "Dikişsiz ve Kaynaklı Tahribatsız Muayene (UT/RT)", "test_frequency": "%10 boru", "acceptance_criteria": "Görsel kontrol"},
            {"test_name": "3LPE Kaplama Kalınlığı", "test_frequency": "1 / vardiya", "acceptance_criteria": "Min 1.8 mm"},
            {"test_name": "Elektrik Porozite (Holiday) Testi", "test_frequency": "%50 boru", "acceptance_criteria": "10 kV test gerilimi"}
        ]
        audit = ITPAuditEngine.audit_itp(bad_items, cfg)
        audit["customer"] = "BOTAŞ & TANAP Consortium"
        audit["project_name"] = "Trans-Anatolian Natural Gas Pipeline Project - Section 4"
        audit["source_filename"] = "TANAP-ITP-SAWH-48IN.pdf"

        self.assertEqual(audit["kpi"]["overall_verdict"], "REJECTED")
        self.assertGreaterEqual(len(audit["findings"]), 4)

        pdf_stream = PDFExporter.export_itp_audit_pdf(audit, lang="tr")
        pdf_bytes = pdf_stream.getvalue()
        self.assertGreater(len(pdf_bytes), 15000)

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        self.assertGreaterEqual(len(doc), 1)
        full_text = "".join([p.get_text() for p in doc])
        self.assertIn("RED / REVİZYON GEREKLİ", full_text)
        self.assertIn("REJECTED", full_text)
        self.assertIn("TANAP", full_text)
        self.assertIn("48\"", full_text)
        self.assertIn("X70", full_text)
        self.assertIn("Kritik Uygunsuzluklar", full_text)

    def test_46_multi_standard_metadata_detection_resilience(self):
        """
        Validates metadata detection across various industrial formats, casing, customer names,
        diameter representations (DN, inch, mm) and manufacturing processes.
        """
        from core.unlimited_ocr_engine import UnlimitedOCREngine

        # 1. TANAP SAWH 48" X70 PSL2
        text_tanap = """
        CLIENT: TANAP NATURAL GAS TRANSMISSION COMPANY
        SPECIFICATION: API Spec 5L 47th Edition PSL 2 / ISO 3183
        ITEM DESCRIPTION: 48 INCH (1219.0 MM) WT 18.40 MM GRADE L485M (X70M)
        MANUFACTURING METHOD: SUBMERGED ARC HELICAL WELDED (SAWH) PIPES
        TEST PLAN: FULL COMBINED INSPECTION AND 3LPE COATING
        """
        m1 = UnlimitedOCREngine.detect_itp_metadata(text_tanap, [], "TANAP_SAWH_ITP.pdf")
        self.assertEqual(m1["detected_diameter_mm"], 1219.0)
        self.assertEqual(m1["detected_diameter_inch"], '48"')
        self.assertEqual(m1["detected_grade"], "X70")
        self.assertEqual(m1["detected_process"], "SAWH")
        self.assertEqual(m1["detected_psl"], "PSL2")
        self.assertEqual(m1["detected_scope_mode"], "COMBINED")

        # 2. SOCAR SMLS 6" X52 PSL1
        text_socar = """
        MÜŞTERİ: SOCAR TÜRKİYE ENERJİ A.Ş.
        STANDART: API 5L 46TH ED.
        ÜRÜN: DİKİŞSİZ ÇELİK BORU (SEAMLESS - SMLS)
        EBAT: 6" (168,3 MM) X 7,11 MM - GRADE B / X52 PSL 1
        SADECE ÇIPLAK BORU İMALAT DENETİM PLANI
        """
        m2 = UnlimitedOCREngine.detect_itp_metadata(text_socar, [], "SOCAR_SMLS_ITP.pdf")
        self.assertEqual(m2["detected_standard"], "API")
        self.assertEqual(m2["detected_diameter_mm"], 168.3)
        self.assertEqual(m2["detected_diameter_inch"], '6"')
        self.assertEqual(m2["detected_grade"], "X52")
        self.assertEqual(m2["detected_process"], "SMLS")
        self.assertEqual(m2["detected_psl"], "PSL1")
        self.assertEqual(m2["detected_scope_mode"], "BARE_PIPE_ONLY")

    def test_47_itp_audit_engine_dynamic_tolerance_and_dimension_verification(self):
        """
        Verifies that all 12 dimensional and geometric tolerance checks from PipeQAQCEngine
        correctly populate calculated target strings and pass compliance audit when valid.
        """
        from core.itp_audit_engine import ITPAuditEngine

        pipe_cfg = {
            "diameter_mm": 508.0, "diameter_inch": '20"', "wall_thickness_mm": 9.53,
            "material_grade": "X52", "manufacturing_process": "ERW", "standard_type": "BOTAŞ",
            "psl_level": "PSL2", "scope_mode": "BARE_PIPE_ONLY"
        }
        perfect_items = [
            {"test_name": "Dış Çap - Boru Ucu (Diameter Pipe End)", "test_frequency": "Her borunun her iki ucu (%100)", "acceptance_criteria": "±1.6 mm (506.4 - 509.6 mm)"},
            {"test_name": "Dış Çap - Boru Gövdesi (Diameter Pipe Body)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "±3.8 mm (504.2 - 511.8 mm)"},
            {"test_name": "Et Kalınlığı Toleransı (Wall Thickness Tolerance)", "test_frequency": "Her boru (%100) ultrasonik/kumpas", "acceptance_criteria": "-%0 / +%10 (9.53 - 10.48 mm)"},
            {"test_name": "Ovalite / Yuvarlaklıktan Sapma - Boru Ucu (Ovality End)", "test_frequency": "Her borunun her iki ucu (%100)", "acceptance_criteria": "Max 3.05 mm (%0.6 D)"},
            {"test_name": "Ovalite / Yuvarlaklıktan Sapma - Boru Gövdesi (Ovality Body)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Max 6.10 mm (%1.2 D)"},
            {"test_name": "Boru Çevre Toleransı - Boru Ucu (Circumference End)", "test_frequency": "Her borunun her iki ucu (%100)", "acceptance_criteria": "±5.0 mm"},
            {"test_name": "Boru Çevre Toleransı - Boru Gövdesi (Circumference Body)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "±10.0 mm"},
            {"test_name": "Boru Doğrusallığı / Düzlemsellik (Straightness)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "Max %0.15 L veya 3.0 mm/m, uç 1.5m'de max 2.5 mm"},
            {"test_name": "Kaynak Yüksekliği (Weld Reinforcement)", "test_frequency": "Her boru (%100)", "acceptance_criteria": "İç çapak max 0.38 mm / 0 mm"},
            {"test_name": "Boru Ucu Kaynak Ağzı Pah Açısı (Bevel Angle)", "test_frequency": "Her borunun her iki ucu (%100)", "acceptance_criteria": "30° (-0° / +5°), Kök yüzü (Root face): 1.6 ± 0.8 mm"},
            {"test_name": "Boru Ucu Dikliği (Out of Squareness)", "test_frequency": "Her borunun her iki ucu (%100)", "acceptance_criteria": "Max 1.6 mm"},
            {"test_name": "Kalıntı Manyetizma (Residual Magnetism)", "test_frequency": "Her borunun her iki ucu (%100)", "acceptance_criteria": "Ortalama ≤ 3.0 mT (30 Gauss), max tekil ≤ 3.5 mT (35 Gauss)"}
        ]
        res = ITPAuditEngine.audit_itp(perfect_items, pipe_cfg)
        matched_uploaded = [r for r in res["audit_rows"] if r.get("uploaded_criteria") != "—"]
        self.assertEqual(len(matched_uploaded), 12)
        self.assertTrue(all(r["status"] == "COMPLIANT" for r in matched_uploaded))

    def test_48_itp_fastapi_endpoints_stress_and_negative_handling(self):
        """
        Validates edge cases and negative inputs for all ITP FastAPI endpoints:
        corrupted uploads, invalid file extensions, empty payloads, and missing configuration fields.
        """
        # 1. Invalid file extension upload
        resp_invalid_ext = self.client.post(
            "/api/itp/upload-and-audit",
            files={"file": ("invalid_script.exe", b"binary content", "application/octet-stream")},
            data={"pipe_config_json": "{}"},
            headers={"X-CSRF-Token": _APP_CSRF_TOKEN},
        )
        self.assertEqual(resp_invalid_ext.status_code, 400)
        self.assertIn("Geçersiz dosya formatı", resp_invalid_ext.json().get("message", ""))

        # 2. Demo upload fallback
        resp_demo = self.client.post(
            "/api/itp/upload-and-audit",
            data={"use_demo": "true", "pipe_config_json": "{}"},
            headers={"X-CSRF-Token": _APP_CSRF_TOKEN},
        )
        self.assertEqual(resp_demo.status_code, 200)
        self.assertEqual(resp_demo.json()["status"], "success")

        # 3. PDF Export with empty/minimal audit data
        minimal_audit = {
            "pipe_summary": {"diameter_mm": 219.1, "diameter_inch": '8"', "material_grade": "X42"},
            "kpi": {"compliance_score_percent": 100.0, "overall_verdict": "APPROVED"},
            "audit_rows": [],
            "findings": []
        }
        resp_pdf = self.client.post("/api/itp/export-audit-pdf", json={"audit_result": minimal_audit, "lang": "en"})
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertEqual(resp_pdf.headers["content-type"], "application/pdf")
        self.assertGreater(len(resp_pdf.content), 5000)

    def test_49_itp_bipartite_matching_synonyms_and_turkish_diacritics(self):
        """
        Validates the bipartite matcher across all 42 master tests against various Turkish synonyms,
        casing, and typical mill spelling variations.
        """
        from core.itp_audit_engine import ITPAuditEngine

        pipe_cfg = {
            "diameter_mm": 1016.0, "diameter_inch": '40"', "wall_thickness_mm": 16.0,
            "material_grade": "X65", "manufacturing_process": "SAWL", "standard_type": "BOTAŞ",
            "psl_level": "PSL2", "scope_mode": "COMBINED"
        }
        varied_items = [
            {"test_name": "Ladle Analizi ve Ürün Kimyasal Bileşimi (CE Vakkum Spektrometre)", "test_frequency": "Her döküm partisi", "acceptance_criteria": "C max 0.12, CEpcm max 0.20"},
            {"test_name": "Tavlama ve Normalizasyon Sıcaklığı Kontrolü (Gözlem / Kayıt)", "test_frequency": "Sürekli pirometre", "acceptance_criteria": "Ac3 + 50°C tam ostenitizasyon"},
            {"test_name": "Eddy Current & Kaçak Akı Girdap Muayenesi", "test_frequency": "%100 boru gövdesi", "acceptance_criteria": "EN ISO 10893-1 / 2 uyarınca kusursuz"},
            {"test_name": "Radyografi (X-Ray / Dijital RT) Muayenesi", "test_frequency": "Boru uçları ve tamir bölgeleri", "acceptance_criteria": "EN ISO 10893-6 Class B"},
            {"test_name": "Ultrasonik (Phased Array / UT) Muayene", "test_frequency": "%100 kaynak dikişi ve saç kenarları", "acceptance_criteria": "EN ISO 10893-11 U2 kabul seviyesi"}
        ]
        res = ITPAuditEngine.audit_itp(varied_items, pipe_cfg)
        self.assertGreaterEqual(res["kpi"]["total_tests_audited"], 5)
        # Check that test keys were matched properly
        matched_keys = [r["test_key"] for r in res["audit_rows"] if r.get("uploaded_frequency") != "—"]
        self.assertTrue(any("chemistry" in k or "chemical" in k for k in matched_keys))
        self.assertTrue(any("ndt" in k for k in matched_keys))

    def test_50_full_end_to_end_project_persistence_and_itp_state_lifecycle(self):
        """
        Validates complete multi-pipe project persistence, performing an ITP audit on Pipe #1,
        verifying project state persistence in ProjectManager presets, and exporting dual reports (Excel + PDF).
        """
        from core.project_manager import ProjectManager
        from core.itp_audit_engine import ITPAuditEngine
        from core.pdf_exporter import PDFExporter
        from core.excel_exporter import ExcelExporter

        proj_data = ProjectManager.get_reference_preset_48_18()
        self.assertIsNotNone(proj_data)
        self.assertGreaterEqual(len(proj_data["pipes"]), 2)

        # Audit Pipe #1
        pipe1_cfg = proj_data["pipes"][0]
        items_pipe1 = [
            {"test_name": "Kumlama Sa 2.5", "test_frequency": "100%", "acceptance_criteria": "Sa 2.5, Rz 60-100 µm"},
            {"test_name": "3LPE Kaplama Kalınlığı", "test_frequency": "100%", "acceptance_criteria": "Min 2.7 mm"},
            {"test_name": "Holiday Testi", "test_frequency": "100%", "acceptance_criteria": "25 kV hatasız"},
        ]
        audit1 = ITPAuditEngine.audit_itp(items_pipe1, dict(pipe1_cfg, scope_mode="COATING_ONLY"))

        # Export both PDF and Excel for Pipe #1
        pdf_buf = PDFExporter.export_itp_audit_pdf(audit1)
        self.assertGreater(len(pdf_buf.getvalue()), 10000)

        excel_buf = ExcelExporter.export_itp_audit_report(audit1, lang="tr")
        self.assertGreater(len(excel_buf.getvalue()), 5000)

    def test_51_english_and_expanded_bilingual_itp_matching(self):
        """
        Validates that international English-only ITP test names, abbreviations, and mixed
        Turkish/English mill nomenclature are correctly mapped to standard test keys.
        """
        from core.itp_audit_engine import ITPAuditEngine

        pipe_cfg = {
            "diameter_mm": 1219.0, "diameter_inch": '48"', "wall_thickness_mm": 18.0,
            "material_grade": "X65", "manufacturing_process": "SAWH", "standard_type": "BOTAŞ",
            "psl_level": "PSL2", "scope_mode": "COMBINED"
        }

        english_itp_items = [
            {"test_name": "Ladle Heat Chemical Analysis", "test_frequency": "Per Heat", "acceptance_criteria": "C max 0.12, CEpcm max 0.20", "test_standard": "API Spec 5L / ASTM A751"},
            {"test_name": "Transverse Tensile Test on Pipe Body", "test_frequency": "1 per test unit (max 50 pipes)", "acceptance_criteria": "Rt0.5: 450-570 MPa, Rm: 535-760 MPa", "test_standard": "ISO 6892-1"},
            {"test_name": "Charpy V-Notch Impact Test on Pipe Body @ -20°C", "test_frequency": "1 per test unit (max 50 pipes)", "acceptance_criteria": "Min 60 J avg / 45 J ind @ -20°C", "test_standard": "ISO 148-1"},
            {"test_name": "Charpy V-Notch on Weld Seam & HAZ", "test_frequency": "1 per test unit (max 50 pipes)", "acceptance_criteria": "Min 50 J avg / 38 J ind @ -20°C", "test_standard": "ISO 148-1"},
            {"test_name": "Drop-Weight Tear Testing (DWTT)", "test_frequency": "1 per heat", "acceptance_criteria": "Min 85% avg shear area @ 0°C", "test_standard": "API 5L / ASTM E436"},
            {"test_name": "Mill Hydrostatic Pressure Test", "test_frequency": "100% of all pipes", "acceptance_criteria": "155 bar, min 10 seconds duration", "test_standard": "API 5L Section 10.2.6"},
            {"test_name": "Full Length Automated Ultrasonic Testing (AUT) of Weld Seam", "test_frequency": "100% of weld seams", "acceptance_criteria": "EN ISO 10893-11 U2 acceptance level", "test_standard": "EN ISO 10893-11"},
            {"test_name": "Ultrasonic Testing of Pipe Ends for Lamination", "test_frequency": "100% of pipe ends (50 mm band)", "acceptance_criteria": "EN ISO 10893-8 Table 2", "test_standard": "EN ISO 10893-8"},
            {"test_name": "Outside Diameter at Pipe Ends", "test_frequency": "100% of pipes (both ends)", "acceptance_criteria": "±1.6 mm or -0.5 / +2.0 mm", "test_standard": "API 5L Table 10"},
            {"test_name": "Out of Roundness (Ovality) at Pipe Ends", "test_frequency": "100% of pipes", "acceptance_criteria": "Max 3.05 mm (BOTAŞ 5120)", "test_standard": "API 5L / BOTAŞ"},
            {"test_name": "Ultrasonic Wall Thickness Verification", "test_frequency": "100% of pipes", "acceptance_criteria": "-0% / +10.0% (BOTAŞ 5120 Clause 5.1)", "test_standard": "EN ISO 10893-12"},
            {"test_name": "High Voltage Spark Testing (Holiday Detection)", "test_frequency": "100% of coated surface", "acceptance_criteria": "25 kV, defect-free continuous spark test", "test_standard": "DIN 30670 / NACE RP0274"},
            {"test_name": "3-Layer Polyethylene Coating Thickness", "test_frequency": "100% of coated pipes", "acceptance_criteria": "Min 3.0 mm (Reinforced Class v)", "test_standard": "DIN 30670 / BOTAŞ 5410"},
            {"test_name": "Peel Strength Test (Adhesion at 23°C)", "test_frequency": "1 pipe per shift / lot", "acceptance_criteria": "Min 150 N/cm (15 N/mm)", "test_standard": "DIN 30670 Clause 5.2.3"}
        ]

        res = ITPAuditEngine.audit_itp(english_itp_items, pipe_cfg)
        self.assertIsNotNone(res)
        self.assertGreaterEqual(res["kpi"]["total_tests_audited"], 14)

        # Confirm all 14 English items were matched to correct standard test keys
        matched_keys = [r["test_key"] for r in res["audit_rows"] if not r.get("uploaded_frequency", "").startswith("—")]
        self.assertIn("chemical_heat", matched_keys)
        self.assertIn("tensile_body", matched_keys)
        self.assertIn("cvn_body", matched_keys)
        self.assertIn("cvn_weld_haz", matched_keys)
        self.assertIn("dwtt", matched_keys)
        self.assertIn("hydrostatic", matched_keys)
        self.assertIn("ndt_weld_seam", matched_keys)
        self.assertIn("ndt_pipe_ends", matched_keys)
        self.assertIn("dimensional_diameter_ends", matched_keys)
        self.assertIn("dimensional_ovality_ends", matched_keys)
        self.assertIn("dimensional_wall_thickness", matched_keys)
        self.assertIn("coating_holiday_test", matched_keys)
        self.assertIn("coating_thickness_3lpe", matched_keys)
        self.assertIn("coating_peel_adhesion", matched_keys)

    def test_52_numerical_criteria_entity_parser(self):
        """
        Validates the ITPCriteriaParser numerical extraction across tensile, CVN,
        hydrostatic, coating, and dimensional criteria in multiple notation formats.
        """
        from core.itp_criteria_parser import ITPCriteriaParser

        # 1. Tensile
        t1 = ITPCriteriaParser.parse_tensile_criteria("Rt0.5: 450 - 570 MPa, Rm: 535-760 MPa, Rt/Rm <= 0.93, Uzama: >= %23")
        self.assertEqual(t1["yield_min"], 450.0)
        self.assertEqual(t1["yield_max"], 570.0)
        self.assertEqual(t1["tensile_min"], 535.0)
        self.assertEqual(t1["tensile_max"], 760.0)
        self.assertEqual(t1["ratio_max"], 0.93)
        self.assertEqual(t1["elongation_min"], 23.0)

        # 2. CVN
        cvn1 = ITPCriteriaParser.parse_cvn_criteria("-20°C'de ortalama min 60 J, tekil min 45 J, %85 shear")
        self.assertEqual(cvn1["temp_c"], -20.0)
        self.assertEqual(cvn1["energy_avg_j"], 60.0)
        self.assertEqual(cvn1["energy_min_j"], 45.0)
        self.assertEqual(cvn1["shear_area_percent"], 85.0)

        # 3. Hydrostatic
        h1 = ITPCriteriaParser.parse_hydrostatic_criteria("155.4 bar, %95 SMYS, 10 saniye süreyle")
        self.assertAlmostEqual(h1["pressure_bar"], 155.4, places=1)
        self.assertEqual(h1["holding_time_sec"], 10.0)
        self.assertEqual(h1["smys_percent"], 95.0)

        # 4. Coating
        c1 = ITPCriteriaParser.parse_coating_criteria("Min 3.0 mm toplam kalınlık, 25 kV holiday, 150 N/cm soyulma, Rz 60-100 µm")
        self.assertEqual(c1["thickness_mm"], 3.0)
        self.assertEqual(c1["holiday_kv"], 25.0)
        self.assertEqual(c1["peel_n_mm"], 15.0)
        self.assertEqual(c1["roughness_rz_min_um"], 60.0)
        self.assertEqual(c1["roughness_rz_max_um"], 100.0)

    def test_53_borusan_18_page_itp_table_parsing_and_witness_extraction(self):
        """
        Verifies that UnlimitedOCREngine._parse_table_matrix_into_itp correctly extracts
        Borusan / BOTAŞ style multi-column table matrices with witness/hold columns (C/W/H)
        and preserves HIGH reading confidence without mixing criteria with witness markers.
        """
        from core.unlimited_ocr_engine import UnlimitedOCREngine

        # Simulated Borusan GBB 18-page style multi-column table matrix
        table_matrix = [
            ["No", "Proses / Faaliyet", "Kontrol Maddesi / Test Parametresi", "Numune Sıklığı", "Numune Yeri", "Kontrol Eden Şartname", "Kabul Kriteri / Tolerans", "İmalatçı", "TPI", "BOTAŞ"],
            ["1.0", "Hammadde Giriş", "Rulo Sac Kimyasal Analizi (Ladle/Product)", "Her dökümde 1 analiz", "Pota / Sac Başı", "API 5L / BOTAŞ 5120 R7", "C ≤ 0.12%, P ≤ 0.020%, S ≤ 0.010%, CE_IIW ≤ 0.40", "C", "W", "H"],
            ["1.1", "Hammadde Giriş", "Rulo Sac Mekanik Çekme Testi", "Her test ünitesinde 1 set", "Rulo ucu", "ISO 6892-1 / BOTAŞ", "Rt0.5: 450 - 570 MPa, Rm: 535 - 760 MPa, Af ≥ %19.5", "C", "W", "H"],
            ["2.0", "Boru Şekillendirme & Kaynak", "ERW Yüksek Frekans Kaynak Dikişi", "%100 boru boyu", "Kaynak dikişi", "API 5L Madde 10.2.5.3", "Tam normalizasyon tavlaması, sıfır martenzit", "C", "W", "W"],
            ["3.0", "Tahribatsız Muayene", "Kaynak Dikişi Otomatik Ultrasonik (AUT)", "%100 tam boy", "Kaynak dikişi", "ISO 10893-11", "Kabul Seviyesi ISO 10893-11 Seviye U2", "C", "W", "H"],
            ["4.0", "Fabrika Testi", "Fabrika Hidrostatik Basınç Testi", "Her boruda %100", "Tüm boru", "API 5L / BOTAŞ Madde 8.4", "Min 168.0 bar, 20 saniye tutma süresi, sızıntısız", "C", "W", "H"],
            ["5.0", "Dış Kaplama", "3LPE Kaplama Kalınlığı ve 25 kV Holiday", "Her boru (%100)", "Gövde ve kaynak kepi", "DIN 30670 / BOTAŞ 5410 R1", "Toplam 3LPE ≥ 3.0 mm, FBE ≥ 120 µm, 25 kV sıfır kıvılcım", "C", "W", "H"]
        ]

        items, state = UnlimitedOCREngine._parse_table_matrix_into_itp(table_matrix)
        self.assertEqual(len(items), 6)
        self.assertEqual(items[0]["reading_confidence"], "HIGH")
        self.assertEqual(items[0]["inspection_points"]["mfg"], "C")
        self.assertEqual(items[0]["inspection_points"]["tpi"], "W")
        self.assertEqual(items[0]["inspection_points"]["client"], "H")
        self.assertIn("0.12%", items[0]["acceptance_criteria"])

        # Continuation table without header on next page
        cont_table = [
            ["6.0", "Son Kontrol", "Görsel ve Boyutsal Son Muayene", "Her boru (%100)", "Boru uçları ve gövde", "API 5L 46th/47th / BOTAŞ", "Çap, et kalınlığı, ovallik, diklik ve kaynak ağzı şartnameye uygun", "C", "W", "H"]
        ]
        cont_items, _ = UnlimitedOCREngine._parse_table_matrix_into_itp(cont_table, last_state=state)
        self.assertEqual(len(cont_items), 1)
        self.assertEqual(cont_items[0]["reading_confidence"], "MEDIUM")
        self.assertEqual(cont_items[0]["inspection_points"]["client"], "H")

    def test_54_inadequate_sampling_sparse_frequency_1_per_200(self):
        """
        Verifies that sparse sampling expressions (e.g. '1/200 boru', '1 per 100 pipes', '50 boruda 1')
        are normalized to INADEQUATE_SAMPLING and flagged as NON_COMPLIANT in audit.
        """
        from core.itp_audit_engine import FrequencyNormalizer, FrequencyCanonical, ITPAuditEngine

        self.assertEqual(FrequencyNormalizer.normalize("1/200 boru"), FrequencyCanonical.INADEQUATE_SAMPLING)
        self.assertEqual(FrequencyNormalizer.normalize("1 / 200"), FrequencyCanonical.INADEQUATE_SAMPLING)
        self.assertEqual(FrequencyNormalizer.normalize("1 per 100 pipes"), FrequencyCanonical.INADEQUATE_SAMPLING)
        self.assertEqual(FrequencyNormalizer.normalize("50 boruda 1"), FrequencyCanonical.INADEQUATE_SAMPLING)
        self.assertEqual(FrequencyNormalizer.normalize("1/10"), FrequencyCanonical.INADEQUATE_SAMPLING)

        # Audit with 1/200 frequency
        pipe_cfg = {
            "diameter_mm": 219.1, "diameter_inch": '8"', "wall_thickness_mm": 6.40,
            "material_grade": "X42", "manufacturing_process": "ERW", "standard_type": "BOTAŞ",
            "psl_level": "PSL2"
        }
        sparse_items = [
            {
                "test_name": "Gövde Çekme Testi (Body Tensile)",
                "test_frequency": "1/200 boru (seyrek frekans)",
                "acceptance_criteria": "Rt0.5 ≥ 290 MPa, Rm ≥ 415 MPa, Af ≥ %23.0"
            }
        ]
        res = ITPAuditEngine.audit_itp(sparse_items, pipe_cfg)
        tensile_row = next(r for r in res["audit_rows"] if r["test_key"] == "tensile_body")
        self.assertEqual(tensile_row["status"], "NON_COMPLIANT")
        self.assertEqual(tensile_row["issue_type"], "INADEQUATE_SAMPLING_FREQUENCY")

    def test_55_ndt_acceptance_level_u1_vs_u2_compliance(self):
        """
        Verifies that NDT weld seam acceptance level U1 / U1H produces NON_COMPLIANT rejection
        while ISO 10893-11 Level U2 passes as COMPLIANT.
        """
        from core.itp_audit_engine import ITPAuditEngine

        pipe_cfg = {
            "diameter_mm": 1219.0, "diameter_inch": '48"', "wall_thickness_mm": 14.30,
            "material_grade": "X65", "manufacturing_process": "SAWH", "standard_type": "BOTAŞ",
            "psl_level": "PSL2"
        }

        # Substandard U1 level
        u1_items = [
            {
                "test_name": "Kaynak Dikişi NDT Ultrasonik Muayene",
                "test_frequency": "%100 tam boy",
                "test_standard": "ISO 10893-11",
                "acceptance_criteria": "Kabul Seviyesi ISO 10893-11 Seviye U1 (Substandard)"
            }
        ]
        res_u1 = ITPAuditEngine.audit_itp(u1_items, pipe_cfg)
        ndt_row = next(r for r in res_u1["audit_rows"] if r["test_key"] == "ndt_weld_seam")
        self.assertEqual(ndt_row["status"], "NON_COMPLIANT")
        self.assertIn("U2", ndt_row["audit_remarks"])

        # Compliant U2 level
        u2_items = [
            {
                "test_name": "Kaynak Dikişi NDT Ultrasonik Muayene",
                "test_frequency": "%100 tam boy",
                "test_standard": "ISO 10893-11",
                "acceptance_criteria": "Kabul Seviyesi ISO 10893-11 Seviye U2 ve RT ISO 10893-6 Sınıf B"
            }
        ]
        res_u2 = ITPAuditEngine.audit_itp(u2_items, pipe_cfg)
        ndt_row_u2 = next(r for r in res_u2["audit_rows"] if r["test_key"] == "ndt_weld_seam")
        self.assertEqual(ndt_row_u2["status"], "COMPLIANT")

    def test_56_api5l_46th_vs_47th_edition_clause_and_table_mapping(self):
        """
        Verifies dynamic mapping of API 5L 46th vs 47th Edition clauses and Excel export headers.
        """
        from core.test_plan import get_comprehensive_itp_specification
        from core.excel_exporter import ExcelExporter
        from core.itp_audit_engine import ITPAuditEngine

        cfg_46 = {
            "diameter_mm": 219.1, "diameter_inch": '8"', "wall_thickness_mm": 6.40,
            "material_grade": "X42", "manufacturing_process": "ERW", "standard_type": "API 5L",
            "psl_level": "PSL2", "standard_edition": "46th"
        }
        spec_46 = get_comprehensive_itp_specification(cfg_46)
        hydro_item = next(it for it in spec_46 if it["test_key"] == "hydrostatic")
        norm_item = next(it for it in spec_46 if it["test_key"] == "erw_metallographic_seam")

        self.assertIn("46. Baskı", hydro_item["clause_ref"])
        self.assertIn("Tablo 26", hydro_item["table_ref"])
        self.assertIn("46. Baskı", norm_item["clause_ref"])

        # Test Excel Exporter with 46th edition header and findings sheet
        audit_res = ITPAuditEngine.audit_itp([], cfg_46)
        excel_buf = ExcelExporter.export_itp_audit_report(audit_res)
        self.assertGreater(len(excel_buf.getvalue()), 5000)

    def test_57_hybrid_dual_scoring_bare_pipe_vs_coating_isolation(self):
        """
        Verifies hybrid dual scoring (bare_pipe_score_percent, coating_score_percent, overall_score).
        """
        from core.itp_audit_engine import ITPAuditEngine

        pipe_cfg = {
            "diameter_mm": 1219.0, "diameter_inch": '48"', "wall_thickness_mm": 14.30,
            "material_grade": "X65", "manufacturing_process": "SAWH", "standard_type": "BOTAŞ",
            "psl_level": "PSL2"
        }

        # Perfect bare pipe items + substandard coating items
        mixed_items = [
            {"test_name": "Isı Analizi (Ladle Heat)", "test_frequency": "Her dökümde 1", "acceptance_criteria": "C ≤ 0.12%, P ≤ 0.020%, S ≤ 0.010%, CE_IIW ≤ 0.40"},
            {"test_name": "Gövde Çekme Testi", "test_frequency": "Test ünitesi başına 2 set", "acceptance_criteria": "Rt0.5: 450 - 570 MPa, Rm: 535 - 760 MPa, Af ≥ %19.5, Y/T ≤ 0.90"},
            {"test_name": "Gövde Çentik Darbe (-20°C)", "test_frequency": "Test ünitesi başına 1 set", "acceptance_criteria": "Min. Ortalama 60 J, Min. Tekil 45 J"},
            {"test_name": "Fabrika Hidrostatik Testi", "test_frequency": "%100 her boru", "acceptance_criteria": "Min. 168.0 bar, 20 sn süreyle"},
            {"test_name": "3LPE Kaplama Kalınlığı", "test_frequency": "Her boru", "acceptance_criteria": "Toplam 3LPE < 2.0 mm (Yetersiz)"}
        ]

        res = ITPAuditEngine.audit_itp(mixed_items, pipe_cfg)
        kpi = res["kpi"]
        self.assertIsNotNone(kpi["bare_pipe_score_percent"])
        self.assertIsNotNone(kpi["coating_score_percent"])
        # Coating score is penalized by substandard thickness, but bare pipe score remains unaffected by coating rules
        self.assertGreater(kpi["bare_pipe_score_percent"], kpi["coating_score_percent"])

    def test_58_standard_conditional_explanations(self):
        """Explanations must follow the selected evaluation standard (BOTAŞ vs API 5L PSL1/PSL2)."""
        from core.pipe_qaqc_engine import PipeQAQCEngine

        botas = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"', diameter_mm=1219.0, wall_thickness_mm=14.30,
            material_grade='X65', manufacturing_process='SAWH', standard_type='BOTAŞ', psl_level='PSL2')
        api2 = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"', diameter_mm=1219.0, wall_thickness_mm=14.30,
            material_grade='X65', manufacturing_process='SAWH', standard_type='API 5L', psl_level='PSL2')
        api1 = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"', diameter_mm=1219.0, wall_thickness_mm=14.30,
            material_grade='X65', manufacturing_process='SAWH', standard_type='API 5L', psl_level='PSL1')

        # Each pipe carries its own independent explanations object
        self.assertIsNot(botas['explanations'], api2['explanations'])
        self.assertIsNot(api2['explanations'], api1['explanations'])

        # CVN: BOTAŞ -> -20°C + Tablo 3 ; API PSL2 -> 0°C + Çizelge 8 ; PSL1 -> not mandatory
        self.assertIn('CVN -20°C', botas['explanations']['cvn']['tr'])
        self.assertIn('Tablo 3', botas['explanations']['cvn']['tr'])
        self.assertNotIn('CVN 0°C', botas['explanations']['cvn']['tr'])
        self.assertIn('CVN 0°C', api2['explanations']['cvn']['tr'])
        self.assertIn('Çizelge 8', api2['explanations']['cvn']['tr'])
        self.assertIn('zorunlu değil', api1['explanations']['cvn']['tr'].lower())

        # Chemical table: PSL1 -> Çizelge 4, PSL2 -> Çizelge 5
        self.assertIn('Çizelge 4', api1['explanations']['chemical']['tr'])
        self.assertIn('Çizelge 5', api2['explanations']['chemical']['tr'])

        # Hardness / DWTT reflect PSL1 rules
        self.assertIn('9.10.6', api1['explanations']['hardness']['tr'])
        self.assertIn('zorunlu değil', api1['explanations']['dwtt']['tr'].lower())

        # Residual stress uses mean-diameter formula and BOTAŞ clause
        self.assertIn('Dₘ', botas['explanations']['residual_stress']['tr'])
        self.assertIn('3.3.9', botas['explanations']['residual_stress']['tr'])

        # Dimensional / weld tolerance explanations must differ between standards
        for key in ('diameter_tol', 'circumference_tol', 'ovality', 'radial_offset',
                    'weld_height', 'misalignment', 'peaking', 'hydro_test',
                    'api_std_test', 'smys', 'yield_tensile', 'weld_repair',
                    'mandrel_jaw', 'squareness', 'design_factor', 'wall_thickness'):
            self.assertNotEqual(botas['explanations'][key]['tr'], api2['explanations'][key]['tr'],
                                f"explanation '{key}' should differ between BOTAŞ and API 5L")

        # Explanation text must match the computed value rule (weld_k = 0.75 for BOTAŞ)
        self.assertIn('1.125', botas['explanations']['radial_offset']['tr'])
        self.assertIn('2.625', botas['explanations']['weld_height']['tr'])
        self.assertEqual(botas['weld_and_geometry']['radial_offset_max_mm'], 1.12)
        self.assertAlmostEqual(botas['weld_and_geometry']['weld_height_inside_mm'], 2.62, delta=0.01)
        self.assertAlmostEqual(api2['weld_and_geometry']['radial_offset_max_mm'], 1.5, delta=0.01)

        # BOTAŞ min hydro test pressure = P_max - 2.0 bar ; API = standard test pressure
        self.assertAlmostEqual(
            botas['hydrostatic_test']['hydro_test_min_bar'],
            botas['hydrostatic_test']['hydro_test_max_bar'] - 2.0, delta=0.01)
        self.assertAlmostEqual(
            api2['hydrostatic_test']['hydro_test_min_bar'],
            api2['hydrostatic_test']['api_5l_std_test_bar'], delta=0.01)

    def test_59_process_availability_and_residual_stress_scope(self):
        """API 5L Table 2/3 process availability and BOTAŞ 3.3.9 residual stress scope."""
        from core.database import (
            get_psl1_processes, get_psl2_processes_for_delivery, PSL1_PROCESSES,
        )
        from core.pipe_qaqc_engine import PipeQAQCEngine
        from core.test_plan import get_test_plan

        # --- API 5L Table 2: PSL 1 permits welded processes (SAW/COW) too ---
        psl1 = get_psl1_processes()
        for p in ("SMLS", "ERW HFW", "SAWH", "SAWL", "COW"):
            self.assertIn(p, psl1, f"PSL1 must permit {p} per API 5L Table 2")
        self.assertIn("SAWH", PSL1_PROCESSES)
        self.assertIn("COW", PSL1_PROCESSES)

        # --- API 5L Table 3: PSL 2 delivery M is welded-only; COW/SAWL permitted ---
        m = get_psl2_processes_for_delivery("M")
        self.assertNotIn("SMLS", m, "PSL2-M has no seamless route (Table 3)")
        for p in ("ERW HFW", "SAWH", "SAWL", "COW"):
            self.assertIn(p, m)
        n = get_psl2_processes_for_delivery("N")
        self.assertIn("SMLS", n)
        self.assertIn("COW", n)

        def qc(proc, std):
            return PipeQAQCEngine.calculate_pipe_qc(
                diameter_inch='48"', diameter_mm=1219.0, wall_thickness_mm=14.30,
                material_grade='X65', manufacturing_process=proc, standard_type=std,
                psl_level='PSL2')

        def plan_has_residual(proc):
            plan = get_test_plan({
                'diameter_mm': 1219.0, 'wall_thickness_mm': 14.3, 'material_grade': 'X65',
                'manufacturing_process': proc, 'standard_type': 'BOTAŞ', 'psl_level': 'PSL2'})
            return any('Artık Stres' in t['test'] for t in plan)

        # --- BOTAŞ 3.3.9: arc-welded SAW (SAWH/SAWL) and COW require the ring test ---
        for proc in ("SAWH", "SAWL", "COW"):
            val = qc(proc, 'BOTAŞ')['toughness_and_tests']['residual_stress_max_mm']
            self.assertIsInstance(val, float, f"{proc} must compute residual stress delta")
            self.assertAlmostEqual(val, 286.95, delta=0.1)
            self.assertTrue(plan_has_residual(proc), f"{proc} must have an ITP residual row")

        # --- ERW/HFW (electric resistance) and SMLS are outside BOTAŞ 3.3.9 scope ---
        for proc in ("ERW HFW", "SMLS"):
            self.assertEqual(
                qc(proc, 'BOTAŞ')['toughness_and_tests']['residual_stress_max_mm'], "TEST YOK")
            self.assertFalse(plan_has_residual(proc), f"{proc} must NOT have an ITP residual row")

        # --- API 5L has no ring-slit residual stress test ---
        for proc in ("SAWH", "SAWL", "COW", "ERW HFW"):
            self.assertEqual(
                qc(proc, 'API 5L')['toughness_and_tests']['residual_stress_max_mm'], "TEST YOK")

    def test_60_round_bar_dia_table21_consistency(self):
        """Round-bar diameter follows API 5L Table 21 in both the engine and the ITP plan."""
        from core.pipe_qaqc_engine import get_round_bar_dia_mm
        from core.test_plan import get_test_plan

        # Table 21 (D, t) -> round-bar diameter
        for d, t, dia in ((1219.0, 14.30, 6.4), (610.0, 20.50, 8.9),
                          (610.0, 19.00, 6.4), (1422.0, 25.40, 12.7),
                          (457.0, 21.50, 8.9), (219.1, 28.10, 8.9),
                          (168.3, 9.00, 6.4)):
            self.assertAlmostEqual(get_round_bar_dia_mm(d, t), dia, delta=0.001,
                                   msg=f"D={d} t={t}")

        # The ITP plan text must quote the same diameter (Turkish decimal)
        plan = get_test_plan({'diameter_mm': 610.0, 'wall_thickness_mm': 20.5,
                              'material_grade': 'X60', 'manufacturing_process': 'SAWH',
                              'standard_type': 'API 5L', 'psl_level': 'PSL2'})
        row = next(r for r in plan if r['test'] == 'Çekme Testi (Yuvarlak Çubuk)')
        self.assertIn('8,9 mm', row['specimen'])
        self.assertIn('Tablo 21', row['specimen'])

        # SMLS longitudinal with t >= 19.0 mm -> mandatory 12.7 mm bar (10.2.3.2.5)
        plan2 = get_test_plan({'diameter_mm': 610.0, 'wall_thickness_mm': 22.0,
                               'material_grade': 'X60', 'manufacturing_process': 'SMLS',
                               'standard_type': 'API 5L', 'psl_level': 'PSL2'})
        row2 = next(r for r in plan2 if 'Yuvarlak Çubuk' in r['test'])
        self.assertIn('12,7 mm', row2['specimen'])


    def test_61_botas_nb_minimum_x52_and_above(self):
        """BOTAŞ 5120 R7 Tablo-1: X52 ve üzeri Nb 0.015-0.050; alt kalitelerde Nb max 0.050."""
        # X52 and above -> Nb 0.015-0.050 (min shown)
        for grade in ('X52', 'X56', 'X60', 'X65', 'X70', 'X80'):
            res = PipeQAQCEngine.calculate_pipe_qc(
                diameter_inch='48"', material_grade=grade, standard_type='BOTAŞ'
            )
            chem = res['chemical_analysis']
            self.assertEqual(chem['Nb_min'], 0.015, msg=grade)
            self.assertEqual(chem['Nb_max'], 0.05, msg=grade)
            self.assertEqual(chem['Nb_min_max'], '0.015-0.050', msg=grade)
            self.assertEqual(chem['Nb_label'], 'Min%-Max%', msg=grade)

        # Below X52 -> no minimum, Nb max 0.050 only
        for grade in ('GRADE B', 'X42', 'X46'):
            res = PipeQAQCEngine.calculate_pipe_qc(
                diameter_inch='48"', material_grade=grade, standard_type='BOTAŞ'
            )
            chem = res['chemical_analysis']
            self.assertEqual(chem['Nb_min'], 0.0, msg=grade)
            self.assertEqual(chem['Nb_max'], 0.05, msg=grade)
            self.assertEqual(chem['Nb_min_max'], '0.05', msg=grade)
            self.assertEqual(chem['Nb_label'], 'Max %', msg=grade)

        # API 5L PSL2 must remain without a Nb minimum (Table 5 uses max/combined)
        api_res = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='12"', material_grade='X52', standard_type='API 5L',
            psl_level='PSL2', delivery_condition='M'
        )
        self.assertEqual(api_res['chemical_analysis']['Nb_min'], 0.0)

    def test_61b_botas_5120_table1_values(self):
        """BOTAŞ 5120 R7 Tablo-1: V 0.050, Ti 0.040, CE_IIW 0.40, CE_Pcm 0.22 tüm kalitelerde."""
        expected_c = {'GRADE B': 0.18, 'X42': 0.18, 'X46': 0.18, 'X52': 0.18, 'X56': 0.18,
                      'X60': 0.12, 'X65': 0.12, 'X70': 0.12, 'X80': 0.12}
        expected_mn = {'GRADE B': 1.20, 'X42': 1.30, 'X46': 1.30, 'X52': 1.40, 'X56': 1.40,
                       'X60': 1.60, 'X65': 1.60, 'X70': 1.70, 'X80': 1.85}
        for grade in expected_c:
            chem = PipeQAQCEngine.calculate_pipe_qc(
                diameter_inch='48"', material_grade=grade, standard_type='BOTAŞ'
            )['chemical_analysis']
            self.assertAlmostEqual(chem['C_max'], expected_c[grade], delta=0.001, msg=grade)
            self.assertAlmostEqual(chem['Mn_max'], expected_mn[grade], delta=0.001, msg=grade)
            self.assertAlmostEqual(chem['P_max'], 0.025, delta=0.0001, msg=grade)
            self.assertAlmostEqual(chem['S_max'], 0.010, delta=0.0001, msg=grade)
            self.assertAlmostEqual(chem['V_max'], 0.05, delta=0.0001, msg=grade)
            self.assertAlmostEqual(chem['Ti_max'], 0.04, delta=0.0001, msg=grade)
            self.assertAlmostEqual(chem['N_max'], 0.009, delta=0.0001, msg=grade)
            self.assertAlmostEqual(chem['CE_IIW_max'], 0.40, delta=0.0001, msg=grade)
            self.assertAlmostEqual(chem['CE_Pcm_max'], 0.22, delta=0.0001, msg=grade)

    def test_62_botas_nb_minimum_verification(self):
        """Verification engine enforces the new BOTAŞ Nb minimum for X52+."""
        pipe_cfg = {
            'diameter_inch': '48"', 'diameter_mm': 1219.0,
            'wall_thickness_mm': 14.30, 'material_grade': 'X52',
            'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ',
        }
        # Below minimum -> FAIL
        low = PipeVerificationEngine.verify_pipe_test_results(pipe_cfg, {'Nb': 0.010})
        nb_checks = [c for c in low['checks'] if c['parameter'] == 'Niyobyum (Nb %)']
        self.assertEqual(len(nb_checks), 1)
        self.assertIn('Min', nb_checks[0]['required_limit'])
        self.assertEqual(nb_checks[0]['status'], 'FAIL')

        # At/above minimum -> PASS
        ok = PipeVerificationEngine.verify_pipe_test_results(pipe_cfg, {'Nb': 0.035})
        nb_checks_ok = [c for c in ok['checks'] if c['parameter'] == 'Niyobyum (Nb %)']
        self.assertEqual(len(nb_checks_ok), 1)
        self.assertIn('Min', nb_checks_ok[0]['required_limit'])
        self.assertEqual(nb_checks_ok[0]['status'], 'PASS')

    def test_63_botas_table1_note_c_mn_compensation(self):
        """BOTAŞ 5120 Tablo-1 not c: C azalması başına Mn üst sınırı artar, kalite üst sınırına kadar."""
        from core.database import get_mn_max_compensated
        # X65: base 1.60, cap 1.75
        self.assertAlmostEqual(get_mn_max_compensated('X65', 0.12, 0.12, 1.60, 'BOTAŞ'), 1.60)
        self.assertAlmostEqual(get_mn_max_compensated('X65', 0.12, 0.11, 1.60, 'BOTAŞ'), 1.65)
        self.assertAlmostEqual(get_mn_max_compensated('X65', 0.12, 0.10, 1.60, 'BOTAŞ'), 1.70)
        self.assertAlmostEqual(get_mn_max_compensated('X65', 0.12, 0.08, 1.60, 'BOTAŞ'), 1.75)  # cap
        # X52: base 1.40, cap 1.65
        self.assertAlmostEqual(get_mn_max_compensated('X52', 0.18, 0.10, 1.40, 'BOTAŞ'), 1.65)  # cap
        # X70: base 1.70, cap 2.00
        self.assertAlmostEqual(get_mn_max_compensated('X70', 0.12, 0.00, 1.70, 'BOTAŞ'), 2.00)  # cap

        # Verification: without C reduction 1.70% Mn FAILs; with C=0.08 it PASSes (cap 1.75)
        cfg = {'diameter_inch': '48"', 'diameter_mm': 1219.0, 'wall_thickness_mm': 14.30,
               'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ'}
        no_comp = [c for c in PipeVerificationEngine.verify_pipe_test_results(
            cfg, {'C': 0.12, 'Mn': 1.70})['checks'] if c['parameter'] == 'Mangan (Mn %)']
        self.assertEqual(no_comp[0]['status'], 'FAIL')
        comp = [c for c in PipeVerificationEngine.verify_pipe_test_results(
            cfg, {'C': 0.08, 'Mn': 1.70})['checks'] if c['parameter'] == 'Mangan (Mn %)']
        self.assertEqual(comp[0]['status'], 'PASS')
        self.assertIn('not c', comp[0]['notes'])

    def test_64_botas_table1_notes_a_b_nb_v_ti(self):
        """BOTAŞ 5120 Tablo-1 not a/b: X42+ Nb+V+Ti <= 0.15; Gr.B <= 0.06."""
        for grade, limit in (('X42', 0.15), ('X65', 0.15), ('X80', 0.15), ('GRADE B', 0.06)):
            chem = PipeQAQCEngine.calculate_pipe_qc(
                diameter_inch='48"', material_grade=grade, standard_type='BOTAŞ'
            )['chemical_analysis']
            self.assertAlmostEqual(chem['nb_v_ti_combined_max'], limit, delta=0.0001, msg=grade)

        cfg = {'diameter_inch': '48"', 'diameter_mm': 1219.0, 'wall_thickness_mm': 14.30,
               'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ'}
        over = [c for c in PipeVerificationEngine.verify_pipe_test_results(
            cfg, {'Nb': 0.06, 'V': 0.06, 'Ti': 0.05})['checks']
            if 'kombine' in c['parameter'].lower()]
        self.assertEqual(over[0]['status'], 'FAIL')
        under = [c for c in PipeVerificationEngine.verify_pipe_test_results(
            cfg, {'Nb': 0.04, 'V': 0.04, 'Ti': 0.04})['checks']
            if 'kombine' in c['parameter'].lower()]
        self.assertEqual(under[0]['status'], 'PASS')

    def test_65_botas_grades_not_in_table1_follow_api5l(self):
        """Tablo-1 dışı kaliteler API 5L'e göre: X90/X100/X120 (PSL2 M) ve GRADE A (PSL1)."""
        # X90/X100/X120 -> API 5L PSL2 Table 5 (M)
        for grade in ('X90', 'X100', 'X120'):
            chem = PipeQAQCEngine.calculate_pipe_qc(
                diameter_inch='48"', material_grade=grade, standard_type='BOTAŞ'
            )['chemical_analysis']
            self.assertAlmostEqual(chem['C_max'], 0.10, delta=0.001, msg=grade)
            self.assertAlmostEqual(chem['Mn_max'], 2.10, delta=0.001, msg=grade)
            self.assertAlmostEqual(chem['P_max'], 0.020, delta=0.001, msg=grade)
            self.assertAlmostEqual(chem['S_max'], 0.010, delta=0.001, msg=grade)
            self.assertIsNone(chem['Nb_max'], msg=grade)
            self.assertIsNone(chem['V_max'], msg=grade)
            self.assertAlmostEqual(chem['Ti_max'], 0.06, delta=0.001, msg=grade)
            self.assertAlmostEqual(chem['N_max'], 0.015, delta=0.001, msg=grade)
            self.assertAlmostEqual(chem['nb_v_ti_combined_max'], 0.15, delta=0.001, msg=grade)
            self.assertIsNone(chem['CE_IIW_max'], msg=grade)
            self.assertAlmostEqual(chem['CE_Pcm_max'], 0.25, delta=0.001, msg=grade)

        # Mn compensation cap for X90+ under BOTAŞ = 2.20 (API 5L note b)
        from core.database import get_mn_max_compensated
        self.assertAlmostEqual(
            get_mn_max_compensated('X100', 0.10, 0.00, 2.10, 'BOTAŞ'), 2.20)

        # GRADE A -> API 5L PSL1 Table 4 (no microalloy / CE)
        ga = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"', material_grade='GRADE A', standard_type='BOTAŞ'
        )['chemical_analysis']
        self.assertAlmostEqual(ga['C_max'], 0.22, delta=0.001)
        self.assertAlmostEqual(ga['Mn_max'], 0.90, delta=0.001)
        self.assertAlmostEqual(ga['P_max'], 0.030, delta=0.001)
        self.assertAlmostEqual(ga['S_max'], 0.030, delta=0.001)
        self.assertIsNone(ga['Nb_max'])
        self.assertIsNone(ga['CE_IIW_max'])
        self.assertIsNone(ga['CE_Pcm_max'])

    def test_66_test_frequency_section_and_verification_references(self):
        """Test frekansı çap/kalite/PSL'e göre türetilir; matris ve doğrulamada görünür."""
        # 48" X65 SAWH BOTAŞ -> artık stres + DWTT satırları
        big = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"', material_grade='X65', manufacturing_process='SAWH',
            standard_type='BOTAŞ')
        names_big = {f['test'] for f in big['test_frequency']}
        self.assertIn('Artık Stres Testi (Residual Stress)', names_big)
        self.assertIn('DWTT (Drop Weight Tear Test)', names_big)
        self.assertTrue(all(f['frequency'] for f in big['test_frequency']))

        # 12" X52 ERW BOTAŞ -> DWTT ve artık stres yok (D < 508 mm / ERW)
        small = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='12"', material_grade='X52', manufacturing_process='ERW HFW',
            standard_type='BOTAŞ')
        names_small = {f['test'] for f in small['test_frequency']}
        self.assertNotIn('DWTT (Drop Weight Tear Test)', names_small)
        self.assertNotIn('Artık Stres Testi (Residual Stress)', names_small)

        # PSL1 -> CVN ve DWTT yok
        psl1 = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='24"', material_grade='X65', manufacturing_process='SAWH',
            standard_type='API 5L', psl_level='PSL1')
        names_psl1 = {f['test'] for f in psl1['test_frequency']}
        self.assertNotIn('Çentik Darbe (CVN)', names_psl1)

        # Doğrulama: frekans referansları dolu; checks listesi/durumu etkilenmez
        cfg = {'diameter_inch': '48"', 'diameter_mm': 1219.0, 'wall_thickness_mm': 14.30,
               'material_grade': 'X65', 'manufacturing_process': 'SAWH', 'standard_type': 'BOTAŞ'}
        ver = PipeVerificationEngine.verify_pipe_test_results(cfg, {'C': 0.10, 'Mn': 1.45})
        self.assertGreater(len(ver['frequency_references']), 0)
        self.assertNotIn('Test Frekansı', {chk['category'] for chk in ver['checks']})

    def test_67_row_frequency_mapping(self):
        """row_frequency satır→test eşlemesi çap/kalite/PSL/prosese göre doğru doldurulur."""
        big = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"', material_grade='X65', manufacturing_process='SAWH',
            standard_type='BOTAŞ')['row_frequency']
        for k in ('chemical', 'tensile', 'hydro', 'dimensional', 'cvn',
                  'residual_stress', 'dwtt', 'hardness'):
            self.assertTrue(big.get(k), msg=f"48in SAWH {k} boş")

        small = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='12"', material_grade='X52', manufacturing_process='ERW HFW',
            standard_type='BOTAŞ')['row_frequency']
        self.assertIsNone(small['dwtt'])
        self.assertIsNone(small['residual_stress'])

        psl1 = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='24"', material_grade='X65', manufacturing_process='SAWH',
            standard_type='API 5L', psl_level='PSL1')['row_frequency']
        self.assertIsNone(psl1['cvn'])
        self.assertIsNone(psl1['dwtt'])

        # API free selection has no dimensional/NDT row -> None
        api = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"', material_grade='X65', manufacturing_process='SAWH',
            standard_type='API 5L', psl_level='PSL2', delivery_condition='M')['row_frequency']
        self.assertIsNone(api['dimensional'])

    def test_68_operating_pressure_ratio(self):
        """operating_pressure_bar girilince Operating/SMYS oranı bu değere göre hesaplanır."""
        base = dict(diameter_inch='48"', wall_thickness_mm=14.30, material_grade='X65',
                    manufacturing_process='SAWH', standard_type='API 5L',
                    psl_level='PSL2', delivery_condition='M')
        r_default = PipeQAQCEngine.calculate_pipe_qc(**base)
        r_oper = PipeQAQCEngine.calculate_pipe_qc(**base, operating_pressure_bar=90.0)
        # Operating pressure takes priority over the design-pressure fallback
        self.assertEqual(r_oper['input_summary']['design_pressure_bar'], 90.0)
        self.assertEqual(r_oper['input_summary']['operating_pressure_bar'], 90.0)
        self.assertNotEqual(r_oper['weights_and_safety']['operating_press_over_smys_percent'],
                            r_default['weights_and_safety']['operating_press_over_smys_percent'])
        # Ratio = p_oper / (2*SMYS*t/D); 90 bar must be higher than the 75 bar default
        ratio_oper = float(r_oper['weights_and_safety']['operating_press_over_smys_percent'].rstrip('%'))
        ratio_def = float(r_default['weights_and_safety']['operating_press_over_smys_percent'].rstrip('%'))
        self.assertGreater(ratio_oper, ratio_def)
        # BOTAŞ without operating pressure keeps previous behaviour
        botas = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"', material_grade='X65', manufacturing_process='SAWH',
            standard_type='BOTAŞ')
        self.assertIsNone(botas['input_summary']['operating_pressure_bar'])

    def test_69_table17_18_inspection_items(self):
        """Tablo 17/18 tüm muayene kalemleri test planında mevcut (eksik yok)."""
        from core.test_plan import get_test_plan
        cfg = dict(diameter_mm=1219.0, wall_thickness_mm=14.30, diameter_inch='48"',
                   material_grade='X65', manufacturing_process='SAWH',
                   standard_type='BOTAŞ', psl_level='PSL2')
        names = {r['test'] for r in get_test_plan(cfg, psl_level='PSL2')}
        required = {
            'Kaynak Çekme Testi (Weld Tensile)', 'Bobin/Plaka Uç Kaynağı Çekme Testi',
            'Bobin/Plaka Uç Kaynağı CVN', 'Bobin/Plaka Uç Kaynağı Kılavuzlu Bükme',
            'Makrografik Muayene', 'Görsel Muayene',
            'Çap ve Ovalite (Diameter & Out-of-Roundness)', 'Et Kalınlığı Ölçümü',
            'Diğer Boyutsal Testler', 'Tartım (Ağırlık)', 'Uzunluk Ölçümü',
            'Tahribatsız Muayene (NDT)',
        }
        missing = required - names
        self.assertFalse(missing, f"Eksik kalemler: {missing}")

        # PSL1: bükme/kılavuzlu bükme kalemleri + ortak kalemler
        psl1 = dict(diameter_mm=610.0, wall_thickness_mm=9.53, diameter_inch='24"',
                    material_grade='X52', manufacturing_process='SAWH',
                    standard_type='API 5L', psl_level='PSL1')
        psl1_names = {r['test'] for r in get_test_plan(psl1, psl_level='PSL1')}
        self.assertIn('Kılavuzlu Bükme (Guided Bend)', psl1_names)
        self.assertIn('Görsel Muayene', psl1_names)
        self.assertIn('Tahribatsız Muayene (NDT)', psl1_names)

    def test_70_botas_frequency_fallback_reasons(self):
        """BOTAŞ: şartname frekansları korunur, belirtilmeyenler API PSL2 Tablo 18'e düşer (gerekçeli)."""
        from core.test_plan import get_test_plan
        cfg = dict(diameter_mm=1219.0, wall_thickness_mm=14.30, diameter_inch='48"',
                   material_grade='X65', manufacturing_process='SAWH',
                   standard_type='BOTAŞ', psl_level='PSL2')
        plan = {r['test']: r for r in get_test_plan(cfg, psl_level='PSL2')}

        # BOTAŞ şartname override'ları
        self.assertIn('Her döküm', plan['Artık Stres Testi (Residual Stress)']['frequency'])
        self.assertIn('%40', plan['Boru Gövdesi UT Laminasyon Muayenesi']['frequency'])
        self.assertIn('%100', plan['Hidrostatik Test']['frequency'])
        self.assertIn('D ≥ 20', plan['Görsel Muayene']['note'])

        # Şartname belirtmeyen kalemler -> API Tablo 18 gerekçesi
        self.assertIn('belirtilmemiştir', plan['Kaynak Çekme Testi (Weld Tensile)']['note'])
        self.assertIn('Table 18', plan['Kaynak Çekme Testi (Weld Tensile)']['note'])
        self.assertIn('belirtilmemiştir', plan['Makrografik Muayene']['note'])

        # D < 20" -> Madde 8.1.3 gereği API'ye düşülür (gerekçe note'ta)
        small = dict(diameter_mm=323.9, wall_thickness_mm=6.4, diameter_inch='12"',
                     material_grade='X52', manufacturing_process='ERW HFW',
                     standard_type='BOTAŞ', psl_level='PSL2')
        small_plan = {r['test']: r for r in get_test_plan(small, psl_level='PSL2')}
        self.assertIn('8.1.3', small_plan['Görsel Muayene']['note'])
        self.assertIn('8.1.3', small_plan['Çap ve Ovalite (Diameter & Out-of-Roundness)']['note'])

        # row_frequency yeni anahtarları dolu
        rf = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"', wall_thickness_mm=14.30, material_grade='X65',
            manufacturing_process='SAWH', standard_type='BOTAŞ')['row_frequency']
        for k in ('weld_tensile', 'macro', 'visual', 'diameter_oor',
                  'wall_thickness', 'weight', 'length', 'ndt'):
            self.assertTrue(rf.get(k), msg=f"row_frequency['{k}'] boş")

    def test_44_dwtt_verification_checks(self):
        """DWTT shear area >= 85% average and >= 60% single specimen compliance checks."""
        from core.verification_engine import PipeVerificationEngine, applicable_parameter_keys

        pipe_48 = {
            'diameter_inch': '48"',
            'diameter_mm': 1219.0,
            'wall_thickness_mm': 14.30,
            'material_grade': 'X65',
            'manufacturing_process': 'SAWH',
            'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }

        # 1. DWTT is applicable for 48" PSL2 welded pipe
        limits = PipeQAQCEngine.calculate_pipe_qc(**pipe_48)
        keys = applicable_parameter_keys(limits)
        self.assertIn('dwtt', keys)

        # 2. Passing DWTT (avg 92%, single 85%)
        res_pass = PipeVerificationEngine.verify_pipe_test_results(pipe_48, {
            'dwtt_shear_actual': 92.0,
            'dwtt_shear_ind_actual': 85.0
        })
        dwtt_check = next(c for c in res_pass['checks'] if 'DWTT' in c['parameter'])
        self.assertEqual(dwtt_check['status'], 'PASS')
        self.assertEqual(res_pass['overall_status'], 'ACCEPTED')

        # 3. Failing DWTT (avg 80% < 85%)
        res_fail_avg = PipeVerificationEngine.verify_pipe_test_results(pipe_48, {
            'dwtt_shear_actual': 80.0,
            'dwtt_shear_ind_actual': 75.0
        })
        dwtt_check_avg = next(c for c in res_fail_avg['checks'] if 'DWTT' in c['parameter'])
        self.assertEqual(dwtt_check_avg['status'], 'FAIL')
        self.assertEqual(res_fail_avg['overall_status'], 'REJECTED')

        # 4. Failing DWTT on single specimen (avg 88% >= 85% but single 55% < 60%)
        res_fail_ind = PipeVerificationEngine.verify_pipe_test_results(pipe_48, {
            'dwtt_shear_actual': 88.0,
            'dwtt_shear_ind_actual': 55.0
        })
        dwtt_check_ind = next(c for c in res_fail_ind['checks'] if 'DWTT' in c['parameter'])
        self.assertEqual(dwtt_check_ind['status'], 'FAIL')
        self.assertIn("Tekil numune kırılma yüzeyi %60'ın altında", dwtt_check_ind['notes'])
        self.assertEqual(res_fail_ind['overall_status'], 'REJECTED')

        # 5. Non-applicable pipes (D < 508 mm, SMLS, PSL1)
        pipe_12 = dict(pipe_48, diameter_inch='12"', diameter_mm=323.9)
        keys_12 = applicable_parameter_keys(PipeQAQCEngine.calculate_pipe_qc(**pipe_12))
        self.assertNotIn('dwtt', keys_12)

        pipe_smls = dict(pipe_48, manufacturing_process='SMLS')
        keys_smls = applicable_parameter_keys(PipeQAQCEngine.calculate_pipe_qc(**pipe_smls))
        self.assertNotIn('dwtt', keys_smls)

        pipe_psl1 = dict(pipe_48, psl_level='PSL1')
        keys_psl1 = applicable_parameter_keys(PipeQAQCEngine.calculate_pipe_qc(**pipe_psl1))
        self.assertNotIn('dwtt', keys_psl1)

    def test_71_export_verification_excel(self):
        """MTC inspection verification Excel export unit & API endpoint test."""
        import io
        import openpyxl
        from core.excel_exporter import ExcelExporter
        from core.verification_engine import PipeVerificationEngine

        pipe_48 = {
            'diameter_inch': '48"',
            'diameter_mm': 1219.0,
            'wall_thickness_mm': 14.30,
            'material_grade': 'X65',
            'manufacturing_process': 'SAWH',
            'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }
        actual_data = {
            'yield_strength_body_actual': 485.0,
            'tensile_strength_body_actual': 580.0,
            'elongation_actual': 26.5,
            'cvn_body_actual': 120.0,
            'dwtt_shear_actual': 90.0,
            'dwtt_shear_ind_actual': 82.0,
            'c_actual': 0.08,
            'ce_pcm_actual': 0.16
        }
        res_verif = PipeVerificationEngine.verify_pipe_test_results(pipe_48, actual_data)
        project_info = {
            "project_name": "Test Doğrulama Projesi",
            "project_no": "PRJ-2026-001",
            "client": "BOTAŞ A.Ş.",
            "contractor": "Borusan Mannesmann"
        }

        # 1. Direct engine export test
        bio = ExcelExporter.export_verification_report(project_info, res_verif, lang="tr")
        self.assertIsNotNone(bio)
        wb = openpyxl.load_workbook(bio)
        ws = wb.active
        self.assertIn("MTC Doğrulama ve Kabul", ws.title)
        self.assertIn("BORU MALZEME TEST SERTİFİKASI", ws.cell(1, 1).value)
        self.assertIn("PRJ-2026-001", ws.cell(2, 1).value)
        self.assertIn("GENEL FABRİKA KABUL KARARI", ws.cell(5, 1).value)

        # 2. API Endpoint test
        resp = self.client.post("/api/export-verification-excel", json={
            "project_info": project_info,
            "verification": res_verif,
            "lang": "tr"
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertIn("attachment; filename=", resp.headers["content-disposition"])
        self.assertIn("MTC_Dogrulama_PRJ-2026-001.xlsx", resp.headers["content-disposition"])

        api_wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        self.assertIn("MTC Doğrulama ve Kabul", api_wb.active.title)

    def test_72_weld_tensile_verification(self):
        """Transverse weld tensile strength compliance checks (API 5L Tablo 18 / BOTAŞ 4.2)."""
        from core.verification_engine import PipeVerificationEngine, applicable_parameter_keys

        pipe_48 = {
            'diameter_inch': '48"',
            'diameter_mm': 1219.0,
            'wall_thickness_mm': 14.30,
            'material_grade': 'X65',
            'manufacturing_process': 'SAWH',
            'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }

        # 1. Weld tensile is applicable for welded pipe (SAWH), but NOT for seamless (SMLS)
        limits_sawh = PipeQAQCEngine.calculate_pipe_qc(**pipe_48)
        keys_sawh = applicable_parameter_keys(limits_sawh)
        self.assertIn('weld_tensile', keys_sawh)

        pipe_smls = dict(pipe_48, manufacturing_process='SMLS')
        limits_smls = PipeQAQCEngine.calculate_pipe_qc(**pipe_smls)
        keys_smls = applicable_parameter_keys(limits_smls)
        self.assertNotIn('weld_tensile', keys_smls)

        # 2. Passing Weld Tensile (X65 min tensile is 535 MPa -> 580 MPa >= 535 MPa)
        res_pass = PipeVerificationEngine.verify_pipe_test_results(pipe_48, {
            'yield_strength_actual': 485.0,
            'tensile_strength_actual': 560.0,
            'weld_tensile_actual': 580.0
        })
        weld_chk = next(c for c in res_pass['checks'] if 'Kaynak Çekme' in c['parameter'])
        self.assertEqual(weld_chk['status'], 'PASS')
        self.assertIn("Min 535.00 MPa", weld_chk['required_limit'])
        self.assertEqual(res_pass['overall_status'], 'ACCEPTED')

        # 3. Failing Weld Tensile (510 MPa < 535 MPa)
        res_fail = PipeVerificationEngine.verify_pipe_test_results(pipe_48, {
            'yield_strength_actual': 485.0,
            'tensile_strength_actual': 560.0,
            'weld_tensile_actual': 510.0
        })
        weld_chk_fail = next(c for c in res_fail['checks'] if 'Kaynak Çekme' in c['parameter'])
        self.assertEqual(weld_chk_fail['status'], 'FAIL')
        self.assertIn("minimum çekme sınırının (535.0 MPa) altında", weld_chk_fail['notes'])
        self.assertEqual(res_fail['overall_status'], 'REJECTED')

        # 4. SMLS pipe ignores weld_tensile_actual
        res_smls = PipeVerificationEngine.verify_pipe_test_results(pipe_smls, {
            'yield_strength_actual': 485.0,
            'tensile_strength_actual': 560.0,
            'weld_tensile_actual': 580.0
        })
        self.assertFalse(any('Kaynak Çekme' in c['parameter'] for c in res_smls['checks']))

    def test_73_export_wall_thickness_excel(self):
        """Pipe wall thickness engineering calculation sheet Excel export & API test."""
        import io
        import openpyxl
        from core.excel_exporter import ExcelExporter
        from core.wall_thickness_engine import WallThicknessEngine

        calc_res = WallThicknessEngine.calculate_wall_thickness(
            diameter_inch='48"',
            material_grade='X65',
            design_pressure_bar=75.0,
            design_factor_f=0.72,
            longitudinal_joint_factor_e=1.0,
            temperature_derating_factor_t=1.0,
            corrosion_allowance_mm=1.0,
            location_type='Pipeline',
            standard_code='BOTAŞ',
            manufacturing_process='SAWH'
        )
        project_info = {
            "project_name": "Doğalgaz Boru Hattı Genişletme Projesi",
            "project_no": "PRJ-2026-WT",
            "client": "BOTAŞ A.Ş."
        }

        # 1. Direct engine export test
        bio = ExcelExporter.export_wall_thickness_report(calc_res, project_info, lang="tr")
        self.assertIsNotNone(bio)
        wb = openpyxl.load_workbook(bio)
        ws = wb.active
        self.assertIn("Et Kalınlığı Hesabı", ws.title)
        self.assertIn("BORU HATTI & BASINÇLI BORULAMA ET KALINLIĞI", ws.cell(1, 1).value)
        self.assertIn("PRJ-2026-WT", ws.cell(2, 1).value)
        self.assertIn("GENEL DEĞERLENDİRME", ws.cell(4, 1).value)

        # 2. API Endpoint test
        resp = self.client.post("/api/export-wall-thickness-excel", json={
            "project_info": project_info,
            "calculation_data": calc_res,
            "lang": "tr"
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertIn("attachment; filename=", resp.headers["content-disposition"])
        self.assertIn("Et_Kalinligi_Hesabi_PRJ-2026-WT_48in.xlsx", resp.headers["content-disposition"])

        api_wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        self.assertIn("Et Kalınlığı Hesabı", api_wb.active.title)

    def test_74_bevel_angle_and_root_face_verification(self):
        """Pipe end bevel angle (30° +5°/-0°) and root face (1.6±0.8 mm) compliance checks."""
        from core.verification_engine import PipeVerificationEngine, applicable_parameter_keys

        pipe_48 = {
            'diameter_inch': '48"',
            'diameter_mm': 1219.0,
            'wall_thickness_mm': 14.30,
            'material_grade': 'X65',
            'manufacturing_process': 'SAWH',
            'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }

        # 1. Bevel angle and root face applicable for standard pipe (t >= 3.2 mm)
        limits_48 = PipeQAQCEngine.calculate_pipe_qc(**pipe_48)
        keys_48 = applicable_parameter_keys(limits_48)
        self.assertIn('bevel_angle', keys_48)
        self.assertIn('root_face', keys_48)

        # 2. Passing Bevel & Root face (32.5° and 1.6 mm)
        res_pass = PipeVerificationEngine.verify_pipe_test_results(pipe_48, {
            'bevel_angle_actual': 32.5,
            'root_face_actual': 1.60
        })
        chk_ba = next(c for c in res_pass['checks'] if 'Kaynak Ağzı Açısı' in c['parameter'])
        chk_rf = next(c for c in res_pass['checks'] if 'Kök Yüzeyi' in c['parameter'])
        self.assertEqual(chk_ba['status'], 'PASS')
        self.assertIn("30.0° - 35.0°", chk_ba['required_limit'])
        self.assertEqual(chk_rf['status'], 'PASS')
        self.assertIn("0.80 - 2.40 mm", chk_rf['required_limit'])
        self.assertEqual(res_pass['overall_status'], 'ACCEPTED')

        # 3. Failing Bevel Angle (too steep: 37.0° > 35.0°)
        res_fail_ba = PipeVerificationEngine.verify_pipe_test_results(pipe_48, {
            'bevel_angle_actual': 37.0,
            'root_face_actual': 1.60
        })
        chk_ba_fail = next(c for c in res_fail_ba['checks'] if 'Kaynak Ağzı Açısı' in c['parameter'])
        self.assertEqual(chk_ba_fail['status'], 'FAIL')
        self.assertIn("30°-35° limitleri dışında", chk_ba_fail['notes'])
        self.assertEqual(res_fail_ba['overall_status'], 'REJECTED')

        # 4. Failing Root Face (too narrow: 0.50 mm < 0.80 mm)
        res_fail_rf = PipeVerificationEngine.verify_pipe_test_results(pipe_48, {
            'bevel_angle_actual': 32.0,
            'root_face_actual': 0.50
        })
        chk_rf_fail = next(c for c in res_fail_rf['checks'] if 'Kök Yüzeyi' in c['parameter'])
        self.assertEqual(chk_rf_fail['status'], 'FAIL')
        self.assertIn("0.8-2.4 mm limitleri dışında", chk_rf_fail['notes'])
        self.assertEqual(res_fail_rf['overall_status'], 'REJECTED')

    def test_75_guided_bend_verification(self):
        """API 5L 9.7 & Table 18 / BOTAŞ 3.3.4 Guided Bend Test (Kılavuzlu Bükme Testi: çatlak ≤ 3.2 mm)."""
        from core.verification_engine import PipeVerificationEngine, applicable_parameter_keys

        pipe_sawh = {
            'diameter_inch': '48"',
            'diameter_mm': 1219.0,
            'wall_thickness_mm': 14.30,
            'material_grade': 'X65',
            'manufacturing_process': 'SAWH',
            'standard_type': 'BOTAŞ',
            'psl_level': 'PSL2'
        }
        pipe_smls = {
            'diameter_inch': '12"',
            'diameter_mm': 323.9,
            'wall_thickness_mm': 9.53,
            'material_grade': 'X52',
            'manufacturing_process': 'SMLS',
            'standard_type': 'API 5L',
            'psl_level': 'PSL2'
        }

        # 1. Applicability: welded pipes require guided_bend, seamless pipes do not
        limits_sawh = PipeQAQCEngine.calculate_pipe_qc(**pipe_sawh)
        keys_sawh = applicable_parameter_keys(limits_sawh)
        self.assertIn('guided_bend', keys_sawh)
        self.assertIn('weld_tensile', keys_sawh)

        limits_smls = PipeQAQCEngine.calculate_pipe_qc(**pipe_smls)
        keys_smls = applicable_parameter_keys(limits_smls)
        self.assertNotIn('guided_bend', keys_smls)
        self.assertNotIn('weld_tensile', keys_smls)

        # 2. Qualitative Pass: "Kusursuz (≤ 3.2 mm)"
        res_pass_qual = PipeVerificationEngine.verify_pipe_test_results(pipe_sawh, {
            'guided_bend_actual': 'Kusursuz (≤ 3.2 mm)'
        })
        chk_qual = next(c for c in res_pass_qual['checks'] if 'Kılavuzlu Bükme' in c['parameter'])
        self.assertEqual(chk_qual['status'], 'PASS')
        self.assertEqual(chk_qual['actual_value'], 'Kusursuz (Çatlak Yok)')
        self.assertIn("3.2 mm", chk_qual['required_limit'])
        self.assertEqual(res_pass_qual['overall_status'], 'ACCEPTED')

        # 3. Qualitative Pass: "Uygun"
        res_pass_uygun = PipeVerificationEngine.verify_pipe_test_results(pipe_sawh, {
            'guided_bend_actual': 'Uygun'
        })
        chk_uygun = next(c for c in res_pass_uygun['checks'] if 'Kılavuzlu Bükme' in c['parameter'])
        self.assertEqual(chk_uygun['status'], 'PASS')

        # 4. Numeric Pass: 1.5 mm (<= 3.2 mm)
        res_pass_num = PipeVerificationEngine.verify_pipe_test_results(pipe_sawh, {
            'guided_bend_actual': 1.5
        })
        chk_num = next(c for c in res_pass_num['checks'] if 'Kılavuzlu Bükme' in c['parameter'])
        self.assertEqual(chk_num['status'], 'PASS')
        self.assertIn("1.5 mm", chk_num['actual_value'])
        self.assertEqual(res_pass_num['overall_status'], 'ACCEPTED')

        # 5. Numeric Fail: 4.5 mm (> 3.2 mm)
        res_fail_num = PipeVerificationEngine.verify_pipe_test_results(pipe_sawh, {
            'guided_bend_actual': 4.5
        })
        chk_fail_num = next(c for c in res_fail_num['checks'] if 'Kılavuzlu Bükme' in c['parameter'])
        self.assertEqual(chk_fail_num['status'], 'FAIL')
        self.assertIn("4.5 mm", chk_fail_num['actual_value'])
        self.assertEqual(res_fail_num['overall_status'], 'REJECTED')

        # 6. Qualitative Fail: "Red (Kırık)"
        res_fail_qual = PipeVerificationEngine.verify_pipe_test_results(pipe_sawh, {
            'guided_bend_actual': 'Red (Kırık)'
        })
        chk_fail_qual = next(c for c in res_fail_qual['checks'] if 'Kılavuzlu Bükme' in c['parameter'])
        self.assertEqual(chk_fail_qual['status'], 'FAIL')
        self.assertEqual(res_fail_qual['overall_status'], 'REJECTED')

        # 7. SMLS pipe ignores guided_bend check
        res_smls = PipeVerificationEngine.verify_pipe_test_results(pipe_smls, {
            'guided_bend_actual': 5.0
        })
        self.assertFalse(any('Kılavuzlu Bükme' in c['parameter'] for c in res_smls['checks']))

        # 8. Flask API /api/verify endpoint verification
        api_res = self.client.post("/api/verify", json={
            "pipe_config": pipe_sawh,
            "actual_data": {
                "guided_bend_actual": "Kusursuz (≤ 3.2 mm)"
            }
        })
        self.assertEqual(api_res.status_code, 200)
        api_json = api_res.json()
        self.assertEqual(api_json["status"], "success")
        self.assertTrue(any("Kılavuzlu Bükme" in c["parameter"] and c["status"] == "PASS" for c in api_json["verification"]["checks"]))

    def test_76_tensile_strip_concave_specimen_geometry(self):
        """ASTM A370 Fig 3 & API 5L 10.2.3.2.1 Tensile strip dog-bone specimen concave shoulder fillet (R >= 25 mm)."""
        import pathlib

        base_dir = pathlib.Path(__file__).resolve().parent.parent

        # 1. Verify 2D SVG drawing in static/js/specimen_drawings.js
        svg_js_path = base_dir / "static" / "js" / "specimen_drawings.js"
        self.assertTrue(svg_js_path.exists())
        svg_content = svg_js_path.read_text(encoding="utf-8")

        # Must have concave transition (control points tangent to reduced width 74 / 122)
        self.assertIn("Q 165 74, 185 74", svg_content)
        self.assertIn("Q 455 74, 475 62", svg_content)
        self.assertIn("Q 455 122, 435 122", svg_content)
        self.assertIn("Q 165 122, 145 134", svg_content)

        # Must not contain old convex shoulder path
        self.assertNotIn("Q 165 62, 185 74", svg_content)
        self.assertNotIn("Q 455 62, 480 62", svg_content)

        # Must have concave fillet radius callout
        self.assertIn("İçbükey Omuz Radyüsü", svg_content)

        # 2. Verify 3D WebGL model in static/js/specimen_visualizer_3d.js
        model_3d_path = base_dir / "static" / "js" / "specimen_visualizer_3d.js"
        self.assertTrue(model_3d_path.exists())
        model_3d_content = model_3d_path.read_text(encoding="utf-8")

        # Must use concave quadratic curves tangent to halfW / -halfW
        self.assertIn("shape.quadraticCurveTo(cpXLeft, halfW, -halfA, halfW)", model_3d_content)
        self.assertIn("shape.quadraticCurveTo(cpXRight, halfW, xGrip, halfC)", model_3d_content)
        self.assertIn("shape.quadraticCurveTo(cpXRight, -halfW, halfA, -halfW)", model_3d_content)
        self.assertIn("shape.quadraticCurveTo(cpXLeft, -halfW, -xGrip, -halfC)", model_3d_content)

        # Must not contain old convex shoulder bezierCurveTo
        self.assertNotIn("shape.bezierCurveTo(-9.5, halfC", model_3d_content)
        self.assertNotIn("shape.bezierCurveTo(7.5, halfW, 9.5, halfC", model_3d_content)

        # Must have high smooth curveSegments
        self.assertIn("curveSegments: 24", model_3d_content)
        self.assertIn("İçbükey / Concave Omuz", model_3d_content)

    def test_77_sawh_geometry_excel_export(self):
        """SAWH forming geometry & coil strip procurement calculation sheet Excel export and endpoint test."""
        import io
        import openpyxl
        from core.sawh_engine import compute_sawh_calc
        from core.excel_exporter import ExcelExporter

        # 1. Calculation Engine with procurement metrics
        calc = compute_sawh_calc(
            d_mm=1219.0,
            t_mm=14.30,
            helix_angle_deg=45.0,
            edge_milling_allowance_mm=15.0
        )
        self.assertAlmostEqual(calc['d_mid_mm'], 1204.70, places=2)
        self.assertAlmostEqual(calc['strip_width_mm'], 2676.17, places=1)
        self.assertAlmostEqual(calc['strip_width_gross_mm'], 2691.17, places=1)
        self.assertAlmostEqual(calc['strip_length_per_meter_pipe'], 1.4142, places=3)
        self.assertAlmostEqual(calc['seam_stress_factor'], 0.75, places=3)
        self.assertAlmostEqual(calc['seam_stress_reduction_percent'], 25.0, places=1)
        self.assertTrue(calc['valid'])

        # 2. Excel Exporter Workbook Generation
        project_info = {
            "project_name": "BOTAŞ Batı Karadeniz Faz-2",
            "project_no": "PRJ-2026-SAWH",
            "client": "BOTAŞ Genel Müdürlüğü",
            "revision_date": "2026-10-09"
        }
        pipe_info = {
            "diameter_inch": '48"',
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "standard_type": "BOTAŞ",
            "psl_level": "PSL2"
        }

        excel_stream = ExcelExporter.export_sawh_geometry_report(
            sawh_data=calc,
            project_info=project_info,
            pipe_info=pipe_info,
            lang="tr"
        )
        self.assertIsInstance(excel_stream, io.BytesIO)
        self.assertGreater(len(excel_stream.getvalue()), 5000)

        wb = openpyxl.load_workbook(excel_stream)
        ws = wb.active
        self.assertEqual(ws.title, "SAWH İmalat Geometrisi")
        self.assertIn("SAWH SPİRAL İMALAT GEOMETRİSİ", ws.cell(1, 1).value)
        self.assertIn("PRJ-2026-SAWH", ws.cell(2, 1).value)
        self.assertIn("GENEL İMALAT UYGUNLUK KARARI: UYGUN", ws.cell(4, 1).value)

        # Check section contents
        full_text = " ".join(str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None)
        self.assertIn("Boru Dış Çapı", full_text)
        self.assertIn("Şekillendirme / Helis Açısı", full_text)
        self.assertIn("Net Şerit Genişliği", full_text)
        self.assertIn("Sipariş Brüt Bant Genişliği", full_text)
        self.assertIn("Spiral Dikiş Normal Gerilme Çarpanı", full_text)
        self.assertIn("API 5L Madde 8.10", full_text)
        self.assertIn("HAZIRLAYAN", full_text)

        # 3. FastAPI Endpoint /api/export-sawh-excel
        api_res = self.client.post("/api/export-sawh-excel", json={
            "project_info": project_info,
            "sawh_data": {
                "d_mm": 1219.0,
                "t_mm": 14.30,
                "strip_width_mm": 2676.17,
                "helix_angle_deg": 45.0,
                "edge_milling_allowance_mm": 15.0
            },
            "pipe_info": pipe_info,
            "lang": "tr"
        })
        self.assertEqual(api_res.status_code, 200)
        self.assertEqual(
            api_res.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertIn("SAWH_Spiral_Geometri_PRJ-2026-SAWH_48in.xlsx", api_res.headers["content-disposition"])

        wb_api = openpyxl.load_workbook(io.BytesIO(api_res.content))
        self.assertEqual(wb_api.active.title, "SAWH İmalat Geometrisi")

    def test_78_skelp_end_weld_distance_verification(self):
        """API 5L 8.10 Skelp end weld (bobin uç kaynağı) safety margin (>= 300 mm) verification."""
        import math
        import openpyxl
        from core.sawh_engine import compute_sawh_calc
        from core.excel_exporter import ExcelExporter

        # Case 1: Standard Coil 800m, 12m pipe, alpha=45.0 deg -> SAFE (1685.4 mm > 300 mm)
        safe_calc = compute_sawh_calc(
            d_mm=1219.0,
            t_mm=14.30,
            helix_angle_deg=45.0,
            coil_length_m=800.0,
            pipe_length_m=12.0,
            min_skelp_end_distance_mm=300.0
        )
        self.assertAlmostEqual(safe_calc["total_pipe_length_per_coil_m"], 565.69, places=1)
        self.assertEqual(safe_calc["pipes_per_coil_count"], 47)
        self.assertAlmostEqual(safe_calc["skelp_weld_distance_to_nearest_end_mm"], 1685.4, places=0)
        self.assertTrue(safe_calc["skelp_weld_safe"])
        self.assertEqual(safe_calc["skelp_weld_status"], "PASS")
        self.assertIn("UYGUN", safe_calc["skelp_weld_note"])

        # Case 2: Custom coil length engineered to yield distance < 300 mm -> REJECT_OR_CROP
        # Total pipe length = 120.15 m -> 120.15 % 12.0 = 0.15 m = 150.0 mm (< 300 mm)
        sin_45 = math.sin(math.radians(45.0))
        crop_coil_len = 120.15 / sin_45
        crop_calc = compute_sawh_calc(
            d_mm=1219.0,
            t_mm=14.30,
            helix_angle_deg=45.0,
            coil_length_m=crop_coil_len,
            pipe_length_m=12.0,
            min_skelp_end_distance_mm=300.0
        )
        self.assertAlmostEqual(crop_calc["skelp_weld_distance_to_nearest_end_mm"], 150.0, places=0)
        self.assertFalse(crop_calc["skelp_weld_safe"])
        self.assertEqual(crop_calc["skelp_weld_status"], "REJECT_OR_CROP")
        self.assertIn("UYARI", crop_calc["skelp_weld_note"])

        # Case 3: Excel report generation includes Section 5 Skelp End Weld Analysis
        excel_stream = ExcelExporter.export_sawh_geometry_report(
            sawh_data=safe_calc,
            project_info={"project_no": "TEST-SKELP"},
            pipe_info={"diameter_inch": '48"', "wall_thickness_mm": 14.30},
            lang="tr"
        )
        wb = openpyxl.load_workbook(excel_stream)
        ws = wb.active
        all_text = " ".join(str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None)
        self.assertIn("BOBİN UÇ KAYNAĞI VE BORU UCUNA MESAFE KONTROLÜ", all_text)
        self.assertIn("En Yakın Boru Alnına Olan Mesafe", all_text)
        self.assertIn("1685.4", all_text)
        self.assertIn("API 5L Madde 8.10 Emniyet Kararı", all_text)

        # Case 4: API endpoint /api/sawh-strip returns skelp weld metrics
        resp = self.client.post("/api/sawh-strip", json={
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "helix_angle_deg": 45.0,
            "coil_length_m": 800.0,
            "pipe_length_m": 12.0,
            "min_skelp_end_distance_mm": 300.0
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.json()["data"]
        self.assertIn("skelp_weld_safe", data)
        self.assertIn("skelp_weld_distance_to_nearest_end_mm", data)
        self.assertEqual(data["skelp_weld_status"], "PASS")

    def test_79_sawl_geometry_and_expansion_verification(self):
        """SAWL pipe JCOE plate sizing, mechanical expansion (API 5L 8.9), and Excel export verification."""
        import io
        import openpyxl
        from core.sawl_engine import compute_sawl_calc
        from core.excel_exporter import ExcelExporter

        # 1. Calculation Engine: Nominal 48" X65 14.30mm SAWL pipe
        calc = compute_sawl_calc(
            d_mm=1219.0,
            t_mm=14.30,
            pipe_length_m=12.0,
            edge_milling_allowance_mm=30.0,
            expansion_ratio_pct=1.0
        )
        self.assertAlmostEqual(calc["d_mid_mm"], 1204.70, places=2)
        self.assertAlmostEqual(calc["plate_width_net_mm"], 3784.68, places=1)
        self.assertAlmostEqual(calc["plate_width_gross_mm"], 3814.68, places=1)
        self.assertGreater(calc["plate_weight_gross_kg"], 5000.0)
        self.assertGreater(calc["plate_weight_net_kg"], 5000.0)
        self.assertAlmostEqual(calc["delta_d_mm"], 12.07, delta=0.5)
        self.assertTrue(calc["expansion_valid"])
        self.assertEqual(calc["expansion_status"], "PASS")
        self.assertIn("JCOE", calc["forming_method"])

        # 2. Low and High Expansion Ratio checks
        calc_low = compute_sawl_calc(1219.0, 14.30, expansion_ratio_pct=0.5)
        self.assertFalse(calc_low["expansion_valid"])
        self.assertEqual(calc_low["expansion_status"], "LOW_EXPANSION")

        calc_high = compute_sawl_calc(1219.0, 14.30, expansion_ratio_pct=2.0)
        self.assertFalse(calc_high["expansion_valid"])
        self.assertEqual(calc_high["expansion_status"], "HIGH_EXPANSION")

        # 3. Excel Export Workbook Generation
        project_info = {
            "project_name": "BOTAŞ SAWL Ana İletim Hattı",
            "project_no": "PRJ-SAWL-2026",
            "client": "BOTAŞ Genel Müdürlüğü",
            "revision_date": "2026-10-09"
        }
        pipe_info = {
            "diameter_inch": '48"',
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "standard_type": "BOTAŞ",
            "psl_level": "PSL2"
        }
        excel_stream = ExcelExporter.export_sawl_geometry_report(
            sawl_data=calc,
            project_info=project_info,
            pipe_info=pipe_info,
            lang="tr"
        )
        self.assertIsInstance(excel_stream, io.BytesIO)
        self.assertGreater(len(excel_stream.getvalue()), 5000)

        wb = openpyxl.load_workbook(excel_stream)
        ws = wb.active
        self.assertEqual(ws.title, "SAWL İmalat Geometrisi")
        all_text = " ".join(str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None)
        self.assertIn("SAWL BOYUNA KAYNAKLI BORU İMALAT GEOMETRİSİ", all_text)
        self.assertIn("ÇELİK PLAKA TEDARİK VE SİPARİŞ ÖLÇÜLERİ", all_text)
        self.assertIn("JCOE SOĞUK ŞEKİLLENDİRME ADIMLARI", all_text)
        self.assertIn("MEKANİK GENİŞLETİCİ (EXPANDER)", all_text)
        self.assertIn("UYGUN (PASS)", all_text)

        # 4. FastAPI Endpoints
        # 4a. /api/sawl-calc
        resp_calc = self.client.post("/api/sawl-calc", json={
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "pipe_length_m": 12.0,
            "edge_milling_allowance_mm": 30.0,
            "expansion_ratio_pct": 1.0
        })
        self.assertEqual(resp_calc.status_code, 200)
        self.assertEqual(resp_calc.json()["status"], "success")
        self.assertAlmostEqual(resp_calc.json()["data"]["plate_width_net_mm"], 3784.68, places=1)

        # 4b. /api/export-sawl-excel
        resp_exp = self.client.post("/api/export-sawl-excel", json={
            "project_info": project_info,
            "sawl_data": calc,
            "pipe_info": pipe_info,
            "lang": "tr"
        })
        self.assertEqual(resp_exp.status_code, 200)
        self.assertIn("SAWL_Boyuna_Geometri_PRJ-SAWL-2026_48in.xlsx", resp_exp.headers["content-disposition"])

    def test_80_hydrostatic_pressure_and_water_volume_verification(self):
        """API 5L Equation 6 & BOTAŞ 8.4 hydrostatic test pressure, water volume, and Excel export verification."""
        import io
        import openpyxl
        from core.hydrostatic_engine import compute_hydrostatic_calc
        from core.excel_exporter import ExcelExporter

        # 1. Calculation Engine: 48" X65 (SMYS 450 MPa) 14.30mm, 12m pipe
        calc_botas = compute_hydrostatic_calc(
            d_mm=1219.0,
            t_mm=14.30,
            smys_mpa=450.0,
            pipe_length_m=12.0,
            is_botas=True,
            press_cap_bar=250.0
        )
        self.assertAlmostEqual(calc_botas["p_botas_100_smys_bar"], 105.6, places=1)
        self.assertAlmostEqual(calc_botas["p_api_95_smys_bar"], 100.3, places=1)
        self.assertAlmostEqual(calc_botas["target_test_pressure_bar"], 105.6, places=1)
        self.assertAlmostEqual(calc_botas["min_acceptable_pressure_bar"], 103.6, places=1)
        self.assertEqual(calc_botas["holding_time_sec"], 20)
        self.assertAlmostEqual(calc_botas["water_volume_m3"], 13.355, delta=0.05)
        self.assertGreater(calc_botas["additional_water_liters"], 10.0)
        self.assertEqual(calc_botas["test_status"], "PASS")

        # 1b. API 5L mode: 95% SMYS, 10s holding time
        calc_api = compute_hydrostatic_calc(
            d_mm=1219.0,
            t_mm=14.30,
            smys_mpa=450.0,
            pipe_length_m=12.0,
            is_botas=False,
            press_cap_bar=250.0
        )
        self.assertAlmostEqual(calc_api["target_test_pressure_bar"], 100.3, places=1)
        self.assertEqual(calc_api["holding_time_sec"], 10)

        # 1c. Bench capacity limited check
        calc_bench = compute_hydrostatic_calc(
            d_mm=1219.0,
            t_mm=14.30,
            smys_mpa=450.0,
            press_cap_bar=90.0
        )
        self.assertTrue(calc_bench["bench_limited"])
        self.assertEqual(calc_bench["test_status"], "BENCH_LIMITED")

        # 2. Excel Exporter
        project_info = {
            "project_name": "BOTAŞ Doğal Gaz Faz-2",
            "project_no": "PRJ-HYDRO-2026",
            "client": "BOTAŞ Genel Müdürlüğü",
            "revision_date": "2026-10-09"
        }
        pipe_info = {
            "diameter_inch": '48"',
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "standard_type": "BOTAŞ",
            "psl_level": "PSL2"
        }
        excel_stream = ExcelExporter.export_hydrostatic_test_report(
            hydro_data=calc_botas,
            project_info=project_info,
            pipe_info=pipe_info,
            lang="tr"
        )
        self.assertIsInstance(excel_stream, io.BytesIO)
        self.assertGreater(len(excel_stream.getvalue()), 5000)

        wb = openpyxl.load_workbook(excel_stream)
        ws = wb.active
        self.assertEqual(ws.title, "Hidrostatik Test Föyü")
        all_text = " ".join(str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None)
        self.assertIn("FABRİKA HİDROSTATİK BASINÇ TESTİ KABUL", all_text)
        self.assertIn("HİDROSTATİK TEST BASINÇLARI VE ÇEVRESEL GERİLME", all_text)
        self.assertIn("TEST SUYU DOLUM HACMİ VE TONAJI", all_text)
        self.assertIn("BASINÇ ALTINDA ELASTİK GENLEŞME", all_text)
        self.assertIn("BOTAŞ Madde 8.4", all_text)

        # 3. FastAPI Endpoints
        # 3a. /api/hydro-calc
        resp_calc = self.client.post("/api/hydro-calc", json={
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "smys_mpa": 450.0,
            "pipe_length_m": 12.0,
            "is_botas": True,
            "press_cap_bar": 250.0
        })
        self.assertEqual(resp_calc.status_code, 200)
        self.assertEqual(resp_calc.json()["status"], "success")
        self.assertAlmostEqual(resp_calc.json()["data"]["p_botas_100_smys_bar"], 105.6, places=1)

        # 3b. /api/export-hydro-excel
        resp_exp = self.client.post("/api/export-hydro-excel", json={
            "project_info": project_info,
            "hydro_data": calc_botas,
            "pipe_info": pipe_info,
            "lang": "tr"
        })
        self.assertEqual(resp_exp.status_code, 200)
        self.assertEqual(
            resp_exp.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertIn("Hidrostatik_Test_Foyu_PRJ-HYDRO-2026_48in.xlsx", resp_exp.headers["content-disposition"])

    def test_80b_hydrostatic_input_domain_enforcement(self):
        """Out-of-domain hydrostatic inputs must fail fast instead of certifying garbage pressures."""
        from core.hydrostatic_engine import compute_hydrostatic_calc
        bad_kwargs = [
            {"d_mm": -100.0},
            {"d_mm": 0.0},
            {"t_mm": -5.0},
            {"t_mm": 0.0},
            {"smys_mpa": -100.0},
            {"pipe_length_m": 0.0},
            {"press_cap_bar": -50.0},
        ]
        for kw in bad_kwargs:
            with self.assertRaises(ValueError, msg=str(kw)):
                compute_hydrostatic_calc(
                    **{**{"d_mm": 1219.0, "t_mm": 14.30}, **kw}
                )

        # API layer must reject the same inputs with 422 (Pydantic bounds).
        base_payload = {
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "smys_mpa": 450.0,
            "pipe_length_m": 12.0,
            "is_botas": True,
            "press_cap_bar": 250.0,
        }
        for key, bad in (("diameter_mm", -100.0), ("wall_thickness_mm", -5.0),
                         ("wall_thickness_mm", 0.0), ("pipe_length_m", 0.0),
                         ("press_cap_bar", -50.0)):
            payload = dict(base_payload, **{key: bad})
            r = self.client.post('/api/hydro-calc', json=payload)
            self.assertEqual(r.status_code, 422, msg=key)
        r_ok = self.client.post('/api/hydro-calc', json=base_payload)
        self.assertEqual(r_ok.status_code, 200)
        self.assertAlmostEqual(r_ok.json()["data"]["target_test_pressure_bar"], 105.6, places=1)

    def test_81_ramberg_osgood_stress_strain_and_hardening_verification(self):
        """
        Verifies Ramberg-Osgood elastic-plastic stress-strain (sigma - epsilon) modeling,
        strain hardening exponent (n), uniform elongation (Agt), energy capacities (Ur, Ut),
        MTC verification integration, Excel report section, and HTML report view.
        """
        from core.verification_engine import compute_ramberg_osgood_model, PipeVerificationEngine
        from core.excel_exporter import ExcelExporter
        import openpyxl

        # 1. Direct Model Evaluation for X65 Pipeline Steel
        # Rt0.5 = 480 MPa, Rm = 560 MPa, Af = 24.5%, E = 206,000 MPa
        ro = compute_ramberg_osgood_model(
            yield_strength_mpa=480.0,
            tensile_strength_mpa=560.0,
            elongation_percent=24.5,
            elastic_modulus_mpa=206000.0
        )

        self.assertAlmostEqual(ro["yield_strength_mpa"], 480.0, places=1)
        self.assertAlmostEqual(ro["tensile_strength_mpa"], 560.0, places=1)
        self.assertAlmostEqual(ro["hardening_margin_mpa"], 80.0, places=1)
        self.assertAlmostEqual(ro["yt_ratio"], 480.0 / 560.0, places=3)
        self.assertTrue(15.0 <= ro["n_exponent"] <= 25.0)
        self.assertTrue(ro["uniform_strain_pct"] >= 5.0)
        self.assertAlmostEqual(ro["resilience_modulus_mpa"], (480.0**2) / (2.0 * 206000.0), places=3)
        self.assertTrue(100.0 <= ro["toughness_modulus_mpa"] <= 150.0)
        self.assertTrue(ro["is_high_strain_compliant"])
        self.assertIn("Yüksek Süneklik", ro["verdict_text"])

        # Check landmarks and curve points
        self.assertIn("yield", ro["landmarks"])
        self.assertIn("uts", ro["landmarks"])
        self.assertIn("fracture", ro["landmarks"])
        self.assertTrue(len(ro["curve_points"]) >= 60)
        first_pt = ro["curve_points"][0]
        self.assertEqual(first_pt["stress"], 0.0)
        self.assertEqual(first_pt["strain"], 0.0)
        last_pt = ro["curve_points"][-1]
        self.assertAlmostEqual(last_pt["strain_pct"], 24.5, places=2)

        # 2. Borderline / Low Hardening Steel Check
        # Rt0.5 = 520 MPa, Rm = 540 MPa (delta_R = 20 MPa < 80 MPa)
        ro_low = compute_ramberg_osgood_model(520.0, 540.0, 18.0)
        self.assertFalse(ro_low["is_high_strain_compliant"])
        self.assertIn("Standart Süneklik", ro_low["verdict_text"])

        # 3. MTC Verification Engine Integration
        pipe_config = {
            "diameter_inch": '48"',
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "manufacturing_process": "SAWH",
            "psl_level": "PSL2",
            "standard_type": "BOTAŞ"
        }
        actual_data = {
            "yield_strength_actual": 480.0,
            "tensile_strength_actual": 560.0,
            "elongation_actual": 24.5
        }
        ver_res = PipeVerificationEngine.verify_pipe_test_results(pipe_config, actual_data)
        self.assertIn("ramberg_osgood", ver_res)
        self.assertIsNotNone(ver_res["ramberg_osgood"])
        self.assertEqual(ver_res["ramberg_osgood"]["hardening_margin_mpa"], 80.0)

        # 4. Excel Exporter Verification
        project_info = {
            "project_name": "Trans-Anatolian Pipeline",
            "project_no": "TANAP-RO-2026",
            "client": "BOTAŞ",
            "contractor": "Borusan Mannesmann",
            "standard": "API 5L PSL2 & BOTAŞ",
            "revision_date": "2026-10-09"
        }
        excel_buf = ExcelExporter.export_verification_report(project_info, ver_res, lang="tr")
        wb = openpyxl.load_workbook(excel_buf, data_only=True)
        ws = wb.active
        all_text = " ".join(str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None)
        self.assertIn("GERİNİM BAZLI TASARIM & RAMBERG-OSGOOD PEKLEŞME MODELİ", all_text)
        self.assertIn("Pekleşme Üssü (n)", all_text)
        self.assertIn("Homojen Uzama (Agt %)", all_text)
        self.assertIn("Pekleşme Marjı (ΔR)", all_text)
        self.assertIn("Tokluk Modülü (Ut)", all_text)

        # 5. HTML Report View Endpoint (/api/report-view)
        resp_html = self.client.post("/api/report-view", json={
            "project_info": project_info,
            "pipes": [pipe_config],
            "lang": "tr",
            "verification": ver_res
        })
        self.assertEqual(resp_html.status_code, 200)
        self.assertIn("text/html", resp_html.headers["content-type"])
        self.assertIn("Ramberg-Osgood Pekleşme Modeli", resp_html.text)
        self.assertIn("Pekleşme Üssü (n)", resp_html.text)
        self.assertIn("Tokluk Modülü (Ut)", resp_html.text)

    def test_82_erw_hfw_manufacturing_and_flattening_verification(self):
        """ERW/HFW Pipe Manufacturing Geometry, Flash Trimming, Flattening Test & Excel Exporter Verification."""
        import openpyxl
        from core.erw_engine import ErwEngine
        from core.excel_exporter import ExcelExporter

        # 1. Core Engine Verification - 12" X52 (t > 7.5 mm)
        res_x52 = ErwEngine.calculate_erw_geometry(
            diameter_mm=323.9,
            wall_thickness_mm=9.53,
            material_grade="X52",
            pipe_length_m=12.0
        )
        self.assertAlmostEqual(res_x52["mean_diameter_mm"], 314.37, places=2)
        self.assertTrue(995.0 <= res_x52["skelp_width_net_mm"] <= 1005.0)
        self.assertAlmostEqual(res_x52["upset_allowance_mm"], 1.35 * 9.53, places=2)
        self.assertEqual(res_x52["deformation_factor_e"], 0.07)
        self.assertTrue(100.0 <= res_x52["flattening_h_mm"] <= 105.0)
        self.assertAlmostEqual(res_x52["flattening_ductility_h_mm"], 0.33 * 323.9, places=2)
        self.assertAlmostEqual(res_x52["flattening_soundness_h_mm"], 2.0 * 9.53, places=2)
        self.assertEqual(res_x52["flash_outside_max_mm"], 0.0)
        self.assertEqual(res_x52["flash_inside_max_mm"], 0.50)  # t > 7.5 mm
        self.assertEqual(res_x52["normalizing_temp_min_c"], 720.0)

        # 2. Core Engine Verification - 8" Grade B (t <= 7.5 mm)
        res_b = ErwEngine.calculate_erw_geometry(
            diameter_mm=219.1,
            wall_thickness_mm=6.35,
            material_grade="Grade B",
            pipe_length_m=12.0
        )
        self.assertEqual(res_b["deformation_factor_e"], 0.08)
        self.assertEqual(res_b["flash_inside_max_mm"], 0.38)  # t <= 7.5 mm
        self.assertTrue(res_b["flattening_h_mm"] > 0)

        # 3. API Endpoint /api/erw-calc Test
        resp_calc = self.client.post("/api/erw-calc", json={
            "diameter_mm": 323.9,
            "wall_thickness_mm": 9.53,
            "material_grade": "X52",
            "pipe_length_m": 12.0
        })
        self.assertEqual(resp_calc.status_code, 200)
        data_calc = resp_calc.json()
        self.assertEqual(data_calc["status"], "success")
        self.assertIn("skelp_width_net_mm", data_calc["data"])
        self.assertIn("flattening_h_mm", data_calc["data"])
        self.assertEqual(data_calc["data"]["flash_inside_max_mm"], 0.50)

        # 4. Corporate Excel Exporter Direct Test
        project_info = {
            "project_name": "Doğal Gaz Dağıtım Şebekesi",
            "project_no": "ERW-2026-DIST",
            "client": "BOTAŞ A.Ş.",
            "contractor": "Borusan Mannesmann Boru A.Ş.",
            "standard": "API 5L PSL2 & BOTAŞ",
            "revision_date": "2026-10-09"
        }
        pipe_info = {
            "diameter_inch": '12"',
            "diameter_mm": 323.9,
            "wall_thickness_mm": 9.53,
            "material_grade": "X52",
            "standard_type": "BOTAŞ",
            "psl_level": "PSL2"
        }
        excel_buf = ExcelExporter.export_erw_geometry_report(project_info, res_x52, pipe_info, lang="tr")
        self.assertIsNotNone(excel_buf)
        wb = openpyxl.load_workbook(excel_buf, data_only=True)
        ws = wb.active
        self.assertEqual(ws.title, "ERW İmalat & Yassıltma")
        all_text = " ".join(str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None)
        self.assertIn("ERW & HFW BORU İMALAT GEOMETRİSİ", all_text)
        self.assertIn("SKELP SIZING", all_text)
        self.assertIn("FLASH TRIMMING", all_text)
        self.assertIn("FLATTENING TEST", all_text)
        self.assertIn("NORMALİZASYON", all_text)
        self.assertIn("HAZIRLAYAN", all_text)

        # 5. API Endpoint /api/export-erw-excel Test
        resp_excel = self.client.post("/api/export-erw-excel", json={
            "project_info": project_info,
            "erw_data": {
                "d_mm": 323.9,
                "t_mm": 9.53,
                "material_grade": "X52",
                "pipe_length_m": 12.0
            },
            "pipe_info": pipe_info,
            "lang": "tr"
        })
        self.assertEqual(resp_excel.status_code, 200)
        self.assertEqual(
            resp_excel.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertIn("attachment; filename=", resp_excel.headers["content-disposition"])

    def test_83_bevel_and_end_prep_verification(self):
        """Pipe End Geometry, Bevel Angle, Root Face, Squareness, Ovality & Excel Exporter Verification."""
        import openpyxl
        from core.bevel_engine import BevelEngine
        from core.excel_exporter import ExcelExporter

        # 1. Nominal Calculation Verification (48" X65 BOTAŞ)
        res_nom = BevelEngine.calculate_bevel_geometry(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            material_grade="X65",
            standard_code="BOTAŞ"
        )
        self.assertEqual(res_nom["bevel_angle_deg"], 30.0)
        self.assertEqual(res_nom["bevel_angle_min_deg"], 30.0)
        self.assertEqual(res_nom["bevel_angle_max_deg"], 35.0)
        self.assertEqual(res_nom["root_face_mm"], 1.60)
        self.assertEqual(res_nom["root_face_min_mm"], 0.80)
        self.assertEqual(res_nom["root_face_max_mm"], 2.40)
        self.assertAlmostEqual(res_nom["bevel_depth_mm"], 12.70, places=2)
        self.assertAlmostEqual(res_nom["axial_cut_width_mm"], 12.70 * 0.57735, places=1)
        self.assertEqual(res_nom["included_groove_angle_deg"], 60.0)
        self.assertEqual(res_nom["squareness_max_limit_mm"], 1.60)
        self.assertEqual(res_nom["end_ovality_max_limit_mm"], 3.50)
        self.assertEqual(res_nom["end_dia_min_allowed_mm"], 1217.40)
        self.assertEqual(res_nom["end_dia_max_allowed_mm"], 1220.60)

        # 2. Compliant Actual Inspection Evaluation
        res_pass = BevelEngine.calculate_bevel_geometry(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            bevel_angle_actual=32.5,
            root_face_actual=1.55,
            out_of_squareness_actual=0.75,
            end_diameter_min_actual=1218.5,
            end_diameter_max_actual=1220.0
        )
        self.assertTrue(res_pass["is_compliant"])
        self.assertEqual(res_pass["verdict"], "APPROVED (UYGUN / KABUL)")
        self.assertTrue(all(c["status"] == "PASS" for c in res_pass["checks"]))

        # 3. Non-Compliant Inspection Evaluation (Bevel angle too low < 30° & Squareness exceeded > 1.6 mm)
        res_fail = BevelEngine.calculate_bevel_geometry(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            bevel_angle_actual=27.5,      # Under 30.0°
            root_face_actual=2.80,       # Over 2.40 mm
            out_of_squareness_actual=2.1 # Over 1.60 mm
        )
        self.assertFalse(res_fail["is_compliant"])
        self.assertEqual(res_fail["verdict"], "REJECTED (RED)")
        failed_params = [c["parameter"] for c in res_fail["checks"] if c["status"] == "FAIL"]
        self.assertEqual(len(failed_params), 3)

        # 4. API Endpoint /api/bevel-calc Test
        resp_calc = self.client.post("/api/bevel-calc", json={
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "bevel_angle_actual": 31.0,
            "root_face_actual": 1.60,
            "out_of_squareness_actual": 0.50
        })
        self.assertEqual(resp_calc.status_code, 200)
        data_calc = resp_calc.json()
        self.assertEqual(data_calc["status"], "success")
        self.assertTrue(data_calc["data"]["is_compliant"])
        self.assertEqual(data_calc["data"]["bevel_depth_mm"], 12.70)

        # 5. Corporate Excel Exporter Direct Test
        project_info = {
            "project_name": "Trans-Anadolu Doğalgaz Boru Hattı",
            "project_no": "TANAP-BEVEL-2026",
            "client": "BOTAŞ A.Ş.",
            "contractor": "Borusan Mannesmann Boru A.Ş.",
            "standard": "API 5L PSL2 & BOTAŞ",
            "revision_date": "2026-10-09"
        }
        pipe_info = {
            "diameter_inch": '48"',
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "standard_type": "BOTAŞ",
            "psl_level": "PSL2"
        }
        excel_buf = ExcelExporter.export_bevel_geometry_report(project_info, res_pass, pipe_info, lang="tr")
        self.assertIsNotNone(excel_buf)
        wb = openpyxl.load_workbook(excel_buf, data_only=True)
        ws = wb.active
        self.assertEqual(ws.title, "Kaynak Ağzı & Uç Geometrisi")
        all_text = " ".join(str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None)
        self.assertIn("API 5L / BOTAŞ BORU UÇ GEOMETRİSİ", all_text)
        self.assertIn("ALIN KAYNAK AĞZI & KÖK YÜZEYİ DETAYLARI", all_text)
        self.assertIn("BORU UCU DİKLİKTEN SAPMA KONTROLÜ", all_text)
        self.assertIn("OVALİTE", all_text)
        self.assertIn("İÇ TALAŞ KALDIRMA", all_text)
        self.assertIn("HAZIRLAYAN", all_text)

        # 6. API Endpoint /api/export-bevel-excel Test
        resp_excel = self.client.post("/api/export-bevel-excel", json={
            "project_info": project_info,
            "bevel_data": {
                "diameter_mm": 1219.0,
                "wall_thickness_mm": 14.30,
                "bevel_angle_actual": 32.0,
                "root_face_actual": 1.60,
                "out_of_squareness_actual": 0.80
            },
            "pipe_info": pipe_info,
            "lang": "tr"
        })
        self.assertEqual(resp_excel.status_code, 200)
        self.assertEqual(
            resp_excel.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertIn("attachment; filename=", resp_excel.headers["content-disposition"])

    def test_83b_bevel_input_domain_enforcement(self):
        """Out-of-domain bevel geometry inputs must fail fast instead of being silently clamped."""
        from core.bevel_engine import BevelEngine
        bad_kwargs = [
            {"diameter_mm": -100.0},
            {"diameter_mm": 0.0},
            {"wall_thickness_mm": -5.0},
            {"pipe_length_m": 0.0},
        ]
        for kw in bad_kwargs:
            with self.assertRaises(ValueError, msg=str(kw)):
                BevelEngine.calculate_bevel_geometry(
                    **{**{"diameter_mm": 1219.0, "wall_thickness_mm": 14.30}, **kw}
                )

        # API layer must reject the same inputs with 422 (Pydantic bounds).
        base_payload = {
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "bevel_angle_actual": 31.0,
            "root_face_actual": 1.60,
            "out_of_squareness_actual": 0.50,
        }
        for key, bad in (("diameter_mm", -100.0), ("wall_thickness_mm", -5.0),
                         ("pipe_length_m", 0.0)):
            payload = dict(base_payload, **{key: bad})
            r = self.client.post('/api/bevel-calc', json=payload)
            self.assertEqual(r.status_code, 422, msg=key)
        r_ok = self.client.post('/api/bevel-calc', json=base_payload)
        self.assertEqual(r_ok.status_code, 200)

    def test_84_straightness_and_end_camber_verification(self):
        """
        Tests API Spec 5L Clause 9.11.3 & Table 12 and BOTAŞ Clauses 5.5 & 8.1.2.4
        straightness, full-length sweep/camber, and 1.0 m end straightness verification engine,
        API calculation endpoints, and corporate Excel export.
        """
        from core.straightness_engine import StraightnessEngine
        from core.excel_exporter import ExcelExporter
        import openpyxl

        # 1. BOTAŞ Limits Calculation (12.0 m pipe)
        # BOTAŞ 5120 R7 5.5: Total deviation <= 0.10% * L = 12.00 mm
        # BOTAŞ 8.1.2.4: 1.0 m end deviation <= 3.00 mm
        res_botas = StraightnessEngine.calculate_straightness(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            pipe_length_m=12.0,
            standard_code="BOTAŞ"
        )
        self.assertEqual(res_botas["total_straightness_max_limit_mm"], 12.00)
        self.assertEqual(res_botas["total_straightness_ratio_pct"], 0.10)
        self.assertEqual(res_botas["end_straightness_max_limit_mm"], 3.00)
        self.assertTrue(res_botas["is_botas"])
        self.assertEqual(res_botas["verdict"], "NOMINAL (DENETİME HAZIR)")
        self.assertEqual(len(res_botas["stations"]), 7)

        # 2. API 5L Limits Calculation (12.0 m pipe)
        # API 5L 9.11.3.1: Total deviation <= 0.20% * L = 24.00 mm
        # API 5L 9.11.3.2: 1.0 m end deviation <= 4.00 mm
        res_api = StraightnessEngine.calculate_straightness(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            pipe_length_m=12.0,
            standard_code="API 5L"
        )
        self.assertEqual(res_api["total_straightness_max_limit_mm"], 24.00)
        self.assertEqual(res_api["total_straightness_ratio_pct"], 0.20)
        self.assertEqual(res_api["end_straightness_max_limit_mm"], 4.00)
        self.assertFalse(res_api["is_botas"])

        # 3. Actual Measurements PASS Case
        res_pass = StraightnessEngine.calculate_straightness(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            pipe_length_m=12.0,
            standard_code="BOTAŞ",
            total_straightness_actual_mm=11.2,
            end_straightness_left_actual_mm=1.5,
            end_straightness_right_actual_mm=2.0
        )
        self.assertTrue(res_pass["is_compliant"])
        self.assertEqual(res_pass["verdict"], "UYGUN (KABUL / PASS)")
        for chk in res_pass["checks"]:
            self.assertEqual(chk["status"], "PASS")

        # 4. Actual Measurements FAIL Cases
        # Total sweep exceeds 12.0 mm
        res_fail_tot = StraightnessEngine.calculate_straightness(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            pipe_length_m=12.0,
            standard_code="BOTAŞ",
            total_straightness_actual_mm=19.5,
            end_straightness_left_actual_mm=1.5,
            end_straightness_right_actual_mm=2.0
        )
        self.assertFalse(res_fail_tot["is_compliant"])
        self.assertEqual(res_fail_tot["verdict"], "RED (UYGUNSUZ / REJECT)")
        self.assertEqual(res_fail_tot["checks"][0]["status"], "FAIL")

        # End chord exceeds 3.0 mm
        res_fail_end = StraightnessEngine.calculate_straightness(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            pipe_length_m=12.0,
            standard_code="BOTAŞ",
            total_straightness_actual_mm=12.0,
            end_straightness_left_actual_mm=3.6,
            end_straightness_right_actual_mm=1.8
        )
        self.assertFalse(res_fail_end["is_compliant"])
        self.assertEqual(res_fail_end["verdict"], "RED (UYGUNSUZ / REJECT)")
        self.assertEqual(res_fail_end["checks"][1]["status"], "FAIL")

        # 5. API Endpoint /api/straightness-calc Test
        resp_calc = self.client.post("/api/straightness-calc", json={
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "pipe_length_m": 12.0,
            "standard_code": "BOTAŞ",
            "total_straightness_actual_mm": 9.5,
            "end_straightness_left_actual_mm": 1.2,
            "end_straightness_right_actual_mm": 1.5
        })
        self.assertEqual(resp_calc.status_code, 200)
        data_calc = resp_calc.json()
        self.assertEqual(data_calc["status"], "success")
        self.assertTrue(data_calc["data"]["is_compliant"])
        self.assertEqual(data_calc["data"]["total_straightness_max_limit_mm"], 12.0)

        # 6. Corporate Excel Exporter Direct Test
        project_info = {
            "project_name": "BOTAŞ Batı Karadeniz Doğalgaz Boru Hattı",
            "project_no": "STR-BOTAS-2026-001"
        }
        pipe_info = {
            "diameter_inch": "48\"",
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "standard_type": "BOTAŞ",
            "pipe_length_m": 12.0
        }
        excel_buf = ExcelExporter.export_straightness_report(project_info, res_pass, pipe_info, lang="tr")
        self.assertIsNotNone(excel_buf)
        wb = openpyxl.load_workbook(excel_buf, data_only=True)
        ws = wb.active
        self.assertEqual(ws.title, "Düzlük & Sapma Raporu")
        all_text = " ".join(str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None)
        self.assertIn("API SPEC 5L & BOTAŞ BORU DÜZLÜK VE UÇ SAPMASI DOĞRULAMA RAPORU", all_text)
        self.assertIn("DÜZLÜK KABUL KRİTERLERİ", all_text)
        self.assertIn("BOYUNA LAZER / TEL ÖLÇÜM İSTASYONLARI", all_text)
        self.assertIn("NİHAİ KALİTE GÜVENCE DEĞERLENDİRMESİ", all_text)
        self.assertIn("UYGUN (KABUL / PASS)", all_text)
        self.assertIn("HAZIRLAYAN", all_text)

        # 7. API Endpoint /api/export-straightness-excel Test
        resp_excel = self.client.post("/api/export-straightness-excel", json={
            "project_info": project_info,
            "straightness_data": {
                "diameter_mm": 1219.0,
                "wall_thickness_mm": 14.30,
                "pipe_length_m": 12.0,
                "total_straightness_actual_mm": 10.0,
                "end_straightness_left_actual_mm": 1.2,
                "end_straightness_right_actual_mm": 1.4
            },
            "pipe_info": pipe_info,
            "lang": "tr"
        })
        self.assertEqual(resp_excel.status_code, 200)
        self.assertEqual(
            resp_excel.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertIn("attachment; filename=", resp_excel.headers["content-disposition"])

    def test_84b_straightness_input_domain_enforcement(self):
        """Out-of-domain straightness geometry must fail fast instead of being silently clamped."""
        from core.straightness_engine import StraightnessEngine
        bad_kwargs = [
            {"diameter_mm": -100.0},
            {"wall_thickness_mm": -5.0},
            {"pipe_length_m": -5.0},
            {"pipe_length_m": 0.0},
        ]
        for kw in bad_kwargs:
            with self.assertRaises(ValueError, msg=str(kw)):
                StraightnessEngine.calculate_straightness(
                    **{**{"diameter_mm": 1219.0, "wall_thickness_mm": 14.30,
                          "pipe_length_m": 12.0}, **kw}
                )

        # Short pup: true BOTAŞ limit is ratio x real L (no clamping).
        res_pup = StraightnessEngine.calculate_straightness(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            pipe_length_m=2.0,
            standard_code="BOTAŞ",
            total_straightness_actual_mm=2.5,
            end_straightness_left_actual_mm=1.0,
            end_straightness_right_actual_mm=1.0
        )
        self.assertEqual(res_pup["total_straightness_max_limit_mm"], 2.0)
        self.assertFalse(res_pup["is_compliant"])
        self.assertEqual(res_pup["verdict"], "RED (UYGUNSUZ / REJECT)")

        # API layer must reject the same inputs with 422 (Pydantic bounds).
        base_payload = {
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "pipe_length_m": 12.0,
            "standard_code": "BOTAŞ",
            "total_straightness_actual_mm": 9.5,
            "end_straightness_left_actual_mm": 1.2,
            "end_straightness_right_actual_mm": 1.5,
        }
        for key, bad in (("pipe_length_m", -5.0), ("pipe_length_m", 0.0),
                         ("diameter_mm", -100.0), ("wall_thickness_mm", -5.0)):
            payload = dict(base_payload, **{key: bad})
            r = self.client.post('/api/straightness-calc', json=payload)
            self.assertEqual(r.status_code, 422, msg=key)
        r_ok = self.client.post('/api/straightness-calc', json=base_payload)
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.json()["data"]["total_straightness_max_limit_mm"], 12.0)

    def test_85_wall_thickness_underflow_and_derating_verification(self):
        """
        Tests API Spec 5L Table 11 & ASME B31.8 Section 841.1 wall thickness
        underflow (minus tolerance), Barlow design pressure derating, hydro stress jump,
        mass variance, API calculation endpoints, and corporate Excel export.
        """
        from core.derating_engine import DeratingEngine
        from core.excel_exporter import ExcelExporter
        import openpyxl

        # 1. Tolerance Lookups (API 5L Table 11 & BOTAŞ 8.1.2.4)
        tols_botas_thick = DeratingEngine.get_wall_thickness_tolerances(1219.0, 16.0, "SAWH", is_botas=True)
        self.assertEqual(tols_botas_thick["tol_neg_mm"], -0.15)
        self.assertEqual(tols_botas_thick["tol_pos_mm"], 1.5)
        self.assertEqual(tols_botas_thick["tol_pos_pct"], 9.375)
        self.assertEqual(tols_botas_thick["t_min_allowed_mm"], 15.85)
        self.assertEqual(tols_botas_thick["t_max_allowed_mm"], 17.5)

        tols_botas_standard = DeratingEngine.get_wall_thickness_tolerances(1219.0, 14.30, "SAWH", is_botas=True)
        self.assertEqual(tols_botas_standard["tol_neg_mm"], -0.15)
        self.assertEqual(tols_botas_standard["tol_pos_pct"], 10.0)
        self.assertEqual(tols_botas_standard["t_min_allowed_mm"], 14.15)
        self.assertEqual(tols_botas_standard["t_max_allowed_mm"], 15.73)

        tols_smls = DeratingEngine.get_wall_thickness_tolerances(508.0, 12.70, "SMLS", is_botas=False)
        self.assertEqual(tols_smls["tol_neg_pct"], -12.5)

        # 2. Calculation of Nominal Derating (48" x 14.30 mm, Grade X65)
        res = DeratingEngine.calculate_derating(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            material_grade="X65",
            manufacturing_process="SAWH",
            standard_code="BOTAŞ",
            design_factor_f=0.72,
            corrosion_allowance_mm=0.0
        )
        self.assertEqual(res["t_min_allowed_mm"], 14.15)
        self.assertAlmostEqual(res["p_des_nom_bar"], 76.02, places=1)
        self.assertAlmostEqual(res["p_des_min_bar"], 75.22, places=1)
        self.assertAlmostEqual(res["delta_p_des_bar"], 0.80, places=1)
        self.assertAlmostEqual(res["derating_loss_pct"], 1.05, places=1)
        self.assertGreater(res["hydro_stress_jump_pct"], 0.5)
        self.assertEqual(res["verdict"], "NOMINAL (DENETİME HAZIR)")

        # 3. Actual Thickness PASS Case
        res_pass = DeratingEngine.calculate_derating(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            material_grade="X65",
            actual_measured_thickness_mm=14.20
        )
        self.assertTrue(res_pass["is_compliant"])
        self.assertEqual(res_pass["verdict"], "UYGUN (KABUL / PASS)")

        # 4. Actual Thickness FAIL Case (under minimum tolerance 14.15 mm)
        res_fail = DeratingEngine.calculate_derating(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            material_grade="X65",
            actual_measured_thickness_mm=12.20
        )
        self.assertFalse(res_fail["is_compliant"])
        self.assertEqual(res_fail["verdict"], "RED (UYGUNSUZ / REJECT)")
        self.assertEqual(res_fail["checks"][0]["status"], "FAIL")

        # 5. API Endpoint /api/derating-calc Test
        resp_calc = self.client.post("/api/derating-calc", json={
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "standard_code": "BOTAŞ",
            "design_factor_f": 0.72,
            "actual_measured_thickness_mm": 13.90
        })
        self.assertEqual(resp_calc.status_code, 200)
        data_calc = resp_calc.json()
        self.assertEqual(data_calc["status"], "success")
        self.assertFalse(data_calc["data"]["is_compliant"])
        self.assertEqual(data_calc["data"]["verdict"], "RED (UYGUNSUZ / REJECT)")
        self.assertAlmostEqual(data_calc["data"]["t_min_allowed_mm"], 14.15, places=2)

        # 6. Corporate Excel Exporter Direct Test
        project_info = {
            "project_name": "BOTAŞ Ege Doğalgaz İletim Hattı",
            "project_no": "DERATING-BOTAS-2026-001"
        }
        pipe_info = {
            "diameter_inch": "48\"",
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "standard_type": "BOTAŞ"
        }
        excel_buf = ExcelExporter.export_derating_report(project_info, res_pass, pipe_info, lang="tr")
        self.assertIsNotNone(excel_buf)
        wb = openpyxl.load_workbook(excel_buf, data_only=True)
        ws = wb.active
        self.assertEqual(ws.title, "Et Kalınlığı İndirgeme Raporu")
        all_text = " ".join(str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None)
        self.assertIn("API SPEC 5L & ASME B31.8 ET KALINLIĞI TOLERANS ALTI", all_text)
        self.assertIn("ET KALINLIĞI İMALAT TOLERANSLARI", all_text)
        self.assertIn("BARLOW TASARIM BASINCI VE GÜVENLİK MARJI İNDİRGEMESİ", all_text)
        self.assertIn("FABRİKA HİDROSTATİK TEST GERİLME SIÇRAMASI", all_text)
        self.assertIn("ÇELİK KÜTLESİ VE AĞIRLIK DEĞİŞİMİ", all_text)
        self.assertIn("HAZIRLAYAN", all_text)

        # 7. API Endpoint /api/export-derating-excel Test
        resp_excel = self.client.post("/api/export-derating-excel", json={
            "project_info": project_info,
            "derating_data": {
                "diameter_mm": 1219.0,
                "wall_thickness_mm": 14.30,
                "actual_measured_thickness_mm": 13.90
            },
            "pipe_info": pipe_info,
            "lang": "tr"
        })
        self.assertEqual(resp_excel.status_code, 200)
        self.assertEqual(
            resp_excel.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertIn("attachment; filename=", resp_excel.headers["content-disposition"])

    def test_85b_derating_input_domain_enforcement(self):
        """Out-of-domain derating inputs must fail fast instead of being silently clamped."""
        from core.derating_engine import DeratingEngine
        bad_kwargs = [
            {"diameter_mm": -100.0},
            {"diameter_mm": 0.0},
            {"wall_thickness_mm": -5.0},
            {"design_factor_f": 72.0},
            {"corrosion_allowance_mm": -1.0},
            {"pipe_length_m": 0.0},
            {"actual_measured_thickness_mm": -2.0},
        ]
        for kw in bad_kwargs:
            with self.assertRaises(ValueError, msg=str(kw)):
                DeratingEngine.calculate_derating(
                    **{**{"diameter_mm": 1219.0, "wall_thickness_mm": 14.30}, **kw}
                )

        # API layer must reject the same inputs with 422 (Pydantic bounds).
        base_payload = {
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "standard_code": "BOTAŞ",
            "design_factor_f": 0.72,
        }
        for key, bad in (("diameter_mm", -100.0), ("wall_thickness_mm", -5.0),
                         ("design_factor_f", 72.0), ("pipe_length_m", 0.0)):
            payload = dict(base_payload, **{key: bad})
            r = self.client.post('/api/derating-calc', json=payload)
            self.assertEqual(r.status_code, 422, msg=key)
        r_ok = self.client.post('/api/derating-calc', json=base_payload)
        self.assertEqual(r_ok.status_code, 200)

    def test_86_matrix_pdf_export_verification(self):
        """
        Tests API Spec 5L 47th Ed. & BOTAŞ Quality Assurance, Factory Acceptance
        and Dimensional Tolerances Matrix publication-grade Landscape A4 PDF export
        generation, NumberedCanvas page numbering, and FastAPI endpoint.
        """
        from core.pdf_exporter import PDFExporter
        import io
        import pypdf

        # 1. Direct PDF Generation Test
        project_info = {
            "project_name": "BOTAŞ Anadolu Doğal Gaz Boru Hattı",
            "project_no": "PRJ-BOTAS-2026-PDF",
            "revision": "Rev. 1",
            "standard": "BOTAŞ Şartnamesi & API Spec 5L"
        }
        calc_resp = self.client.post("/api/calculate", json={
            "pipes": [
                {
                    "diameter_inch": "48\"",
                    "diameter_mm": 1219.0,
                    "wall_thickness_mm": 14.30,
                    "material_grade": "X65",
                    "manufacturing_process": "SAWH",
                    "standard_type": "BOTAŞ",
                    "design_factor_str": "0.72 (Hat)",
                    "design_pressure_bar": 75.0
                },
                {
                    "diameter_inch": "48\"",
                    "diameter_mm": 1219.0,
                    "wall_thickness_mm": 17.15,
                    "material_grade": "X65",
                    "manufacturing_process": "SAWH",
                    "standard_type": "BOTAŞ",
                    "design_factor_str": "0.60 (Hat)",
                    "design_pressure_bar": 75.0
                }
            ],
            "standard_type": "BOTAŞ"
        })
        self.assertEqual(calc_resp.status_code, 200)
        pipes_data = calc_resp.json()["data"]
        self.assertEqual(len(pipes_data), 2)

        pdf_buf = PDFExporter.export_matrix_pdf(project_info, pipes_data, lang="tr")
        self.assertIsNotNone(pdf_buf)
        pdf_bytes = pdf_buf.getvalue()
        self.assertGreater(len(pdf_bytes), 20000)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        self.assertGreaterEqual(len(reader.pages), 1)
        self.assertAlmostEqual(float(reader.pages[0].mediabox.width), 841.89, places=1)
        self.assertAlmostEqual(float(reader.pages[0].mediabox.height), 595.28, places=1)

        # 1b. Matrix PDF content completeness: frequency section + extended rows
        pdf_text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
        for probe in ("TEST FREKANSI", "DWTT", "Mandrel", "Misalignment", "Sertlik",
                      "Flattening", "Hidrostatik Test Alt", "SMYS"):
            self.assertIn(probe, pdf_text)
        # BOTAŞ straightness row must use the tightened 0.10% limit (12 m default)
        self.assertIn("12.00 mm", pdf_text)

        # 2. API Endpoint /api/export-matrix-pdf Test
        resp_pdf_api = self.client.post("/api/export-matrix-pdf", json={
            "project_info": project_info,
            "pipes": [
                {
                    "diameter_inch": "48\"",
                    "diameter_mm": 1219.0,
                    "wall_thickness_mm": 14.30,
                    "material_grade": "X65",
                    "manufacturing_process": "SAWH",
                    "standard_type": "BOTAŞ",
                    "design_factor_str": "0.72 (Hat)",
                    "design_pressure_bar": 75.0
                }
            ],
            "lang": "tr"
        })
        self.assertEqual(resp_pdf_api.status_code, 200)
        self.assertEqual(resp_pdf_api.headers["content-type"], "application/pdf")
        self.assertIn("Boru_Kalite_Guvence_Kabul_Matrisi_", resp_pdf_api.headers["content-disposition"])
        self.assertGreater(len(resp_pdf_api.content), 20000)
        self.assertTrue(resp_pdf_api.content.startswith(b"%PDF-"))

    def test_wall_thickness_tolerance_parity_and_botas_hydro_factor(self):
        from core.derating_engine import DeratingEngine
        from core.pipe_qaqc_engine import PipeQAQCEngine
        from core.wall_thickness_engine import WallThicknessEngine

        cases = [
            ("SAWH", 4.0),
            ("SAWH", 10.0),
            ("SAWH", 16.0),
            ("SAWH", 23.80),
            ("SAWH", 25.0),
            ("SMLS", 3.5),
            ("SMLS", 12.70),
            ("SMLS", 26.0),
        ]
        for proc, wall_t in cases:
            for is_botas in (False, True):
                std = "BOTAŞ" if is_botas else "API 5L"
                shared = WallThicknessEngine.compute_wall_thickness_tolerances(wall_t, proc, is_botas=is_botas)
                der = DeratingEngine.get_wall_thickness_tolerances(1219.0, wall_t, proc, is_botas=is_botas)
                qaqc = PipeQAQCEngine.calculate_pipe_qc(
                    diameter_inch='48"',
                    diameter_mm=1219.0,
                    wall_thickness_mm=wall_t,
                    material_grade="X65",
                    manufacturing_process=proc,
                    standard_type=std,
                )
                wt_tol = qaqc["wall_thickness_tolerance"]
                self.assertEqual(der["t_min_allowed_mm"], shared["t_min_allowed_mm"])
                self.assertEqual(der["t_max_allowed_mm"], shared["t_max_allowed_mm"])
                self.assertEqual(wt_tol["min_mm"], round(shared["t_min_allowed_mm"], 2))
                self.assertEqual(wt_tol["max_mm"], round(shared["t_max_allowed_mm"], 2))

        res_reject = DeratingEngine.calculate_derating(
            diameter_mm=1219.0,
            wall_thickness_mm=23.80,
            manufacturing_process="SAWH",
            standard_code="API 5L",
            actual_measured_thickness_mm=22.00,
        )
        self.assertFalse(res_reject["is_compliant"])
        self.assertEqual(res_reject["t_min_allowed_mm"], 22.3)
        self.assertEqual(res_reject["t_max_allowed_mm"], 25.3)

        res_hydro = DeratingEngine.calculate_derating(
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            material_grade="X65",
            standard_code="BOTAŞ",
        )
        self.assertGreaterEqual(res_hydro["hydro_smys_nom_pct"], 99.9)
        self.assertGreater(res_hydro["hydro_smys_min_pct"], 100.0)
        self.assertTrue(res_hydro["is_hydro_stress_critical"])
        self.assertEqual(res_hydro["checks"][1]["status"], "WARNING")

    def test_wall_thickness_no_global_table_mutation_and_tolerance_fallback(self):
        from core.database import ASME_B36_10_TABLE
        from core.wall_thickness_engine import WallThicknessEngine

        before = list(ASME_B36_10_TABLE["48"])
        res_high = WallThicknessEngine.calculate_wall_thickness(
            diameter_inch='48"',
            material_grade="X65",
            design_pressure_bar=180.0,
            design_factor_f=0.72,
            standard_code="ASME B31.8",
            apply_negative_tolerance=True,
        )
        calc_high = res_high["calculation_results"]
        self.assertEqual(ASME_B36_10_TABLE["48"], before)
        self.assertTrue(calc_high["is_nominal_sufficient"])
        self.assertGreaterEqual(calc_high["negative_tolerance_min_mm"], calc_high["t_required_asme_b31_8_mm"])

        res_tol = WallThicknessEngine.calculate_wall_thickness(
            diameter_inch='48"',
            material_grade="X65",
            design_pressure_bar=160.0,
            design_factor_f=0.72,
            standard_code="ASME B31.8",
            apply_negative_tolerance=True,
            manual_negative_tolerance_percent=12.5,
        )
        calc_tol = res_tol["calculation_results"]
        self.assertEqual(ASME_B36_10_TABLE["48"], before)
        self.assertTrue(calc_tol["is_nominal_sufficient"])
        self.assertGreaterEqual(calc_tol["negative_tolerance_min_mm"], calc_tol["t_required_asme_b31_8_mm"])

    def test_project_metadata_form_hydration_wiring(self):
        import os

        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "static", "js", "app.js"), encoding="utf-8") as f:
            js = f.read()
        with open(os.path.join(root, "templates", "index.html"), encoding="utf-8") as f:
            html = f.read()

        self.assertIn("function populateProjectMetadataForm()", js)
        self.assertGreaterEqual(js.count("populateProjectMetadataForm();"), 2)

        meta_ids = [
            "meta-project-name",
            "meta-project-no",
            "meta-line-name",
            "meta-client",
            "meta-prepared",
            "meta-checked",
            "meta-revision",
            "meta-date",
            "meta-heat-number",
            "meta-cert-number",
            "meta-quantity",
            "meta-order-number",
            "meta-inspection-company",
        ]
        for meta_id in meta_ids:
            self.assertIn(f'"{meta_id}"', js)
            self.assertIn(f'id="{meta_id}"', html)

    def test_tab5_add_detected_pipe_recalculates(self):
        import os

        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "static", "js", "app.js"), encoding="utf-8") as f:
            js = f.read()

        self.assertNotIn("renderProjectPipes", js)
        self.assertNotIn("updatePipeTabs", js)
        start = js.index('btnAddPipe.addEventListener("click", async () => {')
        end = js.index("if (btnExportExcel) {", start)
        handler = js[start:end]
        self.assertIn("await calculateAndRenderAll();", handler)
        self.assertIn("btnAddPipe.disabled = true;", handler)
        self.assertIn("btnAddPipe.disabled = false;", handler)

    def test_large_diameter_api5l_mtc_edge_inputs_and_export_400(self):
        resp_ref = self.client.get(
            "/api/itp/reference-frequencies?diameter_mm=1524&wall_thickness_mm=15.88&standard_type=API"
        )
        self.assertEqual(resp_ref.status_code, 200)

        resp_d60 = self.client.post("/api/verify", json={
            "pipe_config": {
                "diameter_inch": '60"',
                "diameter_mm": 1524.0,
                "wall_thickness_mm": 15.88,
                "material_grade": "X65",
                "standard_type": "API 5L",
            },
            "actual_data": {
                "diameter_end_actual": 1524.0,
                "diameter_body_actual": 1524.0,
            },
        })
        self.assertEqual(resp_d60.status_code, 200)

        resp_comma = self.client.post("/api/verify", json={
            "pipe_config": {
                "diameter_inch": '48"',
                "diameter_mm": 1219.0,
                "wall_thickness_mm": 14.30,
                "material_grade": "X65",
                "standard_type": "API 5L",
            },
            "actual_data": {
                "C": "",
                "yield_strength_actual": "485,5",
            },
        })
        self.assertEqual(resp_comma.status_code, 200)
        yield_checks = [
            c for c in resp_comma.json()["verification"]["checks"]
            if "Akma" in c["parameter"]
        ]
        self.assertTrue(any("485.5" in str(c["actual_value"]) for c in yield_checks))

        resp_bad_c = self.client.post("/api/verify", json={
            "pipe_config": {
                "diameter_inch": '48"',
                "diameter_mm": 1219.0,
                "wall_thickness_mm": 14.30,
                "material_grade": "X65",
                "standard_type": "API 5L",
            },
            "actual_data": {"C": "invalid"},
        })
        self.assertEqual(resp_bad_c.status_code, 400)

        resp_bevel = self.client.post("/api/export-bevel-excel", json={
            "bevel_data": {"diameter_mm": -100}
        })
        self.assertEqual(resp_bevel.status_code, 400)

        resp_derating = self.client.post("/api/export-derating-excel", json={
            "derating_data": {"design_factor_f": 72}
        })
        self.assertEqual(resp_derating.status_code, 400)

    def test_matrix_pdf_xml_escaping_and_updater_url_validation(self):
        import os

        from core.pdf_exporter import PDFExporter
        from core.updater import _safe_github_release_url

        pipe = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"',
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            material_grade="X65",
            manufacturing_process="SAWH",
            standard_type="BOTAŞ",
        )
        pipe["input_summary"]["design_factor_str"] = "0.72 & <a href='http://evil'>x</a>"
        pdf_buf = PDFExporter.export_matrix_pdf(
            project_info={
                "project_name": "Oil & Gas <Pipeline> & Test",
                "project_no": "P&1 <script>",
                "revision": "Rev. 0 & 1",
                "standard": "BOTAŞ & API 5L",
            },
            pipes_data=[pipe],
            lang="tr",
        )
        pdf_bytes = pdf_buf.getvalue()
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        self.assertGreater(len(pdf_bytes), 5000)

        self.assertEqual(
            _safe_github_release_url("https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/tag/v2.16.0"),
            "https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/tag/v2.16.0",
        )
        self.assertIsNone(_safe_github_release_url("javascript:alert(1)"))
        self.assertIsNone(_safe_github_release_url("http://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/tag/v2.16.0"))
        self.assertIsNone(_safe_github_release_url("https://evil.example/SLedgehammer-dev12/API-5L-Pipe/releases/tag/v2.16.0"))

        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "static", "js", "app.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("esc(data.latest_version)", js)
        self.assertIn('rel="noopener noreferrer"', js)

    def test_hidden_tab_lazy_visualizers_and_inplace_column_highlight(self):
        import os

        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "static", "js", "app.js"), encoding="utf-8") as f:
            js = f.read()
        with open(os.path.join(root, "templates", "index.html"), encoding="utf-8") as f:
            html = f.read()

        self.assertIn("let schematicDirty = false;", js)
        self.assertIn("let testPlanDirty = false;", js)
        self.assertIn("function highlightActivePipeColumn(idx)", js)
        self.assertIn("highlightActivePipeColumn(idx);", js)
        self.assertIn("function updateVisualizers(pipeData, force = false)", js)
        self.assertIn("async function loadTestPlan(force = false)", js)
        self.assertIn("schematicDirty", html)
        self.assertIn("testPlanDirty", html)

    def test_webgl_disposal_and_specimen_modal_timer_cleanup(self):
        import os

        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "static", "js", "specimen_visualizer_3d.js"), encoding="utf-8") as f:
            sp_js = f.read()
        with open(os.path.join(root, "static", "js", "pipe_visualizer_3d.js"), encoding="utf-8") as f:
            pv_js = f.read()
        with open(os.path.join(root, "static", "js", "app.js"), encoding="utf-8") as f:
            app_js = f.read()

        self.assertIn("obj.isMesh || obj.isLine || obj.isLineSegments", sp_js)
        self.assertIn("this.gridHelper", sp_js)
        self.assertIn("this.controls.dispose()", sp_js)
        self.assertIn("forceContextLoss()", sp_js)

        self.assertIn("this.onResizeBound", pv_js)
        self.assertIn("dispose()", pv_js)

        self.assertIn("let specimen3DInitTimer = null;", app_js)
        self.assertGreaterEqual(app_js.count("clearTimeout(specimen3DInitTimer);"), 2)

    def test_pipes_batch_cap_and_itp_norm_keyword_cache(self):
        from core.itp_audit_engine import ITPAuditEngine

        resp = self.client.post(
            "/api/calculate",
            json={"pipes": [{"diameter_inch": '48"', "wall_thickness_mm": 14.30}] * 101},
        )
        self.assertEqual(resp.status_code, 422)

        cache1 = ITPAuditEngine._get_norm_keywords()
        cache2 = ITPAuditEngine._get_norm_keywords()
        self.assertIs(cache1, cache2)
        self.assertIn("tensile_body", cache1)
        self.assertTrue(len(cache1["tensile_body"]) > 0)

    def test_report_template_markup_and_i18n_switcher(self):
        import os

        resp = self.client.post("/api/report-view", json={
            "project_info": {"project_name": "Markup Test"},
            "pipes": [{
                "diameter_inch": '48"',
                "diameter_mm": 1219.0,
                "wall_thickness_mm": 14.30,
                "material_grade": "X65",
                "manufacturing_process": "SAWH",
                "standard_type": "BOTAŞ",
            }],
            "lang": "tr",
        })
        self.assertEqual(resp.status_code, 200)
        html = resp.text
        inch_pos = html.index("ÇAP (inch)")
        mm_pos = html.index("<!-- Diameter Mm -->")
        self.assertIn("</tr>", html[inch_pos:mm_pos])
        after_table = html.split("</table>", 1)[1]
        self.assertNotIn('freq-col', after_table.split("<!-- API 5L Inspection & Test Plan", 1)[0])

        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "templates", "index.html"), encoding="utf-8") as f:
            idx_html = f.read()
        with open(os.path.join(root, "static", "js", "i18n.js"), encoding="utf-8") as f:
            i18n_js = f.read()
        with open(os.path.join(root, "static", "js", "app.js"), encoding="utf-8") as f:
            app_js = f.read()

        self.assertIn('id="btn-lang-tr"', idx_html)
        self.assertIn('id="btn-lang-en"', idx_html)
        self.assertIn("document.documentElement.lang = lang;", i18n_js)
        self.assertIn('btn.setAttribute("aria-pressed"', i18n_js)
        self.assertIn("if (calculatedPipes.length > 0) renderMatrixTable();", app_js)
        self.assertIn("if (!resp.ok) throw new Error(`HTTP ${resp.status}`);", app_js)

    def test_error_toasts_responsive_sticky_and_modal_a11y(self):
        import os

        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "templates", "index.html"), encoding="utf-8") as f:
            html = f.read()
        with open(os.path.join(root, "static", "js", "app.js"), encoding="utf-8") as f:
            app_js = f.read()
        with open(os.path.join(root, "static", "css", "style.css"), encoding="utf-8") as f:
            css = f.read()

        for modal_id in ("about-modal", "feedback-modal", "ocr-settings-modal", "add-pipe-modal", "itp-info-modal"):
            self.assertIn(f'id="{modal_id}" role="dialog" aria-modal="true"', html)
        self.assertIn("BOTAŞ otomatik doldurma hatası:", html)
        self.assertIn("çapı için BOTAŞ otomatik tablosu bulunamadı.", html)
        self.assertIn('e.key === "Escape"', app_js)
        self.assertIn("if (openModals.length > 0) return;", app_js)
        self.assertIn('showToast("Hesaplama hatası: "', app_js)
        self.assertIn("@media (min-width: 1024px)", css)

    def test_security_headers_middleware_and_deferred_threejs(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("x-frame-options"), "DENY")
        self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(resp.headers.get("referrer-policy"), "no-referrer")
        self.assertIn("frame-ancestors 'none'", resp.headers.get("content-security-policy", ""))
        self.assertIn('defer crossorigin="anonymous" src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"', resp.text)
        self.assertIn('defer crossorigin="anonymous" src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"', resp.text)

    def test_batch_mtc_template_and_multi_heat_verification(self):
        import io

        import openpyxl

        r_tpl = self.client.get("/api/verify-batch/template")
        self.assertEqual(r_tpl.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(r_tpl.content), data_only=True)
        headers = [c.value for c in next(wb.active.iter_rows(min_row=1, max_row=1))]
        self.assertIn("heat_number", headers)
        self.assertIn("C", headers)
        self.assertIn("yield_strength_actual", headers)

        csv_bytes = (
            "heat_number,pipe_no,C,yield_strength_actual,tensile_strength_actual\n"
            "H26-001,P-001,0.08,495,585\n"
            "H26-002,P-002,0.35,495,585\n"
        ).encode("utf-8")

        r_no_csrf = self.client.post(
            "/api/verify-batch",
            files={"file": ("mtc.csv", csv_bytes, "text/csv")},
            data={"pipe_config_json": '{"diameter_inch":"48\\"","diameter_mm":1219.0,"wall_thickness_mm":14.30,"material_grade":"X65","standard_type":"BOTAŞ"}'},
        )
        self.assertEqual(r_no_csrf.status_code, 403)

        r_ok = self.client.post(
            "/api/verify-batch",
            files={"file": ("mtc.csv", csv_bytes, "text/csv")},
            data={"pipe_config_json": '{"diameter_inch":"48\\"","diameter_mm":1219.0,"wall_thickness_mm":14.30,"material_grade":"X65","standard_type":"BOTAŞ"}'},
            headers={"X-CSRF-Token": _APP_CSRF_TOKEN},
        )
        self.assertEqual(r_ok.status_code, 200)
        batch = r_ok.json()["batch"]
        self.assertEqual(batch["total_rows"], 2)
        self.assertEqual(batch["accepted_count"], 1)
        self.assertEqual(batch["rejected_count"], 1)
        self.assertEqual(batch["lot_status"], "REJECTED")
        self.assertIn("Karbon (C %)", batch["rows"][1]["failed_parameters"])

    def test_annex_h_sour_service_chemistry_hardness_hic_ssc(self):
        cfg = {
            "diameter_inch": '48"',
            "diameter_mm": 1219.0,
            "wall_thickness_mm": 14.30,
            "material_grade": "X65",
            "manufacturing_process": "SAWH",
            "standard_type": "API 5L",
            "psl_level": "PSL2",
            "sour_service": True,
        }
        qc = PipeQAQCEngine.calculate_pipe_qc(**cfg)
        chem = qc["chemical_analysis"]
        self.assertLessEqual(chem["S_max"], 0.002)
        self.assertLessEqual(chem["P_max"], 0.020)
        self.assertLessEqual(chem["C_max"], 0.10)
        self.assertLessEqual(chem["CE_Pcm_max"], 0.22)
        self.assertEqual(qc["toughness_and_tests"]["hardness_test_max"], "250 HV10 (Annex H)")
        freq_names = [f["test"] for f in qc["test_frequency"]]
        self.assertTrue(any("HIC" in n for n in freq_names))
        self.assertTrue(any("SSC" in n for n in freq_names))

        ver_fail = PipeVerificationEngine.verify_pipe_test_results(cfg, {
            "hardness_actual": 265,
            "S": 0.005,
            "hic_clr_actual": 18.0,
        })
        self.assertEqual(ver_fail["overall_status"], "REJECTED")
        self.assertEqual(ver_fail["failed_count"], 3)

        ver_pass = PipeVerificationEngine.verify_pipe_test_results(cfg, {
            "hardness_actual": 240,
            "S": 0.0015,
            "hic_clr_actual": 8.0,
            "hic_ctr_actual": 2.0,
            "hic_csr_actual": 0.5,
            "ssc_result": "PASS",
        })
        self.assertEqual(ver_pass["overall_status"], "ACCEPTED")

    def test_annex_g_fracture_arrest_and_table22_temp_shift(self):
        sh_mpa = (75.0 / 10.0) * 1219.0 / (2.0 * 14.30)
        res_x65 = PipeQAQCEngine.compute_annex_g_fracture_arrest(
            1219.0, 14.30, sh_mpa, "X65", cvn_specified_j=60.0, width_ratio=1.0
        )
        self.assertGreaterEqual(res_x65["cvn_battelle_j"], 74.0)
        self.assertLessEqual(res_x65["cvn_battelle_j"], 76.0)
        self.assertGreaterEqual(res_x65["cvn_arrest_required_j"], 74.0)
        self.assertEqual(res_x65["subsize_temp_shift_c"], 0)
        self.assertFalse(res_x65["cvn_meets_arrest"])

        res_x80 = PipeQAQCEngine.compute_annex_g_fracture_arrest(
            1219.0, 14.30, 100.0, "X80", cvn_specified_j=90.0, width_ratio=1.0
        )
        self.assertGreaterEqual(res_x80["cvn_arrest_required_j"], 80.0)
        res_x80_high = PipeQAQCEngine.compute_annex_g_fracture_arrest(
            1219.0, 14.30, sh_mpa, "X80", cvn_specified_j=120.0, width_ratio=1.0
        )
        self.assertAlmostEqual(
            res_x80_high["cvn_arrest_required_j"],
            round(res_x80_high["cvn_battelle_j"] * 1.30, 1),
            delta=0.2,
        )

        self.assertEqual(PipeQAQCEngine.compute_annex_g_fracture_arrest(508.0, 10.0, 200.0, "X65", width_ratio=0.75)["subsize_temp_shift_c"], -3)
        self.assertEqual(PipeQAQCEngine.compute_annex_g_fracture_arrest(508.0, 10.0, 200.0, "X65", width_ratio=0.67)["subsize_temp_shift_c"], -4)
        self.assertEqual(PipeQAQCEngine.compute_annex_g_fracture_arrest(508.0, 10.0, 200.0, "X65", width_ratio=0.50)["subsize_temp_shift_c"], -11)

        qc = PipeQAQCEngine.calculate_pipe_qc(
            diameter_inch='48"',
            diameter_mm=1219.0,
            wall_thickness_mm=14.30,
            material_grade="X65",
            manufacturing_process="SAWH",
            standard_type="BOTAŞ",
            design_pressure_bar=75.0,
        )
        ws = qc["weights_and_safety"]
        self.assertIn("annex_g_cvn_arrest_j", ws)
        self.assertGreater(ws["annex_g_cvn_arrest_j"], 70.0)
        self.assertIn("Annex G", ws["fracture_control_asme_841_1_2"])
        self.assertIn("J", ws["fracture_control_asme_841_1_2"])


if __name__ == '__main__':
    unittest.main()







