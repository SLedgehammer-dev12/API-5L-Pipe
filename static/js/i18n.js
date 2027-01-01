/**
 * Client-side i18n dictionary and helper functions
 */
const I18N_DICTIONARY = {
    tr: {
        app_title: "API 5L PSL2 & BOTAŞ Boru Kalite Güvence Yazılımı",
        app_subtitle: "Boru Seçim, Kabul Kriterleri, Fabrika Test Denetimi & Et Kalınlığı Tasarım Motoru",
        nav_qaqc: "Boru Kalite Güvence & Kabul Matrisi",
        nav_verification: "Fabrika Test Doğrulama (PASS/FAIL)",
        nav_wall_thickness: "Et Kalınlığı Tasarım Aracı (ASME B31.8)",
        nav_itp_audit: "ITP Akıllı Denetim & AI Okuyucu",
        nav_schematic_3d: "2D / 3D Şematik Gösterim",
        sawh_title: "SAWH Spiral Bant Genişliği, Helis Açısı & Canlı İmalat Simülasyonu",
        sawh_sub: "B = π·D_mid·cos(α) • α = arccos(B/(π·D_mid)) • D_mid = D − t • P = π·D_mid·cot(α)",
        sawh_anim: "Şeridin boruya sarımı ve helisel tozaltı kaynağı (canlı simülasyon)",
        sawh_na: "SAWH borular için geçerlidir",
        nav_projects: "Proje & Revizyon",
        nav_about: "Hakkında & Yasal Uyarı",
        
        btn_add_pipe: "Yeni Boru Sütunu Ekle",
        btn_export_excel: "Excel (.xlsx) Olarak İndir",
        btn_export_pdf: "Resmi Rapor / PDF Yazdır",
        btn_save_project: "Projeyi Kaydet (JSON)",
        btn_load_project: "Proje Yükle",
        btn_verify: "Uygunluğu Doğrula (PASS/FAIL)",
        btn_calculate_design: "Et Kalınlığı Hesapla",
        btn_snapshot_3d: "📷 3D Görüntüyü Kaydet (PNG)",
        btn_collapse_all: "Tümünü Daralt",
        btn_expand_all: "Tümünü Genişlet",
        btn_feedback: "💬 Geri Bildirim & İletişim",
        
        search_placeholder: "Tabloda parametre veya standart ara (örn: uzama, ovalite, hydro, C)...",
        kpi_hydro_press: "Maks. Fabrika Test Basıncı",
        kpi_weight: "Nominal Birim Ağırlık",
        kpi_dt_ratio: "D/t Oranı & Tasarım",
        kpi_fracture: "ASME 841.1.2 Kırılma Emniyeti",
        
        footer_copyright: "© 2026 API 5L PSL2 & BOTAŞ Pipe QA/QC & Design Suite. Tüm Hakları Saklıdır.",
        footer_disclaimer_short: "Bu yazılım boru kalite güvence ve ön kabul hesaplamalarını hızlandırmak amacıyla hazırlanmıştır; projelerde nihai onay lisanslı baş mühendis sorumluluğundadır.",
        
        diameter: "Çap",
        wall_thickness: "Et Kalınlığı",
        manufacturing_process: "Üretim Yöntemi",
        material_grade: "Malzeme Kalitesi",
        design_factor: "Tasarım Faktörü",
        standard: "Şartname / Standart",
        design_pressure: "Tasarım Basıncı (Bar)",
        ocr_settings_btn: "OCR / LLM",
        itp_header_title: "ITP Akıllı Denetim & Standart Sapma Karşılaştırma Modülü",
        itp_header_desc: "İmalatçı veya taşeron ITP (PDF, Excel .xlsx/.xls veya taranmış görsel) dokümanlarını yerel OCR ve isteğe bağlı Hibrit LLM ile okuyun; test frekansları ve kabul kriterlerini API 5L 47. Baskı ve BOTAŞ master kütüphanesiyle kıyaslayıp sapmaları tespit edin.",
        itp_btn_demo: "Örnek ITP Dokümanı Yükle",
        itp_btn_export_excel: "Excel Raporu",
        itp_btn_export_pdf: "PDF Denetim Raporu İndir",
        itp_upload_title: "1. ITP Dokümanı Yükleme",
        itp_target_pipe_label: "Denetim Yapılacak Boru Kalemi:",
        itp_coating_std_label: "Kaplama Standardı (3LPE / HDPE):",
        itp_override_coating_label: "Kaplama Standardı:",
        itp_dropzone_prompt: "ITP Dokümanını Sürükleyin veya Seçin",
        itp_dropzone_hint: "Dijital/taranmış PDF, Excel (.xlsx/.xls) ve görsel dosyalar desteklenir",
        itp_btn_start: "Oku & Denetle",
        itp_btn_cancel: "İptal",
        itp_filter_all: "Tümü",
        itp_filter_fail: "Sadece Hatalar (🔴)",
        itp_filter_more: "Daha Sıkı (🟡)",
        itp_filter_pass: "Uyumlu (🟢)",
        itp_filter_review: "İnceleme Gerekli (⚠)",
        ocr_modal_title: "OCR & Hibrit LLM Okuma Ayarları",
        ocr_modal_backend_label: "Yerel OCR Motoru",
        ocr_modal_llm_toggle: "Hibrit LLM Desteğini Etkinleştir (Yalnızca düşük OCR güveninde)",
        ocr_modal_provider_label: "LLM Sağlayıcı",
        ocr_modal_ollama_model_label: "Yerel Ollama Modeli",
        ocr_modal_gemini_model_label: "Google Gemini Modeli",
        ocr_modal_gemini_key_label: "Gemini API Anahtarı",
        ocr_modal_clear_key: "Anahtarı Temizle",
        ocr_modal_kvkk_warning: "KVKK / Veri Gizliliği Uyarısı: Google Gemini bulut sağlayıcısı aktifken yerel OCR güveni düşük olan taranmış ITP sayfalarının görüntü ve metinleri Google sunucularına gönderilir. Kapalı ağ veya gizli dokümanlar için Yerel Ollama veya Salt Çevrimdışı OCR kullanın.",
        ocr_modal_save: "Ayarları Kaydet",
        ocr_modal_cancel: "Kapat",
        coating_title: "3LPE / HDPE Dış Kaplama Mühendislik, Sarfiyat & Kalite Kontrol",
        coating_sub: "BOTAŞ 5410 R1, DIN 30670 & ISO 21809-1 — Çapa Göre Kalınlık, FBE/Adhesive/HDPE Sarfiyatı, Cutback & Holiday Testi",
        coating_btn_3d: "3LPE 3D Model",
        coating_btn_2d: "2D Çizim",
        coating_btn_excel: "Kaplama Excel Föyü"
    },
    en: {
        app_title: "API 5L PSL2 & BOTAŞ Pipe QA/QC & Inspection Suite",
        app_subtitle: "Pipe Selection, Acceptance Criteria, Factory Acceptance Testing & Wall Thickness Design",
        nav_qaqc: "Pipe QA/QC & Acceptance Matrix",
        nav_verification: "Factory Test Verification (PASS/FAIL)",
        nav_wall_thickness: "Wall Thickness Design Tool (ASME B31.8)",
        nav_itp_audit: "ITP Smart Auditor & AI Reader",
        nav_schematic_3d: "2D / 3D Schematic Models",
        sawh_title: "SAWH Spiral Strip Width, Helix Angle & Live Forming Simulation",
        sawh_sub: "B = π·D_mid·cos(α) • α = arccos(B/(π·D_mid)) • D_mid = D − t • P = π·D_mid·cot(α)",
        sawh_anim: "Strip helical forming & submerged arc welding (live simulation)",
        sawh_na: "Applies to SAWH pipes only",
        nav_projects: "Project & Revision",
        nav_about: "About & Legal Disclaimer",
        
        btn_add_pipe: "Add New Pipe Column",
        btn_export_excel: "Download Excel (.xlsx)",
        btn_export_pdf: "Print Official Report / PDF",
        btn_save_project: "Save Project (JSON)",
        btn_load_project: "Load Project",
        btn_verify: "Verify Inspection Data (PASS/FAIL)",
        btn_calculate_design: "Calculate Wall Thickness",
        btn_snapshot_3d: "📷 Export 3D Snapshot (PNG)",
        btn_collapse_all: "Collapse All",
        btn_expand_all: "Expand All",
        btn_feedback: "💬 Feedback & Contact",
        
        search_placeholder: "Search parameter or standard in table (e.g. elongation, ovality, hydro, C)...",
        kpi_hydro_press: "Max Factory Hydro Pressure",
        kpi_weight: "Nominal Unit Weight",
        kpi_dt_ratio: "D/t Ratio & Design",
        kpi_fracture: "ASME 841.1.2 Fracture Control",
        
        footer_copyright: "© 2026 API 5L PSL2 & BOTAŞ Pipe QA/QC & Design Suite. All Rights Reserved.",
        footer_disclaimer_short: "This software is developed for engineering QA/QC and pre-acceptance calculations; final project approvals are the sole responsibility of the licensed chief engineer.",
        
        diameter: "Diameter",
        wall_thickness: "Wall Thickness",
        manufacturing_process: "Manufacturing Process",
        material_grade: "Material Grade",
        design_factor: "Design Factor",
        standard: "Specification / Standard",
        design_pressure: "Design Pressure (Bar)",
        ocr_settings_btn: "OCR / LLM",
        itp_header_title: "ITP Smart Audit & Standard Deviation Comparison Module",
        itp_header_desc: "Read manufacturer or subcontractor ITP documents (PDF, Excel .xlsx/.xls or scanned image) with local OCR and optional Hybrid LLM; compare frequencies and criteria against the API 5L 47th Ed. and BOTAŞ master library.",
        itp_btn_demo: "Load Sample ITP Document",
        itp_btn_export_excel: "Excel Report",
        itp_btn_export_pdf: "Download PDF Audit Report",
        itp_upload_title: "1. Upload ITP Document",
        itp_target_pipe_label: "Target Pipe Item to Audit:",
        itp_coating_std_label: "Coating Standard (3LPE / HDPE):",
        itp_override_coating_label: "Coating Standard:",
        itp_dropzone_prompt: "Drag & Drop or Select ITP Document",
        itp_dropzone_hint: "Digital/scanned PDF, Excel (.xlsx/.xls) and image files supported",
        itp_btn_start: "Scan & Audit",
        itp_btn_cancel: "Cancel",
        itp_filter_all: "All",
        itp_filter_fail: "Non-Compliant (🔴)",
        itp_filter_more: "More Stringent (🟡)",
        itp_filter_pass: "Compliant (🟢)",
        itp_filter_review: "Review Needed (⚠)",
        ocr_modal_title: "OCR & Hybrid LLM Extraction Settings",
        ocr_modal_backend_label: "Local OCR Engine",
        ocr_modal_llm_toggle: "Enable Hybrid LLM Fallback (Only on low OCR confidence)",
        ocr_modal_provider_label: "LLM Provider",
        ocr_modal_ollama_model_label: "Local Ollama Model",
        ocr_modal_gemini_model_label: "Google Gemini Model",
        ocr_modal_gemini_key_label: "Gemini API Key",
        ocr_modal_clear_key: "Clear Key",
        ocr_modal_kvkk_warning: "Privacy Notice: When cloud Google Gemini is active, scanned ITP page images/text with low local OCR confidence are sent to Google cloud servers. Use Local Ollama or offline OCR for confidential documents.",
        ocr_modal_save: "Save Settings",
        ocr_modal_cancel: "Close",
        coating_title: "3LPE / HDPE External Coating Engineering, Consumption & QC",
        coating_sub: "BOTAŞ 5410 R1, DIN 30670 & ISO 21809-1 — Diameter-Tiered Thickness, FBE/Adhesive/HDPE Consumption, Cutback & Holiday Test",
        coating_btn_3d: "3LPE 3D Model",
        coating_btn_2d: "2D Drawing",
        coating_btn_excel: "Coating Excel Sheet"
    }
};

let currentLang = "tr";

function setLanguage(lang) {
    if (I18N_DICTIONARY[lang]) {
        currentLang = lang;
        document.documentElement.lang = lang;
        ["tr", "en"].forEach(code => {
            const btn = document.getElementById(`btn-lang-${code}`);
            if (!btn) return;
            const active = code === lang;
            btn.setAttribute("aria-pressed", active ? "true" : "false");
            btn.classList.toggle("bg-blue-600", active);
            btn.classList.toggle("text-white", active);
            btn.classList.toggle("text-slate-300", !active);
        });
        document.querySelectorAll("[data-i18n]").forEach(el => {
            const key = el.getAttribute("data-i18n");
            if (I18N_DICTIONARY[lang][key]) {
                el.innerText = I18N_DICTIONARY[lang][key];
            }
        });
        document.querySelectorAll("[data-i18n-placeholder]").forEach(el => {
            const key = el.getAttribute("data-i18n-placeholder");
            if (I18N_DICTIONARY[lang][key]) {
                el.setAttribute("placeholder", I18N_DICTIONARY[lang][key]);
            }
        });
        localStorage.setItem("api5l_lang", lang);
        if (typeof window.onLanguageChanged === "function") {
            window.onLanguageChanged(lang);
        }
    }
}

function t(key) {
    return I18N_DICTIONARY[currentLang][key] || key;
}
