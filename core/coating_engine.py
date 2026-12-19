"""3LPE / HDPE External Pipe Coating Design, Material Consumption & Factory QC Engine.

Conforms to:
- BOTAŞ 4-NGTL-0-GN-P-002-5410 R1 (External Three-Layer Polyethylene Coating)
- DIN 30670 (Polyethylene coatings of steel pipes and fittings - Normal & Reinforced)
- ISO 21809-1 (Petroleum and natural gas industries — External coatings for buried or submerged pipelines)
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

_DENSITY_FBE_KG_M3 = 1450.0
_DENSITY_ADH_KG_M3 = 930.0
_DENSITY_HDPE_KG_M3 = 950.0


_THICKNESS_TIERS_MM = {
    # Exact published per-standard 3LPE thickness tiers: (D<=114.3, <=273.1, <508.0, <812.8, >=812.8)
    "BOTAS_5410": (2.5, 2.7, 2.9, 3.0, 3.0),
    "DIN_30670_NN": (1.8, 2.0, 2.2, 2.5, 2.5),
    "DIN_30670_SV": (2.5, 2.7, 2.9, 3.2, 3.2),
    "ISO_21809_1_B2": (1.8, 2.0, 2.2, 2.5, 3.0),
    "ISO_21809_1_B3": (2.5, 2.7, 2.9, 3.2, 3.7),
}


def _standard_min_thickness_mm(diameter_mm: float, std_key: str) -> float:
    tiers = _THICKNESS_TIERS_MM.get(std_key, _THICKNESS_TIERS_MM["BOTAS_5410"])
    if diameter_mm <= 114.3:
        return tiers[0]
    if diameter_mm <= 273.1:
        return tiers[1]
    if diameter_mm < 508.0:
        return tiers[2]
    if diameter_mm < 812.8:
        return tiers[3]
    return tiers[4]


class CoatingEngine:
    """Engineering calculator and QC verifier for 3LPE / HDPE external pipe coatings."""

    STANDARD_PROFILES: Dict[str, Dict[str, Any]] = {
        "BOTAS_5410": {
            "label": "BOTAŞ 5410 R1 (Tip S-v Güçlendirilmiş HDPE)",
            "reinforced": True,
            "min_fbe_um": 120.0,
            "min_adhesive_um": 120.0,
            "cutback_min_mm": 80.0,
            "cutback_max_mm": 100.0,
            "bare_end_min_mm": 45.0,
            "bare_end_max_mm": 55.0,
            "pe_bevel_deg_range": "20° - 30°",
            "min_peel_23c_n_cm": 150.0,
            "min_peel_50c_n_cm": 15.0,
            "min_impact_j_per_mm": 5.0,
            "max_indent_23c_mm": 0.20,
            "max_indent_50c_mm": 0.30,
            "max_cd_radius_mm": 7.0,
            "min_rz_um": 60.0,
            "max_rz_um": 100.0,
            "max_salt_mg_m2": 20.0,
            "fixed_holiday_kv": 25.0,
            "clause_ref": "BOTAŞ 4-NGTL-0-GN-P-002-5410 R1 Madde 5.5, 5.8, 7.4, 9, 10",
        },
        "DIN_30670_SV": {
            "label": "DIN 30670 Tip S-v / N-v (Güçlendirilmiş)",
            "reinforced": True,
            "min_fbe_um": 80.0,
            "min_adhesive_um": 140.0,
            "cutback_min_mm": 100.0,
            "cutback_max_mm": 150.0,
            "bare_end_min_mm": 50.0,
            "bare_end_max_mm": 75.0,
            "pe_bevel_deg_range": "≤ 30°",
            "min_peel_23c_n_cm": 150.0,
            "min_peel_50c_n_cm": 35.0,
            "min_impact_j_per_mm": 5.0,
            "max_indent_23c_mm": 0.20,
            "max_indent_50c_mm": 0.30,
            "max_cd_radius_mm": 7.0,
            "min_rz_um": 50.0,
            "max_rz_um": 100.0,
            "max_salt_mg_m2": 20.0,
            "fixed_holiday_kv": None,
            "clause_ref": "DIN 30670 Table 2 & Section 5 (Reinforced S-v / N-v)",
        },
        "DIN_30670_NN": {
            "label": "DIN 30670 Tip N-n / S-n (Standart)",
            "reinforced": False,
            "min_fbe_um": 80.0,
            "min_adhesive_um": 140.0,
            "cutback_min_mm": 100.0,
            "cutback_max_mm": 150.0,
            "bare_end_min_mm": 50.0,
            "bare_end_max_mm": 75.0,
            "pe_bevel_deg_range": "≤ 30°",
            "min_peel_23c_n_cm": 100.0,
            "min_peel_50c_n_cm": 25.0,
            "min_impact_j_per_mm": 5.0,
            "max_indent_23c_mm": 0.20,
            "max_indent_50c_mm": 0.30,
            "max_cd_radius_mm": 7.0,
            "min_rz_um": 50.0,
            "max_rz_um": 100.0,
            "max_salt_mg_m2": 20.0,
            "fixed_holiday_kv": None,
            "clause_ref": "DIN 30670 Table 2 & Section 5 (Normal N-n / S-n)",
        },
        "ISO_21809_1_B3": {
            "label": "ISO 21809-1 Class B3 (Güçlendirilmiş)",
            "reinforced": True,
            "min_fbe_um": 125.0,
            "min_adhesive_um": 150.0,
            "cutback_min_mm": 100.0,
            "cutback_max_mm": 150.0,
            "bare_end_min_mm": 50.0,
            "bare_end_max_mm": 75.0,
            "pe_bevel_deg_range": "≤ 30°",
            "min_peel_23c_n_cm": 150.0,
            "min_peel_50c_n_cm": 40.0,
            "min_impact_j_per_mm": 7.0,
            "max_indent_23c_mm": 0.20,
            "max_indent_50c_mm": 0.30,
            "max_cd_radius_mm": 7.0,
            "min_rz_um": 50.0,
            "max_rz_um": 100.0,
            "max_salt_mg_m2": 20.0,
            "fixed_holiday_kv": None,
            "clause_ref": "ISO 21809-1 Class B3 (3LPE Reinforced)",
        },
        "ISO_21809_1_B2": {
            "label": "ISO 21809-1 Class B2 (Standart)",
            "reinforced": False,
            "min_fbe_um": 80.0,
            "min_adhesive_um": 150.0,
            "cutback_min_mm": 100.0,
            "cutback_max_mm": 150.0,
            "bare_end_min_mm": 50.0,
            "bare_end_max_mm": 75.0,
            "pe_bevel_deg_range": "≤ 30°",
            "min_peel_23c_n_cm": 100.0,
            "min_peel_50c_n_cm": 40.0,
            "min_impact_j_per_mm": 5.0,
            "max_indent_23c_mm": 0.20,
            "max_indent_50c_mm": 0.30,
            "max_cd_radius_mm": 7.0,
            "min_rz_um": 50.0,
            "max_rz_um": 100.0,
            "max_salt_mg_m2": 20.0,
            "fixed_holiday_kv": None,
            "clause_ref": "ISO 21809-1 Class B2 (3LPE Normal)",
        },
    }

    @classmethod
    def get_standard_requirements(
        cls,
        diameter_mm: float,
        coating_standard: str = "BOTAS_5410",
    ) -> Dict[str, Any]:
        """Return diameter-tiered thickness, cutback, holiday, peel, impact & repair limits."""
        try:
            d = float(diameter_mm)
        except (TypeError, ValueError):
            raise ValueError("diameter_mm must be numeric.")
        if not math.isfinite(d) or d <= 0.0:
            raise ValueError("diameter_mm must be > 0.")

        std_key = str(coating_standard or "BOTAS_5410").upper().strip()
        if std_key not in cls.STANDARD_PROFILES:
            std_key = "BOTAS_5410"

        prof = cls.STANDARD_PROFILES[std_key]
        min_total_mm = _standard_min_thickness_mm(d, std_key)
        min_weld_crown_mm = round(min_total_mm * 0.90, 2)
        holiday_kv = (
            float(prof["fixed_holiday_kv"])
            if prof["fixed_holiday_kv"] is not None
            else min(25.0, round(5.0 + 5.0 * min_total_mm, 1))
        )

        return {
            "coating_standard": std_key,
            "standard_label": prof["label"],
            "reinforced": prof["reinforced"],
            "min_total_mm": min_total_mm,
            "min_weld_crown_mm": min_weld_crown_mm,
            "min_fbe_um": prof["min_fbe_um"],
            "min_adhesive_um": prof["min_adhesive_um"],
            "cutback_min_mm": prof["cutback_min_mm"],
            "cutback_max_mm": prof["cutback_max_mm"],
            "bare_end_min_mm": prof["bare_end_min_mm"],
            "bare_end_max_mm": prof["bare_end_max_mm"],
            "pe_bevel_deg_range": prof["pe_bevel_deg_range"],
            "min_peel_23c_n_cm": prof["min_peel_23c_n_cm"],
            "min_peel_50c_n_cm": prof["min_peel_50c_n_cm"],
            "min_impact_j_per_mm": prof["min_impact_j_per_mm"],
            "max_indent_23c_mm": prof["max_indent_23c_mm"],
            "max_indent_50c_mm": prof["max_indent_50c_mm"],
            "max_cd_radius_mm": prof["max_cd_radius_mm"],
            "min_rz_um": prof["min_rz_um"],
            "max_rz_um": prof["max_rz_um"],
            "max_salt_mg_m2": prof["max_salt_mg_m2"],
            "required_holiday_kv": holiday_kv,
            "max_repairs_per_pipe": 3,
            "max_single_repair_cm2": 25.0,
            "max_total_repair_cm2": 200.0,
            "min_patch_overlap_mm": 50.0,
            "clause_ref": prof["clause_ref"],
        }

    @classmethod
    def calculate_coating(
        cls,
        diameter_mm: float,
        wall_thickness_mm: float,
        pipe_length_m: float = 12.0,
        material_grade: str = "X65",
        manufacturing_process: str = "SAWH",
        coating_standard: str = "BOTAS_5410",
        target_total_thickness_mm: Optional[float] = None,
        target_fbe_um: Optional[float] = None,
        target_adhesive_um: Optional[float] = None,
        cutback_mm: Optional[float] = None,
        actual_total_thickness_mm: Optional[float] = None,
        actual_weld_thickness_mm: Optional[float] = None,
        actual_fbe_um: Optional[float] = None,
        actual_adhesive_um: Optional[float] = None,
        actual_cutback_mm: Optional[float] = None,
        actual_holiday_kv: Optional[float] = None,
        actual_holiday_defects: Optional[int] = None,
        actual_peel_23c_n_cm: Optional[float] = None,
        actual_rz_um: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Compute 3LPE/HDPE layer geometry, material consumption, weight, holiday/impact targets & QC PASS/FAIL."""
        try:
            D = float(diameter_mm)
            t = float(wall_thickness_mm)
            L = float(pipe_length_m)
        except (TypeError, ValueError):
            raise ValueError("diameter_mm, wall_thickness_mm and pipe_length_m must be numeric.")

        if not math.isfinite(D) or D <= 0.0:
            raise ValueError("diameter_mm must be > 0.")
        if not math.isfinite(t) or t <= 0.0:
            raise ValueError("wall_thickness_mm must be > 0.")
        if not math.isfinite(L) or L <= 0.0:
            raise ValueError("pipe_length_m must be > 0.")

        reqs = cls.get_standard_requirements(D, coating_standard)

        design_total_mm = (
            float(target_total_thickness_mm)
            if target_total_thickness_mm is not None
            else reqs["min_total_mm"]
        )
        design_fbe_um = (
            float(target_fbe_um) if target_fbe_um is not None else reqs["min_fbe_um"]
        )
        design_adh_um = (
            float(target_adhesive_um) if target_adhesive_um is not None else reqs["min_adhesive_um"]
        )
        cutback_val = (
            float(cutback_mm)
            if cutback_mm is not None
            else round((reqs["cutback_min_mm"] + reqs["cutback_max_mm"]) / 2.0, 1)
        )

        if not math.isfinite(design_total_mm) or design_total_mm <= 0.0:
            raise ValueError("target_total_thickness_mm must be > 0.")
        if not math.isfinite(design_fbe_um) or design_fbe_um < 0.0:
            raise ValueError("target_fbe_um must be >= 0.")
        if not math.isfinite(design_adh_um) or design_adh_um < 0.0:
            raise ValueError("target_adhesive_um must be >= 0.")
        if not math.isfinite(cutback_val) or cutback_val < 0.0:
            raise ValueError("cutback_mm must be >= 0.")
        if 2.0 * cutback_val >= L * 1000.0:
            raise ValueError("Total cutback on both pipe ends must be smaller than pipe length.")
        if (design_fbe_um + design_adh_um) / 1000.0 >= design_total_mm:
            raise ValueError("Sum of FBE and Adhesive layers must be less than total 3LPE thickness.")

        t_fbe_mm = round(design_fbe_um / 1000.0, 4)
        t_adh_mm = round(design_adh_um / 1000.0, 4)
        t_hdpe_mm = round(design_total_mm - t_fbe_mm - t_adh_mm, 4)

        coated_length_m = round(L - 2.0 * (cutback_val / 1000.0), 4)
        coated_surface_area_m2 = round(math.pi * (D / 1000.0) * coated_length_m, 3)
        coated_od_mm = round(D + 2.0 * design_total_mm, 2)

        def _shell_kg_per_m(r_in_mm: float, layer_mm: float, rho_kg_m3: float) -> float:
            r_in_m = r_in_mm / 1000.0
            r_out_m = (r_in_mm + layer_mm) / 1000.0
            area_m2 = math.pi * (r_out_m * r_out_m - r_in_m * r_in_m)
            return area_m2 * rho_kg_m3

        r0 = D / 2.0
        fbe_kg_m = _shell_kg_per_m(r0, t_fbe_mm, _DENSITY_FBE_KG_M3)
        adh_kg_m = _shell_kg_per_m(r0 + t_fbe_mm, t_adh_mm, _DENSITY_ADH_KG_M3)
        hdpe_kg_m = _shell_kg_per_m(r0 + t_fbe_mm + t_adh_mm, t_hdpe_mm, _DENSITY_HDPE_KG_M3)

        fbe_kg_pipe = round(fbe_kg_m * coated_length_m, 3)
        adh_kg_pipe = round(adh_kg_m * coated_length_m, 3)
        hdpe_kg_pipe = round(hdpe_kg_m * coated_length_m, 3)
        total_coat_kg_pipe = round(fbe_kg_pipe + adh_kg_pipe + hdpe_kg_pipe, 2)

        ratio_km = 1000.0 / L
        fbe_kg_km = round(fbe_kg_pipe * ratio_km, 1)
        adh_kg_km = round(adh_kg_pipe * ratio_km, 1)
        hdpe_kg_km = round(hdpe_kg_pipe * ratio_km, 1)
        total_coat_kg_km = round(total_coat_kg_pipe * ratio_km, 1)
        coating_kg_m = round(total_coat_kg_pipe / L, 3)

        bare_pipe_weight_kg_m = round(0.0246615 * t * (D - t), 2)
        bare_pipe_weight_kg = round(bare_pipe_weight_kg_m * L, 1)
        total_coated_pipe_weight_kg = round(bare_pipe_weight_kg + total_coat_kg_pipe, 1)
        coating_weight_pct = round(
            (total_coat_kg_pipe / bare_pipe_weight_kg) * 100.0 if bare_pipe_weight_kg > 0 else 0.0,
            2,
        )

        profile = cls.STANDARD_PROFILES[reqs["coating_standard"]]
        required_holiday_kv = (
            float(profile["fixed_holiday_kv"])
            if profile["fixed_holiday_kv"] is not None
            else min(25.0, round(5.0 + 5.0 * design_total_mm, 1))
        )
        required_impact_energy_j = round(reqs["min_impact_j_per_mm"] * design_total_mm, 1)

        # Factory QC PASS/FAIL evaluation
        checks: List[Dict[str, Any]] = []

        def _add_check(param: str, actual_val: str, limit_str: str, passed: bool) -> None:
            checks.append(
                {
                    "parameter": param,
                    "actual": actual_val,
                    "limit": limit_str,
                    "status": "PASS" if passed else "FAIL",
                }
            )

        if actual_total_thickness_mm is not None:
            v = float(actual_total_thickness_mm)
            _add_check(
                "Toplam Kaplama Kalınlığı (Gövde)",
                f"{v:.2f} mm",
                f"≥ {reqs['min_total_mm']:.2f} mm",
                v >= reqs["min_total_mm"],
            )
        if actual_weld_thickness_mm is not None:
            v = float(actual_weld_thickness_mm)
            _add_check(
                "Kaynak Kepi Üzeri Kaplama Kalınlığı",
                f"{v:.2f} mm",
                f"≥ {reqs['min_weld_crown_mm']:.2f} mm",
                v >= reqs["min_weld_crown_mm"],
            )
        if actual_fbe_um is not None:
            v = float(actual_fbe_um)
            _add_check(
                "FBE Astar Kalınlığı",
                f"{v:.0f} µm",
                f"≥ {reqs['min_fbe_um']:.0f} µm",
                v >= reqs["min_fbe_um"],
            )
        if actual_adhesive_um is not None:
            v = float(actual_adhesive_um)
            _add_check(
                "Yapıştırıcı (Adhesive) Kalınlığı",
                f"{v:.0f} µm",
                f"≥ {reqs['min_adhesive_um']:.0f} µm",
                v >= reqs["min_adhesive_um"],
            )
        if actual_cutback_mm is not None:
            v = float(actual_cutback_mm)
            _add_check(
                "Boru Ucu Cutback Mesafesi",
                f"{v:.1f} mm",
                f"{reqs['cutback_min_mm']:.0f} - {reqs['cutback_max_mm']:.0f} mm",
                reqs["cutback_min_mm"] <= v <= reqs["cutback_max_mm"],
            )
        if actual_holiday_kv is not None:
            v = float(actual_holiday_kv)
            _add_check(
                "Holiday Test Gerilimi",
                f"{v:.1f} kV",
                f"≥ {required_holiday_kv:.1f} kV",
                v >= required_holiday_kv,
            )
        if actual_holiday_defects is not None:
            d_cnt = int(actual_holiday_defects)
            _add_check(
                "Holiday Porozite / Kıvılcım Sayısı",
                f"{d_cnt} adet",
                "0 adet (%100 Hatasız)",
                d_cnt == 0,
            )
        if actual_peel_23c_n_cm is not None:
            v = float(actual_peel_23c_n_cm)
            _add_check(
                "Soyulma Mukavemeti (23 °C)",
                f"{v:.1f} N/cm",
                f"≥ {reqs['min_peel_23c_n_cm']:.0f} N/cm",
                v >= reqs["min_peel_23c_n_cm"],
            )
        if actual_rz_um is not None:
            v = float(actual_rz_um)
            _add_check(
                "Kumlama Yüzey Pürüzlülüğü (Rz)",
                f"{v:.1f} µm",
                f"{reqs['min_rz_um']:.0f} - {reqs['max_rz_um']:.0f} µm",
                reqs["min_rz_um"] <= v <= reqs["max_rz_um"],
            )

        is_compliant = all(c["status"] == "PASS" for c in checks) if checks else True
        verdict = "PASS" if is_compliant else "FAIL"

        return {
            **reqs,
            "diameter_mm": round(D, 2),
            "wall_thickness_mm": round(t, 2),
            "pipe_length_m": round(L, 2),
            "material_grade": material_grade,
            "manufacturing_process": manufacturing_process,
            "design_total_mm": round(design_total_mm, 2),
            "design_fbe_um": round(design_fbe_um, 1),
            "design_adhesive_um": round(design_adh_um, 1),
            "design_hdpe_mm": round(t_hdpe_mm, 3),
            "cutback_mm": round(cutback_val, 1),
            "coated_length_m": coated_length_m,
            "coated_surface_area_m2": coated_surface_area_m2,
            "coated_od_mm": coated_od_mm,
            "fbe_kg_per_m": round(fbe_kg_m, 3),
            "adhesive_kg_per_m": round(adh_kg_m, 3),
            "hdpe_kg_per_m": round(hdpe_kg_m, 3),
            "coating_kg_per_m": coating_kg_m,
            "fbe_kg_per_pipe": fbe_kg_pipe,
            "adhesive_kg_per_pipe": adh_kg_pipe,
            "hdpe_kg_per_pipe": hdpe_kg_pipe,
            "total_coating_kg_per_pipe": total_coat_kg_pipe,
            "fbe_kg_per_km": fbe_kg_km,
            "adhesive_kg_per_km": adh_kg_km,
            "hdpe_kg_per_km": hdpe_kg_km,
            "total_coating_kg_per_km": total_coat_kg_km,
            "bare_pipe_weight_kg_m": bare_pipe_weight_kg_m,
            "bare_pipe_weight_kg": bare_pipe_weight_kg,
            "total_coated_pipe_weight_kg": total_coated_pipe_weight_kg,
            "coating_weight_pct": coating_weight_pct,
            "required_holiday_kv": required_holiday_kv,
            "required_impact_energy_j": required_impact_energy_j,
            "actual_total_thickness_mm": actual_total_thickness_mm,
            "actual_weld_thickness_mm": actual_weld_thickness_mm,
            "actual_fbe_um": actual_fbe_um,
            "actual_adhesive_um": actual_adhesive_um,
            "actual_cutback_mm": actual_cutback_mm,
            "actual_holiday_kv": actual_holiday_kv,
            "actual_holiday_defects": actual_holiday_defects,
            "actual_peel_23c_n_cm": actual_peel_23c_n_cm,
            "actual_rz_um": actual_rz_um,
            "checks": checks,
            "is_compliant": is_compliant,
            "verdict": verdict,
        }


def resolve_coating_standard(pipe_config: Optional[Dict[str, Any]]) -> str:
    """Resolve explicit coating_standard or infer default from standard_type/standard_code."""
    cfg = pipe_config if isinstance(pipe_config, dict) else {}
    raw = str(cfg.get("coating_standard") or "").upper().strip()
    if raw in CoatingEngine.STANDARD_PROFILES:
        return raw
    std_type = str(cfg.get("standard_type") or cfg.get("standard_code") or "").upper()
    if "BOTAŞ" in std_type or "BOTAS" in std_type:
        return "BOTAS_5410"
    return "ISO_21809_1_B2"
