# Sürüm Notları / Release Notes - v2.17.0

**Tarih / Date:** 2027-01-01
**Odak / Focus:** Güvenlik-Kritik QA/QC Düzeltmeleri, Güvenlik Sertleştirme, Performans, Toplu MTC Doğrulama, API 5L Ek H & Ek G

## Yenilikler ve Düzeltmeler / What's New & Fixed

### 1. Güvenlik-Kritik Mühendislik ve Doğruluk (#1, #2, #5, #6)
- **Ortak API 5L Tablo 11 Et Kalınlığı Toleransları & BOTAŞ Hidrostatik Faktörü:** `WallThicknessEngine.compute_wall_thickness_tolerances()` üzerinden `DeratingEngine`, `PipeQAQCEngine` ve `WallThicknessEngine` birebir aynı API 5L Tablo 11 ve BOTAŞ 5120_R7 Madde 5.5 toleranslarını kullanıyor; `DeratingEngine` BOTAŞ varsayılan hidrostatik test faktörü `%100 SMYS` (Madde 8.4) olarak düzeltildi.
- **Global ASME Tablo Koruması & Toleranslı Fallback:** `WallThicknessEngine.calculate_wall_thickness()` artık global `ASME_B36_10_TABLE` / `ASME_B36_19_TABLE` listelerini mutasyona uğratmıyor ve tablo üstü kalınlıklarda negatif toleransı kapsayan güvenli kalınlık seçiyor.
- **HTTP 500 Çökme Korumaları:** `D > 1422 mm` (>56") API 5L borularında `"Anlaşmaya bağlıdır."` toleransları `core/test_plan.py` ve `core/verification_engine.py` içinde güvenli işleniyor; boş/Türkçe virgüllü MTC değerleri normalize ediliyor; global `@app.exception_handler(ValueError)` geçersiz sayısal girdilerde HTTP `400` döndürüyor.
- **ITP Yanlış Red Düzeltmeleri:** Kaynak dikiş yüksekliği (iç/dış ayrı + `t > 13 mm` bağlam temizleme), BOTAŞ tepeleşme/peaking (`3.20 mm` ile hizalı sayısal kontrol) ve ERW çapak alma (`oyuk ≤ 0.15 mm` / `iç çapak ≤ 1.10 mm` ayrımı) kuralları düzeltildi.

### 2. Güvenlik ve Sağlamlaştırma (#7, #8, #14)
- **CSRF Koruması:** `POST /api/itp/upload-and-audit` ve yeni `POST /api/verify-batch` endpoint'leri `_require_local_csrf(request)` ile korunuyor (`X-CSRF-Token`).
- **Excel Formül Enjeksiyonu Koruması:** `safe_excel_text()` ve `sanitize_workbook()` `core/_excel_style.py`'ye taşındı ve tüm 11 Excel dışa aktarımına uygulandı.
- **Matris PDF XML Kaçışı & Updater Sertleştirme:** `PDFExporter.export_matrix_pdf` tüm dinamik metinleri `_p_esc()` ile kaçışlıyor; `core/updater.py` semver ve `https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases` doğrulaması yapıyor; arayüzde `esc()` + `rel="noopener noreferrer"` uygulanıyor.
- **HTTP Güvenlik Başlıkları & Ertelenmiş Three.js:** `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` ve `Content-Security-Policy` middleware'i eklendi; Three.js/OrbitControls `defer crossorigin="anonymous"` ile yükleniyor.

### 3. Performans, UX ve i18n (#3, #4, #9, #10, #11, #12, #13)
- Sekme 6 proje/EN 10204 3.1 sertifika alanları açılışta ve `.pipeproj` içe aktarmada `populateProjectMetadataForm()` ile yükleniyor (sessiz veri kaybı giderildi).
- Sekme 5 `"+ Dokümandaki Boruyu Projeye Ekle"` butonu ölü fonksiyonlar yerine `await calculateAndRenderAll()` çağırıyor.
- Gizli sekmelerde 60fps canvas/API çağrıları ertelendi (`schematicDirty`, `testPlanDirty`); matris sütun seçimi `highlightActivePipeColumn()` ile yerinde güncelleniyor.
- WebGL GPU bellek sızıntıları (`gridHelper`, `Line`/`LineSegments`, `OrbitControls`, `forceContextLoss`) ve 40ms `setTimeout` yarışı giderildi.
- `ITPAuditEngine` anahtar kelimeleri ve yüklenen satırlar bir kez normalize ediliyor; `pipes` listeleri `max_length=100` ile sınırlandı; ağır hesaplar `run_in_threadpool` içine alındı.
- `templates/report_template.html` bozuk satır kapanışı ve yetim hücre düzeltildi; TR/EN dil seçici vurgusu, `<html lang>`, matris yeniden çizimi, Excel hata/i18n koruması, dar ekran sticky sütunları ve modal `Escape`/ARIA desteği eklendi.

### 4. Yeni Mühendislik Yetenekleri (#15, #16, #17)
- **Toplu Çoklu Döküm (Batch Multi-Heat) MTC Doğrulama:** `GET /api/verify-batch/template` (.xlsx şablon) ve `POST /api/verify-batch` (.xlsx/.csv, maks. 500 satır) + Sekme 3 lot özet tablosu ve satır detay inceleme.
- **API 5L Ek H (Sour Service / H₂S):** `sour_service` bayrağı, Tablo H.1 kimya üst limitleri, `250 HV10 (Annex H)` sertlik sınırı, NACE TM0284 HIC (`CLR/CTR/CSR`) ve NACE TM0177 SSC kontrolleri + Boru Ekleme modalı seçeneği.
- **API 5L Ek G Sünek Çatlak Durdurma ($C_{v,\text{arrest}}$):** Battelle basitleştirilmiş SI denklemi, X80+ düzeltmesi ve Tablo 22 alt-boyut $\Delta T$ sıcaklık kayması hesabı + KPI kartı gösterimi.

---

# Sürüm Notları / Release Notes - v2.16.0

**Tarih / Date:** 2026-12-19
**Odak / Focus:** ITP Akıllı Denetimde HDPE/3LPE Kaplama Standardı Seçici ve `CoatingEngine` Tabanlı Sayısal Denetim

## Yenilikler / What's New

### 1. Kaplama Standardı Seçimi ve Otomatik Algılama (`Auto` / Override)
- **Sekme 5 (ITP Akıllı Denetim) Kaplama Standardı Seçici:** ITP yükleme öncesinde (`#itp-coating-standard-select`) ve analiz sonrası hizalama/override panelinde (`#itp-override-coating-standard`) **Otomatik — Dokümandan Algıla (`auto`)**, **BOTAŞ 5410 R1**, **DIN 30670-N-v/S-v**, **DIN 30670-N-n/S-n**, **ISO 21809-1 Class B3** ve **ISO 21809-1 Class B2** seçenekleri eklendi.
- **Doküman Bazlı Otomatik Tespit:** `core/unlimited_ocr_engine.py` (`detect_itp_metadata`) metinden kaplama standardını (`BOTAS_5410`, `ISO_21809_1_B3`/`B2`, `DIN_30670_SV`/`NN`) otomatik çıkarır; `/api/itp/upload-and-audit` yalnızca `auto` modunda algılanan standardı uygular, kullanıcının manuel seçimi her zaman korunur (`resolve_coating_standard`).

### 2. `CoatingEngine` Tabanlı Gerçek Sayısal ITP Kaplama Denetimi
- **Yayınlanmış Standart Kalınlık Kademeleri:** `core/coating_engine.py` içindeki `_THICKNESS_TIERS_MM` tablosu `BOTAS_5410`, `DIN_30670_NN`, `DIN_30670_SV`, `ISO_21809_1_B2` ve `ISO_21809_1_B3` için gerçek yayınlanmış kademelere göre güncellendi.
- **Genişletilmiş Kriter Çıkarımı (`parse_coating_criteria`):** `core/itp_criteria_parser.py` artık yapıştırıcı (`adhesive_um`), tuz kirlenmesi (`salt_mg_m2`), katodik ayrılma (`cd_radius_mm`), girinti (`indent_23c_mm`, `indent_50c_mm`), kaynak payı (`cutback_min_mm`/`max_mm`, `pe_bevel_max_deg`) ve tamir limitlerini ReDoS-sınırlı regex desenleriyle ayrıştırıyor.
- **Dinamik ITP Master Planı ve Denetim Motoru (`core/test_plan.py`, `core/itp_audit_engine.py`):** 9 kaplama kategorisi (`coating_thickness`, `coating_holiday`, `coating_peel`, `coating_impact`, `coating_cd`, `coating_blasting`, `coating_indentation`, `coating_cutback`, `coating_repair`) artık seçili veya algılanan kaplama standardının sayısal gereksinimlerine göre `MORE_STRINGENT` / `COMPLIANT` / `INSUFFICIENT` kararları üretiyor.

### 3. Doğrulama ve Testler
- `tests/test_itp_pipeline.py` ve `tests/test_coating_engine.py` altına kaplama standardı seçimi, override davranışı ve sayısal HDPE/3LPE uygunluk kuralları için yeni testler eklendi.
- Canlı tarayıcı doğrulamasında Sekme 5 kaplama seçici ve `/api/itp/audit-manual` yeniden denetim akışı (`ISO_21809_1_B3` -> `3.7 mm`, `DIN_30670_NN` -> `2.5 mm`) sıfır hata ile doğrulandı.

---

# Sürüm Notları / Release Notes - v2.15.0

## 🛡️ API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence — 3LPE / HDPE Dış Kaplama Mühendislik, 2D/3D Görselleştirme & QC Modülü (v2.15.0)

Bu sürüm (**v2.15.0**), **3 Katmanlı Polietilen (3LPE / HDPE) Dış Kaplama** için uçtan uca mühendislik hesaplama, malzeme sarfiyatı, 2D/3D etkileşimli kesit & cutback görselleştirme, fabrika kalite kontrol (`PASS/FAIL`) ve kurumsal Excel föyü modülünü ekler.

---

### 🌟 v2.15.0 ile Gelen Başlıca Yenilikler

1. **🛡️ 3LPE / HDPE Dış Kaplama Mühendislik Motoru ([`core/coating_engine.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/core/coating_engine.py)):**
   - **5 Standart Profili:** `BOTAŞ 5410 R1 (Tip S-v Güçlendirilmiş HDPE)`, `DIN 30670 S-v/N-v`, `DIN 30670 N-n/S-n`, `ISO 21809-1 Class B3` ve `ISO 21809-1 Class B2`.
   - **Çapa Göre Kademeli Kalınlık:** Normal sınıf (`1.8 – 3.0 mm`) ve güçlendirilmiş sınıf (`2.5 – 3.7 mm`) kalınlık basamakları ile kaynak kepi üzeri `-10%` alt sınırı.
   - **Katman Sarfiyatı & Ağırlık:** $\rho_{\text{FBE}} = 1450$, $\rho_{\text{Adh}} = 930$, $\rho_{\text{HDPE}} = 950\text{ kg/m}^3$ yoğunluklarıyla `kg/m`, `kg/boru`, `kg/km`, kaplamalı dış çap (`Coated OD`) ve toplam kaplamalı boru ağırlığı hesabı.
   - **Fabrika Kalite Kontrol (`PASS/FAIL`):** Gövde/kaynak kalınlığı, FBE/yapıştırıcı mikronu, cutback (`80–100 mm` / `100–150 mm`), Holiday test gerilimi (BOTAŞ sabit `25.0 kV`, diğerleri `min(25.0, 5 + 5·t)`), darbe enerjisi (`J`), soyulma (`N/cm`) ve kumlama pürüzlülüğü (`Rz`) doğrulaması.

2. **📐 2D SVG & 🧊 3D WebGL Katmanlı Görselleştirme ([`static/js/specimen_drawings.js`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/static/js/specimen_drawings.js), [`static/js/specimen_visualizer_3d.js`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/static/js/specimen_visualizer_3d.js)):**
   - Çelik + FBE Astar + Yapıştırıcı + HDPE Dış Kılıf halkalarını, boru ucu cutback mesafesini ve `20°–30°` PE pah yakasını gösteren canlı 2D mühendislik kesiti ve 270° kesitli Three.js 3D model.

3. **📊 2. Sekme Arayüz Kartı, API & Kurumsal Excel Föyü ([`app.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/app.py), [`core/excel_exporter.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/core/excel_exporter.py), [`templates/index.html`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/templates/index.html), [`static/js/app.js`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/static/js/app.js)):**
   - `POST /api/coating-calc`, `POST /api/export-coating-excel` ve tam TR/EN i18n desteğiyle [`.xlsx`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/core/excel_exporter.py) föy çıktısı.

4. **✅ Test & Doğrulama:**
   - `pytest -q`: **127 passed, 2 skipped** ([`tests/test_coating_engine.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/tests/test_coating_engine.py) dahil).
   - Golden master regresyon testleri: **2 passed, 2 skipped**; `ruff check .` ve canlı tarayıcı 2D/3D/Excel doğrulaması geçti.

---

# Sürüm Notları / Release Notes - v2.14.0

## 🧠 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence — Air-Gapped OCRia-nano, Hibrit OCR/Excel/LLM & HITL ITP Denetçisi (v2.14.0)

Bu sürüm (**v2.14.0**), ITP (Muayene ve Test Planı) doküman okuma altyapısını tamamen yenileyerek **çevrimdışı gömülü `OCRia-nano` sinirsel tablo motoru (Seçenek B)**, **çok katmanlı işletim sistemi OCR / Tesseract TSV / doğrudan `.xlsx` & `.xls` okuma**, **fail-closed güvenlik kapıları**, **isteğe bağlı Katman-3 Hibrit LLM desteği (yerel Ollama veya Google Gemini)** ve **insan doğrulamalı (HITL) denetim arayüzünü** sunar.

---

### 🌟 v2.14.0 ile Gelen Başlıca Yenilikler ve İyileştirmeler

1. **🧠 Çevrimdışı `OCRia-nano` (`liteparse`) & Çok Katmanlı Yerel OCR Altyapısı ([`core/ocr_backends.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/core/ocr_backends.py)):**
   - **Seçenek B (Air-Gapped Paketleme):** 95.5 MB boyutundaki `ocria-nano` ONNX model paketi [`tools/bundle_ocria_model.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/tools/bundle_ocria_model.py) ile masaüstü paketlere (`.dmg` / `.exe`) gömülür; internet olmadan taranmış ITP tablolarını okur.
   - **Çapraz Platform Yedekleme Sırası (`auto`):** `OCRia-nano` → macOS Apple Vision (`ocrmac`) → Windows WinRT OCR → Tesseract TSV + uzamsal koordinat (`bbox`) tablo yeniden yapılandırma ve 4 yönlü otomatik açı denemesi.
   - **PIL Ön İşleme:** EXIF döndürme, düşük çözünürlük ölçekleme, renkli kaşe/mühür bastırma, dengesiz ışık normalizasyonu ve ±4° eğrilik düzeltme.
   - **Doğrudan Excel (`.xlsx` / `.xls`) Desteği:** ZIP-bomba, makro (`.bin` / `vbaProject`) ve dış bağlantı korumalı doğrudan elektronik tablo çıkarımı.

2. **🛡️ Fail-Closed Güvenlik & Hibrit PDF Sayfa Ayrımı ([`core/unlimited_ocr_engine.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/core/unlimited_ocr_engine.py), [`core/schemas.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/core/schemas.py)):**
   - Gerçek doküman yüklemelerinde başarısız okuma durumunda sessiz örnek/demo veri ikamesi kaldırıldı; yapılandırılmış `error_code` (`empty_file`, `encrypted_pdf`, `corrupt_pdf`, `corrupt_image`, `corrupt_spreadsheet`, `ocr_unavailable`, `ocr_timeout`) ile güvenli durdurma uygulanır.
   - Sayfa bazında hibrit PDF işleme (dijital sayfalar `find_tables()`, taranmış sayfalar yerel OCR kuyruğuna), şifreli PDF engeli, piksel/sayfa/zaman sınırı ve uzak OCR API SSRF koruması (IPv6-eşlenmiş adresler dahil).

3. **🤖 İsteğe Bağlı Katman-3 Hibrit LLM & Gizli Anahtar İzolasyonu ([`core/ocr_llm_fallback.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/core/ocr_llm_fallback.py), [`app.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/app.py)):**
   - Varsayılan olarak **kapalıdır**; yalnızca kullanıcı etkinleştirdiğinde ve yerel OCR düşük güven verdiğinde çalışır (`auto` modunda önce `127.0.0.1` Ollama, yoksa Gemini).
   - `GET /api/ocr/status` ve `X-CSRF-Token` + yerel `Host`/`Origin` korumalı `PATCH /api/ocr/settings` eklendi; Gemini API anahtarı `0o600` izinli `ocr_secrets.json` dosyasında izole edilir.
   - Halüsinasyon önleme: LLM satırları `ExtractedITPItem` şemasıyla doğrulanır ve `reading_confidence = "MEDIUM"` sınırını aşamaz.

4. **🎛️ Yeni Arayüz, OCR/LLM Ayar Modalı & HITL Satır Düzenleme ([`templates/index.html`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/templates/index.html), [`static/js/app.js`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/static/js/app.js), [`static/js/i18n.js`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/static/js/i18n.js), [`core/i18n.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/core/i18n.py)):**
   - Dinamik motor durum rozeti (`#itp-ocr-status-pill`), **OCR / LLM Ayar Modalı** (canlı **KVKK / Veri Gizliliği** uyarısı dahil), 90 sn iptal edilebilir tarama çubuğu ve okuma kaynağı/kurtarma bandı.
   - **HITL İnceleme:** `İnceleme Gerekli (⚠)` filtresi, düşük güvenli satır vurgusu ve satır içi `✏️` düzenleme + yeniden denetleme akışı (tam TR/EN i18n uyumlu).

5. **✅ Test & Kalite Güvencesi:**
   - `pytest -q`: **123 passed, 2 skipped** (canlı `OCRia-nano` taranmış PDF testi, `.xlsx` testleri, CSRF/`0o600` izolasyon testleri ve arayüz kontrolleri dahil).
   - Golden master regresyon testleri: **2 passed, 2 skipped**; `ruff check .` ve canlı tarayıcı uçtan uca ITP/OCR/HITL arayüz doğrulaması geçti.

---

# Sürüm Notları / Release Notes - v2.13.0

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.13.0)

Bu sürüm (**v2.13.0**), **Akıllı ITP Denetim Motoru & Frekans Kanonikleştirmesi**, **BOTAŞ 5120_R7 Madde 5.5 İmalat Düşümü & Standart Minimum Et Kalınlığı Hesabı**, **Çift Platformlu Otonom Ajan/Beceri Mimarisi (Google Antigravity & OpenCode)** ve **119 Kapsamlı Test Doğrulaması** ile donatılmıştır.

---

### 🌟 v2.13.0 ile Gelen Başlıca Yenilikler ve İyileştirmeler

1. **📋 Akıllı ITP Denetim Motoru & Frekans Kanonikleştirmesi:**
   - **Kanonik Frekans Sınıflandırması:** `core/itp_audit_engine.py` içinde `FrequencyCanonical` ve `FrequencyNormalizer` mimarisi kuruldu.
   - **Yetersiz/Seyrek Test Tespiti (Inadequate/Sparse Sampling):** Şartnamelere aykırı seyrek test frekansları (`1/5`, `1/10`, `1 per 100`, `50 boruda 1`, `sample 1 per shift`, `%5-%10 spot` vb.) otomatik olarak tespit edilir ve denetim raporunda `NON_COMPLIANT` bayrağıyla işaretlenir.
   - **Kompozit Denetim Paketleri:** `dimensional_bundle` ve `weld_geometry_bundle` ile çoklu boyutsal ve dikiş muayene maddeleri API 5L / BOTAŞ frekanslarıyla paket halinde doğrulanır.
   - **OCR & Metin Ayrıştırma İyileştirmeleri:** `core/itp_criteria_parser.py` Türkçe karakter normalizasyonu (`norm_tr`), `core/unlimited_ocr_engine.py` tablo/üstveri tespiti ve `POST /api/itp/upload-and-audit` endpoint güvenliği (dosya adı sanitizasyonu, DoS koruması).
   - **Yeni Doğrulama Testleri:** [`tests/test_itp_pipeline.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/tests/test_itp_pipeline.py) ile 12 yeni uçtan uca boru hattı testi eklendi.

2. **📉 BOTAŞ 5120_R7 Madde 5.5 İmalat Düşümü & Standart Minimum Et Kalınlığı Hesabı ($t_{\min}$):**
   - **Şartname Kademeli Düşüm:** `core/wall_thickness_engine.py` içine `get_botas_wall_negative_tolerance` metodu entegre edildi:
     * $t < 8.71\text{ mm}$ için $-0.04\text{ mm}$
     * $8.71 \le t < 12.71\text{ mm}$ için $-0.10\text{ mm}$
     * $t \ge 12.71\text{ mm}$ için $-0.15\text{ mm}$
   - **Standart Tolerans Analizi:** `compute_standard_min_wall_thickness` metodu ile hem BOTAŞ hem de API 5L Tablo 11 alt sınırları hesaplanıp `t_min_standard_mm` ve `standard_tolerance_rule` olarak doğrudan tasarım çıktısına yansıtıldı.
   - **Derating Entegrasyonu:** `core/derating_engine.py` BOTAŞ ve API 5L gerçek imalat alt toleransları ile uyumlu hale getirildi.

3. **🤖 Çift Platformlu Otonom Ajan & Beceri Mimarisi (Google Antigravity & OpenCode):**
   - **Tam Parite ve Senkronizasyon:** Hem Google Antigravity ([`.agents/`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/.agents/)) hem de OpenCode ([`.opencode/`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/.opencode/)) dizinlerinde çalışan 8 otonom alt ajan (`improver`, `qa-auditor`, `perf-analyst`, `ux-reviewer`, `feature-scout`, `refactor-architect`, `verifier`, `ponytail-reviewer`) dual-architecture ile eşitlendi.
   - **OpenCode Regex / Zod Uyumluluğu:** Ajan ön başlıklarındaki renkler 6 haneli Hex kod formatına (`^#[0-9a-fA-F]{6}$`) dönüştürüldü; `opencode.json` şeması düzeltildi.
   - **Mühendislik Becerileri (Skills):** `improvement-loop`, `ponytail`, `ponytail-audit`, `ponytail-debt`, `ponytail-gain`, `ponytail-help`, `ponytail-review`, `stageshow`.
   - **Araçlar ve Testler:** [`tools/sync_agents_and_skills.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/tools/sync_agents_and_skills.py), [`tools/sync_ponytail.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/tools/sync_ponytail.py) ve [`tests/test_agents_skills_sync.py`](file:///Users/macbook/Documents/Kodlama/API%205L%20Pipe/tests/test_agents_skills_sync.py).

4. **✅ Test & Kalite Güvencesi:**
   - Test paketi: `pytest -q`: **119 passed, 2 skipped** (%100 başarı).
   - Golden master regresyon testleri: **2 passed, 2 skipped** (tam uyum).

---

# Sürüm Notları / Release Notes - v2.12.0

## 🛡️ API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence Süiti (v2.12.0)

Bu sürüm (**v2.12.0**), **güvenlik kritik düzeltmeler**, **uçtan uca girdi doğrulaması**, **performans iyileştirmeleri** ve **matris PDF kapsam tamamlama** içerir. Tüm değişiklikler 103 test + golden master ile doğrulanmıştır.

---

### 🌟 v2.12.0 ile Gelen Başlıca Yenilikler ve Düzeltmeler

1. **🛡️ Güvenlik Kritik Düzeltmeler:**
   - **BOTAŞ Düzlük Limiti:** BOTAŞ 5120 R7 Madde 5.5'e göre `%0.10 × L` (12 m boruda 12 mm). Önceki `%0.15` değeri uygunsuz boruyu UYGUN gösteriyordu.
   - **Et Kalınlığı Güvenlik Bayrağı:** Tolerans-altı minimum esas alınıyor; ölü koşul kaldırıldı.
   - **Fail-Fast Girdi Doğrulaması:** Et kalınlığı, derating, bevel, hidrostatik ve düzlük hesaplarında fiziksel anlamsız girdiler (negatif basınç/çap/cidar, `F=72`, 0 bar test) 422/400 ile reddediliyor.
   - **Boru Değişiminde Sıfırlama:** Yanlış boruya ait doğrulama raporu ihracı engellendi.

2. **⚡ Performans:** ITP OCR ve tüm Excel/PDF export işlemleri arka plan thread'lerine taşındı; ağır işlemler sırasında arayüz donmuyor.

3. **🎨 UX:** Verify ve et kalınlığı formlarında yükleniyor durumu, hata bildirimleri ve çift gönderim engeli.

4. **📄 Matris PDF:** TEST FREKANSI bölümü ve eksik ~23 satır (DWTT, sertlik, mandrel, flattening, çevre toleransları vb.) eklendi; ekran/Excel ile aynı kapsam.

5. **🤖 Altyapı:** Tek-nokta iyileştirme döngüsü ajanları (`.opencode/`) ve ortak Excel stil modülü (`core/_excel_style.py`).

---

# Sürüm Notları / Release Notes - v2.11.0

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.11.0)

Bu ana sürüm (**v2.11.0**), **Boru Kalite Güvence ve Kabul Matrisi Resmi PDF Raporlama Motoru**, **Et Kalınlığı Eksi Tolerans Alt Sınırı (Underflow) & Barlow Basınç İndirgeme (Derating) Analiz Modülü** ve **95/95 Kapsamlı Test Doğrulaması** ile donatılmıştır.

---

### 🌟 v2.11.0 ile Gelen Başlıca Yenilikler ve İyileştirmeler

1. **📄 Kalite Güvence ve Boyutsal Tolerans Matrisi Resmi PDF Raporu:**
   - **Tek Tıkla Çıktı:** Arayüzün üst araç çubuğuna ve matris tablosuna **"📄 PDF Raporu"** butonları eklendi.
   - **Yatay A4 (Landscape) Mühendislik Düzeni:** ReportLab ve `NumberedCanvas` (iki geçişli sayfalama "Sayfa X / Y") ile tam sayfa kurumsal mühendislik belgesi.
   - **5 Kapsamlı Bölüm:**
     * 1. Genel Boru Özellikleri ve Tasarım Verileri
     * 2. Boyutsal Toleranslar (API 5L Tablo 9-14 & BOTAŞ 8.1.2)
     * 3. Kimyasal Bileşim & Karbon Eşdeğeri Sınırları (API 5L Tablo 5 & BOTAŞ Çizelge 2)
     * 4. Mekanik Dayanım & Darbe Tokluğu (API 5L Tablo 7, 8 & BOTAŞ Çizelge 3)
     * 5. Fabrika Hidrostatik Testi & ASME B31.8 Tasarım Emniyeti
   - **Resmi Mühendislik Onay & İmza Bloğu:** İmalatçı Kalite Kontrol Mühendisi, Boru QA/QC Şefi / IWE ve BOTAŞ / Müşteri Temsilcisi için 3'lü kaşe/imza kutuları.
   - **Görüntüleme & İndirme:** Tarayıcıda yeni sekmede görüntülenirken aynı zamanda otomatik `.pdf` indirmesi yapılır.

2. **📉 Et Kalınlığı Eksi Tolerans Alt Sınırı (Underflow) & Barlow Derating Analiz Motoru:**
   - **API 5L Tablo 11 & BOTAŞ 8.1.2.4 Tolerans Alt Sınırı ($t_{\min}$):** Kaynaklı borularda $-\%10.0$ (BOTAŞ $t \ge 15\text{ mm}$ için $-\%8.0$), dikişsiz borularda $-\%12.5$ alt sınır hesabı.
   - **ASME B31.8 Madde 841.1 Barlow Basınç Kapasite Kaybı ($\Delta P$):** Nominal ile alt tolerans sınırı arasındaki güvenli tasarım basıncı kapasite düşüşü ve kayıp yüzdesi.
   - **API 5L Madde 10.2.6.7 Hidrotest Gerilme Sıçraması:** Fabrika test basıncında nominalde $\%90-\%95\text{ SMYS}$ olan gerilmenin $t_{\min}$'de akma sınırına ($\ge \%100\text{ SMYS}$) sıçrama riski denetimi.
   - **API 5L Madde 9.11.3 Çelik Kütle Sapması:** Boru başına doğrusal kütle farkı ($\text{kg/m}$ ve boru boyu başına $\text{kg}$).
   - **2D & 3D Görselleştirme:** 2D dinamik kesit SVG (`pipe_derating`), 270° kesitli parıltılı 3D WebGL modeli (`buildPipeDerating3D`) ve 7 bölümlü kurumsal Excel hesap föyü (`export_derating_report`).

3. **🛠️ Arayüz Kararlılığı ve Sözdizimi Düzeltmeleri:**
   - JavaScript template literal sözdizimi `.toFixed(1)` ile temizlendi.
   - BOTAŞ otomatik doldurma / elle parametre girişi görünürlük kontrolleri güçlendirildi.
   - 95 testin 95'i de eksiksiz geçti (%100 Başarı).

---

### 💻 İndirme Bağlantıları (v2.11.0)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.11.0.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.11.0/API-5L-Pipe-Windows-x64-v2.11.0.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.11.0.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.11.0/API-5L-Pipe-macOS-v2.11.0.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

# Sürüm Notları / Release Notes - v2.10.1 (Hotfix)

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.10.1)

Bu hotfix sürümü (**v2.10.1**), **ASTM A370 & API 5L numune 2D/3D modellerinin standart uyumu**, **üç boyutlu etkileşimli WebGL numune görselleştiricisi** ve **kaynak/geometri ölçüm frekansı önerileri**ni getirir.

---

### 🌟 v2.10.1 ile Gelen Başlıca Yenilikler ve Düzeltmeler

1. **🔬 ASTM A370 Gövde Çekme Numuneleri (Dikişsiz Saf Ana Metal):**
   - **Çekme Şerit (`tensile_strip`):** ASTM A370 Şekil 3 dog-bone omuzlu geometri ($W=38.1\text{ mm}$, $G=50.0\text{ mm}$, $R \ge 25\text{ mm}$). Boru gövdesinden alındığı için kaynak dikişi ve ITAB kaldırıldı.
   - **Yuvarlak Çubuk (`tensile_round`):** ASTM A370 Şekil 4/5 ve Tablo 21 torna finişli silindirik mastar ($d=12.7 / 8.9 / 6.4\text{ mm}$). Gövde cidar ortasından alındığı için kaynak dikişi kaldırıldı.

2. **⚡ Kaynak Çekme Testi Numunesi (`tensile_weld`):**
   - ASTM A370 Şekil A2.3 ve API 5L 10.2.3.3 enine kaynak numunesi oluşturuldu. Çekme kuvveti eksenelken kaynak dikişi tam ortada **enine ($Z$ ekseni)** konumlandırıldı; taç pasosu, kök paso ve dalgalanmalar eklendi.

3. **🔨 Çentik Darbe (CVN) & DWTT Fiziksel Test Doğrulaması:**
   - **Charpy V-Çentik (`charpy`):** 45° V-çentik alttaki $40\text{ mm}$ örs mesnetleri tarafına (çekme gerilmesi yüzeyine) yerleştirildi; sarkaç çekici ters düz basma yüzeyine vuracak şekilde düzeltildi.
   - **DWTT (`dwtt`):** 45° pres-çentik altta $254\text{ mm}$ örs mesnetleri tarafına, düşen ağırlık çekici üst düz kenara vuracak şekilde hizalandı.

4. **🧊 3D Etkileşimli Numune Görselleştiricisi (WebGL / Three.js):**
   - ITP modalında 2D Teknik Çizim ve 3D Etkileşimli Model arasında dinamik geçiş düğmeleri, OrbitControls ile 360° döndürme, yakınlaştırma, tel kafes modu eklendi.

5. **📏 Kaynak & Geometri Ölçüm Frekansı Önerileri:**
   - `Radial Offset`, `Kaynak Yüksekliği`, `Misalignment`, `Boru Ucu Çatılaşma / Diklik` parametreleri için API 5L Çizelge 14/16/Ek E ve BOTAŞ Çizelge 4 frekans önerileri matrise, Excel'e, Master ITP'ye ve `ⓘ` bilgi pencerelerine eklendi.

---

### 💻 İndirme Bağlantıları (v2.10.1)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.10.1.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.10.1/API-5L-Pipe-Windows-x64-v2.10.1.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.10.1.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.10.1/API-5L-Pipe-macOS-v2.10.1.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

# Sürüm Notları / Release Notes - v2.10.0

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.10.0)

Bu sürüm (**v2.10.0**), **satır bazlı Test Frekansı sütunu**, **SAWL boyuna dikiş 3D imalat simülasyonu** ve **API 5L serbest seçimde Operating Pressure girişi**ni getirir.

---

### 🌟 v2.10.0 ile Gelen Başlıca Yenilikler

1. **🧪 Test Frekansı Sütunu (Matris + Excel + Rapor):**
   - "Standart & Mühendislik Açıklamaları" sütununun sağında, en sağda sabit yeni sütun.
   - Her satırın testine karşılık gelen frekans; boru standartları farklıysa `BOTAŞ: … | API 5L PSL2: …` biçiminde birleşir. Eşleşmeyenlerde "—".
   - Ayrı "🧪 TEST FREKANSI" bölümü de korunur.

2. **📏 SAWL Boyuna Dikiş Kartı (3D Canlı Simülasyon):**
   - SAWL/LSAW seçildiğinde artık spiral kart değil, **boyuna dikiş kartı** açılır.
   - Plakanın rulolarla silindire bükülmesi, tek boyuna dikiş, iç/dış SAW torçları, kıvılcımlar, ölçü okları ve 2D açınım (plaka genişliği = π·D_mid).
   - **Düzeltme:** SAWH spiral kartı artık yalnız SAWH için açılır.

3. **⚙️ API 5L Serbest Seçimde Operating Pressure:**
   - Yeni "Çalışma Basıncı / Operating Pressure (bar)" alanı (yalnız API PSL1/PSL2 serbest seçimde).
   - Girilen basınçla **Operating pressure / SMYS** oranı hesaplanır ve hücre dolar.

4. **🧪 Deneme Koşusu:** **115/115 senaryo başarılı**; birim testleri **78/78** geçer, ruff temiz.

---

### 💻 İndirme Bağlantıları (v2.10.0)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.10.0.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.10.0/API-5L-Pipe-Windows-x64-v2.10.0.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.10.0.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.10.0/API-5L-Pipe-macOS-v2.10.0.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

# Sürüm Notları / Release Notes - v2.9.5

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.9.5)

Bu sürüm (**v2.9.5**), **test ve ölçüm frekansı (sıklık/numune) kontrolünü** QA/QC matrisi, Fabrika Test Doğrulama motoru, resmi rapor ve Excel çıktısına ekler. Frekanslar **çap, malzeme kalitesi, PSL seviyesi, imalat yöntemi ve standarda** göre otomatik belirlenir.

---

### 🌟 v2.9.5 ile Gelen Başlıca Yenilikler

1. **🧪 QA/QC Matrisi "Test Frekansı" Bölümü:**
   - Her test için gerekli sıklık/numune sayısı matriste ayrı bölüm olarak gösterilir.
   - Çapa/prosese göre değişir: 48" X65 SAWH BOTAŞ → **Artık Stres (her döküm)** + **DWTT**; 12" X52 ERW → düzleştirme (DWTT/artık stres yok); PSL1 → CVN/DWTT yok.

2. **📋 Doğrulama Motorunda Frekans Referansları:**
   - Fabrika Test Doğrulama sekmesinde ve resmi raporda "Şartname Test Frekansları" tablosu.
   - PASS/FAIL sayıları ve parametre toplamı etkilenmez (yanlış RED üretmez).

3. **📄 Rapor & Excel:** Resmi rapor ve matris Excel çıktısına "Test Frekansı" blokları eklendi.

4. **🧪 Deneme (Trial) Koşusu:** 16 çap × kalite × proses × BOTAŞ/API PSL1/PSL2 + 10'luk presetler + kural senaryoları → **107/107 başarılı**.

---

### 💻 İndirme Bağlantıları (v2.9.5)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.9.5.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.9.5/API-5L-Pipe-Windows-x64-v2.9.5.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.9.5.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.9.5/API-5L-Pipe-macOS-v2.9.5.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

# Sürüm Notları / Release Notes - v2.9.0

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.9.0)

Bu sürüm (**v2.9.0**), kimyasal bileşim modülünü **BOTAŞ 5120 R7 Tablo-1** ile birebir uyumlu hale getirir: **X52 ve üzeri Nb minimumu**, **CE_IIW 0.40 / CE_Pcm 0.22**, **not a/b (Nb+V+Ti)** ve **not c (C azalmasına bağlı Mn telafisi)** artık uygulanır; Tablo-1 dışı kaliteler API 5L'e göre değerlendirilir.

---

### 🌟 v2.9.0 ile Gelen Başlıca Yenilikler

1. **🧪 BOTAŞ 5120 R7 Tablo-1 Kimyasal Uyumu:**
   - **Nb:** Gr.B / X42 / X46 → yalnız max **0.050**; **X52 ve üzeri → 0.015–0.050** (minimum sütunda görünür).
   - **X80:** hatalı Nb max `0.06` kaldırıldı → **0.050**; V max **0.050**, Ti max **0.040**.
   - **CE (Madde 3.2.1):** tüm Tablo-1 kalitelerinde **CE_IIW ≤ 0.40**, **CE_Pcm ≤ 0.22**.

2. **📏 Tablo-1 Dipnotları:**
   - **Not a/b:** Gr.B için **Nb+V+Ti ≤ 0.06%**, X42 ve üzeri için **≤ 0.15%** denetlenir.
   - **Not c:** C max'tan her tam **0.01%** azalma için Mn üst sınırına **+0.05%** eklenir; tavan Gr.B–X52 **1.65%**, X56–X65 **1.75%**, X70+ **2.00%**.

3. **🔄 Tablo-1 Dışı Kaliteler → API 5L:**
   - **X90/X100/X120:** API 5L PSL2 Tablo 5 (M) — C 0.10, Mn 2.10, Ti 0.06, N 0.015, Nb+V+Ti ≤ 0.15, CE_Pcm 0.25.
   - **GRADE A:** API 5L PSL1 Tablo 4 — C 0.22, Mn 0.90, P/S 0.030, mikroalaşım ve CE yok.

4. **🏷️ Dinamik Nb Etiketi:** Seçili borularda minimum yoksa başlık **"Max %"**, varsa **"Min%-Max%"** (matris, Excel ve rapor).

5. **📐 Ovalite Yuvarlama:** Ovalite uç/gövde değerleri **yüzdelik basamağa (2 hane)** yuvarlanır (örn. `0.45225 → 0.45`).

6. **🧪 Testler:** `test_61`–`test_65` eklendi. **73/73** birim testi geçer, ruff temiz.

---

### 💻 İndirme Bağlantıları (v2.9.0)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.9.0.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.9.0/API-5L-Pipe-Windows-x64-v2.9.0.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.9.0.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.9.0/API-5L-Pipe-macOS-v2.9.0.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

# Sürüm Notları / Release Notes - v2.8.3

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.8.3)

Bu sürüm (**v2.8.3**), **API 5L Tablo 2/3 Uyumlu Proses Seçenekleri**, **Gerçekçi Numune Çizimleri** (Charpy V-çentik, çekme şerit, yuvarlak çubuk) ve **İçi Boş (Cidarlı) Artık Stres Ring Animasyonu** ile ITP görsellerini ve proses seçimini standarda tam uyumlu hale getirir.

---

### 🌟 v2.8.3 ile Gelen Başlıca Yenilikler

1. **🧭 API 5L Tablo 2/3 Uyumlu Proses Seçenekleri:**
   - **PSL 1:** SMLS, ERW/HFW, **SAWH, SAWL, COW** (Tablo 2, PSL 1'de kaynaklı proseslere izin verir).
   - **PSL 2 – Teslim M:** ERW/HFW, SAWH, SAWL, **COW** (SMLS geçerli değil — Tablo 3).
   - **PSL 2 – N/Q/R:** SMLS + tüm kaynaklı prosesler.
   - Modal proses listesine **SAWL** ve **COW** eklendi (önceden DOM'da hiç yoktu, bu yüzden görünemiyordu); wall-thickness sekmesine COW eklendi.

2. **📐 Gerçekçi Numune Çizimleri (ortoğrafik mühendislik çizimi):**
   - **Charpy V-çentik:** gerçek V-çentik (45°, 2 mm, **r = 0,25 mm**, 8 mm ligaman), büyütülmüş kesit detayı, **40 mm örs açıklıklı darbe düzeni** ve **Çizelge 22 alt boyutları** — seçili boyut vurgulu, PSL1'de "zorunlu değil" rozeti.
   - **Çekme şerit (38,1 mm × t):** tutma bölgeleri, 50 mm mastar çizgileri, kaynaklı boruda **enine kaynak + ITAB**, dinamik **t**, boru kesitinde numune alım inset'i.
   - **Yuvarlak çubuk:** dişli uçlar + omuz yarıçapı, **Tablo 21'e göre dinamik mastar çapı** (6,4 / 8,9 / 12,7 mm), gauge ortasında enine kaynak, cidardan alım inset'i (**d ≤ t**).

3. **🪚 İçi Boş (Cidarlı) Artık Stres Ring Animasyonu:**
   - Ring artık katı disk değil: delik **geçirgen (içi boş)**, **iç cidar yüzeyi** görünür.
   - Kesme/açılma **cidardan ve 150 mm boyunca**; açılan kenarlarda **amber cidar kesit yüzeyleri** ayrılır.
   - Faz A'daki ayrılan halka parçası her iki ucunda **içi boş ring kesiti** gösterir.

4. **🛠️ Düzeltmeler:**
   - **Tablo 21 tutarlılığı:** ITP satır metni artık motorla aynı kaynağı kullanır (örn. 24" t=19,0 mm → **6,4 mm**; önceki metin 8,9 mm diyordu).
   - **BOTAŞ 3.3.9 kapsamı:** artık stres yalnız ark kaynaklı SAW (SAWH/SAWL/LSAW) ve COW için hesaplanır; ERW/HFW ve SMLS hariç. API 5L'de "TEST YOK".
   - Ring figüründeki mükerrer yorum ve iç cidar yayı geometrisi düzeltildi.

5. **🧪 Testler:**
   - `test_59_process_availability_and_residual_stress_scope` ve `test_60_round_bar_dia_table21_consistency` eklendi. **67/67 test** geçer, ruff temiz.

---

### 💻 İndirme Bağlantıları (v2.8.3)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.8.3.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.8.3/API-5L-Pipe-Windows-x64-v2.8.3.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.8.3.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.8.3/API-5L-Pipe-macOS-v2.8.3.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

# Sürüm Notları / Release Notes - v2.8.2

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.8.2)

Bu sürüm (**v2.8.2**), **Standarta Göre Özelleşen Mühendislik Açıklamaları**, **Artık Stres Formülünde Ortalama Çap (Dₘ = D − t) Düzeltmesi** ve **OCR Et Kalınlığı Fallback Düzeltmesi** ile matrisin seçilen Değerlendirme Kriteri / Şartname'ye tam uyumlu açıklama üretmesini sağlar.

---

### 🌟 v2.8.2 ile Gelen Başlıca Yenilikler

1. **🧭 Standarta Göre Özelleşen Mühendislik Açıklamaları:**
   - Matristeki "Standart & Mühendislik Açıklamaları" sütunu artık **her borunun kendi seçimine** göre üretilir (BOTAŞ / API 5L PSL1 / API 5L PSL2).
   - **CVN/Çentik Darbe:** BOTAŞ → **Tablo 3, -20°C**; API 5L PSL2 → **Çizelge 8, 0°C**; PSL1 → zorunlu değil.
   - **Boyutsal & kaynak toleransları:** Çap toleransı, çevre toleransı, ovalite, radial offset, kaynak yüksekliği, misalignment, tepeleşme ve diklik açıklamaları; değerlerin farklılaştığı her hücrede standarta özel referans/limit metni gösterir (örn. BOTAŞ 0.75 katsayılı radial offset 1.125 mm / API 1.5 mm).
   - **Mekanik & test referansları:** Kimyasal, sertlik, DWTT, Y/T oranı, hidrostatik alt sınır, akma-çekme, tamir kaynağı, tasarım faktörü, et kalınlığı ve SMYS açıklamaları standarta göre ayrıştırıldı.
   - **Karışık standartlı projeler:** Tek açıklama sütununda `BOTAŞ: … | API 5L PSL2: …` biçiminde etiketli birleşik metin gösterilir.

2. **📐 Artık Stres Formülü — Ortalama Çap (Dₘ = D − t):**
   - BOTAŞ Madde 3.3.9 halka açılma formülü, dış çap $D$ yerine halka ortalama çapı $D_m = D - t$ ile hesaplanır.
   - $\Delta_{\text{max}} = \frac{12.566 \cdot D_m^2 \cdot 0.10 \cdot \text{SMYS}}{E \cdot t}$; 48" X65 SAWH t=14.30 mm için Δ max **286.95 mm** (önceki 293.80 mm yerine).

3. **🧪 OCR Et Kalınlığı Fallback Düzeltmesi:**
   - Yüklenen ITP'den et kalınlığı okunamadığında ASME B36.10 schedule değerleri yerine, tespit edilen çapa ait **BOTAŞ standart et kalınlıkları** aranır.

4. **🧾 Tepeleşme Açıklaması Düzeltmesi:**
   - BOTAŞ için hatalı "1.50 mm sabit" ifadesi kaldırıldı; motorun ürettiği **3.2 mm** değeriyle uyumlu hale getirildi.

5. **🧪 Testler:**
   - Yeni `test_58_standard_conditional_explanations` regresyon testi (standart bazlı açıklama + değer tutarlılığı). Toplam **65/65 test** geçer, ruff temiz.

---

### 💻 İndirme Bağlantıları (v2.8.2)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.8.2.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.8.2/API-5L-Pipe-Windows-x64-v2.8.2.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.8.2.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.8.2/API-5L-Pipe-macOS-v2.8.2.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.8.0)

Bu sürüm (**v2.8.0**), **Telif Hassasiyeti Temizliği** (program çalışması için gerekli olmayan örnek ITP/şartname/Excel dokümanlarının depodan kaldırılması) ve **Artık Stres (Ring Kesme) Testi Canlı Animasyonu** ile birlikte önemli sürüm iyileştirmeleri sunmaktadır.

---

### 🌟 v2.8.0 ile Gelen Başlıca Yenilikler

1. **🪚 Artık Stres (Ring Kesme) Testi Animasyonu:**
   - 2D/3D şematik sekmesine spiral/düz dikişli ark kaynaklı (SAWH/SAWL/LSAW) borular için BOTAŞ Madde 3.3.9'a uygun canlı animasyon eklendi.
   - **150 mm halka kesimi**, **kaynak karşısından çentik** ve **halka açılması (Δ boşluğu)** adımları seçili borunun gerçek ölçüleriyle (D, t, Δ max) gösterilir.
   - ITP listesindeki "Artık Stres Testi (Residual Stress)" satırının numune çizimi doğru `residual_stress_ring` figürüyle düzeltildi (önceden yanlışlıkla `flattening` kullanılıyordu).

2. **🧹 Telif Hassasiyeti Temizliği:**
   - Programın çalışması için gerekli olmayan ve telif hakkı riski taşıyan dokümanlar GitHub deposundan kaldırıldı:
     - `itp_sample_library/` örnek ITP PDF'leri (26 doküman)
     - `5120_R7.pdf` (BOTAŞ şartname)
     - `Pipe Fittings Flange Calc *.xlsx` çalışma kitapları
     - `tests/sample_vendor_itp.pdf`
   - Bu dosyaların yeniden commit edilmemesi için `.gitignore` güncellendi.

3. **🔧 Artık Stres Formül Düzeltmesi (BOTAŞ 3.3.9):**
   - **Ortalama çap kullanımı:** Artık stres halka açılma formülü artık dış çap $D$ yerine halka ortalama çapı $D_m = D - t$ kullanıyor (BOTAŞ Şartnamesi Madde 3.3.9). Bu, Δ max hesaplamasında ~2.4% düzeltme sağlar.
   - **Formül:** $\Delta_{\text{max}} = \frac{12.566 \cdot D_m^2 \cdot 0.10 \cdot \text{SMYS}}{E \cdot t}$ burada $D_m = D - t$.

4. **🧪 Test & Lint İyileştirmeleri:**
   - Örnek ITP kütüphanesi olmadan golden master PDF testleri zarifçe atlanır; JSON bazlı golden master testleri çalışmaya devam eder.
   - `test_regression_golden.py` mükerrer fonksiyon tanımlarından (F811) temizlendi.
   - CI ruff lint kontrolü tamamen temiz.

5. **🧹 Telif Hassasiyeti Temizliği:**
   - Programın çalışması için gerekli olmayan ve telif hakkı riski taşıyan dokümanlar GitHub deposundan kaldırıldı:
     - `itp_sample_library/` örnek ITP PDF'leri (26 doküman)
     - `5120_R7.pdf` (BOTAŞ şartname)
     - `Pipe Fittings Flange Calc *.xlsx` çalışma kitapları
     - `tests/sample_vendor_itp.pdf`
   - Bu dosyaların yeniden commit edilmemesi için `.gitignore` güncellendi.

---

### 💻 İndirme Bağlantıları (v2.8.0)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.8.0.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.8.0/API-5L-Pipe-Windows-x64-v2.8.0.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.8.0.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.8.0/API-5L-Pipe-macOS-v2.8.0.dmg)  
  *Disk kalıbını açın `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

### 🔧 v2.8.0 Hotfix Düzeltmeleri (Bu Sürümde Dahil)

- **OCR Engine Fallback:** ITP yükleme sırasında et kalınlığı tablo okunamazsa, ASME B36.10 schedule değerleri yerine **BOTAŞ standart et kalınlıkları** (seçilen çapa göre `botas_thk` tablosundan) aranır.
- **Artık Stres Formülü:** Dış çap $D$ yerine halka ortalama çapı $D_m = D - t$ kullanılıyor (BOTAŞ 3.3.9). Δ max değerleri ~2.4% azaldı (daha gerçekçi).
- **Formül Belgelenmesi:** Tüm ITP notları, rapor şablonları ve animasyon şemalarında formül $S = \frac{E \cdot t \cdot \Delta}{12.566 \cdot D_m^2}$ ile $D_m = D - t$ olarak güncellendi.
- **OCR Fallback:** Yüklenen ITP'den et kalınlığı okunamazsa, ASME B36.10 schedule listesi yerine o çap için **BOTAŞ standart et kalınlıkları** (`botas_thk` tablosu) aranır.

---

## 🚀 API 5L PSL1/PSL2 & BOTAŞ Boru Kalite Güvence, Et Kalınlığı Tasarım ve Akıllı ITP Denetim Süiti (v2.7.0)

Bu sürüm (**v2.7.0**), **Doğal Gaz Boru Hatları 3LPE Dış Polietilen Kaplama**, **İç Akış Artırıcı Epoksi Kaplama**, **Çift Katmanlı FBE/ARO**, **Ağır Etli (t > 25 mm) Mega Boru Desteği**, **Uluslararası IOGP JIP33 Kalite Dokümanları Entegrasyonu** ve **93/93 Kapsamlı Test Süiti** ile ITP denetimlerini eksiksiz kılmaktadır.

---

### 🌟 v2.7.0 ile Gelen Başlıca Yenilikler

1. **📦 Genişletilmiş Doğal Gaz Boru Hattı ITP Kütüphanesi (26 Doküman):**
   - **3LPE Dış Kaplama:** ISO 21809-1 / DIN 30670 / BOTAŞ uyumlu, 22 kritik adımlı denetim matrisi (Sa 2.5, 25 kV holiday testi, soyulma, katodik ayrılma, darbe ve batma direnci).
   - **İç Akış Artırıcı Epoksi Kaplama:** API RP 5L2 / ISO 15741 uyumlu (Rz <= 25 µm hidrolik pürüzlülük ile gaz debi artışı, hızlı gaz dekompresyon testi, MEK 50 çift silme).
   - **Çift Katmanlı FBE/ARO Kaplama:** CSA Z245.20 / NACE SP0394 uyumlu yatay sondaj (HDD) ve aşınma korumalı kaplama denetimi.
   - **56" X80 Ağır Etli Mega Boru:** API 5L PSL 2 / ISO 3183 ultra yüksek basınç (120 bar) 190.5 bar hidrostatik testli boru denetimi.
   - **IOGP JIP33 Kalite Standartları:** S-616Q, S-616 ve S-715Q normatif gözetim matrisleri sisteme entegre edildi.

2. **⚙️ Ağır Et Kalınlığı ($t > 25.0\text{ mm}$) API 5L 9.2.3 Desteği:**
   - Ağır et kalınlıklarında API 5L Madde 9.2.3 uyarınca kimyasal analizin anlaşmaya bağlı (`as_agreed`) olduğu durumlar güvenli varsayılan değerlerle desteklenerek olası `NoneType` formatlama açıkları giderildi.

3. **🧪 93/93 Kapsamlı Test Süiti (%100 PASS):**
   - 26 ITP dosyasının tamamı deterministik golden master testleriyle indekslendi, 93 testin tamamı 0 hata ile doğrulandı.

---

### 💻 İndirme Bağlantıları (v2.7.0)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.7.0.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.7.0/API-5L-Pipe-Windows-x64-v2.7.0.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.7.0.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.7.0/API-5L-Pipe-macOS-v2.7.0.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

### Sürüm Özeti - v2.5.0 (2026-09-01)

---

### 🌟 v2.5.0 ile Gelen Başlıca Yenilikler

1. **📚 API Spec 5L 46. Baskı vs 47. Baskı Dinamik Seçeneği:**
   - 46. ve 47. baskılar arasındaki kritik standart madde ve çizelge farkları (Hidrostatik Çizelge 26 / Barlow formülü, ERW Normalizasyon Madde 10.2.5.3, Çekme Çizelge 7, Çentik Darbe Çizelge 8) ayrıştırıldı.
   - Denetim raporlarında ve Excel çıktılarında standart baskısı dinamik olarak referans gösterilir.

2. **📊 Hibrit Çift Skorlama Sistemi (Çıplak Boru & 3LPE Kaplama):**
   - Çıplak Boru Uyum Puanı (`bare_pipe_score_percent`) ve 3LPE Dış Kaplama Uyum Puanı (`coating_score_percent`) birbirinden bağımsız olarak hesaplanır.
   - Kombine denetimlerde %70 Çıplak Boru / %30 Kaplama ağırlıklı genel uyum skoru üretilir; tek disiplinli ITP yüklemelerinde ise diğer disiplin cezalandırılmadan izole edilir.

3. **🛡️ H/W/R/I/C Şahitlik Noktaları (Witness / Hold Matrix) Ayrıştırması:**
   - İmalatçı, Üçüncü Taraf Gözetim (TPI) ve Müşteri (BOTAŞ) şahitlik ve durdurma noktaları kabul kriterlerinden temiz şekilde ayrıştırıldı.
   - Excel ve PDF raporlarına özel şahitlik matrisi sütunu eklendi.

4. **🔍 Gelişmiş Frekans & NDT Seviyesi Reddi:**
   - `1/200 boru`, `1 per 100`, `50 boruda 1` gibi yetersiz seyrek frekanslar `INADEQUATE_SAMPLING` olarak tanınıp uygunsuzluk olarak işaretlenir.
   - NDT kaynak dikişi kabul kriterinde yetersiz kalan `U1 / U1H / U3 / U4` seviyeleri reddedilir, `ISO 10893-11 Seviye U2` zorunluluğu denetlenir.

5. **🧪 64/64 Kapsamlı Test Süiti (%100 PASS):**
   - Borusan GBB 18 sayfalık tablo matrisi, seyrek frekans reddi, NDT U1 reddi, 46. baskı eşleşmeleri ve hibrit çift skorlama dahil tüm 64 test senaryosu %100 başarıyla geçmektedir.

---

### 💻 İndirme Bağlantıları (v2.5.0)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.5.0.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.5.0/API-5L-Pipe-Windows-x64-v2.5.0.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.5.0.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.5.0/API-5L-Pipe-macOS-v2.5.0.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*


---

1. **📏 Tüm Boru Boyut Ölçüleri ve Toleranslarının ITP Denetimine Eklenmesi:**
   - **Boru Ucu & Gövde Dış Çap Toleransları:** $d_{\text{end\_min}} - d_{\text{end\_max}}\text{ mm}$ ve $d_{\text{body\_min}} - d_{\text{body\_max}}\text{ mm}$ tolerans kontrolleri.
   - **Boru Ucu & Gövde Çevre Toleransları:** $\pi \cdot D_{\text{end}}$ ve $\pi \cdot D_{\text{body}}$ Pi-Mezura çevre kontrolleri.
   - **Boru Ucu & Gövde Ovalite Toleransları:** $D_{\text{max}} - D_{\text{min}} \le \text{ovality\_end}\text{ mm}$ (BOTAŞ $\le 3.05\text{ mm}$) ve gövde ovalite kontrolleri.
   - **Et Kalınlığı & Birim Ağırlık:** Ultrasonik cidar kalınlığı ($t_{\text{min}} - t_{\text{max}}\text{ mm}$) ve kantar tartım ($-\%3.5 / +\%10.0$) denetimleri.
   - **Doğrusallık, Kaynak Ağzı & Diklik:** Toplam doğrusallık ($\le \%0.10 L$), alın kaynak ağzı açısı ($30^\circ (+5^\circ/-0^\circ)$), kök yüzeyi ($1.6 \pm 0.8\text{ mm}$) ve diklik sapması ($\le 1.6\text{ mm}$).
   - **Kaynak Dikiş Geometrisi:** Tepeleşme ($\le \text{peaking\_max}\text{ mm}$), sac kenarları radyal basamaklanma ($\le \text{radial\_offset}\text{ mm}$) ve iç/dış paso kaynak yüksekliği limitleri.

2. **🎥 Canlı 3D/2.5D Helisel Sarım & Kaynak Sahnesi (`SawhSimulationEngine`):**
   - Rulo çelik sac şeridin $\alpha$ helis açısıyla girişini, şekillendirme kafesini ve borunun 3D silindirik dönüş/ilerleyişini 60 FPS akıcılıkla simüle eder.
   - Altın tonlu helisel spiral kaynak dikişi ve çift taraflı tozaltı ark kaynağı (Dış OD SAW + İç ID SAW torçları) plazma arkı ve uçuşan fiziksel kıvılcım efektleriyle canlandırıldı.

3. **📐 2D Geometrik Açınım & Trigonometri Düzlemi:**
   - 1 tam turun açılmış dikdörtgen yüzeyi ($w = \pi \cdot D_{\text{mid}}$, $h = P$) ve açılmış şerit paralelkenarı ($B = \pi \cdot D_{\text{mid}} \cdot \cos\alpha$) net mühendislik blueprint görünümünde sunuldu.

4. **🎛️ Ergonomik Kontroller & Telemetri:**
   - `🎥 3D İmalat`, `📐 2D Açınım` ve `◫ İkili Görünüm (Split View)` mod geçişleri.
   - Oynat/Durdur, Başa Sar, $0.5\text{x} / 1.0\text{x} / 2.0\text{x}$ hız ayarları.
   - Tozaltı Arkı, Ölçülendirme Okları, Şekillendirme Ruloları ve Röntgen (X-Ray Wireframe) katman anahtarları.
   - `Min B` ($65^\circ$), `Nominal` ($55^\circ$), `Max B` ($30^\circ$) tek tıkla şerit genişliği ön ayarları.
   - Retina / 4K ekranlar için `devicePixelRatio` keskin çizim entegrasyonu.

---

### 💻 İndirme Bağlantıları (v2.2.0)

- **🪟 Windows (x64):**  
  [**`API-5L-Pipe-Windows-x64-v2.2.0.exe` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.2.0/API-5L-Pipe-Windows-x64-v2.2.0.exe)  
  *Tek dosyadır, kurulum gerektirmez. Doğrudan çift tıklayarak çalıştırabilirsiniz.*

- **🍏 macOS (Apple Silicon M1/M2/M3/M4 & Intel):**  
  [**`API-5L-Pipe-macOS-v2.2.0.dmg` İndir**](https://github.com/SLedgehammer-dev12/API-5L-Pipe/releases/download/v2.2.0/API-5L-Pipe-macOS-v2.2.0.dmg)  
  *Disk kalıbını açıp `API-5L-Pipe.app` uygulamasını Applications klasörüne sürükleyin.*

---

## Önceki Sürümler / Previous Versions

### Sürüm Özeti - v2.1.1 (2026-09-01)
- SAWH Helisel Sarım & Çift Taraflı Tozaltı Kaynağı (SAW) Canlı 3D/2D İnteraktif Simülasyon Motoru (`SawhSimulationEngine`).

### Sürüm Özeti - v2.1.0 (2026-08-31)
- Çok Sütunlu Gerçek Tablo Ekstraksiyonu (PyMuPDF 1.23+ `find_tables()`).
- Maksimum Ağırlıklı İki Kümeli Eşleştirici (Maximum-Weight Bipartite Matcher).
- 24 Disiplin İçin Sayısal Kriter & Tolerans Denetimi (DWTT, Çekme, Kimya, NDT, Tamir).
- Kapsamlı Kod Sağlığı ve Güvenilirlik Refaktörü (C1-C18, F1-F13, B1-B6).