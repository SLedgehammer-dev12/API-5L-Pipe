"""
Inspection & Test Plan (ITP) Automated Comparison & Audit Engine.

Audits uploaded/parsed manufacturer ITP documents against API 5L 47th Edition
(Tables 17, 18, 19, 20) and BOTAŞ specifications.

Detects:
    - Inadequate testing/sampling frequencies (🔴 Non-compliant)
    - Insufficient mechanical/chemical acceptance limits (🔴 Non-compliant)
    - Shorter hydrostatic holding times / low pressures (🔴 Non-compliant)
    - Missing mandatory standard tests (🔴 Critical Missing Test)
    - Tighter/superior quality commitments (🟡 More Stringent / Acceptable)
    - Conforming items (🟢 Compliant)
"""

import re
from typing import Any, Dict, List, Optional
from core.coating_engine import CoatingEngine, resolve_coating_standard
from core.test_plan import get_comprehensive_itp_specification
from core.itp_criteria_parser import ITPCriteriaParser, norm_tr


class FrequencyCanonical:
    EVERY_PIPE_100 = "EVERY_PIPE_100"
    PER_HEAT = "PER_HEAT"
    PER_TEST_UNIT = "PER_TEST_UNIT"
    PER_COIL_ENDS = "PER_COIL_ENDS"
    PERIODIC_SHIFT = "PERIODIC_SHIFT"
    INADEQUATE_SAMPLING = "INADEQUATE_SAMPLING"
    UNKNOWN = "UNKNOWN"


class FrequencyNormalizer:
    """Normalizes raw unstructured frequency text into a canonical engineering classification."""

    @staticmethod
    def normalize(freq_text: str) -> str:
        t = (freq_text or "").lower().strip()
        if not t or t == "—":
            return FrequencyCanonical.UNKNOWN

        # Sparse sampling detection (e.g. 1/200 boru, 1 per 100, 1 in 50, 1 set per 100, 50 boruda 1, every 10 pipes)
        m_sparse = re.search(
            r'(?:(?<![\d.])1\s{0,3}(?:/\s{0,3}|(?:in|(?:(?:set|test|sample|pipe|boru|adet)\s{1,3})?(?:per|in))\s{1,3})(\d+)\b'
            r'|(\d+)\s{0,3}(?:boruda|pipes?)\s{1,3}(?:1|bir)\b'
            r'|(?:every|her)\s{1,3}(\d+)\s{1,3}(?:pipes?|boru)\b)',
            t,
        )
        if m_sparse:
            denom = int(m_sparse.group(1) or m_sparse.group(2) or m_sparse.group(3))
            if denom >= 5:
                return FrequencyCanonical.INADEQUATE_SAMPLING

        if (
            any(k in t for k in ("1 per 5", "1 per 10", "1/5", "1/10", "örneklem", "orneklem", "sample 1 per shift"))
            or re.search(r'(?<!hard\s)\bspot\b', t)
            or re.search(r'(?<![\d.])(?:%\s{0,2}(?:5|10|20|50)|(?:5|10|20|50)\s{0,2}%)(?!\d)', t)
        ):
            return FrequencyCanonical.INADEQUATE_SAMPLING
        if any(
            k in t
            for k in (
                "her boru", "%100", "100%", "each pipe", "all pipes", "tüm borular",
                "istisnasız", "every pipe", "her kaynaklı boru",
                "her iki uç", "her iki uc", "both ends", "all coated", "all welded",
                "each length", "continuous", "sürekli", "surekli", "tam boy", "full length",
            )
        ):
            return FrequencyCanonical.EVERY_PIPE_100
        if any(k in t for k in ("her döküm", "döküm başına", "dokum", "heat", "ısı başına", "isi basina", "pota", "per heat", "her dökümde")):
            return FrequencyCanonical.PER_HEAT
        if any(k in t for k in ("rulo", "bobin", "crop end", "coil")):
            return FrequencyCanonical.PER_COIL_ENDS
        if any(k in t for k in ("vardiya", "shift", "saatte", "hour")):
            return FrequencyCanonical.PERIODIC_SHIFT
        if any(k in t for k in ("test ünitesi", "test unitesi", "lot", "unit", "ebat bazında")):
            return FrequencyCanonical.PER_TEST_UNIT
        return FrequencyCanonical.UNKNOWN


class ITPAuditEngine:
    """
    Automated ITP Audit and Discrepancy Evaluation Engine.
    Dynamically compares uploaded ITPs against API 5L 47th Ed. / BOTAŞ master requirements
    and 40+ computed pipe column parameters.
    """

    # Composite / Bundled test groups (1-N unbundling).
    # Vendors routinely merge several standard checks into one ITP row:
    #   "Dış Çap, Ovallik ve Geometrik Muayene"  -> diameter + ovality + circumference
    #   "Kaynak Geometrisi, Radyal Kaçıklık ve Tepeleşme" -> weld geometry + radial + peaking
    #   "Doğrusallık, Boy ve Alın Kaynak Ağzı"   -> straightness + bevel + squareness
    # Each entry has its own "family".  A row is a *composite* only when it covers at
    # least COMPOSITE_MIN_COVERED DISTINCT families, so a specific row such as
    # "Boru Ucu Dış Çap Toleransı" (single family "diam") stays a clean single match.
    COMPOSITE_GROUPS = {
        "dimensional_bundle": {
            "entries": [
                {"family": "diam", "triggers": ["boru ucu dış çap", "boru ucu çap", "uç çap", "uc cap", "end diameter", "pipe end diameter"], "keys": ["dimensional_diameter_ends"]},
                {"family": "diam", "triggers": ["gövde çap", "govde cap", "body diameter"], "keys": ["dimensional_diameter_body"]},
                {"family": "diam", "triggers": ["dii çap", "dış çap", "dis cap", "çap toleransı", "çap tolerans", "outside diameter"], "keys": ["dimensional_diameter_ends", "dimensional_diameter_body"]},
                {"family": "oval", "triggers": ["boru ucu oval", "uç oval", "end ovality", "uç ovalite", "uc ovalite"], "keys": ["dimensional_ovality_ends"]},
                {"family": "oval", "triggers": ["gövde oval", "body ovality", "gövde ovalite", "govde ovalite", "gövde ovalitesi"], "keys": ["dimensional_ovality_body"]},
                {"family": "oval", "triggers": ["ovallik", "ovality", "roundness", "dairesellik", "yuvarlaklık", "ovalite"], "keys": ["dimensional_ovality_ends", "dimensional_ovality_body"]},
                {"family": "circ", "triggers": ["çevre", "circumference", "cevre", "cevresi", "çevre tolerans"], "keys": ["dimensional_circumference_ends", "dimensional_circumference_body"]},
                {"family": "circ", "triggers": ["geometrik muayene", "boyutsal muayene", "geometrik kontrol", "boyutsal kontrol"], "keys": ["dimensional_circumference_ends", "dimensional_circumference_body"]},
            ],
        },
        "weld_geometry_bundle": {
            "entries": [
                {"family": "weldh", "triggers": ["kaynak yüksekliği", "weld height", "reinforcement", "iç paso", "dış paso", "kaynak yuksekligi"], "keys": ["weld_geometry_offset_height"]},
                {"family": "misalign", "triggers": ["hiza kaçıklığı", "hiza kacikligi", "merkez kaçıklığı", "merkez kacikligi", "eksenel kaçıklık", "eksenel kaciklik", "weld misalignment", "seam misalignment", "misalignment"], "keys": ["weld_misalignment"]},
                {"family": "radial", "triggers": ["radyal kaçıklık", "radial offset", "basamaklanma", "radyal kaçiklik", "radyal kaciklik"], "keys": ["weld_radial_offset"]},
                {"family": "peaking", "triggers": ["tepeleşme", "peaking", "tepelesme", "tepeleime"], "keys": ["dimensional_peaking_offset"]},
            ],
        },
        "straightness_length_bevel_bundle": {
            "entries": [
                {"family": "straight", "triggers": ["doğrusallık", "straightness", "dogrusallik", "doirusallik", "doğrusallıktan"], "keys": ["dimensional_straightness"]},
                {"family": "bevel", "triggers": ["alın kaynak ağzı", "bevel", "kaynak ağzı", "ağız açısı", "pah", "alin kaynak aizi", "kaynak aizi", "alin kaynak agzi"], "keys": ["dimensional_bevel_ends"]},
                {"family": "square", "triggers": ["diklik", "squareness", "gönye", "dikligi"], "keys": ["dimensional_squareness_ends"]},
            ],
        },
        "chemical_bundle": {
            "entries": [
                {"family": "heat", "triggers": ["ladle", "ısı analizi", "isi analizi", "döküm analizi", "dokum analizi", "pota", "heat analysis"], "keys": ["chemical_heat"]},
                {"family": "product", "triggers": ["ürün", "urun", "product analysis", "check analysis", "mamul"], "keys": ["chemical_product"]},
            ],
        },
        "coating_thickness_holiday_bundle": {
            "entries": [
                {"family": "thick", "triggers": ["kaplama kalın", "kaplama kalin", "coating thickness", "3lpe kalın", "3lpe kalin"], "keys": ["coating_thickness_3lpe"]},
                {"family": "holiday", "triggers": ["holiday", "porozite", "spark test", "25 kv"], "keys": ["coating_holiday_test"]},
            ],
        },
    }
    COMPOSITE_MIN_COVERED = 2

    # Comprehensive bilingual (TR & EN) keyword mappings to match uploaded ITP test names to standard test keys
    TEST_MATCHER_KEYWORDS = {
        "chemical_heat": [
            "ısı analizi", "isi analizi", "döküm analizi", "dokum analizi", "pota analizi", "kimyasal bileşim",
            "kimyasal analiz", "spektrometre", "ladle chemical", "heat analysis", "ladle analysis", "cast analysis",
            "ladle heat", "chemical composition", "heat chemistry", "melt analysis", "ladle sample", "karbon eşdeğeri",
            "carbon equivalent", "ceiiw", "cepcm", "kimyasal bileşim kontrolü", "heat chemical analysis"
        ],
        "chemical_product": [
            "ürün analizi", "urun analizi", "ürün kimyasal", "product analysis", "check analysis", "product chemical",
            "product chemistry", "pipe chemistry", "body chemical analysis", "ürün kontrol analizi", "mamul analizi",
            "cross-product chemical", "pipe product analysis"
        ],
        "tensile_body": [
            "gövde çekme", "govde cekme", "pipe body tensile", "body tensile", "çekme testi", "cekme testi",
            "tensile test", "transverse tensile", "longitudinal tensile", "enine çekme", "boyuna çekme", "akma dayanımı",
            "akma mukavemeti", "yield strength", "proof stress", "rt0.5", "rp0.2", "uts", "ultimate tensile",
            "kopma uzaması", "elongation", "çekme deneyi", "strap specimen", "round bar tensile", "çekme - boru gövdesi",
            "tensile test on pipe body", "body mechanical tensile", "çekme dayanımı", "yield to tensile ratio"
        ],
        "tensile_weld": [
            "kaynak çekme", "kaynak cekme", "weld tensile", "weld seam tensile", "kaynak dikişi çekme", "all weld tensile",
            "transverse weld tensile", "cross weld tensile", "kaynak dikiş çekme", "kaynak metali çekme",
            "reduced section tensile", "kaynak çekme testi", "tensile test on weld seam"
        ],
        "cvn_body": [
            "gövde çentik", "gövde darbe", "govde centik", "govde darbe", "cvn body", "charpy body", "body impact",
            "çentik darbe", "charpy v-notch", "charpy impact", "absorbed energy", "darbe tokluğu", "yutulan enerji",
            "gövde tokluk", "transverse charpy", "body cvn", "impact test body", "çentik darbe - boru gövdesi",
            "çentik darbe testi (gövde)", "charpy v-notch on pipe body", "cvn impact test @ -20"
        ],
        "cvn_weld_haz": [
            "kaynak darbe", "itab darbe", "haz impact", "weld impact", "cvn weld", "charpy weld", "weld & haz",
            "weld and haz", "weld seam & haz", "weld seam and haz", "charpy v-notch on weld", "weld haz",
            "seam & haz", "kaynak/itab", "kaynak / itab", "kaynak/haz", "kaynak & itab", "kaynak ve itab",
            "fusion line impact", "erime hattı darbe", "weld metal cvn",
            "fl+2mm", "fl+5mm", "kaynak çentik darbe", "çentik darbe - kaynak ve itab", "çentik darbe testi (kaynak/haz)",
            "charpy v-notch on weld & haz", "heat affected zone impact", "weld center impact"
        ],
        "dwtt": [
            "dwtt", "drop weight", "yırtılma testi", "yirtilma testi", "düşen ağırlık", "dusen agirlik",
            "drop-weight tear test", "shear area", "liflilik oranı", "kırılma yüzeyi görünümü", "dwtt deneyi",
            "düşen ağırlık darbe", "drop weight tear testing", "fracture appearance transit"
        ],
        "guided_bend": [
            "kılavuzlu bükme", "kilavuzlu bukme", "guided bend", "guided-bend", "kök bükme", "kapak bükme", "yan bükme",
            "root bend", "face bend", "side bend", "transverse bend", "bend test", "mandrel", "bükme deneyi",
            "kılavuzlu bükme testi", "transverse guided bend test"
        ],
        "flattening": [
            "düzleştirme", "duzlestirme", "flattening", "yassıltma", "flattening test", "ring flattening", "ezme testi",
            "halka yassıltma", "yassıltma deneyi", "crush test", "hfw flattening"
        ],
        "hardness": [
            "sertlik", "hardness", "hv10", "hrc", "hbw", "vickers", "vickers hardness", "rockwell", "brinell",
            "sertlik taraması", "sertlik dağılımı", "traverse hardness", "weld hardness", "haz hardness",
            "kaynak sertlik", "sertlik testi", "vickers hardness test hv10", "microhardness survey"
        ],
        "residual_stress": [
            "artık stres", "artik stres", "artık gerilme", "residual stress", "halka kesme", "stres kontrolü",
            "ring test", "çevresel gerilme", "ring slit test", "halka kesme deneyi", "kalıntı gerilme",
            "residual stress measurement", "ring expansion test"
        ],
        "hydrostatic": [
            "hidrostatik", "hydrostatic", "su basınç", "su basinc", "basınç testi", "basinc testi", "hydro test",
            "mill hydro", "hydrostatic test", "sızdırmazlık", "leak tightness", "su basıncı",
            "fabrika hidrostatik basınç testi", "hydrostatic pressure test", "full body hydro test"
        ],
        "ndt_weld_seam": [
            "kaynak dikişi ndt", "kaynak ndt", "weld seam ndt", "weld ut", "weld rt", "radyografi", "ultrasonik kaynak",
            "ultrasonic weld", "weld inspection", "radiographic weld", "kaynak dikişi %100 ndt", "kaynak dikisi ndt",
            "paut", "phased array", "x-ray weld", "seam ut", "automated ultrasonic", "dikiş tahribatsız muayene",
            "tahribatsız muayene", "tahribatsiz muayene", "ut/rt",
            "full length seam ut", "weld radiographic inspection", "digital rt on weld"
        ],
        "ndt_pipe_body_lamination": [
            "gövde laminasyon", "gövdesi laminasyon", "body lamination", "gövde ut", "gövdesi ut", "sac laminasyon",
            "plaka laminasyon", "body laminar", "gövde laminas", "boru gövdesi ut laminasyon", "govde laminasyon",
            "full body ut", "mid-wall lamination", "gövde laminasyon kontrolü", "ultrasonic body lamination",
            "plate ultrasonic testing", "strip body ut"
        ],
        "ndt_pipe_ends": [
            "boru uçları ndt", "uç laminasyon", "pipe ends ndt", "laminar testing", "end ut", "ends ut",
            "boru uçları laminasyon", "uçları laminasyon", "uç laminar", "pipe ends laminar", "boru uclari laminasyon",
            "uclari laminasyon", "end zone ut", "pipe end scanning", "boru ucu laminasyon", "ultrasonic testing of pipe ends",
            "end face lamination inspection"
        ],
        "ndt_smls_body": [
            "dikişsiz gövde ndt", "smls body ndt", "flux leakage", "gövde ut", "seamless body", "dikissiz govde",
            "mfl", "magnetic flux leakage", "eddy current smls", "full length seamless body inspection"
        ],
        "ndt_bevel_mt": [
            "kaynak ağzı mt", "tamir mt", "manyetik parçacık", "magnetic particle", "mpi", "bevel mt",
            "kaynak agzi mt", "manyetik muayene", "tamir yüzeyi mt", "alın kaynak ağzı mt", "mt inspection",
            "magnetic particle inspection of bevel", "bevel end mpi"
        ],
        "weld_repair_rules": [
            "tamir kuralları", "tamir kaynağı", "onarım", "weld repair", "repair procedure", "tamir şartları",
            "kaynak tamiri", "repair conditions", "tamir kurallari", "tamir sarti", "repair limit",
            "tamir kaynağı kuralları", "procedure for weld repair", "repair cavity rules"
        ],
        "weld_geometry_offset_height": [
            "kaynak geometrisi", "kaynak dikiş yüksekliği", "kaynak yüksekliği", "weld height", "reinforcement",
            "weld reinforcement", "kaynak yuksekligi", "weld crown", "weld cap", "iç paso yüksekliği",
            "dış paso yüksekliği", "height of weld seam", "weld bead geometry", "reinforcement height"
        ],
        "weld_misalignment": [
            "kaynak hiza kaçıklığı", "hiza kaçıklığı", "hiza kacikligi", "merkez kaçıklığı", "merkez kacikligi",
            "eksenel kaçıklık", "eksenel kaciklik", "weld misalignment", "seam misalignment", "misalignment",
            "iç dış kaynak kaçıklığı", "weld center offset", "weld alignment"
        ],
        "weld_radial_offset": [
            "radyal kaçıklık", "radial offset", "basamaklanma", "sac kenarları kaçıklık", "offset of plate edges",
            "kenar kaçıklığı", "radyal kaciklik", "high-low", "sac basamaklanması",
            "radial offset of strip edges", "edge offset"
        ],
        "dimensional_peaking_offset": [
            "tepeleşme", "tepelesme", "peaking", "weld peaking", "çıkıntı", "boru ucu tepeleşme", "end peaking",
            "body peaking", "kaynak tepeleşmesi", "peaking at seam", "weld seam peaking"
        ],
        "dimensional_diameter_ends": [
            "boru ucu dış çap", "boru ucu çap", "uç çapı", "uç dış çap", "diameter ends", "pipe ends diameter",
            "dış çap - boru ucu", "cap toleransi - boru ucu", "dis cap boru ucu", "boru ucu çap toleransı",
            "boru ucu dış çap toleransı", "end od", "outside diameter ends", "diameter at ends",
            "pipe end diameter tolerance", "calliper end diameter", "outside diameter", "dış çap", "dis cap"
        ],
        "dimensional_diameter_body": [
            "boru gövdesi dış çap", "gövde çapı", "gövde dış çap", "body diameter", "pipe body diameter",
            "dış çap - boru gövdesi", "cap toleransi - boru govdesi", "dis cap boru govdesi",
            "boru gövdesi çap toleransı", "gövde çap toleransı", "body od", "outside diameter body",
            "diameter along body", "pi tape body diameter", "body diameter tolerance", "outside diameter", "dış çap", "dis cap"
        ],
        "dimensional_circumference_ends": [
            "boru ucu çevre", "çevre toleransı - boru ucu", "uç çevre", "circumference ends", "pipe ends circumference",
            "uc cevre", "boru ucu çevre toleransı", "boru çevre toleransı - boru ucu", "pi tape ends", "pi-mezura uç",
            "circumference at pipe ends", "circumference", "çevre toleransı", "cevre toleransi"
        ],
        "dimensional_circumference_body": [
            "boru gövdesi çevre", "çevre toleransı - gövde", "çevre toleransı - boru gövdesi", "gövde çevre",
            "circumference body", "pipe body circumference", "govde cevre", "boru gövdesi çevre toleransı",
            "boru çevre toleransı - gövde", "pi tape body", "circumference along body", "circumference", "çevre toleransı", "cevre toleransi"
        ],
        "dimensional_ovality_ends": [
            "boru ucu ovalite", "ovalite - boru ucu", "uç ovalite", "dairesellikten sapma - boru ucu",
            "yuvarlaklıktan sapma - boru ucu", "ovality ends", "ovality end", "pipe ends ovality",
            "out of roundness ends", "uc ovalite", "ovalite - uc", "ovalite ucu", "boru ucu ovalitesi",
            "boru ucu ovalite toleransı", "ovalite / yuvarlaklıktan sapma - boru ucu", "out-of-roundness ends",
            "end ovality", "out of roundness at pipe ends", "ovality", "ovalite", "out of roundness",
            "out-of-roundness", "yuvarlaklıktan sapma", "dairesellikten sapma"
        ],
        "dimensional_ovality_body": [
            "boru gövdesi ovalite", "gövde ovalite", "ovalite - boru gövdesi", "ovalite - gövde",
            "dairesellikten sapma - gövde", "yuvarlaklıktan sapma - boru gövdesi", "ovality body",
            "pipe body ovality", "out of roundness body", "govde ovalite", "gövde ovalitesi",
            "boru gövdesi ovalite toleransı", "ovalite / yuvarlaklıktan sapma - boru gövdesi",
            "out-of-roundness body", "body ovality", "out of roundness along body", "ovality", "ovalite",
            "out of roundness", "out-of-roundness", "yuvarlaklıktan sapma", "dairesellikten sapma"
        ],
        "dimensional_wall_thickness": [
            "et kalınlığı", "wall thickness", "cidar kalınlığı", "thickness verification",
            "et kalınlığı ölçümü", "et kalinligi", "et kal", "wt tolerance", "minimum wall thickness",
            "ultrasonic thickness", "et kalınlığı toleransı", "wall thickness tolerance", "nominal thickness check"
        ],
        "dimensional_weight": [
            "birim ağırlık", "boru ağırlığı", "weight per meter", "mass", "tartım", "kantar",
            "ağırlık toleransı", "pipe weight", "birim agirlik", "boru agirligi", "mass per unit length",
            "weighing of pipe", "pipe mass tolerance", "scale weighting"
        ],
        "dimensional_straightness": [
            "doğrusallık", "dogrusallik", "straightness", "doğrusallıktan sapma", "boru doğrusallığı",
            "straightness deviation", "toplam doğrusallık", "full length straightness", "end straightness",
            "düzlemsellik", "straightness verification", "string line measurement"
        ],
        "dimensional_bevel_ends": [
            "alın kaynak ağzı", "kaynak ağzı", "kaynak agzi", "bevel", "bevel angle", "ağız açısı",
            "kök yüzeyi", "root face", "kaynak ağzı geometrisi", "alın kaynak ağzı açısı", "end bevel",
            "weld preparation", "pah açısı", "bevel angle and root face", "pipe end preparation"
        ],
        "dimensional_squareness_ends": [
            "diklik", "diklikten sapma", "squareness", "pipe end squareness", "uç diklik", "boru ucu diklik",
            "end squareness", "out-of-squareness", "gönye kaçıklığı", "squareness of pipe ends"
        ],
        "erw_metallographic_seam": [
            "metalografik", "metalografi", "martenzit", "mikro yapı", "tavlama", "normalizasyon sıcaklığı",
            "kaynak tavlama", "metallographic", "microstructure", "tavlama sıcaklığı", "seam heat treatment",
            "seam normalization", "hfw seam metallography", "mikro yapı incelemesi", "metallographic examination of seam"
        ],
        "erw_flash_trim_weld": [
            "çapak", "iç ve dış çapak", "çapak alma", "kaynak çapağı", "flash trim", "oyuk derinliği",
            "iç çapak", "dış çapak", "flash removal", "capak alma", "iç çapak alma", "dış çapak alma",
            "weld flash removal", "internal flash trim", "external flash trim", "height of remaining flash"
        ],
        "coating_surface_prep_blasting": [
            "kumlama", "yüzey hazırlığı", "yüzey temizliği", "surface preparation", "blasting", "sa 2.5",
            "yüzey profili", "rz", "toz testi", "tuz testi", "çiğ noktası", "kumlama öncesi", "kumlama sonrası",
            "boru yüzeyi kumlama", "boru yüzey kalitesi", "grit blasting", "shot blasting", "anchor profile",
            "surface cleanliness", "blast cleaning to sa 2.5", "surface profile rz"
        ],
        "coating_thickness_3lpe": [
            "kaplama kalınlığı", "3lpe kalınlık", "hdpe kalınlık", "fbe kalınlığı", "yapıştırıcı kalınlığı",
            "pe kaplama", "coating thickness", "3lpe", "3l hdpe", "3000 mikron", "fbe kaplama",
            "yapışkan tabaka", "3lpe – muayene", "kaplama kalınlık", "total coating thickness",
            "polyethylene thickness", "toplam kaplama kalınlığı", "3-layer pe coating thickness"
        ],
        "coating_holiday_test": [
            "holiday", "elektrik testi", "porozite", "holiday dedektör", "kıvılcım", "25 kv", "25000 volt",
            "spark test", "pinhole", "elektrik (holiday) testi", "porozite kontrolü", "holiday detection",
            "high voltage spark test", "spark testing", "delik kontrolü", "holiday detector testing"
        ],
        "coating_peel_adhesion": [
            "soyulma", "yapışma", "peel adhesion", "peel strength", "150 n/cm", "15 n/mm", "18 n/mm", "soyulma testi",
            "pe kaplama testleri", "soyulma mukavemeti", "yapışma testi", "adhesion test", "peel resistance",
            "yapışma dayanımı", "peel strength test at 23°c", "coating peel adhesion"
        ],
        "coating_impact_resistance": [
            "darbe direnci", "kaplama darbe", "impact resistance", "5 j/mm", "darbe testi kaplama",
            "kaplama darbe testi", "falling weight impact", "drop weight coating impact", "darbe dayanımı",
            "impact strength of coating"
        ],
        "coating_indentation": [
            "delici uca direnç", "indentation", "batma direnci", "penetrasyon", "delici uç", "indentation test",
            "delici uca direnç testi", "batma", "penetration resistance", "delici uç batma", "indentation resistance test"
        ],
        "coating_cathodic_disbondment": [
            "katodik", "cd test", "cathodic disbondment", "katodik test", "cd testi", "katodik soyulma testi",
            "disbondment", "katodik soyulma", "28 days cd", "cathodic delamination", "cathodic disbondment 28 days"
        ],
        "coating_cutback_bevel": [
            "cutback", "cut-back", "kaplamasız bölge", "boru ucu geri kesme", "pah açısı kaplama", "pe açısı",
            "cutback mesafesi", "koruyucu tapa", "vernik", "kaplamasız bölge (cut back) hazırlığı",
            "boru ucu koruma", "cutback length", "chamfer angle", "end cutback", "cutback preparation"
        ],
        "coating_repair_rules": [
            "kaplama tamiri", "kaplama kusur tamiri", "kusur tamir", "tamir metodu", "heatshrink",
            "yama malzemesi", "kaplama onarım", "coating repair", "pe tamiri", "tamir metodu ve kontrolü",
            "repair of coating", "melt stick repair", "patch repair", "coating defect repair"
        ],
        "personnel_qualification_ndt": [
            "personel yetkinliği", "ndt personeli", "seviye 3", "level 3", "level 2", "en iso 9712",
            "en iso 11484", "personel kalifikasyon", "ndt operatörleri", "ndt personnel qualification",
            "operator certification", "asnt level ii", "iso 9712 level 2"
        ],
        "visual_surface": [
            "görsel muayene", "yüzey muayenesi", "visual inspection", "surface inspection", "gözle muayene",
            "görsel yüzey", "gorsel", "yuzey muayenesi", "görsel kontrol", "visual examination",
            "surface imperfections", "gözle kontrol", "pipe visual inspection"
        ],
        "residual_magnetism": [
            "kalıntı manyetizma", "manyetizma", "residual magnetism", "gaussmetre", "gauss", "kalinti manyetizma",
            "kalıcı manyetiklik", "remanent magnetism", "magnetic field strength", "gauss level", "hall effect measurement"
        ],
        "quality_marking_surface_prep": [
            "proje markalaması", "markalama", "stenciling", "şablonlama", "yüzey hazırlığı", "surface prep",
            "en 10204", "mtc", "kalite sertifikası", "3.1 sertifika", "3.2 sertifika", "marking",
            "sablonlama", "sertifikalandırma", "pipe marking", "die stamping", "inspection certificate 3.1"
        ],
    }

    _NORM_KEYWORDS_CACHE: Optional[Dict[str, List[str]]] = None

    @classmethod
    def _get_norm_keywords(cls) -> Dict[str, List[str]]:
        if cls._NORM_KEYWORDS_CACHE is None:
            cls._NORM_KEYWORDS_CACHE = {
                k: [norm_tr(kw) for kw in kws]
                for k, kws in cls.TEST_MATCHER_KEYWORDS.items()
            }
        return cls._NORM_KEYWORDS_CACHE

    @classmethod
    def audit_itp(
        cls,
        uploaded_items: List[Dict[str, Any]],
        pipe_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Audits a list of uploaded ITP items against official API 5L 47th Ed. / BOTAŞ master requirements
        and exact calculated pipe parameters using Maximum-Weight Bipartite Assignment.
        """
        master_spec = get_comprehensive_itp_specification(pipe_config)
        audit_rows: List[Dict[str, Any]] = []
        findings: List[Dict[str, Any]] = []

        process = str(pipe_config.get("manufacturing_process") or "SAWH").upper()
        is_smls = any(k in process for k in ("SMLS", "SEAMLESS", "DIKISSIZ"))
        
        # Turkish İ/ı normalization for matching
        _norm_tr = norm_tr

        # --- 1. Compute Scored Bipartite Match Matrix (A2 Solution) ---
        norm_uploaded = []
        for up_item in uploaded_items:
            up_name = _norm_tr(up_item.get("test_name") or "")
            up_crit = _norm_tr(up_item.get("acceptance_criteria") or "")
            up_std = _norm_tr(up_item.get("test_standard") or "")
            norm_uploaded.append((up_name, f"{up_name} {up_crit} {up_std}"))
        norm_kw_map = cls._get_norm_keywords()

        candidates = []
        for m_idx, master_item in enumerate(master_spec):
            test_key = master_item["test_key"]
            norm_keywords = norm_kw_map.get(test_key, ())

            for u_idx, (up_name, full_up_text) in enumerate(norm_uploaded):
                score = 0
                for norm_kw in norm_keywords:
                    if norm_kw in up_name:
                        score = max(score, 60 + len(norm_kw) * 3)
                    elif norm_kw in full_up_text:
                        score = max(score, 30 + len(norm_kw) * 2)

                # Contextual & Specificity Reinforcement (Bilingual TR & EN, only when keyword matched)
                if score > 0:
                    if test_key == "tensile_body" and any(_norm_tr(k) in full_up_text for k in ("gövde", "govde", "body", "pipe body", "transverse", "longitudinal", "base metal")):
                        score += 40
                    elif test_key == "tensile_weld" and any(_norm_tr(k) in full_up_text for k in ("kaynak", "weld", "seam", "dikiş", "cross weld")):
                        score += 45
                    elif test_key == "cvn_body" and any(_norm_tr(k) in full_up_text for k in ("gövde", "govde", "body", "pipe body", "base metal", "charpy body")):
                        score += 40
                    elif test_key == "cvn_weld_haz" and any(_norm_tr(k) in full_up_text for k in ("kaynak", "weld", "itab", "haz", "fusion line", "fl+2", "fl+5")):
                        score += 45
                    elif test_key == "dwtt" and any(_norm_tr(k) in full_up_text for k in ("dwtt", "drop weight", "shear", "liflilik", "tear test")):
                        score += 55
                    elif test_key == "dimensional_diameter_ends" and (any(_norm_tr(k) in full_up_text for k in ("uç", "uclari", "ends", "pipe end", "both ends", "pipe ends", "ucu", "boru ucu")) or re.search(r'\bend\b', full_up_text)):
                        score += 60
                    elif test_key == "dimensional_diameter_body" and any(_norm_tr(k) in full_up_text for k in ("gövde", "govde", "body", "pipe body")):
                        score += 60
                    elif test_key == "dimensional_circumference_ends" and (any(_norm_tr(k) in full_up_text for k in ("uç", "uclari", "ends", "pipe end", "both ends", "pipe ends", "ucu", "boru ucu")) or re.search(r'\bend\b', full_up_text)):
                        score += 60
                    elif test_key == "dimensional_circumference_body" and any(_norm_tr(k) in full_up_text for k in ("gövde", "govde", "body", "pipe body")):
                        score += 60
                    elif test_key == "dimensional_ovality_ends" and (any(_norm_tr(k) in full_up_text for k in ("uç", "uclari", "ends", "pipe end", "both ends", "pipe ends", "ucu", "boru ucu")) or re.search(r'\bend\b', full_up_text)):
                        score += 60
                    elif test_key == "dimensional_ovality_body" and any(_norm_tr(k) in full_up_text for k in ("gövde", "govde", "body", "pipe body")):
                        score += 60
                    elif test_key == "ndt_pipe_ends" and any(_norm_tr(k) in full_up_text for k in ("uç", "uclari", "ends", "pipe end", "end zone", "end face")):
                        score += 45
                    elif test_key == "ndt_pipe_body_lamination" and any(_norm_tr(k) in full_up_text for k in ("40%", "gövde laminas", "sac laminas", "12094", "body lamin", "plate lamination", "full body ut")):
                        score += 45
                    elif test_key == "ndt_weld_seam" and any(_norm_tr(k) in full_up_text for k in ("dikiş", "seam", "10893-11", "10893-6", "aut", "kaynak dikiş", "weld ut", "weld rt", "paut")):
                        score += 50
                    elif test_key == "ndt_smls_body" and is_smls and any(_norm_tr(k) in full_up_text for k in ("dikişsiz", "smls", "10893-10", "flux", "seamless")):
                        score += 60
                    elif test_key == "ndt_bevel_mt" and any(_norm_tr(k) in full_up_text for k in ("kaynak ağzı mt", "bevel mt", "bevel mpi", "magnetic particle", "mpi")):
                        score += 50
                    elif test_key == "weld_repair_rules" and any(_norm_tr(k) in full_up_text for k in ("tamir", "repair", "re-repair", "ön ısıtma", "preheat", "repair procedure")):
                        score += 50
                    elif test_key == "dimensional_weight" and any(_norm_tr(k) in full_up_text for k in ("ağırlık", "weight", "kg/m", "kantar", "mass", "tartım", "weighing")):
                        score += 50
                    elif test_key == "guided_bend" and any(_norm_tr(k) in full_up_text for k in ("mandrel", "bükme", "bend", "çene", "5173", "guided-bend", "root bend", "face bend")):
                        score += 50
                    elif test_key == "flattening" and any(_norm_tr(k) in full_up_text for k in ("flattening", "yassıltma", "düzleştirme", "crush", "ring flattening")):
                        score += 50
                    elif test_key == "hardness" and any(_norm_tr(k) in full_up_text for k in ("hardness", "sertlik", "hv10", "hrc", "vickers", "microhardness")):
                        score += 50
                    elif test_key == "hydrostatic" and any(_norm_tr(k) in full_up_text for k in ("hydrostatic", "hydro", "hidrostatik", "bar", "psi", "smys", "holding time")):
                        score += 50
                    elif test_key == "weld_geometry_offset_height" and any(_norm_tr(k) in full_up_text for k in ("yükseklik", "offset", "peaking", "tepeleşme", "weld crown", "weld height")):
                        score += 50
                    elif test_key == "weld_misalignment" and any(_norm_tr(k) in full_up_text for k in ("hiza", "merkez", "eksenel", "misalignment")):
                        score += 50
                    elif test_key == "quality_marking_surface_prep" and any(_norm_tr(k) in full_up_text for k in ("markalama", "sa 2.5", "stenciling", "şablon", "3.1", "3.2", "mtc", "marking", "die stamp")):
                        score += 50
                    elif test_key == "residual_stress" and any(_norm_tr(k) in full_up_text for k in ("artık stres", "residual stress", "halka kesme", "ring test", "slit ring")):
                        score += 55
                    elif test_key == "coating_holiday_test" and any(_norm_tr(k) in full_up_text for k in ("holiday", "porozite", "25 kv", "gerilim", "spark", "high voltage", "pinhole")):
                        score += 55
                    elif test_key == "coating_thickness_3lpe" and any(_norm_tr(k) in full_up_text for k in ("3lpe", "hdpe", "fbe", "kaplama kalın", "yapıştırıcı", "coating thickness", "polyethylene")):
                        score += 55
                    elif test_key == "coating_peel_adhesion" and any(_norm_tr(k) in full_up_text for k in ("soyulma", "yapışma", "peel", "adhesion", "n/cm", "n/mm", "peel strength")):
                        score += 55
                    elif test_key == "coating_cathodic_disbondment" and any(_norm_tr(k) in full_up_text for k in ("katodik", "cd test", "disbond", "cathodic", "28 days")):
                        score += 55
                    elif test_key == "coating_indentation" and any(_norm_tr(k) in full_up_text for k in ("indentation", "delici", "batma", "penetration")):
                        score += 55
                    elif test_key == "coating_surface_prep_blasting" and any(_norm_tr(k) in full_up_text for k in ("kumlama", "blasting", "sa 2.5", "yüzey hazırl", "grit blast", "anchor profile", "rz")):
                        score += 55
                    elif test_key == "coating_cutback_bevel" and any(_norm_tr(k) in full_up_text for k in ("cutback", "cut-back", "chamfer", "kaplamasız", "vernik", "protective cap")):
                        score += 55
                    elif test_key == "coating_repair_rules" and any(_norm_tr(k) in full_up_text for k in ("coating repair", "melt stick", "heatshrink", "kaplama tamir", "patch repair")):
                        score += 55
                    elif test_key == "erw_flash_trim_weld" and any(_norm_tr(k) in full_up_text for k in ("çapak", "flash", "trim", "oyuk", "flash removal")):
                        score += 55
                    elif test_key == "erw_metallographic_seam" and any(_norm_tr(k) in full_up_text for k in ("metalograf", "martenzit", "tavlama", "metallographic", "microstructure", "normalization")):
                        score += 55

                # Disambiguation and Anti-affinity penalties
                if test_key in ("tensile_body", "tensile_weld") and any(_norm_tr(k) in up_name for k in ("charpy", "cvn", "darbe", "çentik", "impact", "joule", "v-notch", "dwtt")):
                    score = 0
                elif test_key in ("cvn_body", "cvn_weld_haz", "dwtt") and any(_norm_tr(k) in up_name for k in ("tensile", "çekme", "cekme", "akma", "yield", "kopma uzama")) and not any(_norm_tr(k) in up_name for k in ("charpy", "cvn", "darbe", "çentik", "impact", "dwtt")):
                    score = 0
                elif test_key in ("dimensional_diameter_ends", "dimensional_diameter_body") and any(_norm_tr(k) in up_name for k in ("ovality", "ovalite", "roundness", "yuvarlaklık", "dairesellik")):
                    score = 0
                elif test_key in ("dimensional_ovality_ends", "dimensional_ovality_body") and any(_norm_tr(k) in up_name for k in ("outside diameter", "dış çap", "dis cap", "diameter tolerance")) and not any(_norm_tr(k) in up_name for k in ("ovality", "ovalite", "roundness", "yuvarlaklık", "dairesellik")):
                    score = 0
                if test_key == "coating_impact_resistance" and any(_norm_tr(k) in up_name for k in ("charpy", "cvn", "çentik", "v-notch", "dwtt")) and not any(_norm_tr(k) in up_name for k in ("kaplama", "coating", "j/mm")):
                    score = 0
                if test_key == "coating_repair_rules" and any(_norm_tr(k) in up_name for k in ("gövde tamir", "kaynak tamir", "weld repair")) and not any(_norm_tr(k) in up_name for k in ("kaplama", "coating")):
                    score = 0
                if test_key == "weld_repair_rules" and any(_norm_tr(k) in up_name for k in ("kaplama", "coating", "heatshrink")):
                    score = 0
                if test_key == "cvn_body" and any(_norm_tr(k) in up_name for k in ("weld", "kaynak", "haz", "itab")) and not any(_norm_tr(k) in up_name for k in ("body", "gövde", "govde")):
                    score = 0
                if test_key == "cvn_weld_haz" and any(_norm_tr(k) in up_name for k in ("body", "gövde", "govde")) and not any(_norm_tr(k) in up_name for k in ("weld", "kaynak", "haz", "itab")):
                    score = 0
                if test_key == "tensile_body" and any(_norm_tr(k) in up_name for k in ("weld", "kaynak")) and not any(_norm_tr(k) in up_name for k in ("body", "gövde", "govde")):
                    score = 0

                if not is_smls and test_key == "ndt_smls_body":
                    score = 0
                if is_smls and "weld" in test_key and test_key not in ("ndt_pipe_ends", "visual_surface"):
                    score = 0

                if score >= 30:
                    candidates.append((score, m_idx, u_idx))

        # Maximum Weight Greedy Bipartite Assignment
        candidates.sort(key=lambda x: x[0], reverse=True)
        matched_master = set()
        matched_uploaded = set()
        master_to_uploaded: Dict[int, int] = {}

        # Phase 1: Maximum Weight Greedy Bipartite Assignment
        for score, m_idx, u_idx in candidates:
            if m_idx not in matched_master and u_idx not in matched_uploaded:
                matched_master.add(m_idx)
                matched_uploaded.add(u_idx)
                master_to_uploaded[m_idx] = u_idx

        # Phase 3: Composite Test Unbundling (1-N)
        # A single vendor row can legitimately satisfy several fine-grained masters,
        # but only when it mentions several DISTINCT families.
        #   "Dış Çap, Ovallik ve Geometrik Muayene" -> diam + oval families -> unbundle
        #   "Boru Ucu Dış Çap Toleransı"            -> diam family only      -> single match
        composite_assigned: set = set()
        for u_idx, up_item in enumerate(uploaded_items):
            up_name = _norm_tr(up_item.get("test_name") or "")
            up_crit = _norm_tr(up_item.get("acceptance_criteria") or "")
            up_std = _norm_tr(up_item.get("test_standard") or "")
            full_up = f"{up_name} {up_crit} {up_std}"

            for group_name, group in cls.COMPOSITE_GROUPS.items():
                covered_keys = []
                covered_families = set()
                for entry in group["entries"]:
                    if any(_norm_tr(t) in full_up for t in entry["triggers"]):
                        covered_keys.extend(entry["keys"])
                        covered_families.add(entry.get("family", group_name))
                if len(covered_families) < cls.COMPOSITE_MIN_COVERED:
                    continue
                # Assign this row to all currently-unmatched masters it covers
                for t_key in set(covered_keys):
                    for m_idx, master_item in enumerate(master_spec):
                        if m_idx in matched_master:
                            continue
                        if master_item["test_key"] == t_key:
                            matched_master.add(m_idx)
                            matched_uploaded.add(u_idx)
                            master_to_uploaded[m_idx] = u_idx
                            composite_assigned.add((m_idx, u_idx))

        # --- 2. Evaluate Assigned Master Items ---
        for m_idx, master_item in enumerate(master_spec):
            test_key = master_item["test_key"]

            if m_idx in master_to_uploaded:
                u_idx = master_to_uploaded[m_idx]
                matched_uploaded_item = uploaded_items[u_idx]
                is_composite_row = (m_idx, u_idx) in composite_assigned
                if is_composite_row:
                    # Tag the uploaded dict so _evaluate_matched_row can downgrade
                    # ambiguous shared-criteria violations (composite context).
                    matched_uploaded_item = dict(matched_uploaded_item)
                    matched_uploaded_item["_composite_match"] = True
                row_eval = cls._evaluate_matched_row(master_item, matched_uploaded_item, pipe_config)
                row_eval["composite_match"] = is_composite_row
                row_eval["matched_uploaded_idx"] = u_idx
                audit_rows.append(row_eval)
                if row_eval["status"] != "COMPLIANT":
                    findings.append({
                        "test_name": master_item["test_name"],
                        "severity": "CRITICAL" if row_eval["status"] == "NON_COMPLIANT" else "INFO",
                        "issue_type": row_eval["issue_type"],
                        "message": row_eval["audit_remarks"],
                        "clause_ref": master_item["clause_ref"],
                        "table_ref": master_item["table_ref"]
                    })
            else:
                # Missing or Not Detected from uploaded ITP
                is_scanned_or_sparse = len(uploaded_items) < 15
                issue_code = "MISSING_MANDATORY_TEST"
                remark_text = (
                    f"🔴 ZORUNLU TEST EKSİK VEYA DOKÜMANDA ALGILANAMADI: {master_item['clause_ref']} kapsamındaki bu test imalatçı ITP'sinde yer almamakta veya otomatik tespit edilememiştir; lütfen manuel doğrulayınız."
                    if is_scanned_or_sparse else
                    f"🔴 ZORUNLU TEST EKSİK: {master_item['clause_ref']} uyarınca zorunlu olan bu test imalatçı ITP'sinde bulunmamaktadır!"
                )

                if master_item["is_mandatory"]:
                    row_eval = {
                        "test_key": test_key,
                        "category": master_item["category"],
                        "test_name": master_item["test_name"],
                        "calculated_target": master_item.get("calculated_target_str", "—"),
                        "ndt_method_standard": master_item.get("ndt_method_standard", "—"),
                        "ndt_acceptance_level": master_item.get("ndt_acceptance_level", "—"),
                        "uploaded_frequency": "— (Dokümanda Tespit Edilemedi)" if is_scanned_or_sparse else "— (ITP'de Bulunamadı / Eksik)",
                        "standard_frequency": master_item["standard_frequency"],
                        "uploaded_criteria": "—",
                        "standard_criteria": master_item["standard_acceptance_criteria"],
                        "status": "NON_COMPLIANT",
                        "issue_type": issue_code,
                        "audit_remarks": remark_text,
                        "clause_ref": master_item["clause_ref"],
                        "table_ref": master_item["table_ref"],
                        "is_coating": master_item.get("is_coating", False),
                        "reading_confidence": "NOT_DETECTED",
                        "inspection_points": {"mfg": "—", "tpi": "—", "client": "—"}
                    }
                    audit_rows.append(row_eval)
                    findings.append({
                        "test_name": master_item["test_name"],
                        "severity": "WARNING" if is_scanned_or_sparse else "CRITICAL",
                        "issue_type": issue_code,
                        "message": row_eval["audit_remarks"],
                        "clause_ref": master_item["clause_ref"],
                        "table_ref": master_item["table_ref"]
                    })
                else:
                    audit_rows.append({
                        "test_key": test_key,
                        "category": master_item["category"],
                        "test_name": master_item["test_name"],
                        "calculated_target": master_item.get("calculated_target_str", "—"),
                        "ndt_method_standard": master_item.get("ndt_method_standard", "—"),
                        "ndt_acceptance_level": master_item.get("ndt_acceptance_level", "—"),
                        "uploaded_frequency": "— (İsteğe Bağlı)",
                        "standard_frequency": master_item["standard_frequency"],
                        "uploaded_criteria": "—",
                        "standard_criteria": master_item["standard_acceptance_criteria"],
                        "status": "COMPLIANT",
                        "issue_type": "OPTIONAL_NOT_SPECIFIED",
                        "audit_remarks": "🟢 İsteğe bağlı standart maddesi; ITP'de yer almaması uygundur.",
                        "clause_ref": master_item["clause_ref"],
                        "table_ref": master_item["table_ref"],
                        "is_coating": master_item.get("is_coating", False),
                        "reading_confidence": "NOT_DETECTED",
                        "inspection_points": {"mfg": "—", "tpi": "—", "client": "—"}
                    })

        scope_mode = str(pipe_config.get("scope_mode") or "COMBINED").upper()

        # Process any extra unmapped items in uploaded ITP
        for u_idx, up_item in enumerate(uploaded_items):
            if u_idx not in matched_uploaded:
                if scope_mode == "COATING_ONLY":
                    custom_is_coating = True
                elif scope_mode == "BARE_PIPE_ONLY":
                    custom_is_coating = False
                else:
                    up_name_norm = norm_tr(up_item.get("test_name") or "")
                    custom_is_coating = any(k in up_name_norm for k in ("kaplama", "coating", "fbe", "3lpe", "hdpe", "kumlama", "holiday"))
                audit_rows.append({
                    "test_key": f"custom_{u_idx}",
                    "category": "Ek / Özel Muayene",
                    "test_name": up_item.get("test_name", "Özel Muayene"),
                    "calculated_target": "İmalatçı & Müşteri Anlaşmasına Bağlı",
                    "ndt_method_standard": up_item.get("test_standard", "Özel Test Metodu"),
                    "ndt_acceptance_level": up_item.get("acceptance_criteria", "Özel Kabul Kriteri"),
                    "uploaded_frequency": up_item.get("test_frequency", "—"),
                    "standard_frequency": "Standart Dışı / İmalatçı Özel Testi",
                    "uploaded_criteria": up_item.get("acceptance_criteria", "—"),
                    "standard_criteria": "İmalatçı & Müşteri Anlaşmasına Bağlı",
                    "status": "MORE_STRINGENT",
                    "issue_type": "ADDITIONAL_TEST",
                    "audit_remarks": "🟡 Standart haricinde ek kalite kontrol testi taahhüt edilmiştir.",
                    "clause_ref": "Ek Müşteri Şartı",
                    "table_ref": "—",
                    "is_coating": custom_is_coating,
                    "reading_confidence": up_item.get("reading_confidence", "HIGH"),
                    "inspection_points": up_item.get("inspection_points") or {"mfg": "—", "tpi": "—", "client": "—"}
                })

        # Calculate Statistics & Hybrid Dual Compliance Score (Bare Pipe vs Coating)
        bare_rows = [r for r in audit_rows if not r.get("is_coating", False)]
        coat_rows = [r for r in audit_rows if r.get("is_coating", False)]

        # Bare pipe score
        bare_total = len(bare_rows)
        bare_more_str = sum(1 for r in bare_rows if r["status"] == "MORE_STRINGENT")
        bare_comp = sum(1 for r in bare_rows if r["status"] == "COMPLIANT")
        bare_score = max(0.0, round(((bare_comp + bare_more_str) / bare_total) * 100.0, 1)) if bare_total > 0 else None

        # Coating score
        coat_total = len(coat_rows)
        coat_more_str = sum(1 for r in coat_rows if r["status"] == "MORE_STRINGENT")
        coat_comp = sum(1 for r in coat_rows if r["status"] == "COMPLIANT")
        coat_score = max(0.0, round(((coat_comp + coat_more_str) / coat_total) * 100.0, 1)) if coat_total > 0 else None

        if scope_mode == "COATING_ONLY":
            bare_score = None
        elif scope_mode == "BARE_PIPE_ONLY":
            coat_score = None

        total_rows = len(audit_rows)
        non_compliant_count = sum(1 for r in audit_rows if r["status"] == "NON_COMPLIANT")
        more_stringent_count = sum(1 for r in audit_rows if r["status"] == "MORE_STRINGENT")
        compliant_count = sum(1 for r in audit_rows if r["status"] == "COMPLIANT")

        if bare_score is not None and coat_score is not None:
            compliance_score = round((0.70 * bare_score) + (0.30 * coat_score), 1)
        elif bare_score is not None:
            compliance_score = bare_score
        elif coat_score is not None:
            compliance_score = coat_score
        else:
            compliance_score = 100.0

        if non_compliant_count > 0:
            overall_verdict = "REJECTED"
        elif more_stringent_count > 0:
            overall_verdict = "APPROVED_WITH_COMMENTS"
        else:
            overall_verdict = "APPROVED"

        std_ed = "API Spec 5L 46. Baskı" if "46" in str(pipe_config.get("standard_edition", "")).lower() else "API Spec 5L 47. Baskı"
        if "BOTAŞ" in str(pipe_config.get("standard_type", "")).upper():
            std_ed += " & BOTAŞ 5120 R7 / 5410 R1"

        coat_std = resolve_coating_standard(pipe_config)
        coat_req = CoatingEngine.get_standard_requirements(float(pipe_config.get("diameter_mm") or 1219.0), coat_std)

        return {
            "pipe_summary": {
                "diameter_mm": pipe_config.get("diameter_mm", 1219.0),
                "diameter_inch": pipe_config.get("diameter_inch", '48"'),
                "wall_thickness_mm": pipe_config.get("wall_thickness_mm", 14.30),
                "material_grade": pipe_config.get("material_grade", "X65"),
                "manufacturing_process": pipe_config.get("manufacturing_process", "SAWH"),
                "psl_level": pipe_config.get("psl_level", "PSL2"),
                "standard_edition": std_ed,
                "coating_standard": coat_std,
                "coating_standard_label": coat_req["standard_label"],
            },
            "kpi": {
                "total_tests_audited": total_rows,
                "compliant_count": compliant_count,
                "more_stringent_count": more_stringent_count,
                "non_compliant_count": non_compliant_count,
                "compliance_score_percent": compliance_score,
                "bare_pipe_score_percent": bare_score,
                "coating_score_percent": coat_score,
                "overall_verdict": overall_verdict
            },
            "findings_count": len(findings),
            "findings": findings,
            "audit_rows": audit_rows
        }

    @classmethod
    def _evaluate_matched_row(
        cls,
        master: Dict[str, Any],
        uploaded: Dict[str, Any],
        pipe_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Evaluates a single matched ITP test row against dynamic calculations, NDT standards,
        and full dimensional/chemical/mechanical rules (A3 & A4 Solution).
        """
        test_key = master["test_key"]
        up_name = str(uploaded.get("test_name") or "").strip()
        up_freq = str(uploaded.get("test_frequency") or "").strip()
        up_crit = str(uploaded.get("acceptance_criteria") or "").strip()
        up_std = str(uploaded.get("test_standard") or "").strip()
        std_freq = master["standard_frequency"]
        std_crit = master["standard_acceptance_criteria"]
        calc_targets = master.get("calculated_targets", {})

        status = "COMPLIANT"
        issue_type = "CONFORMING"
        remarks: List[str] = []

        d_mm = float(pipe_config.get("diameter_mm") or 1219.0)
        t_mm = float(pipe_config.get("wall_thickness_mm") or 14.30)
        process = str(pipe_config.get("manufacturing_process") or "SAWH").upper()
        is_welded = any(k in process for k in ("SAW", "ERW", "HFW", "LSAW", "COW"))
        std_type = str(pipe_config.get("standard_type") or pipe_config.get("standard_code") or "").upper()
        is_botas = "BOTAŞ" in std_type or "BOTAS" in std_type

        up_name_lower = up_name.lower()
        up_freq_lower = up_freq.lower()
        up_crit_lower = up_crit.lower()
        up_std_lower = up_std.lower()
        full_up_text = f"{up_name_lower} {up_crit_lower} {up_std_lower}"

        # --- 0. Unread Table Cell Guard (never silently pass unread cells) ---
        unread_markers = ("tablodan okunamadi", "tespit edilemedi")
        up_freq_norm = norm_tr(up_freq)
        up_crit_norm = norm_tr(up_crit)
        freq_unread = (not up_freq) or up_freq == "—" or any(m in up_freq_norm for m in unread_markers)
        crit_unread = (not up_crit) or up_crit == "—" or any(m in up_crit_norm for m in unread_markers)
        if freq_unread or crit_unread:
            status = "NON_COMPLIANT"
            issue_type = "UNREAD_CRITERIA"
            remarks.append("🔴 OKUNAMAYAN TABLO HÜCRESİ: İmalatçı ITP tablosundan bu testin frekans veya kabul kriteri okunamadığı için otomatik onay verilemez; lütfen PDF tablosunu manuel doğrulayınız.")

        # --- 1. Comprehensive Canonical Frequency Evaluation (R4 Solution) ---
        if not freq_unread:
            canon_freq = FrequencyNormalizer.normalize(up_freq)
            strict_100_keys = {
                "hydrostatic", "ndt_weld_seam", "visual_surface", "dimensional_wall_thickness",
                "dimensional_diameter_ends", "dimensional_circumference_ends",
                "dimensional_ovality_ends", "dimensional_straightness", "dimensional_bevel_ends",
                "dimensional_squareness_ends", "dimensional_peaking_offset",
                "weld_radial_offset", "weld_geometry_offset_height",
                "coating_holiday_test", "coating_thickness_3lpe", "coating_cutback_bevel",
                "erw_flash_trim_weld", "dimensional_length_straightness_bevel",
                "ndt_pipe_ends", "ndt_bevel_mt", "quality_marking_surface_prep",
                "dimensional_diameter_ovality", "dimensional_weight",
            }
            if is_botas and d_mm >= 508.0:
                strict_100_keys.update({
                    "dimensional_diameter_body",
                    "dimensional_circumference_body",
                    "dimensional_ovality_body",
                })

            if canon_freq == FrequencyCanonical.INADEQUATE_SAMPLING:
                status = "NON_COMPLIANT"
                issue_type = "INADEQUATE_SAMPLING_FREQUENCY"
                remarks.append(f"🔴 NUMUNE FREKANSI YETERSİZ (SEYREK FREKANS): API 5L / BOTAŞ şartnamesi uyarınca test ünitesi veya döküm frekansı aşılmıştır; '{up_freq}' kabul edilemez.")
            elif test_key in strict_100_keys:
                if canon_freq != FrequencyCanonical.EVERY_PIPE_100:
                    status = "NON_COMPLIANT"
                    issue_type = "INADEQUATE_FREQUENCY"
                    remarks.append(f"🔴 FREKANS YETERSİZ: Standart gereği bu test İSTİSNASIZ HER BORUDA (%100) yapılmalıdır; '{up_freq}' kabul edilemez.")
            elif test_key in ("dimensional_diameter_body", "dimensional_circumference_body", "dimensional_ovality_body"):
                if canon_freq in (FrequencyCanonical.PER_HEAT, FrequencyCanonical.PER_COIL_ENDS, FrequencyCanonical.PER_TEST_UNIT):
                    status = "NON_COMPLIANT"
                    issue_type = "INADEQUATE_FREQUENCY"
                    remarks.append(f"🔴 FREKANS YETERSİZ: Gövde boyutsal kontrolü periyodik/vardiya veya %100 yapılmalıdır; '{up_freq}' kabul edilemez.")
            elif test_key == "coating_surface_prep_blasting":
                up_name_norm = norm_tr(up_name)
                is_periodic_prep_check = (
                    any(norm_tr(k) in up_name_norm for k in ("rz", "pürüzlülük", "puruzluluk", "roughness", "profile", "profil", "toz", "dust", "tuz", "salt", "bresle", "çiğ", "cig", "dew"))
                    and not any(norm_tr(k) in up_name_norm for k in ("kumlama", "blast", "sa 2.5", "sa 2½"))
                )
                if is_periodic_prep_check:
                    if canon_freq not in (FrequencyCanonical.EVERY_PIPE_100, FrequencyCanonical.PERIODIC_SHIFT):
                        status = "NON_COMPLIANT"
                        issue_type = "INADEQUATE_FREQUENCY"
                        remarks.append(f"🔴 FREKANS YETERSİZ: Yüzey pürüzlülük/toz/tuz kontrolü en az vardiya/4 saatte bir yapılmalıdır; '{up_freq}' kabul edilemez.")
                elif canon_freq != FrequencyCanonical.EVERY_PIPE_100:
                    status = "NON_COMPLIANT"
                    issue_type = "INADEQUATE_FREQUENCY"
                    remarks.append(f"🔴 FREKANS YETERSİZ: Standart gereği kumlama temizliği İSTİSNASIZ HER BORUDA (%100) yapılmalıdır; '{up_freq}' kabul edilemez.")
            elif test_key == "chemical_product":
                if not is_botas and ("1 analiz" in up_freq_lower or "1 adet" in up_freq_lower or "1 per" in up_freq_lower):
                    status = "NON_COMPLIANT"
                    issue_type = "INADEQUATE_FREQUENCY"
                    remarks.append("🔴 FREKANS YETERSİZ: Ürün analizi ısı başına en az 2 adet (ayrı borulardan) yapılmalıdır (API 5L 9.2).")
            elif test_key == "chemical_heat":
                if any(k in up_freq_lower for k in ("1 per 5", "1 per 10", "1/5", "1/10")):
                    status = "NON_COMPLIANT"
                    issue_type = "INADEQUATE_FREQUENCY"
                    remarks.append("🔴 FREKANS YETERSİZ: Döküm analizi istisnasız her dökümde (per heat) yapılmalıdır!")
            elif test_key == "residual_stress":
                if is_botas and canon_freq != FrequencyCanonical.PER_HEAT and any(k in up_freq_lower for k in ("lot", "örneklem", "sample", "test ünitesi")):
                    status = "NON_COMPLIANT"
                    issue_type = "INADEQUATE_FREQUENCY"
                    remarks.append("🔴 FREKANS YETERSİZ: BOTAŞ Şartnamesi Madde 3.3.9 uyarınca artık stres testi HER DÖKÜMDE (HEAT) zorunludur.")

        # --- 2. Comprehensive Criteria & Numeric Evaluations (via ITPCriteriaParser) ---

        # 2a. CVN Body Impact
        if test_key == "cvn_body":
            parsed_cvn = ITPCriteriaParser.parse_cvn_criteria(f"{up_crit_lower} {up_name.lower()}")
            req_avg = float(calc_targets.get("avg_j", 48.0 if (is_botas and "X52" in str(pipe_config.get("material_grade", ""))) else (60.0 if is_botas else 41.0)))
            req_min = float(calc_targets.get("min_j", req_avg * 0.75))
            req_temp = float(calc_targets.get("temp_c", -20.0 if is_botas else 0.0))
            if parsed_cvn["energy_avg_j"] is not None:
                val = parsed_cvn["energy_avg_j"]
                if val < req_avg - 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YETERSİZ DARBE ENERJİSİ (GÖVDE): Asgari ortalama darbe enerjisi {req_avg:.0f} J olmalıdır; ITP'de {val:.0f} J yazılmıştır!")
                elif val > req_avg + 5.0 and status != "NON_COMPLIANT":
                    status = "MORE_STRINGENT"
                    issue_type = "MORE_STRINGENT"
                    remarks.append(f"🟡 DAHA SIKI DARBE ENERJİSİ: İmalatçı {val:.0f} J taahhüt etmiştir (Hesaplanan: {req_avg:.0f} J).")
            if parsed_cvn["energy_min_j"] is not None:
                val_min = parsed_cvn["energy_min_j"]
                if val_min < req_min - 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YETERSİZ TEKİL DARBE ENERJİSİ (GÖVDE): Asgari münferit darbe enerjisi {req_min:.0f} J olmalıdır; ITP'de {val_min:.0f} J yazılmıştır!")
            if parsed_cvn["temp_c"] is not None:
                val_temp = parsed_cvn["temp_c"]
                if val_temp > req_temp + 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 HATALI TEST SICAKLIĞI: Gövde darbe deneyi en fazla {req_temp:.0f} °C'de yapılmalıdır; ITP'de {val_temp:.0f} °C belirtilmiştir!")
                elif val_temp < req_temp - 5.0 and status != "NON_COMPLIANT":
                    status = "MORE_STRINGENT"
                    issue_type = "MORE_STRINGENT"
                    remarks.append(f"🟡 DAHA SIKI TEST SICAKLIĞI: İmalatçı {val_temp:.0f} °C'de test taahhüt etmiştir (Şartname: {req_temp:.0f} °C).")

        # 2b. CVN Weld & HAZ Impact
        elif test_key == "cvn_weld_haz":
            parsed_cvn = ITPCriteriaParser.parse_cvn_criteria(f"{up_crit_lower} {up_name.lower()}")
            req_avg = float(calc_targets.get("avg_j", 36.0 if (is_botas and "X52" in str(pipe_config.get("material_grade", ""))) else (45.0 if is_botas else 27.0)))
            req_min = float(calc_targets.get("min_j", req_avg * 0.75))
            req_temp = float(calc_targets.get("temp_c", -20.0 if is_botas else 0.0))
            if parsed_cvn["energy_avg_j"] is not None:
                val = parsed_cvn["energy_avg_j"]
                if val < req_avg - 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YETERSİZ DARBE ENERJİSİ (KAYNAK/ITAB): Asgari ortalama {req_avg:.0f} J olmalıdır; ITP'de {val:.0f} J yazılmıştır!")
            if parsed_cvn["energy_min_j"] is not None:
                val_min = parsed_cvn["energy_min_j"]
                if val_min < req_min - 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YETERSİZ TEKİL DARBE ENERJİSİ (KAYNAK/ITAB): Asgari münferit {req_min:.0f} J olmalıdır; ITP'de {val_min:.0f} J yazılmıştır!")
            if parsed_cvn["temp_c"] is not None:
                val_temp = parsed_cvn["temp_c"]
                if val_temp > req_temp + 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 HATALI TEST SICAKLIĞI: Kaynak & ITAB darbe deneyi en fazla {req_temp:.0f} °C'de yapılmalıdır; ITP'de {val_temp:.0f} °C belirtilmiştir!")
                elif val_temp < req_temp - 5.0 and status != "NON_COMPLIANT":
                    status = "MORE_STRINGENT"
                    issue_type = "MORE_STRINGENT"
                    remarks.append(f"🟡 DAHA SIKI TEST SICAKLIĞI: İmalatçı {val_temp:.0f} °C'de test taahhüt etmiştir (Şartname: {req_temp:.0f} °C).")

        # 2c. DWTT (Drop Weight Tear Test)
        elif test_key == "dwtt":
            parsed_cvn = ITPCriteriaParser.parse_cvn_criteria(f"{up_crit_lower} {up_name.lower()}")
            if parsed_cvn["shear_area_percent"] is not None:
                val_shear = parsed_cvn["shear_area_percent"]
                if val_shear < 85:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YETERSİZ DWTT SÜNEK KIRILMA: Ortalama sünek kırılma alanı min %85 olmalıdır; ITP'de %{val_shear:.0f} yazılmıştır!")
            if is_botas and any(k in up_crit_lower for k in ("< 60", "<%60", "tekil < 60")):
                pass  # Compliant individual rule
            elif is_botas and any(k in up_crit_lower for k in ("50%", "tekil 50", "40%")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 DWTT MÜNFERİT LİMİTİ: BOTAŞ Madde 3.3.6 uyarınca hiçbir tekil numune <%60 olamaz!")

        # 2d. Tensile Body & Weld
        elif test_key == "tensile_body":
            parsed_tensile = ITPCriteriaParser.parse_tensile_criteria(f"{up_crit_lower} {up_name.lower()}")
            # Yield Rt0.5 min
            req_rt = float(calc_targets.get("yield_min_mpa", 450.0))
            if parsed_tensile["yield_min"] is not None:
                val_rt = parsed_tensile["yield_min"]
                if val_rt < req_rt - 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 DÜŞÜK AKMA MUKAVEMETİ: Asgari Rt0.5={req_rt:.1f} MPa olmalıdır; ITP'de {val_rt:.1f} MPa belirtilmiş!")

            # Yield Rt0.5 max
            req_rt_max = calc_targets.get("yield_max_mpa")
            if req_rt_max and parsed_tensile["yield_max"] is not None:
                val_rt_max = parsed_tensile["yield_max"]
                if val_rt_max > float(req_rt_max) + 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YÜKSEK AKMA MUKAVEMETİ: Azami Rt0.5={float(req_rt_max):.1f} MPa olmalıdır; ITP'de {val_rt_max:.1f} MPa belirtilmiş!")

            # Tensile Rm min
            req_rm = float(calc_targets.get("tensile_min_mpa", 535.0))
            if parsed_tensile["tensile_min"] is not None:
                val_rm = parsed_tensile["tensile_min"]
                if val_rm < req_rm - 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 DÜŞÜK ÇEKME MUKAVEMETİ: Asgari Rm={req_rm:.1f} MPa olmalıdır; ITP'de {val_rm:.1f} MPa belirtilmiş!")

            # Tensile Rm max
            req_rm_max = calc_targets.get("tensile_max_mpa")
            if req_rm_max and parsed_tensile["tensile_max"] is not None:
                val_rm_max = parsed_tensile["tensile_max"]
                if val_rm_max > float(req_rm_max) + 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YÜKSEK ÇEKME MUKAVEMETİ: Azami Rm={float(req_rm_max):.1f} MPa olmalıdır; ITP'de {val_rm_max:.1f} MPa belirtilmiş!")

            # Elongation Af
            req_af = float(calc_targets.get("elongation_min_pct", 19.5))
            if parsed_tensile["elongation_min"] is not None:
                val_af = parsed_tensile["elongation_min"]
                if val_af < (req_af - 0.2):
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YETERSİZ KOPMA UZAMASI: Boru et kalınlığına göre asgari uzama %{req_af:.1f} iken ITP'de %{val_af:.1f} belirtilmiş!")

            # Y/T Ratio
            yt_raw = calc_targets.get("yt_ratio_max") if calc_targets.get("yt_ratio_max") is not None else calc_targets.get("yt_max")
            req_yt = float(yt_raw if yt_raw is not None else (0.90 if is_botas else 0.93))
            if parsed_tensile["ratio_max"] is not None:
                val_yt = parsed_tensile["ratio_max"]
                if val_yt > (req_yt + 0.005):
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YÜKSEK Y/T ORANI: Azami Y/T={req_yt:.2f} olmalıdır; ITP'de {val_yt:.2f} yazılmıştır!")

        elif test_key == "tensile_weld":
            parsed_tensile = ITPCriteriaParser.parse_tensile_criteria(f"{up_crit_lower} {up_name.lower()}")
            req_rm = float(calc_targets.get("tensile_min_mpa", 535.0))
            if parsed_tensile["tensile_min"] is not None:
                val_rm = parsed_tensile["tensile_min"]
                if val_rm < req_rm - 0.5:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YETERSİZ KAYNAK ÇEKME MUKAVEMETİ: Asgari Rm={req_rm:.1f} MPa olmalıdır; ITP'de {val_rm:.1f} MPa belirtilmiş!")
            req_weld_af = calc_targets.get("weld_elongation_min_pct")
            if req_weld_af and parsed_tensile["elongation_min"] is not None:
                val_w_af = parsed_tensile["elongation_min"]
                if val_w_af < float(req_weld_af) - 0.2:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YETERSİZ KAYNAK KOPMA UZAMASI: BOTAŞ uyarınca kaynak numunesi kopma uzaması en az %{float(req_weld_af):.1f} olmalıdır; ITP'de %{val_w_af:.1f} belirtilmiş!")

        # 2e. Chemical Composition (C, P, S, N, CE)
        elif test_key in ("chemical_heat", "chemical_product"):
            parsed_chem = ITPCriteriaParser.parse_chemical_criteria(full_up_text)

            # Carbon C
            max_c_raw = calc_targets.get("C_max")
            max_c = float(max_c_raw) if max_c_raw is not None else (0.12 if is_botas else 0.16)
            val_c = parsed_chem["C_max"]
            if val_c is None:
                c_matches = re.findall(r"(?<![a-z0-9])c[\s≤<=:%]{1,8}0\.(\d+)", up_crit_lower)
                if c_matches:
                    val_c = float("0." + c_matches[0])
            if val_c is not None and val_c > (max_c + 0.005):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 YÜKSEK KARBON LİMİTİ: C max %{max_c:.2f} olmalıdır; ITP'de %{val_c:.2f} yazılmıştır!")

            # Phosphorus P
            max_p_raw = calc_targets.get("P_max")
            max_p = float(max_p_raw) if max_p_raw is not None else (0.025 if is_botas else 0.020)
            val_p = parsed_chem["P_max"]
            if val_p is None:
                p_matches = re.findall(r"(?<![a-z0-9])p[\s≤<=:%]{1,8}0\.(\d+)", up_crit_lower)
                if p_matches:
                    val_p = float("0." + p_matches[0])
            if val_p is not None and val_p > (max_p + 0.0001):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 YÜKSEK FOSFOR LİMİTİ: P max %{max_p:.3f} olmalıdır; ITP'de %{val_p:.3f} yazılmıştır!")

            # Sulfur S
            max_s_raw = calc_targets.get("S_max")
            max_s = float(max_s_raw) if max_s_raw is not None else (0.010 if is_botas else 0.015)
            val_s = parsed_chem["S_max"]
            if val_s is None:
                s_matches = re.findall(r"(?<![a-z0-9])s[\s≤<=:%]{1,8}0\.(\d+)", up_crit_lower)
                if s_matches:
                    val_s = float("0." + s_matches[0])
            if val_s is not None and val_s > (max_s + 0.0001):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 YÜKSEK KÜKÜRT LİMİTİ: S max %{max_s:.3f} olmalıdır; ITP'de %{val_s:.3f} yazılmıştır!")

            # CE_IIW
            max_ce_raw = calc_targets.get("CE_IIW_max")
            if max_ce_raw is not None or is_botas:
                max_ce = float(max_ce_raw) if max_ce_raw is not None else (0.40 if is_botas else 0.43)
                val_ce = parsed_chem["CE_IIW_max"]
                if val_ce is not None and val_ce > (max_ce + 0.005):
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YÜKSEK KARBON EŞDEĞERİ (CE_IIW): Azami CE(IIW) {max_ce:.2f} olmalıdır; ITP'de {val_ce:.2f} taahhüt edilmiş!")

            # CE_Pcm
            max_pcm_raw = calc_targets.get("CE_Pcm_max")
            if max_pcm_raw is not None or is_botas:
                max_pcm = float(max_pcm_raw) if max_pcm_raw is not None else (0.22 if is_botas else 0.25)
                val_pcm = parsed_chem["CE_Pcm_max"]
                if val_pcm is not None and val_pcm > (max_pcm + 0.005):
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YÜKSEK KARBON EŞDEĞERİ (CE_Pcm): Azami CE(Pcm) {max_pcm:.2f} olmalıdır; ITP'de {val_pcm:.2f} taahhüt edilmiş!")

            # Nitrogen N
            max_n_raw = calc_targets.get("N_max")
            if max_n_raw is not None or is_botas:
                max_n = float(max_n_raw) if max_n_raw is not None else 0.009
                val_n = parsed_chem["N_max"]
                if val_n is not None and val_n > (max_n + 0.0005):
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YÜKSEK AZOT LİMİTİ: N max %{max_n:.3f} olmalıdır; ITP'de %{val_n:.3f} belirtilmiş!")

        # 2f. Hydrostatic Pressure & Holding Time (via ITPCriteriaParser)
        elif test_key == "hydrostatic":
            parsed_hydro = ITPCriteriaParser.parse_hydrostatic_criteria(f"{up_crit_lower} {up_name.lower()}")
            req_time = float(calc_targets.get("min_holding_time_sec", 20 if is_botas else (10 if (is_welded and d_mm > 457.0) else 5)))
            req_nom_p = float(calc_targets.get("nominal_pressure_bar", 100.0))
            req_min_p = float(calc_targets.get("min_pressure_bar", req_nom_p - 2.0 if is_botas else req_nom_p * 0.90))

            if parsed_hydro["holding_time_sec"] is not None:
                val_time = float(parsed_hydro["holding_time_sec"])
                if val_time < req_time - 1e-6:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YETERSİZ TEST SÜRESİ: Hidrostatik tutma süresi EN AZ {req_time:g} SANİYE olmalıdır; ITP'de {val_time:g} sn yazılmıştır!")

            if parsed_hydro["pressure_bar"] is not None:
                val_p = parsed_hydro["pressure_bar"]
                if val_p < req_min_p:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 DÜŞÜK HİDROSTATİK BASINÇ: Boru için hesaplanan fabrika test basıncı {req_nom_p:.1f} bar (Kabul: min {req_min_p:.1f} bar) iken ITP'de {val_p:.1f} bar taahhüt edilmiş!")

        # 2g. Guided Bend Mandrel & Jaw
        elif test_key == "guided_bend":
            parsed_bend = ITPCriteriaParser.parse_bend_criteria(f"{up_crit_lower} {up_name_lower}")
            if parsed_bend.get("max_crack_mm") is not None:
                val_crack = parsed_bend["max_crack_mm"]
                if val_crack > 3.201:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 BÜKME KUSUR LİMİTİ AŞILDI: Maksimum çatlak boyutu 3.2 mm olmalıdır; ITP'de {val_crack:.1f} mm belirtilmiş!")

        # 2h. Residual Stress Ring Test (BOTAŞ)
        elif test_key == "residual_stress":
            s_matches = re.findall(r"(?:artık|stres|stress|\bs\b)[\s≤<=:]{1,6}(\d+(?:\.\d+)?)\s{0,3}mpa\b", up_crit_lower)
            max_s = float(calc_targets.get("max_stress_mpa", 45.0))
            if s_matches:
                val_s = float(s_matches[0])
                if val_s > (max_s + 0.5):
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 ARTIK GERİLME LİMİTİ AŞILDI: Azami artık gerilme {max_s:.1f} MPa (0.10 x SMYS) olmalıdır; ITP'de {val_s:.1f} MPa belirtilmiş!")

        # 2i. Hardness
        elif test_key == "hardness":
            hv_matches = re.findall(r"(\d+)\s*(?:hv|hv10)", up_crit_lower)
            max_hv = float(calc_targets.get("max_hv10", 300.0))
            if hv_matches:
                val_hv = float(hv_matches[0])
                if val_hv > (max_hv + 1.0):
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 YÜKSEK SERTLİK LİMİTİ: Azami sertlik {max_hv:.0f} HV10 olmalıdır; ITP'de {val_hv:.0f} HV10 yazılmıştır!")

        # 2j. NDT Weld Seam
        elif test_key == "ndt_weld_seam":
            if re.search(r'\b(?:u1|u1h|u3|u4|n10)\b', full_up_text) or any(k in full_up_text for k in ("seviye u1", "level u1", "u1h", "class a")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 YETERSİZ NDT KABUL SEVİYESİ: Kaynak dikişi AUT için ISO 10893-11 Seviye U2 ve RT için ISO 10893-6 Sınıf B zorunludur (U1 / U1H kabul edilemez)!")

        # 2k. NDT Body Lamination (BOTAŞ %40 scan)
        elif test_key == "ndt_pipe_body_lamination":
            scan_matches = re.findall(r"(?:%\s*(\d+)|\b(\d+)\s*%)", full_up_text)
            scan_vals = [int(m[0] or m[1]) for m in scan_matches if (m[0] or m[1])]
            if is_botas and scan_vals and any(v < 40 for v in scan_vals):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 YETERSİZ GÖVDE TARAMA ORANI: BOTAŞ Madde 8.8.4.4.1 uyarınca gövde yüzeyinin EN AZ %40'ı ultrasonik taranmalıdır!")
            elif is_botas and re.search(r'(?<!hard\s)\bspot\b', full_up_text):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 YETERSİZ GÖVDE TARAMA ORANI: BOTAŞ Madde 8.8.4.4.1 uyarınca gövde yüzeyinin EN AZ %40'ı ultrasonik taranmalıdır!")

        # 2l. Weld Repair Rules
        elif test_key == "weld_repair_rules":
            parsed_repair = ITPCriteriaParser.parse_weld_repair_criteria(full_up_text)
            if parsed_repair.get("body_repair_allowed") is True:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 GÖVDE TAMİRİ YASAKTIR: API 5L Madde C.1 ve BOTAŞ uyarınca boru ana metaline kaynakla tamir kesinlikle yasaktır!")
            if parsed_repair.get("re_repair_allowed") is True:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 RE-REPAIR YASAKTIR: API 5L Madde C.4 ve BOTAŞ uyarınca aynı bölgede ikinci tamir (re-repair) yasaktır!")
            max_rep = parsed_repair.get("max_single_repair_length_mm")
            if max_rep and max_rep > 150.1:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 TAMİR BOY LİMİTİ AŞILDI: Tek bir kaynak tamirinin boyu en fazla 150 mm olabilir; ITP'de {max_rep:.0f} mm belirtilmiş!")
            if t_mm > 10.0 and any(k in full_up_text for k in ("ön ısıtmasız", "on isitmasiz", "no preheat")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 ÖN ISITMA ZORUNLU: t={t_mm:.1f} mm > 10.0 mm borularda tamir öncesi en az 100 °C ön ısıtma şarttır!")

        # 2m. Dimensional Unit Weight
        elif test_key == "dimensional_weight":
            parsed_w = ITPCriteriaParser.parse_weight_criteria(full_up_text)
            req_w_nom = calc_targets.get("nominal_kg_m")
            
            if parsed_w.get("minus_pct") is not None and parsed_w["minus_pct"] > 3.51:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 AĞIRLIK TOLERANSI AŞILDI: API 5L Madde 9.11.2 uyarınca münferit boru için azami eksi tolerans -%3.5'tir; ITP'de -%{parsed_w['minus_pct']:.1f} belirtilmiş!")
            elif parsed_w.get("plus_pct") is not None and parsed_w["plus_pct"] > 10.01:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 AĞIRLIK TOLERANSI AŞILDI: API 5L Madde 9.11.2 uyarınca münferit boru için azami artı tolerans +%10.0'dur; ITP'de +%{parsed_w['plus_pct']:.1f} belirtilmiş!")
            elif any(k in up_crit_lower for k in ("-%5", "-5%", "+%15", "+15%")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 AĞIRLIK TOLERANSI AŞILDI: API 5L Madde 9.11.2 uyarınca münferit boru ağırlık toleransı -%3.5 / +%10.0'dur!")

            if req_w_nom and parsed_w.get("nominal_kg_m") is not None:
                val_nom = parsed_w["nominal_kg_m"]
                if abs(val_nom - float(req_w_nom)) / float(req_w_nom) > 0.05:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 HATALI BİRİM AĞIRLIK: Boru teorik ağırlığı {float(req_w_nom):.1f} kg/m iken ITP'de {val_nom:.1f} kg/m belirtilmiş!")

        # 2n. Weld Geometry (Weld Height, Radial Offset, Peaking) - numeric comparison
        elif test_key == "weld_geometry_offset_height":
            req_h_in = float(calc_targets.get("max_weld_height_inside_mm", calc_targets.get("max_weld_height_mm", 2.625 if is_botas else 3.5)))
            req_h_out = float(calc_targets.get("max_weld_height_outside_mm", calc_targets.get("max_weld_height_mm", 3.375 if is_botas else 4.5)))
            req_h_any = max(req_h_in, req_h_out)
            crit_clean = up_crit_lower.replace(",", ".")
            crit_clean = re.sub(r'\bt\s*[<>≤≥=]{1,2}\s*\d+(?:\.\d+)?\s*mm\b', ' ', crit_clean)
            crit_clean = re.sub(r'\b\d+(?:\.\d+)?\s*mm\s*(?:içinde|icinde|mesafe|uzunluk|boyunca|genişlik|genislik)\b', ' ', crit_clean)
            inside_m = re.search(r'(?:iç|ic|inside|id)\b[^0-9]{0,20}(\d+(?:\.\d+)?)\s*mm', crit_clean)
            h_vals = [float(v) for v in re.findall(r'(\d+(?:\.\d+)?)\s*mm', crit_clean) if float(v) <= 12.0]
            inside_val = float(inside_m.group(1)) if inside_m else None
            if inside_val is not None and inside_val <= 12.0 and inside_val > req_h_in + 0.05:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 KAYNAK YÜKSEKLİK LİMİTİ: İç ≤ {req_h_in:.2f} mm / Dış ≤ {req_h_out:.2f} mm olmalıdır; ITP'de iç kaynak {inside_val:.2f} mm yazılmıştır!")
            elif h_vals and max(h_vals) > req_h_any + 0.05:
                max_uploaded_h = max(h_vals)
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 KAYNAK YÜKSEKLİK LİMİTİ: İç ≤ {req_h_in:.2f} mm / Dış ≤ {req_h_out:.2f} mm olmalıdır; ITP'de {max_uploaded_h:.2f} mm yazılmıştır!")

        elif test_key == "weld_misalignment":
            req_mis = float(calc_targets.get("max_misalignment_mm", 2.25 if is_botas else 3.0))
            mis_vals = re.findall(r'(\d+(?:\.\d+)?)\s{0,3}mm\b', up_crit_lower.replace(",", "."))
            cand_vals = [float(v) for v in mis_vals if float(v) <= 10.0]
            if cand_vals:
                max_uploaded_mis = max(cand_vals)
                if max_uploaded_mis > req_mis + 0.05:
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 KAYNAK HİZA KAÇIKLIĞI LİMİTİ AŞILDI: Eksenel kaçıklık azami {req_mis:.2f} mm olmalıdır; ITP'de {max_uploaded_mis:.2f} mm yazılmıştır!")

        elif test_key == "weld_radial_offset":
            req_rad = float(calc_targets.get("max_radial_offset_mm", 1.5))
            if any(k in up_crit_lower for k in ("> 2.0", ">2.0", "3.0 mm", "2.5 mm")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 RADYAL KAÇIKLIK LİMİTİ AŞILDI: Azami radyal basamaklanma {req_rad:.2f} mm olabilir!")

        elif test_key == "dimensional_peaking_offset":
            req_peak = float(calc_targets.get("max_peaking_mm", 3.2))
            crit_clean = up_crit_lower.replace(",", ".")
            peak_vals = [float(v) for v in re.findall(r'(\d+(?:\.\d+)?)\s*mm', crit_clean) if float(v) < 50.0]
            if peak_vals and max(peak_vals) > req_peak + 0.05:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 TEPELEŞME (PEAKING) LİMİTİ AŞILDI: Boru ucu tepeleşmesi azami {req_peak:.2f} mm olabilir; ITP'de {max(peak_vals):.2f} mm yazılmıştır!")

        # 2o. Diameter (Ends & Body)
        elif test_key in ("dimensional_diameter_ends", "dimensional_diameter_body"):
            is_end = "ends" in test_key
            # Composite rows carry shared criteria for multiple sub-checks
            # (e.g. "Gövde Çap: 1215.0-1223.0 (±4.0); Uç Ovalitesi <= 3.05").
            # For composite matches the tolerance cannot be unambiguously attributed,
            # so a numeric mismatch is downgraded to a WARNING (INFO finding).
            is_composite = bool(uploaded.get("_composite_match") or (master.get("_composite_match")))
            req_d_min = float(calc_targets.get("d_end_min_mm" if is_end else "d_body_min_mm", d_mm - (1.6 if is_end else 4.0)))
            req_d_max = float(calc_targets.get("d_end_max_mm" if is_end else "d_body_max_mm", d_mm + (1.6 if is_end else 4.0)))
            allowed_plus = abs(req_d_max - d_mm)
            allowed_minus = abs(d_mm - req_d_min)
            parsed_dim = ITPCriteriaParser.parse_dimensional_criteria(up_crit_lower)
            loc_label = "BORU UCU ÇAP TOLERANSI AŞILDI" if is_end else "GÖVDE ÇAP TOLERANSI AŞILDI"
            loc_name = "Boru ucu" if is_end else "Gövde"
            margin = 0.5 if is_end else 1.0

            tol_msg = None
            if parsed_dim.get("plus_mm") is not None and parsed_dim["plus_mm"] > (allowed_plus + margin):
                tol_msg = f"🔴 {loc_label}: İzin verilen azami artı tolerans +{allowed_plus:.1f} mm'dir; ITP'de +{parsed_dim['plus_mm']:.1f} mm yazılmıştır!"
            elif parsed_dim.get("minus_mm") is not None and parsed_dim["minus_mm"] > (allowed_minus + margin):
                tol_msg = f"🔴 {loc_label}: İzin verilen azami eksi tolerans -{allowed_minus:.1f} mm'dir; ITP'de -{parsed_dim['minus_mm']:.1f} mm yazılmıştır!"
            elif any(k in up_crit_lower for k in (("±3.2", "± 3.2", "±4.0", "± 4.0", "±5.0") if is_end else ("±8.0", "± 8.0", "±10.0", "± 10.0"))):
                tol_msg = f"🔴 {loc_label}: {loc_name} çap toleransı {req_d_min:.1f} - {req_d_max:.1f} mm (±{allowed_plus:.1f} mm) aralığında olmalıdır!"

            if is_composite and tol_msg:
                # Shared criteria in a bundled row - downgrade tolerance check unless an earlier failure already stands
                remarks.append(f"⚠️ UYARI (Birleşik satır): {tol_msg} Değer birden fazla kontrolü kapsayan ortak kriterden geliyor; manuel teyit önerilir.")
                if status != "NON_COMPLIANT":
                    status = "COMPLIANT"
                    issue_type = "COMPOSITE_TOLERANCE_REVIEW"
            elif tol_msg:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(tol_msg)

        # 2p. Circumference (Ends & Body)
        elif test_key in ("dimensional_circumference_ends", "dimensional_circumference_body"):
            if any(k in up_crit_lower for k in ("±25 mm", "±30 mm", "± 25", "± 30")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 ÇEVRE TOLERANSI AŞILDI: Pi-mezura çevre ölçüm toleransı aşılmıştır!")

        # 2q. Ovality (Ends & Body)
        elif test_key in ("dimensional_ovality_ends", "dimensional_ovality_body"):
            is_end = "ends" in test_key
            loc_name = "Boru ucu" if is_end else "Gövde"
            req_ov = float(calc_targets.get("ovality_end_max_mm" if is_end else "ovality_body_max_mm", (3.05 if is_botas else 6.10) if is_end else (6.10 if is_botas else 18.30)))
            parsed_ov = ITPCriteriaParser.parse_ovality_criteria(f"{up_crit_lower} {up_name_lower}")
            val_ov = parsed_ov.get("ovality_end_max_mm" if is_end else "ovality_body_max_mm") or parsed_ov.get("ovality_max_mm")
            
            if val_ov is not None and val_ov > (req_ov + 0.05):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 {loc_name.upper()} OVALİTE LİMİTİ AŞILDI: BOTAŞ Şartnamesi Madde 5.1 / API 5L uyarınca {loc_name.lower()} ovalitesi azami {req_ov:.2f} mm olmalıdır; ITP'de {val_ov:.2f} mm belirtilmiş!")
            elif is_botas and any(k in up_crit_lower for k in (("10 mm", "12 mm", "15 mm", "8 mm") if is_end else ("15 mm", "18 mm", "20 mm", "25 mm"))):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 {loc_name.upper()} OVALİTE LİMİTİ AŞILDI: BOTAŞ Şartnamesi Madde 5.1 uyarınca {loc_name.lower()} ovalitesi azami {req_ov:.2f} mm olmalıdır!")

        # 2r. Wall Thickness
        elif test_key == "dimensional_wall_thickness":
            req_min_t = float(calc_targets.get("min_mm", t_mm * 0.90))
            allowed_minus_mm = max(0.0, t_mm - req_min_t)
            allowed_minus_pct = float(calc_targets.get("neg_tol_pct", 8.0 if is_botas else (12.5 if t_mm <= 5.0 else 10.0)))
            allowed_plus_pct = float(calc_targets.get("pos_tol_pct", 10.0 if is_botas else (15.0 if t_mm < 15.0 else 10.0)))
            parsed_dim = ITPCriteriaParser.parse_dimensional_criteria(up_crit_lower)

            if parsed_dim.get("minus_pct") is not None and parsed_dim["minus_pct"] > allowed_minus_pct + 0.1:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 ET KALINLIĞI EKSİ TOLERANSI AŞILDI: İzin verilen azami eksi tolerans -%{allowed_minus_pct:.1f}'dir; ITP'de -%{parsed_dim['minus_pct']:.1f} yazılmıştır!")
            elif parsed_dim.get("minus_mm") is not None and parsed_dim["minus_mm"] < t_mm * 0.5 and parsed_dim["minus_mm"] > allowed_minus_mm + 0.05:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 ET KALINLIĞI EKSİ TOLERANSI AŞILDI: İzin verilen azami eksi tolerans -{allowed_minus_mm:.2f} mm'dir; ITP'de -{parsed_dim['minus_mm']:.2f} mm yazılmıştır!")
            elif parsed_dim.get("plus_pct") is not None and parsed_dim["plus_pct"] > allowed_plus_pct + 0.1:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 ET KALINLIĞI ARTI TOLERANSI AŞILDI: İzin verilen azami artı tolerans +%{allowed_plus_pct:.1f}'dir; ITP'de +%{parsed_dim['plus_pct']:.1f} yazılmıştır!")
            elif parsed_dim.get("min_limit_mm") is not None and parsed_dim["min_limit_mm"] < req_min_t - 0.05:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 YETERSİZ ASGARİ ET KALINLIĞI: Asgari et kalınlığı {req_min_t:.2f} mm olmalıdır; ITP'de {parsed_dim['min_limit_mm']:.2f} mm belirtilmiş!")
            elif any(k in up_crit_lower for k in ("-%15", "-15%", "-%20", "-20%", "-12.5%", "-%12.5")):
                if (is_botas and any(k in up_crit_lower for k in ("-10%", "-%10", "-12.5%", "-%12.5", "-%15", "-15%"))) or any(k in up_crit_lower for k in ("-%15", "-15%", "-%20", "-20%")):
                    status = "NON_COMPLIANT"
                    issue_type = "CRITERIA_VIOLATION"
                    remarks.append(f"🔴 ET KALINLIĞI NEGATİF TOLERANSI AŞILDI: Asgari et kalınlığı {req_min_t:.2f} mm (-%{allowed_minus_pct:.1f}) olmalıdır!")

        # 2s. Straightness
        elif test_key == "dimensional_straightness":
            if any(k in up_crit_lower for k in ("0.4% l", "0.5% l", "%0.4", "%0.5", "0.4%", "0.5%")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 DOĞRUSALLIK SAPMASI AŞILDI: Toplam boy doğrusallıktan sapma azami %0.20L (BOTAŞ: %0.10L) olmalıdır!")

        # 2t. Bevel & Root Face
        elif test_key == "dimensional_bevel_ends":
            if any(k in up_crit_lower for k in ("45°", "45 deg", "50°", "50 deg", "20°")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 KAYNAK AĞZI AÇISI HATALI: Standart alın kaynak ağzı açısı 30° (+5°/-0°) (veya 35°) olmalıdır!")

        # 2u. Squareness
        elif test_key in ("dimensional_squareness_ends", "dimensional_squareness"):
            if any(k in up_crit_lower for k in ("> 3.0 mm", ">3.0", "4.0 mm", "5.0 mm", "2.5 mm", "3.0 mm", "3.5 mm")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 DİKLİKTEN SAPMA LİMİTİ AŞILDI: API 5L Çizelge 11 uyarınca boru ucu diklikten sapma azami 1.6 mm olmalıdır!")

        # 2y. Residual Magnetism
        elif test_key == "residual_magnetism":
            if re.search(r'(?<![\d.])\b(?:50|40)\s*gauss\b|(?<![\d.])\b5(?:\.0)?\s*mt\b', up_crit_lower):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 MANYETİZMA LİMİTİ AŞILDI: BOTAŞ Madde 8.1.1 ve API 5L 9.14 uyarınca artık manyetizma ortalama max 3.0 mT (30 Gauss), tekil max 3.5 mT (35 Gauss) olmalıdır!")

        # 2z. Surface Quality
        elif test_key in ("visual_surface", "surface_visual_quality"):
            if any(k in up_crit_lower for k in ("sınıf a", "sinif a", "class a")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 YÜZEY KALİTE SINIFI YETERSİZ: BOTAŞ Madde 8.2 uyarınca EN 10163-2 Sınıf B Alt Sınıf 3 yüzey kalitesi şarttır!")

        # 2aa. Stenciling / Marking
        elif test_key == "pipe_marking_stenciling":
            if not any(k in full_up_text for k in ("api", "botaş", "botas", "en 10204", "3.1", "3.2", "barkod", "şablon", "markalama")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 EKSİK PROJE MARKALAMASI: Boru üzerinde API 5L Monogramı, BOTAŞ Proje Kodu, Isı/Boru No ve EN 10204 3.1/3.2 sertifikası yer almalıdır!")

        # 2ab. Personnel Qualification
        elif test_key == "personnel_qualification_ndt":
            if any(k in full_up_text for k in ("sertifikasız", "level 1 süpervizör", "asnt level 1")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 NDT PERSONEL YETKİNLİK HATASI: NDT Süpervizörü EN ISO 9712 Level 3, operatörler ise Level 2 sertifikalı olmalıdır!")

        # 2ac. Laboratory Qualification
        elif test_key == "laboratory_qualification":
            if any(k in full_up_text for k in ("akreditesiz", "türkak yok", "no accreditation")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 LABORATUVAR AKREDİTASYONU EKSİK: İmalatçı test laboratuvarı ISO/IEC 17025 (TÜRKAK / ILAC) akreditasyonuna sahip olmalıdır!")

        # 2ad. 3LPE Coating Thickness (CoatingEngine dynamic per-diameter & standard rules)
        elif test_key == "coating_thickness_3lpe":
            coat_std = resolve_coating_standard(pipe_config)
            coat_req = CoatingEngine.get_standard_requirements(d_mm, coat_std)
            parsed_c = ITPCriteriaParser.parse_coating_criteria(f"{up_crit_lower} {up_name.lower()}")
            req_tot = coat_req["min_total_mm"]
            req_fbe = coat_req["min_fbe_um"]
            req_adh = coat_req["min_adhesive_um"]
            if (parsed_c["total_pe_mm"] is not None and parsed_c["total_pe_mm"] < req_tot - 0.05) or f"< {req_tot:.1f}" in up_crit_lower:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(
                    f"🔴 3LPE KAPLAMA KALINLIĞI YETERSİZ ({coat_req['standard_label']}): D={d_mm:.1f} mm boru için toplam PE en az {req_tot:.1f} mm (okunan: {parsed_c['total_pe_mm']} mm) olmalıdır!"
                )
            elif parsed_c["total_pe_mm"] is not None and parsed_c["total_pe_mm"] >= req_tot + 0.5:
                if status == "COMPLIANT":
                    status = "MORE_STRINGENT"
                    issue_type = "MORE_STRINGENT_LIMIT"
                    remarks.append(f"🟡 DAHA SIKI KAPLAMA KALINLIĞI: {parsed_c['total_pe_mm']:.2f} mm ≥ {req_tot:.1f} mm ({coat_req['standard_label']}).")
            if parsed_c["fbe_um"] is not None and parsed_c["fbe_um"] < req_fbe - 5.0:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 FBE ASTAR KALINLIĞI YETERSİZ ({coat_req['standard_label']}): En az {req_fbe:.0f} µm (okunan: {parsed_c['fbe_um']:.0f} µm) olmalıdır!")
            if parsed_c["adhesive_um"] is not None and parsed_c["adhesive_um"] < req_adh - 5.0:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 YAPIŞTIRICI (ADHESIVE) KALINLIĞI YETERSİZ ({coat_req['standard_label']}): En az {req_adh:.0f} µm (okunan: {parsed_c['adhesive_um']:.0f} µm) olmalıdır!")

        # 2ae. Coating Impact Resistance
        elif test_key == "coating_impact_resistance":
            coat_std = resolve_coating_standard(pipe_config)
            coat_req = CoatingEngine.get_standard_requirements(d_mm, coat_std)
            parsed_c = ITPCriteriaParser.parse_coating_criteria(f"{up_crit_lower} {up_name.lower()}")
            req_imp = coat_req["min_impact_j_per_mm"]
            if (parsed_c["impact_j_mm"] is not None and parsed_c["impact_j_mm"] < req_imp - 0.2) or "< 5" in up_crit_lower:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 KAPLAMA DARBE DİRENCİ YETERSİZ ({coat_req['standard_label']}): Darbe enerjisi en az {req_imp:.1f} J/mm olmalıdır!")

        # 2af. Coating Holiday Test
        elif test_key == "coating_holiday_test":
            coat_std = resolve_coating_standard(pipe_config)
            coat_req = CoatingEngine.get_standard_requirements(d_mm, coat_std)
            parsed_c = ITPCriteriaParser.parse_coating_criteria(f"{up_crit_lower} {up_name.lower()}")
            req_kv = coat_req["required_holiday_kv"]
            if (parsed_c["holiday_kv"] is not None and parsed_c["holiday_kv"] < req_kv - 0.5) or (
                req_kv >= 24.0 and re.search(r'(?<![\d.])\b(?:15|10|5)\s{0,3}kv\b(?!\s*/\s*mm)', up_crit_lower)
            ):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 HOLIDAY TEST GERİLİMİ HATALI ({coat_req['standard_label']}): Test gerilimi en az {req_kv:.1f} kV olmalı ve kıvılcım oluşmamalıdır!")

        # 2ag. Coating Peel Adhesion
        elif test_key == "coating_peel_adhesion":
            coat_std = resolve_coating_standard(pipe_config)
            coat_req = CoatingEngine.get_standard_requirements(d_mm, coat_std)
            parsed_c = ITPCriteriaParser.parse_coating_criteria(f"{up_crit_lower} {up_name.lower()}")
            req_peel_n_mm = coat_req["min_peel_23c_n_cm"] / 10.0
            if (parsed_c["peel_n_mm"] is not None and parsed_c["peel_n_mm"] < req_peel_n_mm - 0.5) or (
                req_peel_n_mm >= 14.5 and "< 100" in up_crit_lower
            ):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 SOYULMA MUKAVEMETİ YETERSİZ ({coat_req['standard_label']}): 23 °C'de yapışma direnci en az {coat_req['min_peel_23c_n_cm']:.0f} N/cm ({req_peel_n_mm:.1f} N/mm) olmalıdır!")

        # 2ah. Coating Cathodic Disbondment (CD)
        elif test_key == "coating_cathodic_disbondment":
            coat_std = resolve_coating_standard(pipe_config)
            coat_req = CoatingEngine.get_standard_requirements(d_mm, coat_std)
            parsed_c = ITPCriteriaParser.parse_coating_criteria(f"{up_crit_lower} {up_name.lower()}")
            max_cd = coat_req["max_cd_radius_mm"]
            if (parsed_c["cd_radius_mm"] is not None and parsed_c["cd_radius_mm"] > max_cd + 0.05) or any(
                k in up_crit_lower for k in ("> 10 mm", "> 12 mm", "> 15 mm")
            ):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 KATODİK SOYULMA LİMİTİ AŞILDI ({coat_req['standard_label']}): CD yarıçapı azami {max_cd:.1f} mm olmalıdır!")

        # 2ai. Coating Surface Preparation & Blasting
        elif test_key == "coating_surface_prep_blasting":
            coat_std = resolve_coating_standard(pipe_config)
            coat_req = CoatingEngine.get_standard_requirements(d_mm, coat_std)
            parsed_c = ITPCriteriaParser.parse_coating_criteria(f"{up_crit_lower} {up_name.lower()}")
            bad_sa = bool(re.search(r'\bsa\s{0,2}(?:1(?:\.0)?|2(?:\.0)?)\b(?!\.5|,5|½|\s{0,2}(?:½|1/2))', up_crit_lower))
            bad_salt = (parsed_c["salt_mg_m2"] is not None and parsed_c["salt_mg_m2"] > coat_req["max_salt_mg_m2"] + 0.5) or any(
                k in up_crit_lower for k in ("> 25 mg/m2", "> 30 mg/m2")
            )
            bad_rz = (
                (parsed_c["roughness_rz_min_um"] is not None and parsed_c["roughness_rz_min_um"] < coat_req["min_rz_um"] - 5.0)
                or (parsed_c["roughness_rz_max_um"] is not None and parsed_c["roughness_rz_max_um"] > coat_req["max_rz_um"] + 5.0)
                or "> 120 µm" in up_crit_lower
            )
            if bad_sa or bad_salt or bad_rz:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(
                    f"🔴 KUMLAMA / YÜZEY HAZIRLIĞI UYGUNSUZ ({coat_req['standard_label']}): Min Sa 2½, Rz {coat_req['min_rz_um']:.0f}-{coat_req['max_rz_um']:.0f} µm ve tuz ≤ {coat_req['max_salt_mg_m2']:.0f} mg/m² olmalıdır!"
                )

        # 2aj. Coating Indentation
        elif test_key == "coating_indentation":
            coat_std = resolve_coating_standard(pipe_config)
            coat_req = CoatingEngine.get_standard_requirements(d_mm, coat_std)
            parsed_c = ITPCriteriaParser.parse_coating_criteria(f"{up_crit_lower} {up_name.lower()}")
            bad_23 = parsed_c["indent_23c_mm"] is not None and parsed_c["indent_23c_mm"] > coat_req["max_indent_23c_mm"] + 0.01
            bad_50 = parsed_c["indent_50c_mm"] is not None and parsed_c["indent_50c_mm"] > coat_req["max_indent_50c_mm"] + 0.01
            if bad_23 or bad_50:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(
                    f"🔴 DELİCİ UÇ BATMA LİMİTİ AŞILDI ({coat_req['standard_label']}): 23 °C ≤ {coat_req['max_indent_23c_mm']:.2f} mm, 50 °C ≤ {coat_req['max_indent_50c_mm']:.2f} mm olmalıdır!"
                )

        # 2aj-2. Coating Cutback & PE Bevel
        elif test_key == "coating_cutback_bevel":
            coat_std = resolve_coating_standard(pipe_config)
            coat_req = CoatingEngine.get_standard_requirements(d_mm, coat_std)
            parsed_c = ITPCriteriaParser.parse_coating_criteria(f"{up_crit_lower} {up_name.lower()}")
            cb_min, cb_max = parsed_c["cutback_min_mm"], parsed_c["cutback_max_mm"]
            if (cb_min is not None and cb_min < coat_req["cutback_min_mm"] - 5.0) or (cb_max is not None and cb_max > coat_req["cutback_max_mm"] + 5.0):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(
                    f"🔴 CUTBACK MESAFESİ UYGUNSUZ ({coat_req['standard_label']}): {coat_req['cutback_min_mm']:.0f}-{coat_req['cutback_max_mm']:.0f} mm aralığında olmalıdır!"
                )
            max_pe_deg = 50.0 if coat_std == "BOTAS_5410" else 30.0
            if parsed_c["pe_bevel_max_deg"] is not None and parsed_c["pe_bevel_max_deg"] > max_pe_deg:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(f"🔴 PE PAH AÇISI YÜKSEK ({coat_req['standard_label']}): PE pah açısı azami {max_pe_deg:.0f}° ({coat_req['pe_bevel_deg_range']}) olabilir!")

        # 2aj-3. Coating Repair Rules
        elif test_key == "coating_repair_rules":
            coat_std = resolve_coating_standard(pipe_config)
            coat_req = CoatingEngine.get_standard_requirements(d_mm, coat_std)
            parsed_c = ITPCriteriaParser.parse_coating_criteria(f"{up_crit_lower} {up_name.lower()}")
            bad_cnt = parsed_c["max_repairs_per_pipe"] is not None and parsed_c["max_repairs_per_pipe"] > coat_req["max_repairs_per_pipe"]
            bad_single = parsed_c["max_single_repair_cm2"] is not None and parsed_c["max_single_repair_cm2"] > coat_req["max_single_repair_cm2"]
            bad_tot = parsed_c["max_total_repair_cm2"] is not None and parsed_c["max_total_repair_cm2"] > coat_req["max_total_repair_cm2"]
            bad_ov = parsed_c["min_patch_overlap_mm"] is not None and parsed_c["min_patch_overlap_mm"] < coat_req["min_patch_overlap_mm"]
            if bad_cnt or bad_single or bad_tot or bad_ov:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append(
                    f"🔴 KAPLAMA TAMİR LİMİTİ İHLALİ ({coat_req['standard_label']}): Boru başı max {coat_req['max_repairs_per_pipe']} tamir, tek ≤ {coat_req['max_single_repair_cm2']:.0f} cm², toplam ≤ {coat_req['max_total_repair_cm2']:.0f} cm², bindirme ≥ {coat_req['min_patch_overlap_mm']:.0f} mm!"
                )

        # 2ak. Flattening Test
        elif test_key == "flattening":
            if any(k in up_crit_lower for k in ("laminasyon serbest", "çatlak serbest", "crack permitted")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 YASSILTMA KUSURU: API 5L Madde 9.10.2 uyarınca dikiş açılması veya gövde çatlağı kesinlikle yasaktır!")

        # 2al. ERW Flash Trim & Groove
        elif test_key == "erw_flash_trim_weld":
            crit_clean = up_crit_lower.replace(",", ".")
            groove_m = re.search(r'(?:oyuk|groove|underfill)[^0-9]{0,20}(\d+(?:\.\d+)?)\s*mm', crit_clean)
            groove_val = float(groove_m.group(1)) if groove_m else None
            flash_clean = re.sub(r'(?:oyuk|groove|underfill)[^0-9]{0,20}\d+(?:\.\d+)?\s*mm', ' ', crit_clean)
            flash_vals = [float(v) for v in re.findall(r'(\d+(?:\.\d+)?)\s*mm', flash_clean) if float(v) <= 10.0]
            bad_groove = groove_val is not None and groove_val > 0.16
            bad_flash = bool(flash_vals) and max(flash_vals) > 1.15
            if bad_groove or bad_flash:
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 ERW ÇAPAK LİMİTİ AŞILDI: API 5L Madde 9.13.2 uyarınca iç çapak yüksekliği max 1.10 mm ve oyuk derinliği max 0.15 mm olmalıdır!")

        # 2am. ERW Metallography
        elif test_key == "erw_metallographic_seam":
            if any(k in up_crit_lower for k in ("martenzit serbest", "martensite permitted")):
                status = "NON_COMPLIANT"
                issue_type = "CRITERIA_VIOLATION"
                remarks.append("🔴 MARTENZİT YASAKTIR: ERW kaynak dikişinde martenzit yapısı kesinlikle yasaktır, tam normalizasyon tavlaması zorunludur!")

        # Final remarks formatting
        if not remarks:
            if is_botas:
                remarks_text = "🟢 BOTAŞ Çelik Boru Şartnamesi (4-NGTL-0-GN-P-002-5120 R7) ve hesaplanan boru parametrelerine tam uyumludur."
            else:
                remarks_text = "🟢 API Spec 5L 47. Baskı ve hesaplanan boru parametrelerine tam uyumludur."
        else:
            remarks_text = " ".join(remarks)

        return {
            "test_key": test_key,
            "category": master["category"],
            "test_name": master["test_name"],
            "calculated_target": master.get("calculated_target_str", "—"),
            "ndt_method_standard": master.get("ndt_method_standard", "—"),
            "ndt_acceptance_level": master.get("ndt_acceptance_level", "—"),
            "uploaded_frequency": up_freq or "—",
            "standard_frequency": std_freq,
            "uploaded_criteria": up_crit or "—",
            "standard_criteria": std_crit,
            "status": status,
            "issue_type": issue_type,
            "audit_remarks": remarks_text,
            "clause_ref": master["clause_ref"],
            "table_ref": master["table_ref"],
            "is_coating": master.get("is_coating", False),
            "reading_confidence": uploaded.get("reading_confidence", "HIGH"),
            "inspection_points": uploaded.get("inspection_points") or {"mfg": "—", "tpi": "—", "client": "—"}
        }
