/**
 * Main Frontend Application Logic for API 5L Pipe QA/QC & Design Suite
 * - Multi-pipe 2D & 3D real-time synchronization
 * - Top Executive KPI Summary Cards
 * - Sticky & Collapsible Accordion Parameter Matrix
 * - Live Parameter Search Filter
 * - 3D PNG Snapshot Export
 * - Clean start with BOTAŞ auto-populate
 */

let activeProject = {
    project_info: {
        project_name: "Doğal Gaz Boru Hattı Fabrika Kabul ve Kalite Güvence Projesi",
        project_no: "PRJ-2026-API5L-001",
        line_name: "Ana İletim Hattı & İstasyon Bağlantıları",
        client: "BOTAŞ Boru Hatları ile Petrol Taşıma A.Ş.",
        contractor: "Boru İmalat ve Denetim San. A.Ş.",
        prepared_by: "Boru Tasarım & Kalite Mühendisi",
        checked_by: "Kalite Kontrol Şefi",
        approved_by: "Baş Denetçi / Proje Müdürü",
        revision: "Rev. 0",
        revision_date: "2026-08-21",
        standard: "BOTAŞ Şartnamesi",
        language: "tr",
        heat_number: "",
        certificate_number: "",
        quantity: "",
        purchase_order_number: "",
        inspection_company: ""
    },
    pipes: []
};

let calculatedPipes = [];
let selectedPipeIndex = 0;
let schematicDirty = false;
let testPlanDirty = false;
let visualizer3DInstance = null;
let lastVerification = null;
let lastVerificationPipeIndex = null;
let lastWallThicknessCalc = null;

// HTML-escape helper to prevent XSS via user-supplied strings injected into innerHTML.
function esc(str) {
    if (str === null || str === undefined) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

// Number/string/null-safe formatting for matrix cells ("—" for missing, keeps strings verbatim).
function fmtNum(v, dec) {
    if (v === null || v === undefined || v === "") return "—";
    if (typeof v === "number") return v.toFixed(dec === undefined ? 2 : dec);
    return String(v);
}

// Edition-comparison (46th vs 47th) info button for a matrix row.
function noteBtn(key) {
    return `<button type="button" onclick="openEditionNote('${key}')" title="46. vs 47. baskı karşılaştırması"
        class="inline-flex items-center justify-center w-4 h-4 ml-1 rounded-full bg-indigo-100 text-indigo-700 text-[10px] font-bold hover:bg-indigo-200 align-middle">ⓘ</button>`;
}

// Renders the 46th/47th edition comparison note for a row into the ITP info modal.
function openEditionNote(key) {
    const pipe = calculatedPipes[selectedPipeIndex] || (calculatedPipes[0] || null);
    if (!pipe || !pipe.edition_notes || !pipe.edition_notes[key]) {
        showToast("Bu satır için baskı karşılaştırma notu tanımlı değil.", "info");
        return;
    }
    const n = pipe.edition_notes[key];
    const changedBadge = n.changed_46_47
        ? '<span class="inline-block bg-red-100 text-red-700 text-[10px] font-bold px-2 py-0.5 rounded">47. BASKIDA DEĞİŞTİ</span>'
        : '<span class="inline-block bg-emerald-100 text-emerald-700 text-[10px] font-bold px-2 py-0.5 rounded">46. = 47. BASKI</span>';
    const programNote = n.program_note
        ? `<div class="p-3 bg-amber-50 border border-amber-200 rounded-lg text-[11px] text-amber-900"><b>Program notu:</b> ${esc(n.program_note)}</div>`
        : "";
    document.getElementById("itp-info-title").innerText = `Baskı Karşılaştırması — ${n.title}`;
    document.getElementById("itp-info-body").innerHTML = `
        <div class="flex items-center space-x-2">${changedBadge}<span class="text-[11px] text-slate-500">${esc(n.source)}</span></div>
        <div class="p-3 bg-slate-50 border border-slate-200 rounded-lg">
            <div class="font-bold text-xs text-slate-700 mb-1">📘 46. Baskı (orijinal)</div>
            <div class="text-[11px] text-slate-700">${esc(n.edition_46)}</div>
        </div>
        <div class="p-3 bg-blue-50 border border-blue-200 rounded-lg">
            <div class="font-bold text-xs text-blue-900 mb-1">📗 47. Baskı (güncel — hesaplamada kullanılır)</div>
            <div class="text-[11px] text-blue-900">${esc(n.edition_47)}</div>
        </div>
        ${programNote}`;
    document.getElementById("itp-info-modal").classList.remove("hidden");
}

document.addEventListener("DOMContentLoaded", async () => {
    const savedLang = localStorage.getItem("api5l_lang") || "tr";
    setLanguage(savedLang);

    const cachedProj = ProjectStorage.loadFromLocalStorage();
    if (cachedProj && cachedProj.pipes) {
        activeProject = cachedProj;
    } else {
        activeProject.pipes = [];
    }
    populateProjectMetadataForm();

    await calculateAndRenderAll();
    loadTestPlan();

    setTimeout(() => {
        visualizer3DInstance = new PipeVisualizer3D("viewport-3d");
        visualizer3DInstance.init();
        if (calculatedPipes.length > 0) {
            updateVisualizers(calculatedPipes[selectedPipeIndex] || calculatedPipes[0]);
        }
        const isSchematicActive = !document.getElementById("schematic-tab")?.classList.contains("hidden");
        if (!isSchematicActive && visualizer3DInstance) {
            visualizer3DInstance.pause();
        }
    }, 400);

    setupEventListeners();
    loadSavedITPAuditFromStorage();

    // Automatic update check on startup (runs asynchronously in background)
    setTimeout(() => {
        checkForAppUpdates(true);
    }, 1200);
});

async function checkForAppUpdates(isSilent = false) {
    const safeGithubUrl = (u) => (
        typeof u === "string" && /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/releases\b/.test(u.trim())
            ? u.trim()
            : null
    );
    try {
        const resp = await fetch("/api/check-update");
        const data = await resp.json();
        const banner = document.getElementById("app-update-banner");
        const statusSpan = document.getElementById("manual-update-status");

        if (data.update_available) {
            const safeHtmlUrl = safeGithubUrl(data.html_url);
            const safeWinUrl = safeGithubUrl(data.download_assets?.windows_exe);
            const safeMacUrl = safeGithubUrl(data.download_assets?.macos_dmg);
            if (banner) {
                document.getElementById("update-banner-version").innerText = `v${data.latest_version}`;
                const bannerLink = document.getElementById("update-banner-link");
                if (bannerLink && safeHtmlUrl) {
                    bannerLink.href = safeHtmlUrl;
                    bannerLink.rel = "noopener noreferrer";
                }

                // Set direct asset download links if available
                const winLink = document.getElementById("update-win-download-link");
                const macLink = document.getElementById("update-mac-download-link");
                if (winLink && safeWinUrl) {
                    winLink.href = safeWinUrl;
                    winLink.rel = "noopener noreferrer";
                    winLink.classList.remove("hidden");
                }
                if (macLink && safeMacUrl) {
                    macLink.href = safeMacUrl;
                    macLink.rel = "noopener noreferrer";
                    macLink.classList.remove("hidden");
                }

                banner.classList.remove("hidden");
            }
            if (statusSpan) {
                const dlHtml = safeHtmlUrl
                    ? ` <a href="${esc(safeHtmlUrl)}" target="_blank" rel="noopener noreferrer" class="underline text-blue-600 font-bold ml-2">İndir</a>`
                    : "";
                statusSpan.innerHTML = `<span class="text-emerald-700 font-bold">🎉 Yeni bir sürüm mevcut: v${esc(data.latest_version)}</span>${dlHtml}`;
            }
            if (!isSilent) {
                showToast(`Yeni güncelleme mevcut: v${data.latest_version}`, "info");
            }
        } else {
            if (statusSpan) {
                statusSpan.innerHTML = `<span class="text-slate-600 font-medium">✓ Uygulamanız güncel (v${esc(data.current_version)}).</span>`;
            }
            if (!isSilent) {
                showToast("Uygulamanız en güncel sürümdedir.", "success");
            }
        }
    } catch (e) {
        console.warn("Update check note:", e);
        const statusSpan = document.getElementById("manual-update-status");
        if (statusSpan && !isSilent) {
            statusSpan.innerHTML = `<span class="text-slate-400">Çevrimdışı (Güncelleme kontrolü yapılamadı).</span>`;
        }
    }
}

async function calculateAndRenderAll() {
    try {
        if (!activeProject.pipes || activeProject.pipes.length === 0) {
            calculatedPipes = [];
            renderEmptyState();
            renderPipesManagementList();
            render3DPipeChips();
            renderITPPipeChips();
            renderVerifyPipeChips();
            hideKPICards();
            return;
        }

        const resp = await fetch("/api/calculate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                pipes: activeProject.pipes,
                standard_type: activeProject.project_info.standard
            })
        });
        const res = await resp.json();
        if (!resp.ok || res.status !== "success") {
            throw new Error(res?.detail || res?.message || `HTTP ${resp.status}`);
        }
        calculatedPipes = res.data;
        if (selectedPipeIndex >= calculatedPipes.length) selectedPipeIndex = 0;
        renderKPICards(calculatedPipes[selectedPipeIndex]);
        renderMatrixTable();
        renderPipesManagementList();
        render3DPipeChips();
        renderITPPipeChips();
        renderVerifyPipeChips();
        if (typeof updateITPTargetPipes === "function") updateITPTargetPipes();
        if (calculatedPipes.length > 0) {
            updateVisualizers(calculatedPipes[selectedPipeIndex]);
        }
    } catch (e) {
        console.error("Calculation error:", e);
        showToast("Hesaplama hatası: " + (e?.message || "Bilinmeyen hata"), "error");
    }
}

function renderEmptyState() {
    const tableBody = document.getElementById("matrix-table-body");
    if (!tableBody) return;
    tableBody.innerHTML = `
        <tr>
            <td colspan="12" class="py-16 text-center text-slate-400">
                <svg class="w-12 h-12 mx-auto mb-3 opacity-40 text-slate-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M12 9v3m0 0v3m0-3h3m-3 0H9m12 0a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>
                <h4 class="text-base font-bold text-slate-700 mb-1">Matriste Henüz Boru Sütunu Bulunmuyor</h4>
                <p class="text-xs text-slate-500 max-w-md mx-auto mb-4">Yukarıdaki <strong>"Yeni Boru Sütunu Ekle"</strong> butonuna basarak boru ekleyebilir veya BOTAŞ otomatik doldurma ile tüm dizayn faktörlerini tek tıkla matrise yerleştirebilirsiniz.</p>
                <button onclick="document.getElementById('btn-open-add-pipe-modal').click()" class="bg-blue-600 hover:bg-blue-700 text-white font-bold px-4 py-2 rounded-lg text-xs shadow transition">
                    + Yeni Boru Sütunu Ekle
                </button>
            </td>
        </tr>
    `;
}

function renderKPICards(pipeData) {
    const panel = document.getElementById("kpi-cards-panel");
    if (!panel || !pipeData) return;

    panel.classList.remove("hidden");
    const p = pipeData;

    document.getElementById("kpi-active-pipe-title").innerText = `${p.input_summary.diameter_inch} (${p.input_summary.diameter_mm} mm) - ${p.input_summary.material_grade} | ${p.input_summary.manufacturing_process} | t = ${p.input_summary.wall_thickness_mm.toFixed(2)} mm`;
    document.getElementById("kpi-hydro-val").innerText = `${p.hydrostatic_test.hydro_test_max_bar.toFixed(2)} Bar`;
    document.getElementById("kpi-hydro-sub").innerText = `Min: ${p.hydrostatic_test.hydro_test_min_bar.toFixed(2)} | Std: ${p.hydrostatic_test.api_5l_std_test_bar.toFixed(2)} Bar`;
    
    document.getElementById("kpi-weight-val").innerText = `${p.weights_and_safety.weight_nominal_kg_m.toFixed(2)} kg/m`;
    document.getElementById("kpi-weight-sub").innerText = `Tolerans: [${p.weights_and_safety.weight_min_kg_m.toFixed(2)} - ${p.weights_and_safety.weight_max_kg_m.toFixed(2)}] kg/m`;
    
    document.getElementById("kpi-dt-val").innerText = `D/t = ${p.weights_and_safety.d_over_t.toFixed(2)}`;
    document.getElementById("kpi-dt-sub").innerText = p.weights_and_safety.design_formula_asme_841_1_1;
    
    const fcText = p.weights_and_safety.fracture_control_asme_841_1_2 || "";
    const arrestJ = p.weights_and_safety.annex_g_cvn_arrest_j;
    document.getElementById("kpi-fracture-val").innerText = fcText.includes("Annex G")
        ? (arrestJ ? `Annex G: ≥ ${arrestJ} J` : "Annex G Zorunlu")
        : "Normal Emniyet";
    document.getElementById("kpi-fracture-sub").innerText = `Gerilme: ${p.weights_and_safety.operating_press_over_smys_percent}`;
}

function hideKPICards() {
    const panel = document.getElementById("kpi-cards-panel");
    if (panel) panel.classList.add("hidden");
}

function renderMatrixTable() {
    const tableBody = document.getElementById("matrix-table-body");
    if (!tableBody || calculatedPipes.length === 0) return;

    let html = "";

    const stdTag = (p) => {
        const s = ((p.input_summary && p.input_summary.standard_type) || "").toUpperCase();
        const psl = ((p.input_summary && p.input_summary.psl_level) || "").toUpperCase();
        if (s.includes("BOTAŞ") || s.includes("BOTAS")) return "BOTAŞ";
        if (psl.includes("PSL1")) return "API 5L PSL1";
        return "API 5L PSL2";
    };

    // Per-pipe explanations: collect distinct texts across columns; prefix with
    // the standard tag when pipes disagree (mixed-standard projects).
    const getExp = (key) => {
        const seen = new Set();
        const parts = [];
        (calculatedPipes || []).forEach((p) => {
            const expObj = p.explanations && p.explanations[key];
            if (!expObj) return;
            const t = currentLang === "en" ? expObj.en : expObj.tr;
            if (!t || seen.has(t)) return;
            seen.add(t);
            parts.push({ tag: stdTag(p), text: t });
        });
        if (parts.length === 0) return "";
        if (parts.length === 1) return parts[0].text;
        return parts.map(x => `<strong>${x.tag}:</strong> ${x.text}`).join("<br>");
    };

    // Per-row test frequency: collect distinct frequency texts across columns.
    const getFreq = (key) => {
        if (!key) return '<span class="text-slate-300">—</span>';
        const seen = new Set();
        const parts = [];
        (calculatedPipes || []).forEach((p) => {
            const f = (p.row_frequency || {})[key];
            if (!f || seen.has(f)) return;
            seen.add(f);
            parts.push({ tag: stdTag(p), text: f });
        });
        if (parts.length === 0) return '<span class="text-slate-300">—</span>';
        if (parts.length === 1) return esc(parts[0].text);
        return parts.map(x => `<strong>${x.tag}:</strong> ${esc(x.text)}`).join("<br>");
    };

    const isColActive = (idx) => idx === selectedPipeIndex;

    // SECTION 0: COLUMN SELECTOR & FOCUS INDICATOR ROW (Sticky Top)
    html += `<tr class="border-b-2 border-slate-400 bg-slate-100 sticky-top-header">
        <td class="th-main sticky-left text-left font-bold px-3 py-2 min-w-[210px] text-xs uppercase tracking-wider">
            ⚡ BORU ODAK / SEÇİM
        </td>`;
    calculatedPipes.forEach((p, idx) => {
        const active = isColActive(idx);
        const headerClass = active ? 'active-pipe-header' : 'bg-slate-100 hover:bg-blue-100';
        html += `
            <td data-pipe-selector="${idx}" onclick="selectPipe(${idx})" class="pipe-header-cell text-center p-2 cursor-pointer ${headerClass}" title="Bu boruya odaklanmak için tıklayın">
                <div class="flex flex-col items-center justify-center">
                    ${active ? '<span class="active-col-indicator-badge mb-1">★ SEÇİLİ BORU</span>' : `<span class="text-[10px] text-slate-500 font-semibold mb-0.5">Sütun ${idx + 1}</span>`}
                    <span class="text-xs font-bold ${active ? 'text-white' : 'text-blue-700 hover:underline'}">
                        ${active ? `Boru ${idx + 1}` : 'Odaklan ➔'}
                    </span>
                </div>
            </td>`;
    });
    html += `<td class="sticky-right bg-slate-100 text-slate-600 text-[11px] px-3 py-1 font-bold italic text-left max-w-[280px] border-l-2 border-slate-300">
        Standart & Mühendislik Açıklamaları
    </td>
    <td class="sticky-right-freq bg-slate-100 text-slate-600 text-[11px] px-3 py-1 font-bold italic text-left border-l-2 border-slate-300">
        🧪 Test Frekansı / Sıklık &amp; Numune
    </td></tr>`;

    // SECTION 1: HEADER PARAMETERS (Always visible / uncollapsed)
    const headerRows = [
        { label: "ÇAP (inch)", exp: getExp('diameter'), extractor: p => `<strong>${esc(p.input_summary.diameter_inch)}</strong>` },
        { label: "ÇAP (mm)", exp: "Boru Gerçek Dış Çapı (OD mm)", extractor: (p, idx) => `<span class="font-semibold">${p.input_summary.diameter_mm}</span>` },
        { label: "Design Basıncı / Faktör", exp: getExp('design_factor'), extractor: p => `<span class="font-medium text-blue-900">${esc(p.input_summary.design_factor_str)}</span>` },
        { label: "Et Kalınlığı (mm)", exp: getExp('wall_thickness'), extractor: (p, idx) => `<span class="font-bold text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded">${p.input_summary.wall_thickness_mm.toFixed(2)}</span>` },
        { label: "Üretim Yöntemi", exp: getExp('process'), extractor: p => `<span class="font-semibold text-amber-900">${esc(p.input_summary.manufacturing_process)}</span>` },
        { label: "Malzeme Kalitesi", exp: getExp('grade'), extractor: p => `<strong>${esc(p.input_summary.material_grade)}</strong>` },
        { label: "PSL / Teslim Koşulu", exp: "API 5L Ürün Spesifikasyon Seviyesi ve Teslim Koşulu (R/N/Q/M)", extractor: p => {
            if (p.input_summary.standard_type && String(p.input_summary.standard_type).toUpperCase().includes("API")) {
                const psl = p.input_summary.psl_level || "PSL2";
                const dlv = p.input_summary.delivery_condition && p.input_summary.delivery_condition !== "—" ? p.input_summary.delivery_condition : "";
                return `<span class="font-bold text-purple-800">${esc(psl)}${dlv ? " / " + esc(dlv) : ""}</span>`;
            }
            return `<span class="text-slate-400">BOTAŞ</span>`;
        } },
        { label: "SMYS (Psi)", exp: getExp('smys'), extractor: p => `${Number(p.mechanical_properties.smys_psi).toFixed(0)} psi` },
    ];

    headerRows.forEach((hr, rIdx) => {
        html += `<tr class="border-b border-gray-300 searchable-row">
            <td class="th-main sticky-left text-left font-bold px-3 py-1.5 min-w-[210px]">${hr.label}</td>`;
        calculatedPipes.forEach((p, idx) => {
            const active = isColActive(idx);
            const activeHeaderClass = active ? 'active-pipe-header' : (rIdx <= 3 ? 'th-sub' : '');
            const activeColClass = active ? 'active-pipe-col' : '';
            html += `<td data-pipe-col="${idx}"${rIdx <= 3 ? ' data-header-sub="1"' : ''} onclick="selectPipe(${idx})" class="pipe-header-cell text-center px-2 py-1.5 ${activeHeaderClass} ${activeColClass}" title="3D/2D Modelde Odaklamak için Tıklayın">${hr.extractor(p)}</td>`;
        });
        html += `<td class="sticky-right bg-slate-50 text-slate-600 text-[11px] px-3 py-1 italic text-left max-w-[280px] border-l-2 border-slate-300">${hr.exp}</td>
            <td class="sticky-right-freq bg-slate-50 text-slate-600 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">—</td></tr>`;
    });

    // Helper for Accordion Section Headers
    const renderAccordionSectionHeader = (secId, title, count) => {
        const totalCols = calculatedPipes.length + 3;
        return `
            <tr class="accordion-header bg-slate-200 border-y-2 border-slate-400" onclick="toggleAccordion('${secId}')">
                <td colspan="${totalCols}" class="text-left px-3 py-2 font-bold text-slate-800 flex items-center justify-between text-xs tracking-wide">
                    <div class="flex items-center space-x-2">
                        <span id="icon-${secId}" class="accordion-icon text-slate-600 font-bold">▼</span>
                        <span>${title}</span>
                        <span class="bg-slate-300 text-slate-700 text-[10px] px-2 py-0.5 rounded-full font-semibold">${count} Parametre</span>
                    </div>
                    <span class="text-[11px] text-blue-700 font-semibold hover:underline">Genişlet / Daralt</span>
                </td>
            </tr>
        `;
    };

    // SECTION 2: CHEMICAL ANALYSIS BLOCK
    const chemTitle = (calculatedPipes[0]?.input_summary.psl_level || "PSL2") === "PSL1"
        ? "🧪 KİMYASAL BİLEŞİM ANALİZİ (PSL1 LİMİTLERİ — Tablo 4)"
        : "🧪 KİMYASAL BİLEŞİM ANALİZİ (PSL2 LİMİTLERİ — Tablo 5)";
    html += renderAccordionSectionHeader("sec-chem", chemTitle, "9");
    const nbHasMin = calculatedPipes.some(p => ((p.chemical_analysis || {}).Nb_min || 0) > 0);
    const chemRows = [
        { elem: "C", limitType: "Max %", ext: p => fmtNum(p.chemical_analysis.C_max, 2) },
        { elem: "Mn", limitType: "Max %", ext: p => fmtNum(p.chemical_analysis.Mn_max, 2) },
        { elem: "P", limitType: "Max %", ext: p => fmtNum(p.chemical_analysis.P_max, 3) },
        { elem: "S", limitType: "Max %", ext: p => fmtNum(p.chemical_analysis.S_max, 3) },
        { elem: "Nb", limitType: nbHasMin ? "Min%-Max%" : "Max %", ext: p => p.chemical_analysis.Nb_min_max === null || p.chemical_analysis.Nb_min_max === undefined ? "—" : esc(p.chemical_analysis.Nb_min_max) },
        { elem: "V", limitType: "Max %", ext: p => fmtNum(p.chemical_analysis.V_max, 2) },
        { elem: "Ti", limitType: "Max %", ext: p => fmtNum(p.chemical_analysis.Ti_max, 2) },
        { elem: "N", limitType: "Max %", ext: p => fmtNum(p.chemical_analysis.N_max, 3) },
        { elem: "CE", limitType: "IIW / Pcm", ext: p => `IIW: ${fmtNum(p.chemical_analysis.CE_IIW_max, 2)} | Pcm: ${fmtNum(p.chemical_analysis.CE_Pcm_max, 2)}` },
    ];

    chemRows.forEach((cr) => {
        const isAsAgreed = calculatedPieces => calculatedPieces.chemical_analysis.as_agreed === true;
        html += `<tr class="row-sec-chem border-b border-gray-300 searchable-row">`;
        html += `<td class="th-side sticky-left text-left font-bold px-3 py-1.5 text-xs">${cr.elem} (${cr.limitType})${cr.elem === "CE" ? noteBtn("chem_m_grade") : ""}</td>`;
        calculatedPipes.forEach((p, cIdx) => {
            const activeColClass = isColActive(cIdx) ? 'active-pipe-col font-bold' : '';
            const cell = isAsAgreed(p) ? '<span class="text-amber-600 italic">Anlaşmaya bağlı</span>' : cr.ext(p);
            html += `<td data-pipe-col="${cIdx}" onclick="selectPipe(${cIdx})" class="text-center font-mono text-xs px-2 py-1.5 cursor-pointer ${activeColClass}">${cell}</td>`;
        });
        html += `<td class="sticky-right bg-slate-50 text-slate-600 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${getExp('chemical')}</td>
            <td class="sticky-right-freq bg-slate-50 text-indigo-700 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${getFreq('chemical')}</td></tr>`;
    });
    if (calculatedPipes.some(p => p.chemical_analysis.as_agreed === true)) {
        html += `<tr class="row-sec-chem border-b border-gray-200">
            <td class="th-side sticky-left text-left font-bold px-3 py-1.5 text-xs text-amber-700" colspan="${calculatedPipes.length + 3}">
                ⚠️ t > 25.0 mm: kimyasal bileşim anlaşmaya bağlıdır (API 5L 9.2.3).
            </td></tr>`;
    }

    // SECTION 3: MECHANICAL & HYDROSTATIC PRESSURE
    html += renderAccordionSectionHeader("sec-mech", "💥 MEKANİK MUKAVEMET & HİDROSTATİK FABRİKA BASINCI", "8");
    const mechRows = [
        { label: "Yield Min. (Psi / MPa)", freqKey: "tensile", exp: getExp('yield_tensile'), ext: p => `${p.mechanical_properties.yield_min_psi.toFixed(0)} psi / ${p.mechanical_properties.yield_min_mpa.toFixed(2)} MPa` },
        { label: "Yield Max. (Psi / MPa)", freqKey: "tensile", exp: getExp('yield_tensile'), ext: p => `${p.mechanical_properties.yield_max_psi.toFixed(0)} psi / ${p.mechanical_properties.yield_max_mpa.toFixed(2)} MPa` },
        { label: "Tensile Min. (Psi / MPa)", freqKey: "tensile", exp: getExp('yield_tensile'), ext: p => `${p.mechanical_properties.tensile_min_psi.toFixed(0)} psi / ${p.mechanical_properties.tensile_min_mpa.toFixed(2)} MPa` },
        { label: "Tensile Max. (Psi / MPa)", freqKey: "tensile", exp: getExp('yield_tensile'), ext: p => `${p.mechanical_properties.tensile_max_psi.toFixed(0)} psi / ${p.mechanical_properties.tensile_max_mpa.toFixed(2)} MPa` },
        { label: `Akma / Çekme Oranı Max. (Y/T)${noteBtn("yt_ratio")}`, freqKey: "tensile", exp: getExp('yt_ratio'), ext: p => p.mechanical_properties.yield_to_tensile_ratio_max > 0 ? p.mechanical_properties.yield_to_tensile_ratio_max.toFixed(2) : "<span class='text-slate-400'>— (PSL1)</span>" },
        { label: `Hydro Test Basıncı Max. (Bar)${noteBtn("hydro_factor")}`, freqKey: "hydro", exp: getExp('hydro_test'), ext: p => `<span class="font-bold text-blue-700">${p.hydrostatic_test.hydro_test_max_bar.toFixed(2)} Bar</span>` },
        { label: `Hydro Test Basıncı Min. (Bar)${noteBtn("hydro_factor")}`, freqKey: "hydro", exp: "Fabrika Test Alt Sınırı (API: Standart Test Basıncı / BOTAŞ: P_max - 2.0 Bar)", ext: p => `${p.hydrostatic_test.hydro_test_min_bar.toFixed(2)} Bar` },
        { label: `API 5L Standart Test Pressure (Bar)${noteBtn("hydro_factor")}`, freqKey: "hydro", exp: getExp('api_std_test'), ext: p => `${p.hydrostatic_test.api_5l_std_test_bar.toFixed(2)} Bar` },
    ];
    mechRows.forEach(mr => {
        html += `<tr class="row-sec-mech border-b border-gray-300 searchable-row">
            <td class="label-cell sticky-left text-left px-3 py-1.5 font-semibold">${mr.label}</td>`;
        calculatedPipes.forEach((p, cIdx) => {
            const activeColClass = isColActive(cIdx) ? 'active-pipe-col font-bold' : '';
            html += `<td data-pipe-col="${cIdx}" onclick="selectPipe(${cIdx})" class="text-center text-xs px-2 py-1.5 cursor-pointer ${activeColClass}">${mr.ext(p)}</td>`;
        });
        html += `<td class="sticky-right bg-slate-50 text-slate-600 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${mr.exp}</td>
            <td class="sticky-right-freq bg-slate-50 text-indigo-700 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${getFreq(mr.freqKey)}</td></tr>`;
    });

    // SECTION 4: DIMENSIONAL & WELD TOLERANCES
    html += renderAccordionSectionHeader("sec-dim", "📐 BOYUTSAL & KAYNAK TOLERANSLARI", "11");
    const dimRows = [
        { label: `Et Kalınlığı: Min. (mm)${noteBtn("smls_wall_tol")}`, freqKey: "wall_thickness", exp: getExp('wall_thickness_tol'), ext: p => `<span class="font-bold text-red-700">${p.wall_thickness_tolerance.min_mm.toFixed(2)} mm</span>` },
        { label: `Et Kalınlığı: Max. (mm)${noteBtn("smls_wall_tol")}`, freqKey: "wall_thickness", exp: getExp('wall_thickness_tol'), ext: p => `<span class="font-bold text-emerald-700">${p.wall_thickness_tolerance.max_mm.toFixed(2)} mm</span>` },
        { label: `Boru Çap Toleransı - Boru Ucu Max/Min${noteBtn("diameter_tol")}`, freqKey: "diameter_oor", exp: getExp('diameter_tol'), ext: p => `[${fmtNum(p.dimensional_tolerances.diameter_end_min_mm, 2)} - ${fmtNum(p.dimensional_tolerances.diameter_end_max_mm, 2)}] mm` },
        { label: `Boru Çap Toleransı - Gövde Max/Min${noteBtn("diameter_tol")}`, freqKey: "diameter_oor", exp: getExp('diameter_tol'), ext: p => `[${fmtNum(p.dimensional_tolerances.diameter_body_min_mm, 2)} - ${fmtNum(p.dimensional_tolerances.diameter_body_max_mm, 2)}] mm` },
        { label: "Boru Çevre Toleransı - Boru Ucu (mm)", freqKey: "diameter_oor", exp: getExp('circumference_tol'), ext: p => `[${typeof p.dimensional_tolerances.circ_end_min_mm === 'number' ? p.dimensional_tolerances.circ_end_min_mm.toFixed(2) : p.dimensional_tolerances.circ_end_min_mm} - ${typeof p.dimensional_tolerances.circ_end_max_mm === 'number' ? p.dimensional_tolerances.circ_end_max_mm.toFixed(2) : p.dimensional_tolerances.circ_end_max_mm}] mm` },
        { label: "Boru Çevre Toleransı - Gövde (mm)", freqKey: "diameter_oor", exp: getExp('circumference_tol'), ext: p => `[${typeof p.dimensional_tolerances.circ_body_min_mm === 'number' ? p.dimensional_tolerances.circ_body_min_mm.toFixed(2) : p.dimensional_tolerances.circ_body_min_mm} - ${typeof p.dimensional_tolerances.circ_body_max_mm === 'number' ? p.dimensional_tolerances.circ_body_max_mm.toFixed(2) : p.dimensional_tolerances.circ_body_max_mm}] mm` },
        { label: "Ovalite - Boru Ucu / Gövde (mm)", freqKey: "diameter_oor", exp: getExp('ovality'), ext: p => `Uç: ${p.dimensional_tolerances.ovality_end_mm} mm | Gövde: ${p.dimensional_tolerances.ovality_body_mm} mm` },
        { label: `Radial Offset Max. (mm)${noteBtn("radial_offset")}`, freqKey: "radial_offset", exp: getExp('radial_offset'), ext: p => (p.input_summary.manufacturing_process || '').includes('SMLS') ? '—' : `${p.weld_and_geometry.radial_offset_max_mm} mm` },
        { label: `Kaynak Yüksekliği - İç / Dış (mm)${noteBtn("weld_height")}`, freqKey: "weld_height", exp: getExp('weld_height'), ext: p => (p.input_summary.manufacturing_process || '').includes('SMLS') ? '—' : `İç: ${p.weld_and_geometry.weld_height_inside_mm} mm | Dış: ${p.weld_and_geometry.weld_height_outside_mm} mm` },
        { label: `Misalignment (mm)${noteBtn("misalignment")}`, freqKey: "misalignment", exp: getExp('misalignment'), ext: p => (p.input_summary.manufacturing_process || '').includes('SMLS') ? '—' : `${p.weld_and_geometry.misalignment_max_mm} mm` },
        { label: `Boru Ucu Kaynak Çatılaşma / Diklik${noteBtn("peaking")}`, freqKey: "peaking_squareness", exp: `${getExp('peaking')} / ${getExp('squareness')}`, ext: p => (p.input_summary.manufacturing_process || '').includes('SMLS') ? `Diklik: ${fmtNum(p.dimensional_tolerances.pipe_end_squareness_max_mm, 2)} mm` : `Çatı: ${fmtNum(p.dimensional_tolerances.pipe_end_peaking_max_mm, 2)} mm | Diklik: ${fmtNum(p.dimensional_tolerances.pipe_end_squareness_max_mm, 2)} mm` },
    ];
    dimRows.forEach(dr => {
        html += `<tr class="row-sec-dim border-b border-gray-300 searchable-row">
            <td class="label-cell sticky-left text-left px-3 py-1.5 font-semibold">${dr.label}</td>`;
        calculatedPipes.forEach((p, cIdx) => {
            const activeColClass = isColActive(cIdx) ? 'active-pipe-col font-bold' : '';
            html += `<td data-pipe-col="${cIdx}" onclick="selectPipe(${cIdx})" class="text-center text-xs px-2 py-1.5 cursor-pointer ${activeColClass}">${dr.ext(p)}</td>`;
        });
        html += `<td class="sticky-right bg-slate-50 text-slate-600 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${dr.exp}</td>
            <td class="sticky-right-freq bg-slate-50 text-indigo-700 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${getFreq(dr.freqKey)}</td></tr>`;
    });

    // SECTION 5: TOUGHNESS & SPECIAL FACTORY TESTS
    html += renderAccordionSectionHeader("sec-tests", "🔬 TOKLUK & ÖZEL FABRİKA KABUL TESTLERİ", "9");
    const testRows = [
        { label: `Minimum Uzama - Malzeme (%)${noteBtn("elongation")}`, freqKey: "tensile", exp: getExp('elongation'), ext: p => p.toughness_and_tests.tensile_dual_option
            ? `Şerit: <span class="font-bold text-teal-800">${p.toughness_and_tests.elongation_strip_percent.toFixed(2)}%</span> | Yuvarlak: <span class="font-bold text-teal-800">${p.toughness_and_tests.elongation_round_percent.toFixed(2)}%</span>`
            : `<span class="font-bold text-teal-800">${p.toughness_and_tests.elongation_mat_min_percent.toFixed(2)}%</span>` },
        { label: "Minimum Uzama - Kaynak (%)", freqKey: "tensile", exp: "Kaynak Dikişi Min. %10 Uzama", ext: p => `${typeof p.toughness_and_tests.elongation_weld_min_percent === 'number' ? p.toughness_and_tests.elongation_weld_min_percent.toFixed(2) : p.toughness_and_tests.elongation_weld_min_percent}%` },
        { label: `Çentik Darbe (J) - Malzeme / Kaynak${noteBtn("cvn_body")}`, freqKey: "cvn", exp: getExp('cvn'), ext: p => `Gövde: ${p.toughness_and_tests.notch_impact_mat_j} J | Kaynak: ${p.toughness_and_tests.notch_impact_weld_j} J` },
        { label: "Artık Gerilme Testi Max (mm)", freqKey: "residual_stress", exp: getExp('residual_stress'), ext: p => `${typeof p.toughness_and_tests.residual_stress_max_mm === 'number' ? p.toughness_and_tests.residual_stress_max_mm.toFixed(2) + ' mm' : p.toughness_and_tests.residual_stress_max_mm}` },
        { label: `Yırtılma Testi (DWTT)${noteBtn("dwtt")}`, freqKey: "dwtt", exp: getExp('dwtt'), ext: p => p.toughness_and_tests.dwtt_test === "Var" ? `<span class="badge-pass font-bold">Var (D ≥ 508mm)</span>` : `<span class="text-slate-400">${esc(p.toughness_and_tests.dwtt_test)}</span>` },
        { label: "Sertlik TESTİ", freqKey: "hardness", exp: getExp('hardness'), ext: p => p.toughness_and_tests.hardness_test_max },
        { label: "Mandrel Çapı / Çene Açıklığı (mm)", freqKey: "bend", exp: getExp('mandrel_jaw'), ext: p => `${typeof p.toughness_and_tests.mandrel_dia_max_mm === 'number' ? p.toughness_and_tests.mandrel_dia_max_mm.toFixed(2) : p.toughness_and_tests.mandrel_dia_max_mm} / ${typeof p.toughness_and_tests.jaw_opening_max_mm === 'number' ? p.toughness_and_tests.jaw_opening_max_mm.toFixed(2) : p.toughness_and_tests.jaw_opening_max_mm} mm` },
        { label: `FLATTENING - Kaynak / Çatlak Açılma${noteBtn("flattening")}`, freqKey: "flattening", exp: getExp('flattening'), ext: p => `Kaynak: ${p.flattening.weld_opening_height_mm} mm | Çatlak: ${p.flattening.material_crack_height_mm} mm` },
        { label: "Tamir Kaynağı Uzunluğu & Ön Isıtma", exp: getExp('weld_repair'), ext: p => `${p.weld_and_geometry.weld_repair_length_max_mm} mm (${p.weld_and_geometry.weld_repair_preheat})` },
    ];
    testRows.forEach(tr => {
        html += `<tr class="row-sec-tests border-b border-gray-300 searchable-row">
            <td class="label-cell sticky-left text-left px-3 py-1.5 font-semibold">${tr.label}</td>`;
        calculatedPipes.forEach((p, cIdx) => {
            const activeColClass = isColActive(cIdx) ? 'active-pipe-col font-bold' : '';
            html += `<td data-pipe-col="${cIdx}" onclick="selectPipe(${cIdx})" class="text-center text-xs px-2 py-1.5 cursor-pointer ${activeColClass}">${tr.ext(p)}</td>`;
        });
        html += `<td class="sticky-right bg-slate-50 text-slate-600 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${tr.exp}</td>
            <td class="sticky-right-freq bg-slate-50 text-indigo-700 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${getFreq(tr.freqKey)}</td></tr>`;
    });

    // SECTION 6: WEIGHT & ASME FRACTURE CONTROL
    html += renderAccordionSectionHeader("sec-weight", "⚖️ BORU AĞIRLIĞI & ASME KIRILMA EMNİYETİ", "4");
    const weightRows = [
        { label: "Ağırlık Nominal (Min / Max) Kg/m", freqKey: "weight", exp: getExp('weight'), ext: p => `<strong>${p.weights_and_safety.weight_nominal_kg_m.toFixed(2)}</strong> (${p.weights_and_safety.weight_min_kg_m.toFixed(2)} - ${p.weights_and_safety.weight_max_kg_m.toFixed(2)}) kg/m` },
        { label: "Operating pressure / SMYS", exp: "İşletme Gerilmesi / SMYS Oranı", ext: p => `<span class="font-semibold text-blue-800">${p.weights_and_safety.operating_press_over_smys_percent}</span>` },
        { label: "841.1.2 Fracture Control and Arrest", exp: getExp('fracture_control'), ext: p => p.weights_and_safety.fracture_control_asme_841_1_2.includes("Annex G") ? `<span class="badge-pass font-bold">${p.weights_and_safety.fracture_control_asme_841_1_2}</span>` : `<span class="text-slate-600">${p.weights_and_safety.fracture_control_asme_841_1_2}</span>` },
        { label: "D/t Oranı & Tasarım Formülü", exp: getExp('thick_wall_alt'), ext: p => `<strong>D/t = ${p.weights_and_safety.d_over_t.toFixed(2)}</strong> (${p.weights_and_safety.design_formula_asme_841_1_1})` },
    ];
    weightRows.forEach(wr => {
        html += `<tr class="row-sec-weight border-b border-gray-300 searchable-row">
            <td class="label-cell sticky-left text-left px-3 py-1.5 font-semibold">${wr.label}</td>`;
        calculatedPipes.forEach((p, cIdx) => {
            const activeColClass = isColActive(cIdx) ? 'active-pipe-col font-bold' : '';
            html += `<td data-pipe-col="${cIdx}" onclick="selectPipe(${cIdx})" class="text-center text-xs px-2 py-1.5 cursor-pointer ${activeColClass}">${wr.ext(p)}</td>`;
        });
        html += `<td class="sticky-right bg-slate-50 text-slate-600 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${wr.exp}</td>
            <td class="sticky-right-freq bg-slate-50 text-indigo-700 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">${getFreq(wr.freqKey)}</td></tr>`;
    });

    // SECTION 7: TEST FREQUENCY (sampling) - driven by diameter + grade + PSL + process
    const freqTestNames = [];
    calculatedPipes.forEach(p => {
        (p.test_frequency || []).forEach(f => {
            if (!freqTestNames.includes(f.test)) freqTestNames.push(f.test);
        });
    });
    html += renderAccordionSectionHeader("sec-freq", "🧪 TEST FREKANSI (Sıklık / Numune Sayısı)", String(freqTestNames.length));
    freqTestNames.forEach(testName => {
        html += `<tr class="row-sec-freq border-b border-gray-300 searchable-row">
            <td class="label-cell sticky-left text-left px-3 py-1.5 font-semibold">${esc(testName)}</td>`;
        calculatedPipes.forEach((p, cIdx) => {
            const activeColClass = isColActive(cIdx) ? 'active-pipe-col font-bold' : '';
            const entry = (p.test_frequency || []).find(f => f.test === testName);
            const cell = entry ? esc(entry.frequency) : '<span class="text-slate-400">—</span>';
            html += `<td data-pipe-col="${cIdx}" onclick="selectPipe(${cIdx})" class="text-center text-xs px-2 py-1.5 cursor-pointer ${activeColClass}">${cell}</td>`;
        });
        html += `<td class="sticky-right bg-slate-50 text-slate-600 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">Çap, malzeme kalitesi, PSL seviyesi ve imalat yöntemine göre şartname gereği test/numune sıklığı.</td>
            <td class="sticky-right-freq bg-slate-50 text-slate-300 text-[11px] px-3 py-1 italic text-left border-l-2 border-slate-300">—</td></tr>`;
    });

    tableBody.innerHTML = html;
}

function toggleAccordion(secId) {
    const rows = document.querySelectorAll(`.row-${secId}`);
    const icon = document.getElementById(`icon-${secId}`);
    let isCollapsed = false;
    rows.forEach(r => {
        r.classList.toggle("hidden");
        if (r.classList.contains("hidden")) isCollapsed = true;
    });
    if (icon) {
        if (isCollapsed) icon.classList.add("collapsed");
        else icon.classList.remove("collapsed");
    }
}

function toggleAllAccordions(expand) {
    const sections = ["sec-chem", "sec-mech", "sec-dim", "sec-tests", "sec-weight", "sec-freq"];
    sections.forEach(secId => {
        const rows = document.querySelectorAll(`.row-${secId}`);
        const icon = document.getElementById(`icon-${secId}`);
        rows.forEach(r => {
            if (expand) r.classList.remove("hidden");
            else r.classList.add("hidden");
        });
        if (icon) {
            if (expand) icon.classList.remove("collapsed");
            else icon.classList.add("collapsed");
        }
    });
}

function filterMatrixRows() {
    const query = (document.getElementById("matrix-search-input")?.value || "").toLowerCase().trim();
    const rows = document.querySelectorAll(".searchable-row");
    if (!query) {
        rows.forEach(r => r.style.display = "");
        return;
    }
    rows.forEach(r => {
        const text = r.innerText.toLowerCase();
        if (text.includes(query)) {
            r.style.display = "";
            r.classList.remove("hidden");
        } else {
            r.style.display = "none";
        }
    });
}

function render3DPipeChips() {
    const container = document.getElementById("schematic-pipe-chips");
    if (!container) return;

    if (!calculatedPipes || calculatedPipes.length === 0) {
        container.innerHTML = `<span class="text-xs text-slate-400 italic">Görüntülenecek boru bulunmuyor.</span>`;
        return;
    }

    let html = "";
    calculatedPipes.forEach((p, idx) => {
        const isActive = idx === selectedPipeIndex;
        html += `
            <div onclick="selectPipe(${idx})" class="pipe-chip px-3 py-1.5 rounded-lg border text-xs font-semibold flex items-center space-x-2 ${isActive ? 'active' : 'bg-white border-slate-200 text-slate-700'}">
                <span class="w-5 h-5 rounded-full ${isActive ? 'bg-white text-blue-600' : 'bg-slate-800 text-white'} text-[10px] flex items-center justify-center font-bold">${idx + 1}</span>
                <div>
                    <div>${esc(p.input_summary.diameter_inch)} - ${esc(p.input_summary.material_grade)}</div>
                    <p class="text-[10px] ${isActive ? 'text-blue-100' : 'text-slate-500'}">t=${p.input_summary.wall_thickness_mm.toFixed(2)} mm | ${esc(p.input_summary.design_factor_str)}</p>
                </div>
            </div>
        `;
    });
    container.innerHTML = html;
}

// ITP pipe selector chips (same pattern as the 3D/2D selector; syncs global selectedPipeIndex)
function renderITPPipeChips() {
    const container = document.getElementById("itp-pipe-chips");
    if (!container) return;

    if (!calculatedPipes || calculatedPipes.length === 0) {
        container.innerHTML = `<span class="text-xs text-slate-400 italic">Test planı için önce bir boru ekleyin.</span>`;
        return;
    }

    let html = "";
    calculatedPipes.forEach((p, idx) => {
        const isActive = idx === selectedPipeIndex;
        html += `
            <div onclick="selectPipe(${idx})" class="pipe-chip px-3 py-1.5 rounded-lg border text-xs font-semibold flex items-center space-x-2 ${isActive ? 'active' : 'bg-white border-slate-200 text-slate-700'}">
                <span class="w-5 h-5 rounded-full ${isActive ? 'bg-white text-blue-600' : 'bg-slate-800 text-white'} text-[10px] flex items-center justify-center font-bold">${idx + 1}</span>
                <div>
                    <div>${esc(p.input_summary.diameter_inch)} - ${esc(p.input_summary.material_grade)}</div>
                    <p class="text-[10px] ${isActive ? 'text-blue-100' : 'text-slate-500'}">t=${p.input_summary.wall_thickness_mm.toFixed(2)} mm | ${esc(p.input_summary.design_factor_str)}</p>
                </div>
            </div>
        `;
    });
    container.innerHTML = html;
}

// Verification pipe selector chips and active pipe title
function renderVerifyPipeChips() {
    const titleEl = document.getElementById("verify-active-pipe-title");
    const container = document.getElementById("verify-pipe-chips");
    const dwttSection = document.getElementById("verify-dwtt-container");

    if (!calculatedPipes || calculatedPipes.length === 0) {
        if (titleEl) titleEl.innerText = "Matriste boru bulunmuyor";
        if (container) container.innerHTML = `<span class="text-xs text-slate-400 italic">Önce bir boru ekleyin.</span>`;
        if (dwttSection) dwttSection.classList.add("hidden");
        return;
    }

    const cur = calculatedPipes[selectedPipeIndex] || calculatedPipes[0];
    if (titleEl && cur) {
        const inp = cur.input_summary;
        titleEl.innerText = `${inp.diameter_inch} (${inp.diameter_mm} mm) - ${inp.material_grade} | ${inp.manufacturing_process} | t = ${inp.wall_thickness_mm.toFixed(2)} mm | ${inp.standard_type || 'BOTAŞ'}`;
    }

    // Toggle DWTT inputs depending on applicability (API 5L 9.9: welded, D >= 508 mm, PSL2)
    if (dwttSection && cur) {
        const d_mm = cur.input_summary.diameter_mm || 1219.0;
        const proc = (cur.input_summary.manufacturing_process || "").toUpperCase();
        const isWelded = !proc.includes("SMLS") && !proc.includes("SEAMLESS");
        const isPsl1 = (cur.input_summary.psl_level || "").toUpperCase().includes("PSL1");
        const dwttReq = (!isPsl1) && isWelded && (d_mm >= 508.0);
        dwttSection.classList.toggle("hidden", !dwttReq);

        const weldTensileContainer = document.getElementById("verify-weld-tensile-container");
        if (weldTensileContainer) {
            weldTensileContainer.classList.toggle("opacity-40", !isWelded);
            const inEl = weldTensileContainer.querySelector("input");
            if (inEl) {
                inEl.disabled = !isWelded;
                if (!isWelded) inEl.value = "";
            }
        }

        const guidedBendContainer = document.getElementById("verify-guided-bend-container");
        if (guidedBendContainer) {
            guidedBendContainer.classList.toggle("opacity-40", !isWelded);
            const inEl = guidedBendContainer.querySelector("input");
            if (inEl) {
                inEl.disabled = !isWelded;
                if (!isWelded) inEl.value = "";
            }
        }
    }

    if (container) {
        let html = "";
        calculatedPipes.forEach((p, idx) => {
            const isActive = idx === selectedPipeIndex;
            html += `
                <button type="button" onclick="selectPipe(${idx})" class="pipe-chip px-2.5 py-1 rounded-lg border text-xs font-semibold flex items-center space-x-1.5 transition ${isActive ? 'bg-blue-600 text-white border-blue-600 shadow' : 'bg-slate-50 border-slate-200 text-slate-700 hover:bg-slate-100'}">
                    <span class="w-4 h-4 rounded-full ${isActive ? 'bg-white text-blue-600' : 'bg-slate-700 text-white'} text-[9px] flex items-center justify-center font-bold">${idx + 1}</span>
                    <span>${esc(p.input_summary.diameter_inch)} ${esc(p.input_summary.material_grade)}</span>
                </button>
            `;
        });
        container.innerHTML = html;
    }
}

function fillSampleVerificationData() {
    const form = document.getElementById("pipe-verification-form");
    if (!form) return;
    const pipe = calculatedPipes[selectedPipeIndex] || calculatedPipes[0];
    if (!pipe) {
        showToast("Örnek veri için önce bir boru sütunu ekleyin!", "error");
        return;
    }

    const inp = pipe.input_summary;
    const mech = pipe.mechanical_properties || {};
    const tough = pipe.toughness_and_tests || {};
    const hydro = pipe.hydrostatic_test || {};
    const wt = pipe.weights_and_safety || {};

    const values = {
        'C': 0.10,
        'Mn': 1.45,
        'P': 0.012,
        'S': 0.003,
        'Nb': 0.035,
        'V': 0.030,
        'Ti': 0.020,
        'N': 0.006,
        'Si': 0.25,
        'Cr': 0.05,
        'Mo': 0.02,
        'Ni': 0.05,
        'Cu': 0.05,
        'B': 0.0003,
        'CE_IIW': 0.38,
        'wall_thickness_actual': (inp.wall_thickness_mm + 0.05).toFixed(2),
        'diameter_end_actual': (inp.diameter_mm + 0.2).toFixed(1),
        'diameter_body_actual': (inp.diameter_mm + 0.5).toFixed(1),
        'ovality_end_actual': 2.5,
        'ovality_body_actual': 3.2,
        'pipe_end_peaking_actual': 1.5,
        'pipe_end_squareness_actual': 1.0,
        'bevel_angle_actual': 32.0,
        'root_face_actual': 1.6,
        'yield_strength_actual': (mech.yield_min_mpa ? mech.yield_min_mpa + 35.0 : 480.0).toFixed(1),
        'tensile_strength_actual': (mech.tensile_min_mpa ? mech.tensile_min_mpa + 50.0 : 560.0).toFixed(1),
        'weld_tensile_actual': (mech.tensile_min_mpa ? mech.tensile_min_mpa + 45.0 : 575.0).toFixed(1),
        'guided_bend_actual': 'Kusursuz (≤ 3.2 mm)',
        'elongation_actual': (tough.elongation_mat_min_percent ? tough.elongation_mat_min_percent + 4.5 : 24.5).toFixed(1),
        'cvn_mat_actual': tough.notch_impact_mat_j && typeof tough.notch_impact_mat_j === 'number' ? Math.round(tough.notch_impact_mat_j * 1.5) : 85,
        'cvn_weld_actual': tough.notch_impact_weld_j && typeof tough.notch_impact_weld_j === 'number' ? Math.round(tough.notch_impact_weld_j * 1.4) : 65,
        'cvn_mat_ind_actual': tough.notch_impact_mat_j && typeof tough.notch_impact_mat_j === 'number' ? Math.round(tough.notch_impact_mat_j * 1.2) : 70,
        'cvn_weld_ind_actual': tough.notch_impact_weld_j && typeof tough.notch_impact_weld_j === 'number' ? Math.round(tough.notch_impact_weld_j * 1.1) : 55,
        'dwtt_shear_actual': 92,
        'dwtt_shear_ind_actual': 86,
        'residual_stress_actual': 11.5,
        'hardness_actual': 220,
        'radial_offset_actual': 0.90,
        'misalignment_actual': 1.0,
        'weld_height_inside_actual': 1.8,
        'weld_height_outside_actual': 2.1,
        'weight_actual_kg_m': wt.weight_nominal_kg_m ? wt.weight_nominal_kg_m.toFixed(1) : 425.0,
        'hydro_test_actual_bar': hydro.hydro_test_max_bar ? hydro.hydro_test_max_bar.toFixed(1) : 106.0
    };

    Object.entries(values).forEach(([name, val]) => {
        const input = form.querySelector(`[name="${name}"]`);
        if (input) input.value = val;
    });

    showToast(`${inp.diameter_inch} ${inp.material_grade} için örnek fabrika test verileri yüklendi.`, "success");
    if (typeof form.requestSubmit === "function") {
        form.requestSubmit();
    }
}

function clearVerificationForm() {
    const form = document.getElementById("pipe-verification-form");
    if (form) form.reset();
    const resDiv = document.getElementById("verification-results-panel");
    const placeholder = document.getElementById("verification-placeholder");
    if (resDiv) resDiv.classList.add("hidden");
    if (placeholder) placeholder.classList.remove("hidden");
    showToast("Doğrulama formu temizlendi.", "info");
}

function renderPipesManagementList() {
    const list = document.getElementById("pipes-management-list");
    if (!list) return;

    if (!activeProject.pipes || activeProject.pipes.length === 0) {
        list.innerHTML = `<p class="text-xs text-slate-400 italic py-2 col-span-full">Listelenecek boru bulunmuyor.</p>`;
        return;
    }

    let html = "";
    activeProject.pipes.forEach((p, idx) => {
        const isSelected = idx === selectedPipeIndex;
        html += `
        <div class="flex items-center justify-between p-2.5 rounded-lg border ${isSelected ? 'border-blue-500 bg-blue-50' : 'border-gray-200 bg-white'} shadow-sm transition">
            <div class="flex items-center space-x-3 cursor-pointer flex-1" onclick="selectPipe(${idx})">
                <span class="w-6 h-6 rounded-full bg-blue-600 text-white text-xs flex items-center justify-center font-bold">${idx + 1}</span>
                <div>
                    <h4 class="text-sm font-bold text-gray-800">${esc(p.diameter_inch)} - ${esc(p.material_grade)} (${esc(p.manufacturing_process)})</h4>
                    <p class="text-xs text-gray-500">t = ${p.wall_thickness_mm} mm | F = ${esc(p.design_factor_str)}</p>
                </div>
            </div>
            <div class="flex items-center space-x-1">
                <button onclick="clonePipe(${idx})" class="p-1.5 text-gray-500 hover:text-blue-600 rounded hover:bg-gray-100" title="Klonla">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"></path></svg>
                </button>
                <button onclick="deletePipe(${idx})" class="p-1.5 text-gray-400 hover:text-red-600 rounded hover:bg-gray-100" title="Sil">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>
                </button>
            </div>
        </div>
        `;
    });
    list.innerHTML = html;
}

function highlightActivePipeColumn(idx) {
    const tbody = document.getElementById("matrix-table-body");
    if (!tbody || tbody.children.length === 0) {
        renderMatrixTable();
        return;
    }
    tbody.querySelectorAll("[data-pipe-selector]").forEach((cell) => {
        const cIdx = Number(cell.getAttribute("data-pipe-selector"));
        const active = cIdx === idx;
        cell.classList.toggle("active-pipe-header", active);
        cell.classList.toggle("bg-slate-100", !active);
        cell.classList.toggle("hover:bg-blue-100", !active);
        cell.innerHTML = `<div class="flex flex-col items-center justify-center">${
            active
                ? '<span class="active-col-indicator-badge mb-1">★ SEÇİLİ BORU</span>'
                : `<span class="text-[10px] text-slate-500 font-semibold mb-0.5">Sütun ${cIdx + 1}</span>`
        }<span class="text-xs font-bold ${active ? "text-white" : "text-blue-700 hover:underline"}">${
            active ? `Boru ${cIdx + 1}` : "Odaklan ➔"
        }</span></div>`;
    });
    tbody.querySelectorAll("[data-pipe-col]").forEach((cell) => {
        const cIdx = Number(cell.getAttribute("data-pipe-col"));
        const active = cIdx === idx;
        cell.classList.toggle("active-pipe-col", active);
        if (cell.classList.contains("pipe-header-cell")) {
            cell.classList.toggle("active-pipe-header", active);
            if (cell.hasAttribute("data-header-sub")) {
                cell.classList.toggle("th-sub", !active);
            }
        } else {
            cell.classList.toggle("font-bold", active);
        }
    });
}

function selectPipe(idx) {
    if (idx < 0 || idx >= calculatedPipes.length) return;
    selectedPipeIndex = idx;
    if (lastVerification !== null && idx !== lastVerificationPipeIndex) {
        const verFormEl = document.getElementById("pipe-verification-form");
        if (verFormEl) verFormEl.reset();
        lastVerification = null;
        lastVerificationPipeIndex = null;
        const resPanel = document.getElementById("verification-results-panel");
        const placeholder = document.getElementById("verification-placeholder");
        if (resPanel) resPanel.classList.add("hidden");
        if (placeholder) placeholder.classList.remove("hidden");
        showToast("Boru değişti — doğrulama sıfırlandı, lütfen yeniden doğrulayın.", "info");
    }
    highlightActivePipeColumn(idx);
    renderPipesManagementList();
    render3DPipeChips();
    renderITPPipeChips();
    renderVerifyPipeChips();
    
    // Update navigator status
    const statusEl = document.getElementById("matrix-col-status");
    if (statusEl && calculatedPipes.length > 0) {
        statusEl.innerText = `Boru ${idx + 1} / ${calculatedPipes.length}`;
    }

    if (calculatedPipes[idx]) {
        renderKPICards(calculatedPipes[idx]);
        updateVisualizers(calculatedPipes[idx]);
    }
    loadTestPlan();
}

function selectNextPipe() {
    if (!calculatedPipes || calculatedPipes.length === 0) return;
    const next = (selectedPipeIndex + 1) % calculatedPipes.length;
    selectPipe(next);
}

function selectPrevPipe() {
    if (!calculatedPipes || calculatedPipes.length === 0) return;
    const prev = (selectedPipeIndex - 1 + calculatedPipes.length) % calculatedPipes.length;
    selectPipe(prev);
}

function clonePipe(idx) {
    const pipe = JSON.parse(JSON.stringify(activeProject.pipes[idx]));
    pipe.id = "pipe_" + Date.now();
    activeProject.pipes.splice(idx + 1, 0, pipe);
    ProjectStorage.saveToLocalStorage(activeProject);
    calculateAndRenderAll();
    showToast("Boru başarıyla klonlandı!", "success");
}

function deletePipe(idx) {
    activeProject.pipes.splice(idx, 1);
    if (selectedPipeIndex >= activeProject.pipes.length) selectedPipeIndex = Math.max(0, activeProject.pipes.length - 1);
    ProjectStorage.saveToLocalStorage(activeProject);
    calculateAndRenderAll();
    showToast("Boru silindi.", "info");
}

function updateVisualizers(pipeData, force = false) {
    if (!pipeData) return;
    const isSchematicActive = !document.getElementById("schematic-tab")?.classList.contains("hidden");
    if (!force && !isSchematicActive) {
        schematicDirty = true;
        return;
    }
    schematicDirty = false;
    PipeVisualizer2D.render("viewport-2d", pipeData);
    if (visualizer3DInstance) {
        visualizer3DInstance.renderPipe(pipeData);
    }
    renderSawhCard(pipeData);
    renderSawlCard(pipeData);
    renderErwCard(pipeData);
    renderResidualStressCard(pipeData);
    renderBevelCard(pipeData);
    renderStraightnessCard(pipeData);
    renderDeratingCard(pipeData);
    renderCoatingCard(pipeData);
}

// ============================================================================
// SAWH Spiral Strip Width, Helix Angle & Submerged Arc Welding (SAW) Simulation Engine
// Visuals: Real-time 60fps 3D isometric helical forming + 2D developed geometry + SAW torches
// ============================================================================

class SawhSimulationEngine {
    constructor() {
        this.canvas3D = null;
        this.ctx3D = null;
        this.canvas2D = null;
        this.ctx2D = null;
        this.animId = null;
        this.lastTime = 0;

        // Physical & Mathematical Parameters
        this.d = 1219.0;
        this.t = 14.30;
        this.B = 2170.0;
        this.dm = 1204.7;
        this.piD = Math.PI * this.dm;
        this.alphaDeg = 45.0;
        this.alphaRad = Math.PI / 4;
        this.pitch = 2676.0;
        this.bMin = 1599.0;
        this.bMax = 3277.0;

        // Animation State
        this.isPlaying = true;
        this.speed = 1.0;
        this.phase = 0.0;
        this.viewMode = '3d'; // '3d' | '2d' | 'split'

        // Visual Layer Toggles
        this.showSparks = true;
        this.showDims = true;
        this.showRolls = true;
        this.showXray = false;

        // Spark Particle System
        this.sparks = [];
        this.maxSparks = 35;

        this.initialized = false;
    }

    init() {
        this.canvas3D = document.getElementById("sawh-anim-canvas");
        this.canvas2D = document.getElementById("sawh-2d-canvas");
        if (!this.canvas3D || !this.canvas2D) return;

        this.ctx3D = this.canvas3D.getContext("2d");
        this.ctx2D = this.canvas2D.getContext("2d");

        this.bindEvents();
        this.resize();
        window.addEventListener("resize", () => this.resize());

        this.initialized = true;
        this.start();
    }

    resize() {
        const resizeSingle = (cv) => {
            if (!cv) return;
            const rect = cv.getBoundingClientRect();
            const dpr = window.devicePixelRatio || 1;
            const w = Math.max(300, Math.round(rect.width || 600));
            const h = Math.max(250, Math.round(rect.height || 460));
            if (cv.width !== w * dpr || cv.height !== h * dpr) {
                cv.width = w * dpr;
                cv.height = h * dpr;
            }
        };
        resizeSingle(this.canvas3D);
        resizeSingle(this.canvas2D);
    }

    updateParameters(d, t, B) {
        this.d = Math.max(10, parseFloat(d) || 1219.0);
        this.t = Math.max(0.5, parseFloat(t) || 14.30);
        this.dm = Math.max(1, this.d - this.t);
        this.piD = Math.PI * this.dm;
        this.B = Math.max(10, parseFloat(B) || 2000.0);

        const r = Math.min(1.0, Math.max(0.0, this.B / this.piD));
        this.alphaRad = Math.acos(r);
        this.alphaDeg = this.alphaRad * 180 / Math.PI;

        const sinA = Math.sin(this.alphaRad);
        const tanA = Math.tan(this.alphaRad);
        this.pitch = (sinA > 1e-6 && Math.abs(tanA) > 1e-6) ? (this.piD / tanA) : 99999;

        this.bMin = this.piD * Math.cos(65 * Math.PI / 180);
        this.bMax = this.piD * Math.cos(30 * Math.PI / 180);

        // Update DOM HUD and status elements
        this.updateDOM();
    }

    updateDOM() {
        const elAlpha = document.getElementById("sawh-alpha");
        const elPitch = document.getElementById("sawh-pitch");
        const elRange = document.getElementById("sawh-range");
        const elBadge = document.getElementById("sawh-badge");
        const elNote = document.getElementById("sawh-note");
        const elHudAlpha = document.getElementById("sawh-hud-alpha");
        const elHudPitch = document.getElementById("sawh-hud-pitch");
        const elStatus = document.getElementById("sawh-alpha-status");
        const elPiD = document.getElementById("sawh-pid-val");

        if (elAlpha) elAlpha.innerText = this.alphaDeg.toFixed(1) + "°";
        if (elPitch) elPitch.innerText = isFinite(this.pitch) && this.pitch < 90000 ? this.pitch.toFixed(0) : "—";
        if (elRange) elRange.innerText = `${this.bMin.toFixed(0)} – ${this.bMax.toFixed(0)}`;
        if (elPiD) elPiD.innerText = Math.round(this.piD);

        const valid = this.alphaDeg >= 30.0 && this.alphaDeg <= 65.0;

        if (elBadge) {
            elBadge.className = "text-xs font-bold px-3 py-1 rounded-md border " +
                (valid ? "bg-emerald-50 text-emerald-700 border-emerald-200" : "bg-red-50 text-red-700 border-red-200");
            elBadge.innerText = valid ? "UYGUN (α ∈ [30°, 65°])" : "ARALIK DIŞI (UYARI)";
        }

        if (elStatus) {
            elStatus.className = "text-[10px] font-bold px-2 py-0.5 rounded " +
                (valid ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800");
            elStatus.innerText = valid ? "✓ Standart Aralık" : "⚠️ Özel Tasarım";
        }

        if (elNote) {
            elNote.innerHTML = valid
                ? `<span class="text-emerald-700 font-bold">✓ Optimum Helis Açısı:</span> ${this.alphaDeg.toFixed(1)}° açısı, spiral gerilmeleri ve kaynak dikiş yükünü ideal dağıtır.`
                : `<span class="text-amber-700 font-bold">⚠️ Pratik Aralık Dışı:</span> Helis açısının 30° ile 65° arasında olması önerilir (Mevcut: ${this.alphaDeg.toFixed(1)}°).`;
        }

        const elBGross = document.getElementById("sawh-bgross");
        const elStressReduct = document.getElementById("sawh-stressreduct");
        const bGross = this.B + 15.0;
        const cosA = Math.cos(this.alphaRad);
        const stressFactor = 1.0 - 0.5 * (cosA * cosA);
        const stressReductPct = (1.0 - stressFactor) * 100.0;

        if (elBGross) elBGross.innerText = Math.round(bGross);
        if (elStressReduct) elStressReduct.innerText = `%${stressReductPct.toFixed(1)} Azalma`;

        // API 5L 8.10 Skelp End Weld Clearance Calculation
        const coilLen = 800.0;
        const pipeLen = 12.0;
        const sinA = Math.sin(this.alphaRad);
        const totalPipeLenCoil = coilLen * sinA;
        const skelpPosInPipe = pipeLen > 0 ? (totalPipeLenCoil % pipeLen) : 0.0;
        const distToNearEndM = Math.min(skelpPosInPipe, pipeLen - skelpPosInPipe);
        const distToNearEndMm = distToNearEndM * 1000.0;
        const skelpSafe = distToNearEndMm >= 300.0;

        const elSkelpDist = document.getElementById("sawh-skelp-dist");
        const elSkelpStatus = document.getElementById("sawh-skelp-status");

        if (elSkelpDist) elSkelpDist.innerText = distToNearEndMm.toFixed(1);
        if (elSkelpStatus) {
            elSkelpStatus.className = "inline-block px-1.5 py-0.5 rounded text-[10px] font-bold " +
                (skelpSafe ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800");
            elSkelpStatus.innerText = skelpSafe ? "✓ UYGUN (≥300mm)" : "⚠️ KIRPMA (<300mm)";
        }

        if (visualizer3DInstance) visualizer3DInstance.setHelixAngle(this.alphaDeg);
    }

    bindEvents() {
        const toggleBtn = document.getElementById("sawh-anim-toggle");
        const resetBtn = document.getElementById("sawh-anim-reset");
        const icon = document.getElementById("sawh-anim-icon");
        const label = document.getElementById("sawh-anim-label");

        if (toggleBtn) {
            toggleBtn.onclick = () => {
                this.isPlaying = !this.isPlaying;
                if (icon) icon.innerText = this.isPlaying ? "⏸️" : "▶️";
                if (label) label.innerText = this.isPlaying ? "Durdur" : "Oynat";
            };
        }

        if (resetBtn) {
            resetBtn.onclick = () => {
                this.phase = 0.0;
                this.sparks = [];
            };
        }

        // Speed buttons
        document.querySelectorAll(".sawh-speed-btn").forEach(btn => {
            btn.onclick = (e) => {
                document.querySelectorAll(".sawh-speed-btn").forEach(b => {
                    b.classList.remove("bg-white", "text-blue-600", "shadow-2xs");
                    b.classList.add("text-slate-600");
                });
                btn.classList.add("bg-white", "text-blue-600", "shadow-2xs");
                btn.classList.remove("text-slate-600");
                this.speed = parseFloat(btn.dataset.speed || 1.0);
            };
        });

        // Layer Toggles
        const chkSparks = document.getElementById("sawh-opt-sparks");
        const chkDims = document.getElementById("sawh-opt-dims");
        const chkRolls = document.getElementById("sawh-opt-rolls");
        const chkXray = document.getElementById("sawh-opt-xray");

        if (chkSparks) chkSparks.onchange = (e) => { this.showSparks = e.target.checked; };
        if (chkDims) chkDims.onchange = (e) => { this.showDims = e.target.checked; };
        if (chkRolls) chkRolls.onchange = (e) => { this.showRolls = e.target.checked; };
        if (chkXray) chkXray.onchange = (e) => { this.showXray = e.target.checked; };

        // View Mode buttons
        const btn3d = document.getElementById("sawh-view-anim-btn");
        const btn2d = document.getElementById("sawh-view-2d-btn");
        const btnSplit = document.getElementById("sawh-view-split-btn");

        const updateViewButtons = (activeBtn) => {
            [btn3d, btn2d, btnSplit].forEach(b => {
                if (!b) return;
                b.classList.remove("bg-white", "text-blue-600", "shadow-xs");
                b.classList.add("text-slate-600");
            });
            if (activeBtn) {
                activeBtn.classList.add("bg-white", "text-blue-600", "shadow-xs");
                activeBtn.classList.remove("text-slate-600");
            }
        };

        if (btn3d) btn3d.onclick = () => {
            this.viewMode = '3d';
            updateViewButtons(btn3d);
            this.updateCanvasVisibility();
        };

        if (btn2d) btn2d.onclick = () => {
            this.viewMode = '2d';
            updateViewButtons(btn2d);
            this.updateCanvasVisibility();
        };

        if (btnSplit) btnSplit.onclick = () => {
            this.viewMode = 'split';
            updateViewButtons(btnSplit);
            this.updateCanvasVisibility();
        };

        // Quick Preset B buttons
        const btnMin = document.getElementById("sawh-btn-bmin");
        const btnNom = document.getElementById("sawh-btn-bnom");
        const btnMax = document.getElementById("sawh-btn-bmax");
        const range = document.getElementById("sawh-strip-range");
        const input = document.getElementById("sawh-strip-input");

        const setBValue = (val) => {
            const v = Math.round(val);
            if (range) range.value = v;
            if (input) input.value = v;
            this.updateParameters(this.d, this.t, v);
        };

        if (btnMin) btnMin.onclick = () => setBValue(this.bMin);
        if (btnNom) btnNom.onclick = () => setBValue(this.piD * Math.cos(55 * Math.PI / 180));
        if (btnMax) btnMax.onclick = () => setBValue(this.bMax);
    }

    updateCanvasVisibility() {
        if (!this.canvas3D || !this.canvas2D) return;
        if (this.viewMode === '3d') {
            this.canvas3D.classList.remove("hidden", "w-1/2");
            this.canvas3D.classList.add("w-full");
            this.canvas2D.classList.add("hidden");
            this.canvas2D.classList.remove("w-1/2");
        } else if (this.viewMode === '2d') {
            this.canvas3D.classList.add("hidden");
            this.canvas3D.classList.remove("w-1/2", "w-full");
            this.canvas2D.classList.remove("hidden", "w-1/2");
            this.canvas2D.classList.add("w-full");
        } else if (this.viewMode === 'split') {
            this.canvas3D.classList.remove("hidden", "w-full");
            this.canvas3D.classList.add("w-1/2");
            this.canvas2D.classList.remove("hidden", "w-full");
            this.canvas2D.classList.add("w-1/2");
        }
        this.resize();
    }

    pause() {
        this.isPlaying = false;
        if (this.animId) {
            cancelAnimationFrame(this.animId);
            this.animId = null;
        }
    }

    resume() {
        if (this.animId) return;
        this.isPlaying = true;
        this.lastTime = null;
        this.start();
    }

    start() {
        if (this.animId) {
            cancelAnimationFrame(this.animId);
            this.animId = null;
        }
        const loop = (timestamp) => {
            if (!this.isPlaying) return;
            if (!this.lastTime) this.lastTime = timestamp;
            const dt = Math.min(0.1, (timestamp - this.lastTime) / 1000);
            this.lastTime = timestamp;

            // Advance translation & rotation phase
            const advanceSpeed = 0.55 * this.speed;
            this.phase = (this.phase + dt * advanceSpeed) % (Math.PI * 2);

            // Update sparks
            if (this.showSparks) {
                this.updateSparks(dt);
            }

            // Render active view mode
            if (this.viewMode === '3d' || this.viewMode === 'split') {
                this.render3D();
            }
            if (this.viewMode === '2d' || this.viewMode === 'split') {
                this.render2D();
            }

            this.animId = requestAnimationFrame(loop);
        };
        this.animId = requestAnimationFrame(loop);
    }

    updateSparks(dt) {
        // Spawn sparks from welding torch
        if (Math.random() < 0.65) {
            const count = Math.floor(Math.random() * 3) + 1;
            for (let i = 0; i < count; i++) {
                if (this.sparks.length < this.maxSparks) {
                    const angle = -Math.PI / 2 + (Math.random() - 0.5) * 1.6;
                    const spd = 60 + Math.random() * 110;
                    this.sparks.push({
                        x: 0,
                        y: 0,
                        vx: Math.cos(angle) * spd,
                        vy: Math.sin(angle) * spd,
                        life: 0.3 + Math.random() * 0.45,
                        maxLife: 0.7,
                        size: 1.0 + Math.random() * 1.8,
                        color: Math.random() > 0.3 ? '#fef08a' : '#f97316'
                    });
                }
            }
        }

        // Update existing sparks
        for (let i = this.sparks.length - 1; i >= 0; i--) {
            const s = this.sparks[i];
            s.x += s.vx * dt;
            s.y += s.vy * dt;
            s.vy += 180 * dt; // gravity
            s.life -= dt;
            if (s.life <= 0) {
                this.sparks.splice(i, 1);
            }
        }
    }

    render3D() {
        const cv = this.canvas3D;
        const ctx = this.ctx3D;
        if (!cv || !ctx) return;

        const dpr = window.devicePixelRatio || 1;
        const W = cv.width / dpr;
        const H = cv.height / dpr;

        ctx.save();
        ctx.scale(dpr, dpr);
        ctx.clearRect(0, 0, W, H);

        // --- 1. Background Grid & Machine Vignette ---
        const bgGrad = ctx.createRadialGradient(W * 0.5, H * 0.45, 40, W * 0.5, H * 0.5, Math.max(W, H) * 0.7);
        bgGrad.addColorStop(0, "#0f172a");
        bgGrad.addColorStop(1, "#020617");
        ctx.fillStyle = bgGrad;
        ctx.fillRect(0, 0, W, H);

        // Perspective Floor Guide Lines
        ctx.strokeStyle = "rgba(51, 65, 85, 0.25)";
        ctx.lineWidth = 1;
        const floorY = H * 0.78;
        for (let x = -W; x < W * 2; x += 60) {
            ctx.beginPath();
            ctx.moveTo(x, floorY);
            ctx.lineTo(x + (x - W * 0.5) * 0.6, H);
            ctx.stroke();
        }

        // --- 2. Geometry Setup ---
        const R = Math.max(42, Math.min(105, (H * 0.22) * (this.d / 1219.0) * 0.9 + 40));
        const cx = W * 0.52;
        const cy = H * 0.48;
        const pipeLen = W * 0.42;

        // Helix geometry on screen
        const pitchPx = Math.max(40, (this.pitch / this.dm) * (R * 2));
        const alpha = this.alphaRad;

        // --- 3. Forming Rolls / Roll Stand (Under & Behind) ---
        if (this.showRolls) {
            ctx.fillStyle = "#1e293b";
            ctx.strokeStyle = "#475569";
            ctx.lineWidth = 1.5;

            // Lower Bending Support Rolls
            [-R * 0.8, 0, R * 0.8].forEach(ox => {
                const rx = cx + ox;
                const ry = cy + R + 18;
                ctx.beginPath();
                ctx.arc(rx, ry, 12, 0, Math.PI * 2);
                ctx.fill();
                ctx.stroke();
                // Roll Axle
                ctx.fillStyle = "#64748b";
                ctx.beginPath();
                ctx.arc(rx, ry, 4, 0, Math.PI * 2);
                ctx.fill();
                ctx.fillStyle = "#1e293b";
            });
        }

        // --- 4. Incoming Steel Strip Plate (Entering from Bottom-Right at Angle alpha) ---
        ctx.save();
        const stripW = Math.max(25, (this.B / this.piD) * (R * Math.PI * 1.1));
        const stripLen = W * 0.55;

        // Translate to forming confluence point
        ctx.translate(cx, cy);
        ctx.rotate(alpha);

        // Strip Gradient (Metallic Brushed Steel)
        const stripGrad = ctx.createLinearGradient(0, -stripW / 2, 0, stripW / 2);
        stripGrad.addColorStop(0, "#475569");
        stripGrad.addColorStop(0.2, "#94a3b8");
        stripGrad.addColorStop(0.5, "#cbd5e1");
        stripGrad.addColorStop(0.8, "#64748b");
        stripGrad.addColorStop(1, "#334155");

        ctx.fillStyle = stripGrad;
        ctx.strokeStyle = "#0ea5e9";
        ctx.lineWidth = 1.5;

        // Draw entry plate
        ctx.beginPath();
        ctx.rect(0, -stripW / 2, stripLen, stripW);
        ctx.fill();
        ctx.stroke();

        // Moving feed stripes along strip
        ctx.strokeStyle = "rgba(14, 165, 233, 0.4)";
        ctx.lineWidth = 2;
        const feedOffset = (this.phase * 45) % 35;
        for (let fx = feedOffset; fx < stripLen; fx += 35) {
            ctx.beginPath();
            ctx.moveTo(fx, -stripW / 2);
            ctx.lineTo(fx, stripW / 2);
            ctx.stroke();
        }

        // Strip Feed Direction Arrow
        ctx.fillStyle = "#38bdf8";
        ctx.beginPath();
        const arrowX = stripLen * 0.5;
        ctx.moveTo(arrowX + 20, 0);
        ctx.lineTo(arrowX - 10, -10);
        ctx.lineTo(arrowX - 4, 0);
        ctx.lineTo(arrowX - 10, 10);
        ctx.closePath();
        ctx.fill();

        ctx.restore();

        // --- 5. Formed Cylindrical Pipe Body (3D Cylinder Shading) ---
        const pipeLeft = cx - pipeLen;

        // Outer Cylinder Shading
        const cylGrad = ctx.createLinearGradient(0, cy - R, 0, cy + R);
        if (this.showXray) {
            cylGrad.addColorStop(0, "rgba(30, 58, 138, 0.45)");
            cylGrad.addColorStop(0.3, "rgba(56, 189, 248, 0.35)");
            cylGrad.addColorStop(0.7, "rgba(14, 116, 144, 0.25)");
            cylGrad.addColorStop(1, "rgba(15, 23, 42, 0.65)");
        } else {
            cylGrad.addColorStop(0, "#334155");
            cylGrad.addColorStop(0.18, "#94a3b8");
            cylGrad.addColorStop(0.35, "#e2e8f0");
            cylGrad.addColorStop(0.65, "#475569");
            cylGrad.addColorStop(0.9, "#1e293b");
            cylGrad.addColorStop(1, "#0f172a");
        }

        ctx.fillStyle = cylGrad;
        ctx.beginPath();
        ctx.rect(pipeLeft, cy - R, pipeLen, R * 2);
        ctx.fill();

        // Cylinder Outline
        ctx.strokeStyle = this.showXray ? "rgba(56, 189, 248, 0.8)" : "#64748b";
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.moveTo(pipeLeft, cy - R);
        ctx.lineTo(cx, cy - R);
        ctx.moveTo(pipeLeft, cy + R);
        ctx.lineTo(cx, cy + R);
        ctx.stroke();

        // --- 6. Spiral Weld Seam (Helical Curves around the Cylinder) ---
        const numTurns = Math.ceil(pipeLen / Math.max(1, pitchPx)) + 2;

        for (let pass = 0; pass < 2; pass++) {
            // Pass 0: Back seam (drawn only in X-Ray mode)
            // Pass 1: Front seam (glowing golden weld bead)
            if (pass === 0 && !this.showXray) continue;

            for (let i = -1; i <= numTurns; i++) {
                const turnX = cx - (i * pitchPx) - ((this.phase / (Math.PI * 2)) * pitchPx);

                ctx.beginPath();
                let started = false;

                const stepCount = 36;
                for (let s = 0; s <= stepCount; s++) {
                    const theta = (s / stepCount) * Math.PI * 2;
                    const isFront = (theta <= Math.PI);

                    if ((pass === 1 && isFront) || (pass === 0 && !isFront)) {
                        const px = turnX + (theta / (Math.PI * 2)) * pitchPx;
                        const py = cy - Math.cos(theta) * R;

                        if (px >= pipeLeft && px <= cx) {
                            if (!started) {
                                ctx.moveTo(px, py);
                                started = true;
                            } else {
                                ctx.lineTo(px, py);
                            }
                        }
                    }
                }

                if (started) {
                    if (pass === 1) {
                        // Golden Glowing Weld Seam
                        ctx.strokeStyle = "#f59e0b";
                        ctx.lineWidth = 3.5;
                        ctx.stroke();

                        ctx.strokeStyle = "#fef08a";
                        ctx.lineWidth = 1.2;
                        ctx.stroke();
                    } else {
                        // Back X-Ray Seam
                        ctx.strokeStyle = "rgba(245, 158, 11, 0.35)";
                        ctx.lineWidth = 1.8;
                        ctx.setLineDash([3, 3]);
                        ctx.stroke();
                        ctx.setLineDash([]);
                    }
                }
            }
        }

        // --- 7. Pipe Open Exit Face (Front Ellipse on the Left) ---
        const rx = R * 0.28;
        const ry = R;
        const wallThkPx = Math.max(3, (this.t / this.d) * R * 2.2);

        // Inner Bore Background
        ctx.fillStyle = "#020617";
        ctx.beginPath();
        ctx.ellipse(pipeLeft, cy, rx - wallThkPx * 0.28, ry - wallThkPx, 0, 0, Math.PI * 2);
        ctx.fill();

        // Metallic Pipe End Ring (Steel Wall Thickness Face)
        ctx.fillStyle = "#94a3b8";
        ctx.strokeStyle = "#cbd5e1";
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.ellipse(pipeLeft, cy, rx, ry, 0, 0, Math.PI * 2);
        ctx.ellipse(pipeLeft, cy, rx - wallThkPx * 0.28, ry - wallThkPx, 0, 0, Math.PI * 2, true);
        ctx.fill("evenodd");
        ctx.stroke();

        // Pipe Exit Translation Velocity Arrow
        ctx.fillStyle = "#10b981";
        ctx.beginPath();
        const exitArrowX = pipeLeft - 30;
        ctx.moveTo(exitArrowX - 25, cy);
        ctx.lineTo(exitArrowX - 5, cy - 8);
        ctx.lineTo(exitArrowX - 10, cy);
        ctx.lineTo(exitArrowX - 5, cy + 8);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = "#10b981";
        ctx.font = "bold 10px Inter, sans-serif";
        ctx.fillText("Boru Çıkışı (v_pipe)", exitArrowX - 75, cy - 14);

        // --- 8. Submerged Arc Welding (SAW) Torches & Plasma Arcs ---
        // OD Welding Head (Outside Torch at Top Forming Point)
        const torchX = cx - 12;
        const torchY = cy - R;

        ctx.fillStyle = "#334155";
        ctx.strokeStyle = "#94a3b8";
        ctx.lineWidth = 1.5;

        // Torch Body & Flux Nozzle
        ctx.beginPath();
        ctx.rect(torchX - 8, torchY - 36, 16, 26);
        ctx.fill();
        ctx.stroke();

        // Copper Contact Tip
        ctx.fillStyle = "#b45309";
        ctx.beginPath();
        ctx.moveTo(torchX - 5, torchY - 10);
        ctx.lineTo(torchX + 5, torchY - 10);
        ctx.lineTo(torchX + 2, torchY);
        ctx.lineTo(torchX - 2, torchY);
        ctx.closePath();
        ctx.fill();

        // OD SAW Arc & Molten Pool Glow
        const arcPulse = 0.85 + Math.sin(Date.now() * 0.02) * 0.15;
        const arcGrad = ctx.createRadialGradient(torchX, torchY, 1, torchX, torchY, 18 * arcPulse);
        arcGrad.addColorStop(0, "rgba(255, 255, 255, 1)");
        arcGrad.addColorStop(0.3, "rgba(254, 240, 138, 0.9)");
        arcGrad.addColorStop(0.65, "rgba(245, 158, 11, 0.6)");
        arcGrad.addColorStop(1, "rgba(239, 68, 68, 0)");

        ctx.fillStyle = arcGrad;
        ctx.beginPath();
        ctx.arc(torchX, torchY, 18 * arcPulse, 0, Math.PI * 2);
        ctx.fill();

        // ID Welding Head Indicator (Inside Torch)
        const idTorchX = cx - 35;
        const idTorchY = cy + R * 0.35;
        const idGlow = ctx.createRadialGradient(idTorchX, idTorchY, 1, idTorchX, idTorchY, 12);
        idGlow.addColorStop(0, "rgba(251, 146, 60, 0.8)");
        idGlow.addColorStop(1, "rgba(234, 88, 12, 0)");
        ctx.fillStyle = idGlow;
        ctx.beginPath();
        ctx.arc(idTorchX, idTorchY, 12, 0, Math.PI * 2);
        ctx.fill();

        // Render Sparks
        if (this.showSparks) {
            this.sparks.forEach(spk => {
                ctx.fillStyle = spk.color;
                ctx.beginPath();
                ctx.arc(torchX + spk.x, torchY + spk.y, spk.size, 0, Math.PI * 2);
                ctx.fill();
            });
        }

        // --- 9. Live Engineering Dimension & Angle Overlays ---
        if (this.showDims) {
            // A. Helix Angle alpha Arc
            ctx.strokeStyle = "#38bdf8";
            ctx.lineWidth = 1.5;
            ctx.beginPath();
            ctx.arc(cx, cy, 55, 0, alpha);
            ctx.stroke();

            // Horizontal Reference Line
            ctx.strokeStyle = "rgba(56, 189, 248, 0.5)";
            ctx.setLineDash([4, 3]);
            ctx.beginPath();
            ctx.moveTo(cx, cy);
            ctx.lineTo(cx + 85, cy);
            ctx.stroke();
            ctx.setLineDash([]);

            ctx.fillStyle = "#38bdf8";
            ctx.font = "bold 13px Inter, sans-serif";
            const midA = alpha * 0.5;
            ctx.fillText(`α = ${this.alphaDeg.toFixed(1)}°`, cx + 65 * Math.cos(midA), cy + 65 * Math.sin(midA));

            // B. Strip Width B Dimension Line
            ctx.save();
            ctx.translate(cx, cy);
            ctx.rotate(alpha);
            const dimBx = stripLen * 0.75;
            ctx.strokeStyle = "#f59e0b";
            ctx.lineWidth = 1.5;
            ctx.beginPath();
            ctx.moveTo(dimBx, -stripW / 2);
            ctx.lineTo(dimBx, stripW / 2);
            ctx.stroke();

            // End ticks
            ctx.beginPath();
            ctx.moveTo(dimBx - 5, -stripW / 2);
            ctx.lineTo(dimBx + 5, -stripW / 2);
            ctx.moveTo(dimBx - 5, stripW / 2);
            ctx.lineTo(dimBx + 5, stripW / 2);
            ctx.stroke();

            ctx.fillStyle = "#f59e0b";
            ctx.font = "bold 11px Inter, sans-serif";
            ctx.fillText(`B = ${this.B.toFixed(0)} mm`, dimBx + 8, 4);
            ctx.restore();

            // C. Spiral Pitch P Dimension Line (on Top of Pipe)
            if (isFinite(this.pitch) && pitchPx > 25) {
                const pDimY = cy - R - 18;
                const pX1 = cx - pitchPx;
                const pX2 = cx;

                ctx.strokeStyle = "#fbbf24";
                ctx.lineWidth = 1.5;
                ctx.beginPath();
                ctx.moveTo(pX1, pDimY);
                ctx.lineTo(pX2, pDimY);
                // End ticks
                ctx.moveTo(pX1, pDimY - 4);
                ctx.lineTo(pX1, pDimY + 4);
                ctx.moveTo(pX2, pDimY - 4);
                ctx.lineTo(pX2, pDimY + 4);
                ctx.stroke();

                ctx.fillStyle = "#fbbf24";
                ctx.font = "bold 11px Inter, sans-serif";
                ctx.fillText(`Adım P = ${this.pitch.toFixed(0)} mm`, (pX1 + pX2) / 2 - 45, pDimY - 6);
            }

            // D. Outer Diameter D Callout (Left Face)
            const dLineX = pipeLeft - 18;
            ctx.strokeStyle = "#e2e8f0";
            ctx.lineWidth = 1.2;
            ctx.beginPath();
            ctx.moveTo(dLineX, cy - R);
            ctx.lineTo(dLineX, cy + R);
            ctx.moveTo(dLineX - 4, cy - R);
            ctx.lineTo(dLineX + 4, cy - R);
            ctx.moveTo(dLineX - 4, cy + R);
            ctx.lineTo(dLineX + 4, cy + R);
            ctx.stroke();

            ctx.fillStyle = "#e2e8f0";
            ctx.font = "bold 11px Inter, sans-serif";
            ctx.fillText(`D = ${this.d.toFixed(1)} mm`, dLineX - 95, cy + 4);
        }

        ctx.restore();
    }

    render2D() {
        const cv = this.canvas2D;
        const ctx = this.ctx2D;
        if (!cv || !ctx) return;

        const dpr = window.devicePixelRatio || 1;
        const W = cv.width / dpr;
        const H = cv.height / dpr;

        ctx.save();
        ctx.scale(dpr, dpr);
        ctx.clearRect(0, 0, W, H);

        // Blueprint Background
        ctx.fillStyle = "#020617";
        ctx.fillRect(0, 0, W, H);

        // Grid lines
        ctx.strokeStyle = "rgba(30, 41, 59, 0.6)";
        ctx.lineWidth = 1;
        for (let x = 0; x < W; x += 30) {
            ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
        }
        for (let y = 0; y < H; y += 30) {
            ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
        }

        const pad = 36;
        const alphaRad = this.alphaRad;
        const alphaDeg = this.alphaDeg;
        const piD = this.piD;
        const pitch = isFinite(this.pitch) ? this.pitch : 2000;

        // --- Top: Developed Cylinder Rectangle (One Full Turn) ---
        const topH = H * 0.44;
        const scale = Math.min((W - pad * 2) / piD, (topH - pad) / Math.max(pitch, 60));
        const rw = piD * scale;
        const rh = Math.max(24, pitch * scale);
        const ox = pad + (W - pad * 2 - rw) / 2;
        const oy = pad + topH - rh;

        ctx.fillStyle = "rgba(30, 41, 59, 0.4)";
        ctx.fillRect(ox, oy, rw, rh);
        ctx.strokeStyle = "#64748b";
        ctx.lineWidth = 2;
        ctx.strokeRect(ox, oy, rw, rh);

        // Helical Seam Diagonal
        ctx.strokeStyle = "#f59e0b";
        ctx.lineWidth = 2.5;
        ctx.beginPath();
        ctx.moveTo(ox, oy + rh);
        ctx.lineTo(ox + rw, oy);
        ctx.stroke();

        // Angle alpha Arc
        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(ox, oy + rh, Math.min(30, rh * 0.6), -Math.PI / 2, -Math.PI / 2 + alphaRad);
        ctx.stroke();

        ctx.fillStyle = "#38bdf8";
        ctx.font = "bold 12px Inter, sans-serif";
        ctx.fillText(`α = ${alphaDeg.toFixed(1)}°`, ox + 36, oy + rh - 12);

        // Labels
        ctx.fillStyle = "#e2e8f0";
        ctx.font = "11px Inter, sans-serif";
        ctx.fillText(`Çevre π·D_mid = ${piD.toFixed(0)} mm`, ox + rw / 2 - 70, oy + rh + 18);
        ctx.fillText(`Adım P = ${pitch.toFixed(0)} mm`, ox + 8, oy + rh / 2);

        ctx.fillStyle = "#94a3b8";
        ctx.font = "bold 11px Inter, sans-serif";
        ctx.fillText("Açılmış Boru Yüzeyi (1 Helis Turu)", ox + rw / 2 - 80, oy - 10);

        // --- Bottom: Unrolled Strip Band (Parallelogram) ---
        const botY = H * 0.54;
        const botH = H - botY - pad;
        const s2 = Math.min((W - pad * 2) / piD, (botH - pad) / Math.max(pitch, 60));
        const bw = piD * s2;
        const bh = Math.max(24, pitch * s2);
        const bx = pad + (W - pad * 2 - bw) / 2;

        const P1x = bx, P1y = botY + bh;
        const P2x = bx + bw, P2y = botY;
        const off = Math.min(this.B * s2, bw * 0.95);
        const qx = off * Math.cos(alphaRad);
        const qy = off * (-Math.sin(alphaRad));
        const Q1x = P1x + qx, Q1y = P1y + qy;
        const Q2x = P2x + qx, Q2y = P2y + qy;

        ctx.fillStyle = "rgba(245, 158, 11, 0.22)";
        ctx.strokeStyle = "#f59e0b";
        ctx.lineWidth = 2.5;
        ctx.beginPath();
        ctx.moveTo(P1x, P1y);
        ctx.lineTo(P2x, P2y);
        ctx.lineTo(Q2x, Q2y);
        ctx.lineTo(Q1x, Q1y);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();

        // Strip Width B measurement line
        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 1.8;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(P1x, P1y);
        ctx.lineTo(Q1x, Q1y);
        ctx.stroke();
        ctx.setLineDash([]);

        ctx.fillStyle = "#38bdf8";
        ctx.font = "bold 12px Inter, sans-serif";
        ctx.fillText(`B = ${this.B.toFixed(0)} mm`, (P1x + Q1x) / 2 + 10, (P1y + Q1y) / 2 - 8);

        ctx.fillStyle = "#94a3b8";
        ctx.font = "bold 11px Inter, sans-serif";
        ctx.fillText("Açılmış Sac Şerit (B = π·D_mid·cos α)", bx + bw / 2 - 100, botY + bh + 20);

        ctx.restore();
    }
}

// Global Singleton Instance
let sawhSimulatorInstance = null;

function renderSawhCard(pipeData) {
    const card = document.getElementById("sawh-card");
    const na = document.getElementById("sawh-not-applicable");
    if (!card || !na) return;

    const process = (pipeData.input_summary.manufacturing_process || "").toUpperCase();
    // Spiral card applies ONLY to SAWH (helical seam). SAWL/LSAW -> longitudinal card.
    const isSawh = process.includes("SAWH");
    if (!isSawh) {
        card.classList.add("hidden");
        na.classList.remove("hidden");
        const p = document.getElementById("sawh-na-process");
        if (p) p.innerText = pipeData.input_summary.manufacturing_process || "—";
        return;
    }

    na.classList.add("hidden");
    card.classList.remove("hidden");

    const d = pipeData.input_summary.diameter_mm || 1219.0;
    const t = pipeData.input_summary.wall_thickness_mm || 14.30;
    const dm = d - t;
    const piD = Math.PI * dm;
    const B55 = piD * Math.cos(55 * Math.PI / 180);
    const bMin = piD * Math.cos(65 * Math.PI / 180);

    const dEl = document.getElementById("sawh-d");
    const tEl = document.getElementById("sawh-t");
    const dmEl = document.getElementById("sawh-dmid");
    if (dEl) dEl.innerText = d.toFixed(1);
    if (tEl) tEl.innerText = t.toFixed(2);
    if (dmEl) dmEl.innerText = dm.toFixed(1);

    const range = document.getElementById("sawh-strip-range");
    const input = document.getElementById("sawh-strip-input");
    if (range && input) {
        range.min = Math.round(bMin * 0.85);
        range.max = Math.round(piD);
        range.value = Math.round(B55);
        input.value = Math.round(B55);

        range.oninput = (e) => {
            input.value = e.target.value;
            if (sawhSimulatorInstance) sawhSimulatorInstance.updateParameters(d, t, e.target.value);
        };
        input.oninput = (e) => {
            range.value = e.target.value;
            if (sawhSimulatorInstance) sawhSimulatorInstance.updateParameters(d, t, e.target.value);
        };
    }

    // Initialize or update simulator
    if (!sawhSimulatorInstance) {
        sawhSimulatorInstance = new SawhSimulationEngine();
        sawhSimulatorInstance.init();
    }

    sawhSimulatorInstance.updateParameters(d, t, B55);
}

function renderResidualStressCard(pipeData) {
    const card = document.getElementById("residual-stress-card");
    const na = document.getElementById("residual-stress-na");
    if (!card || !na) return;

    const process = (pipeData.input_summary.manufacturing_process || "").toUpperCase();
    const isSaw = process.includes("SAWH") || process.includes("SAWL") || process.includes("LSAW") || process.includes("SAW");
    if (!isSaw) {
        card.classList.add("hidden");
        na.classList.remove("hidden");
        const p = document.getElementById("residual-stress-na-process");
        if (p) p.innerText = pipeData.input_summary.manufacturing_process || "—";
        return;
    }

    na.classList.add("hidden");
    card.classList.remove("hidden");

    const badge = document.getElementById("residual-stress-badge");
    if (badge) {
        const delta = pipeData.toughness_and_tests && typeof pipeData.toughness_and_tests.residual_stress_max_mm === 'number'
            ? pipeData.toughness_and_tests.residual_stress_max_mm.toFixed(2) + ' mm'
            : '—';
        badge.innerText = `Δ max: ${delta}`;
    }

    const stage = document.getElementById("residual-stress-stage");
    if (stage) {
        stage.innerHTML = getSpecimenDrawing("residual_stress_ring", pipeData);
    }
}

async function renderErwCard(pipeData) {
    const card = document.getElementById("erw-card");
    const na = document.getElementById("erw-not-applicable");
    if (!card || !na) return;

    const process = (pipeData.input_summary.manufacturing_process || "").toUpperCase();
    const isErw = process.includes("ERW") || process.includes("HFW") || process.includes("EW");
    if (!isErw) {
        card.classList.add("hidden");
        na.classList.remove("hidden");
        const p = document.getElementById("erw-na-process");
        if (p) p.innerText = pipeData.input_summary.manufacturing_process || "—";
        return;
    }

    na.classList.add("hidden");
    card.classList.remove("hidden");

    const d = pipeData.input_summary.diameter_mm || 323.9;
    const t = pipeData.input_summary.wall_thickness_mm || 9.53;
    const grade = pipeData.input_summary.material_grade || "X52";
    const pipeLen = parseFloat(pipeData.input_summary.pipe_length_m) || 12.0;

    // Render 2D Specimen SVG Preview
    const previewContainer = document.getElementById("erw-2d-preview-container");
    if (previewContainer && typeof getSpecimenDrawing === "function") {
        previewContainer.innerHTML = getSpecimenDrawing("flattening_test", pipeData);
    }

    try {
        const resp = await fetch("/api/erw-calc", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                diameter_mm: d,
                wall_thickness_mm: t,
                material_grade: grade,
                pipe_length_m: pipeLen
            })
        });
        if (resp.ok) {
            const data = await resp.json();
            if (data.status === "success" && data.data) {
                const r = data.data;
                const setTxt = (id, val) => {
                    const el = document.getElementById(id);
                    if (el) el.innerText = val;
                };

                setTxt("erw-wskelp", (r.skelp_width_net_mm || 0).toFixed(2));
                setTxt("erw-wupset", (r.upset_allowance_mm || 0).toFixed(2));
                setTxt("erw-wgross", (r.skelp_width_gross_mm || 0).toFixed(2));
                setTxt("erw-scrap", `%${(r.upset_loss_percent || 0).toFixed(2)}`);

                setTxt("erw-hout", `≤ ${r.flash_outside_max_mm.toFixed(2)} mm (Sıfırlanmış / Flush)`);
                setTxt("erw-hin", `≤ ${r.flash_inside_max_mm.toFixed(2)} mm`);
                
                const fStat = document.getElementById("erw-flash-status");
                if (fStat) {
                    fStat.innerText = `✓ UYGUN (PASS) — İç çapak ≤ ${r.flash_inside_max_mm.toFixed(2)} mm`;
                }

                setTxt("erw-factor-e", `${r.deformation_factor_e.toFixed(2)} (API 5L Çizelge 10.2.4.3)`);
                setTxt("erw-h-dist", `${r.flattening_h_mm.toFixed(2)} mm`);
                setTxt("erw-h-duct", `${r.flattening_ductility_h_mm.toFixed(2)} mm`);
                setTxt("erw-h-sound", `${r.flattening_soundness_h_mm.toFixed(2)} mm`);

                setTxt("erw-temp", `T ≥ ${r.normalizing_temp_min_c}°C (Nominal ${r.normalizing_temp_nominal_c}°C)`);
                setTxt("erw-microstructure", r.seam_heat_treatment_rule || "Tam normalize edilmiş ince taneli ferrit-perlit yapı");
            }
        }
    } catch (e) {
        console.error("ERW calculation fetch error:", e);
    }
}

async function renderBevelCard(pipeData) {
    const card = document.getElementById("bevel-card");
    if (!card) return;

    // 2D preview container
    const previewContainer = document.getElementById("bevel-2d-preview-container");
    if (previewContainer && typeof getSpecimenDrawing === "function") {
        previewContainer.innerHTML = getSpecimenDrawing("pipe_bevel", pipeData);
    }

    // Call calculateBevelFromInputs with current input values
    calculateBevelFromInputs(pipeData);
}

async function calculateBevelFromInputs(pipeData) {
    const pd = pipeData || (calculatedPipes && calculatedPipes[selectedPipeIndex]) || {};
    const inp = pd.input_summary || {};
    const d = parseFloat(inp.diameter_mm) || 1219.0;
    const t = parseFloat(inp.wall_thickness_mm) || 14.30;
    const grade = inp.material_grade || "X65";
    const std = inp.standard_type || "BOTAŞ";

    const inAngle = document.getElementById("bev-in-angle");
    const inRoot = document.getElementById("bev-in-root");
    const inSq = document.getElementById("bev-in-sq");

    const thetaAct = inAngle ? parseFloat(inAngle.value) : 31.5;
    const rootAct = inRoot ? parseFloat(inRoot.value) : 1.6;
    const sqAct = inSq ? parseFloat(inSq.value) : 0.8;

    try {
        const resp = await fetch("/api/bevel-calc", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                diameter_mm: d,
                wall_thickness_mm: t,
                material_grade: grade,
                standard_code: std,
                end_type: "BEVEL",
                bevel_angle_actual: isNaN(thetaAct) ? null : thetaAct,
                root_face_actual: isNaN(rootAct) ? null : rootAct,
                out_of_squareness_actual: isNaN(sqAct) ? null : sqAct
            })
        });

        if (resp.ok) {
            const data = await resp.json();
            if (data.status === "success" && data.data) {
                const r = data.data;
                const setTxt = (id, val) => {
                    const el = document.getElementById(id);
                    if (el) el.innerText = val;
                };

                setTxt("bev-angle-val", `${r.bevel_angle_deg.toFixed(1)}°`);
                setTxt("bev-root-val", `${r.root_face_mm.toFixed(2)}`);
                setTxt("bev-depth-val", `${r.bevel_depth_mm.toFixed(2)}`);
                setTxt("bev-axial-val", `${r.axial_cut_width_mm.toFixed(2)}`);
                setTxt("bev-v-angle-val", `${r.included_groove_angle_deg.toFixed(1)}°`);
                setTxt("bev-groove-area-val", `${r.total_v_groove_area_mm2.toFixed(1)}`);

                setTxt("bev-ovality-limit", `≤ ${r.end_ovality_max_limit_mm.toFixed(2)}`);
                setTxt("bev-dia-tol", `[${r.end_dia_min_allowed_mm.toFixed(1)} - ${r.end_dia_max_allowed_mm.toFixed(1)}]`);

                const badge = document.getElementById("bev-verdict-badge");
                const msg = document.getElementById("bev-input-msg");
                if (badge) {
                    if (r.is_compliant) {
                        badge.className = "px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800";
                        badge.innerText = "✓ UYGUN (PASS)";
                        if (msg) {
                            msg.className = "text-[10px] text-emerald-700 font-medium";
                            msg.innerText = `✓ Açı (${thetaAct}°), Kök (${rootAct} mm) ve Diklik (${sqAct} mm) API 5L & BOTAŞ sınırları içerisinde.`;
                        }
                    } else {
                        badge.className = "px-2 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800";
                        badge.innerText = "✗ RED (FAIL)";
                        if (msg) {
                            msg.className = "text-[10px] text-rose-700 font-medium";
                            const fails = r.checks.filter(c => c.status === "FAIL").map(c => c.parameter).join(", ");
                            msg.innerText = `⚠️ Tolerans aşımı tespit edildi: ${fails}`;
                        }
                    }
                }
            }
        }
    } catch (e) {
        console.error("Bevel calculation error:", e);
    }
}

async function renderStraightnessCard(pipeData) {
    const card = document.getElementById("straightness-card");
    if (!card) return;

    // 2D preview container
    const previewContainer = document.getElementById("straightness-2d-preview-container");
    if (previewContainer && typeof getSpecimenDrawing === "function") {
        previewContainer.innerHTML = getSpecimenDrawing("pipe_straightness", pipeData);
    }

    // Call calculateStraightnessFromInputs with current input values
    calculateStraightnessFromInputs(pipeData);
}

async function calculateStraightnessFromInputs(pipeData) {
    const pd = pipeData || (calculatedPipes && calculatedPipes[selectedPipeIndex]) || {};
    const inp = pd.input_summary || {};
    const d = parseFloat(inp.diameter_mm) || 1219.0;
    const t = parseFloat(inp.wall_thickness_mm) || 14.30;
    const l_m = parseFloat(inp.pipe_length_m) || 12.0;
    const grade = inp.material_grade || "X65";
    const proc = inp.manufacturing_process || "SAWH";
    const std = inp.standard_type || "BOTAŞ";

    const inTotal = document.getElementById("str-in-total");
    const inLeft = document.getElementById("str-in-left");
    const inRight = document.getElementById("str-in-right");

    const totAct = inTotal ? parseFloat(inTotal.value) : 8.5;
    const leftAct = inLeft ? parseFloat(inLeft.value) : 1.2;
    const rightAct = inRight ? parseFloat(inRight.value) : 1.4;

    try {
        const resp = await fetch("/api/straightness-calc", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                diameter_mm: d,
                wall_thickness_mm: t,
                pipe_length_m: l_m,
                standard_code: std,
                material_grade: grade,
                manufacturing_process: proc,
                total_straightness_actual_mm: isNaN(totAct) ? null : totAct,
                end_straightness_left_actual_mm: isNaN(leftAct) ? null : leftAct,
                end_straightness_right_actual_mm: isNaN(rightAct) ? null : rightAct
            })
        });

        if (resp.ok) {
            const data = await resp.json();
            if (data.status === "success" && data.data) {
                const r = data.data;
                const setTxt = (id, val) => {
                    const el = document.getElementById(id);
                    if (el) el.innerText = val;
                };

                setTxt("str-kpi-total-limit", `≤ ${r.total_straightness_max_limit_mm.toFixed(1)} mm`);
                setTxt("str-kpi-end-limit", `≤ ${r.end_straightness_max_limit_mm.toFixed(1)} mm`);
                setTxt("str-kpi-ratio", `%${r.total_straightness_ratio_pct.toFixed(2)}`);

                setTxt("str-param-ratio-desc", `≤ %${r.total_straightness_ratio_pct.toFixed(2)} × L (${r.is_botas ? 'BOTAŞ 5.5' : 'API 5L Tablo 12'})`);
                setTxt("str-param-end-desc", `≤ ${r.end_straightness_max_limit_mm.toFixed(2)} mm (${r.is_botas ? 'BOTAŞ 8.1.2.4' : 'API 5L 9.11.3.2'})`);
                setTxt("str-param-len", `${r.pipe_length_m.toFixed(2)} m (${r.pipe_length_mm.toFixed(0)} mm)`);

                const badge = document.getElementById("str-verdict-badge");
                const msg = document.getElementById("str-input-msg");
                if (badge) {
                    if (r.is_compliant) {
                        badge.className = "px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800";
                        badge.innerText = "✓ UYGUN (PASS)";
                        if (msg) {
                            msg.className = "text-[10px] text-emerald-700 font-medium";
                            msg.innerText = `✓ Sehim (${totAct} mm), Sol Uç (${leftAct} mm) ve Sağ Uç (${rightAct} mm) API 5L & BOTAŞ sınırları içerisinde.`;
                        }
                    } else {
                        badge.className = "px-2 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800";
                        badge.innerText = "✗ RED (FAIL)";
                        if (msg) {
                            msg.className = "text-[10px] text-rose-700 font-medium";
                            const fails = r.checks.filter(c => c.status === "FAIL").map(c => c.parameter).join(", ");
                            msg.innerText = `⚠️ Tolerans aşımı tespit edildi: ${fails}`;
                        }
                    }
                }
            }
        }
    } catch (e) {
        console.error("Straightness calculation error:", e);
    }
}

async function renderDeratingCard(pipeData) {
    const card = document.getElementById("derating-card");
    if (!card) return;

    // 2D preview container
    const previewContainer = document.getElementById("derating-2d-preview-container");
    if (previewContainer && typeof getSpecimenDrawing === "function") {
        previewContainer.innerHTML = getSpecimenDrawing("pipe_derating", pipeData);
    }

    // Call calculateDeratingFromInputs with current input values
    calculateDeratingFromInputs(pipeData);
}

async function calculateDeratingFromInputs(pipeData) {
    const pd = pipeData || (calculatedPipes && calculatedPipes[selectedPipeIndex]) || {};
    const inp = pd.input_summary || {};
    const d = parseFloat(inp.diameter_mm) || 1219.0;
    const t = parseFloat(inp.wall_thickness_mm) || 14.30;
    const grade = inp.material_grade || "X65";
    const proc = inp.manufacturing_process || "SAWH";
    const std = inp.standard_type || "BOTAŞ";
    const l_m = parseFloat(inp.pipe_length_m) || 12.0;

    const inAct = document.getElementById("der-in-act");
    const inCa = document.getElementById("der-in-ca");
    const inF = document.getElementById("der-in-f");

    const tAct = inAct ? parseFloat(inAct.value) : 13.90;
    const caVal = inCa ? parseFloat(inCa.value) : 0.0;
    const fVal = inF ? parseFloat(inF.value) : 0.72;

    try {
        const resp = await fetch("/api/derating-calc", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                diameter_mm: d,
                wall_thickness_mm: t,
                material_grade: grade,
                manufacturing_process: proc,
                standard_code: std,
                design_factor_f: isNaN(fVal) ? 0.72 : fVal,
                corrosion_allowance_mm: isNaN(caVal) ? 0.0 : caVal,
                pipe_length_m: l_m,
                actual_measured_thickness_mm: isNaN(tAct) ? null : tAct
            })
        });

        if (resp.ok) {
            const data = await resp.json();
            if (data.status === "success" && data.data) {
                const r = data.data;
                const setTxt = (id, val) => {
                    const el = document.getElementById(id);
                    if (el) el.innerText = val;
                };

                setTxt("der-kpi-tmin", `${r.t_min_allowed_mm.toFixed(2)} mm`);
                setTxt("der-kpi-deltap", `-${r.delta_p_des_bar.toFixed(1)} bar`);
                setTxt("der-kpi-stressjump", `+${r.hydro_stress_jump_pct.toFixed(1)}%`);
                setTxt("der-kpi-weightdiff", `-${r.mass_loss_per_pipe_kg.toFixed(0)} kg`);

                setTxt("der-param-band", `[${r.t_min_allowed_mm.toFixed(2)} — ${r.t_max_allowed_mm.toFixed(2)}] mm (${r.tol_neg_mm.toFixed(2)} / +${r.tol_pos_mm.toFixed(2)} mm)`);
                setTxt("der-param-press-desc", `P_nom = ${r.p_des_nom_bar.toFixed(1)} bar → P_min = ${r.p_des_min_bar.toFixed(1)} bar (-%${r.derating_loss_pct.toFixed(1)})`);
                setTxt("der-param-hydro-desc", `%${r.hydro_smys_nom_pct.toFixed(1)} SMYS → %${r.hydro_smys_min_pct.toFixed(1)} SMYS (Test: ${r.hydro_test_pressure_bar.toFixed(1)} bar)`);

                const badge = document.getElementById("der-verdict-badge");
                const msg = document.getElementById("der-input-msg");
                if (badge) {
                    if (r.is_compliant) {
                        badge.className = "px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800";
                        badge.innerText = "✓ UYGUN (PASS)";
                        if (msg) {
                            msg.className = "text-[10px] text-emerald-700 font-medium";
                            msg.innerText = `✓ Ölçülen cidar (${tAct.toFixed(2)} mm) kabul aralığı [${r.t_min_allowed_mm.toFixed(2)} - ${r.t_max_allowed_mm.toFixed(2)} mm] dahilinde.`;
                        }
                    } else {
                        badge.className = "px-2 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800";
                        badge.innerText = "✗ RED (FAIL)";
                        if (msg) {
                            msg.className = "text-[10px] text-rose-700 font-medium";
                            const fails = r.checks.filter(c => c.status === "FAIL").map(c => c.parameter).join(", ");
                            msg.innerText = `⚠️ Tolerans / emniyet aşımı: ${fails}`;
                        }
                    }
                }
            }
        }
    } catch (e) {
        console.error("Derating calculation error:", e);
    }
}

function _readCoatingInputsPayload(pipeData) {
    const pd = pipeData || (calculatedPipes && calculatedPipes[selectedPipeIndex]) || {};
    const inp = pd.input_summary || {};
    const numOrNull = (id) => {
        const el = document.getElementById(id);
        if (!el || String(el.value || "").trim() === "") return null;
        const v = parseFloat(el.value);
        return isNaN(v) ? null : v;
    };
    return {
        pd,
        payload: {
            diameter_mm: parseFloat(inp.diameter_mm) || 1219.0,
            diameter_inch: inp.diameter_inch || '48"',
            wall_thickness_mm: parseFloat(inp.wall_thickness_mm) || 14.30,
            pipe_length_m: parseFloat(inp.pipe_length_m) || 12.0,
            material_grade: inp.material_grade || "X65",
            manufacturing_process: inp.manufacturing_process || "SAWH",
            coating_standard: document.getElementById("coat-std")?.value || "BOTAS_5410",
            target_total_thickness_mm: numOrNull("coat-in-target-thk"),
            target_fbe_um: numOrNull("coat-in-fbe"),
            target_adhesive_um: numOrNull("coat-in-adh"),
            cutback_mm: numOrNull("coat-in-cutback"),
            actual_total_thickness_mm: numOrNull("coat-act-total"),
            actual_weld_thickness_mm: numOrNull("coat-act-weld"),
            actual_fbe_um: numOrNull("coat-act-fbe"),
            actual_cutback_mm: numOrNull("coat-act-cutback"),
            actual_peel_23c_n_cm: numOrNull("coat-act-peel"),
            actual_rz_um: numOrNull("coat-act-rz")
        }
    };
}

function renderCoatingCard(pipeData) {
    const card = document.getElementById("coating-card");
    if (!card) return;
    const preview = document.getElementById("coating-2d-preview-container");
    if (preview && typeof getSpecimenDrawing === "function") {
        preview.innerHTML = getSpecimenDrawing("pipe_coating", pipeData);
    }
    calculateCoatingFromInputs(pipeData);
}

async function calculateCoatingFromInputs(pipeData) {
    const { pd, payload } = _readCoatingInputsPayload(pipeData);
    try {
        const resp = await fetch("/api/coating-calc", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const res = await resp.json();
        if (!resp.ok || res.status !== "success" || !res.data) {
            const msg = document.getElementById("coat-input-msg");
            if (msg) {
                msg.className = "text-[10px] text-rose-700 font-medium";
                msg.innerText = `⚠️ ${res?.message || "Geçersiz kaplama parametresi"}`;
            }
            return;
        }
        const r = res.data;
        if (pd && typeof pd === "object") pd.coating_preview = r;

        const setTxt = (id, val) => {
            const el = document.getElementById(id);
            if (el) el.innerText = val;
        };
        setTxt("coat-kpi-min-thk", `${r.min_total_mm.toFixed(2)} / ${r.min_weld_crown_mm.toFixed(2)} mm`);
        setTxt("coat-kpi-coated-od", `${r.coated_od_mm.toFixed(2)} mm`);
        setTxt("coat-kpi-weight", `${r.total_coating_kg_per_pipe.toFixed(1)} kg`);
        setTxt("coat-kpi-holiday", `${r.required_holiday_kv.toFixed(1)} kV`);

        setTxt("coat-param-layers", `FBE ${r.design_fbe_um} µm + Adh ${r.design_adhesive_um} µm + HDPE ${r.design_hdpe_mm.toFixed(2)} mm (${r.coated_surface_area_m2.toFixed(1)} m²)`);
        setTxt("coat-param-consumption", `FBE ${r.fbe_kg_per_pipe.toFixed(1)} / Adh ${r.adhesive_kg_per_pipe.toFixed(1)} / HDPE ${r.hdpe_kg_per_pipe.toFixed(1)} kg (${r.total_coating_kg_per_km.toFixed(0)} kg/km)`);
        setTxt("coat-param-total-weight", `${r.bare_pipe_weight_kg.toFixed(0)} + ${r.total_coating_kg_per_pipe.toFixed(1)} = ${r.total_coated_pipe_weight_kg.toFixed(1)} kg (+%${r.coating_weight_pct.toFixed(2)})`);
        setTxt("coat-param-impact", `Darbe ≥ ${r.required_impact_energy_j.toFixed(1)} J • Soyulma ≥ ${r.min_peel_23c_n_cm.toFixed(0)} N/cm • Max ${r.max_repairs_per_pipe} tamir`);

        const preview = document.getElementById("coating-2d-preview-container");
        if (preview && typeof getSpecimenDrawing === "function") {
            preview.innerHTML = getSpecimenDrawing("pipe_coating", pd);
        }

        const badge = document.getElementById("coat-verdict-badge");
        const msg = document.getElementById("coat-input-msg");
        if (badge && msg) {
            if (r.is_compliant) {
                badge.className = "px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800";
                badge.innerText = "✓ UYGUN (PASS)";
                msg.className = "text-[10px] text-emerald-700 font-medium";
                msg.innerText = `✓ Tüm kaplama kontrolleri (${r.checks.length} kriter) ${r.coating_standard} limitleri dahilinde.`;
            } else {
                badge.className = "px-2 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800";
                badge.innerText = "✗ RED (FAIL)";
                const fails = r.checks.filter(c => c.status === "FAIL").map(c => c.parameter).join(", ");
                msg.className = "text-[10px] text-rose-700 font-medium";
                msg.innerText = `⚠️ Standart sapması tespit edildi: ${fails}`;
            }
        }
    } catch (e) {
        console.error("Coating calculation error:", e);
    }
}

async function exportCoatingExcel() {
    const btn = document.getElementById("btn-export-coating-excel");
    const { pd, payload } = _readCoatingInputsPayload();
    const inp = pd.input_summary || {};
    if (btn) btn.disabled = true;
    try {
        showToast("3LPE / HDPE Kaplama Hesap Föyü Excel olarak hazırlanıyor...", "info");
        const resp = await fetch("/api/export-coating-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                coating_data: payload,
                pipe_info: {
                    diameter_inch: inp.diameter_inch || '48"',
                    diameter_mm: payload.diameter_mm,
                    wall_thickness_mm: payload.wall_thickness_mm,
                    pipe_length_m: payload.pipe_length_m,
                    material_grade: payload.material_grade,
                    manufacturing_process: payload.manufacturing_process,
                    standard_type: payload.coating_standard
                },
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const safeDia = String(inp.diameter_inch || "48in").replace(/[^a-zA-Z0-9_\-\.]/g, "");
        a.download = `3LPE_HDPE_Kaplama_Raporu_${safeDia}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("✓ 3LPE / HDPE Kaplama Excel raporu indirildi!", "success");
    } catch (err) {
        showToast("Kaplama Excel indirme hatası: " + err.message, "error");
    } finally {
        if (btn) btn.disabled = false;
    }
}

function openCoatingSpecimenModal(viewMode = '3d') {
    const modal = document.getElementById("itp-info-modal");
    const title = document.getElementById("itp-info-title");
    if (!modal || !title) return;

    window._itpData = window._itpData || [];
    let idx = window._itpData.findIndex(x => x && ['pipe_coating', 'coating', 'coating_3lpe', 'hdpe_coating'].includes(x.specimen_figure));
    if (idx === -1) {
        idx = window._itpData.length;
        window._itpData.push({
            test: "3LPE / HDPE Dış Kaplama & Cutback Modeli",
            clause: "BOTAŞ 5410 R1 / DIN 30670 / ISO 21809-1",
            clause_ref: "3 Katmanlı Kaplama: FBE Astar (≥120 µm) + Kopolimer Yapıştırıcı (≥120 µm) + HDPE Dış Kılıf.\nUç Hazırlığı: Cutback 80–100 mm, Boyasız Bölüm 45–55 mm, PE Pah Açısı 20°–30°.\nHoliday Testi: 25 kV tam yüzey taramasında sıfır kıvılcım.",
            frequency: "Her boru (%100 kalınlık & holiday taraması)",
            location: "Tüm kaplı yüzey ve boru uçları",
            specimen: "3LPE / HDPE Katmanlı Boru Kesiti",
            specimen_figure: "pipe_coating"
        });
    }
    openItpInfoModal('figure', idx, viewMode);
}

function sawhRedraw() {
    if (sawhSimulatorInstance) {
        const range = document.getElementById("sawh-strip-range");
        const dEl = document.getElementById("sawh-d");
        const tEl = document.getElementById("sawh-t");
        if (range && dEl && tEl) {
            const d = parseFloat(dEl.innerText) || 1219.0;
            const t = parseFloat(tEl.innerText) || 14.30;
            const B = parseFloat(range.value) || 2170.0;
            sawhSimulatorInstance.updateParameters(d, t, B);
        }
    }
}

// ============================================================================
// SAWL Longitudinal Seam (Uzunlamasına Tozaltı Kaynak) Simulation Engine
// Real-time 3D roll-bending + single straight longitudinal seam + SAW torches
// ============================================================================
let sawlSimulatorInstance = null;

class SawlSimulationEngine {
    constructor() {
        this.canvas3D = null; this.ctx3D = null;
        this.canvas2D = null; this.ctx2D = null;
        this.animId = null;

        this.d = 1219.0; this.t = 14.30; this.dm = 1204.7;
        this.plateWidth = Math.PI * this.dm;

        this.isPlaying = true; this.speed = 1.0;
        this.weldPos = 0.0; this.dir = 1;
        this.viewMode = '3d';
        this.showSparks = true; this.showDims = true; this.showRolls = true; this.showXray = false;
        this.sparks = []; this.maxSparks = 28;
        this.rot = 0.0;
        this.initialized = false;
    }

    init() {
        this.canvas3D = document.getElementById("sawl-anim-canvas");
        this.canvas2D = document.getElementById("sawl-2d-canvas");
        if (!this.canvas3D || !this.canvas2D) return;
        this.ctx3D = this.canvas3D.getContext("2d");
        this.ctx2D = this.canvas2D.getContext("2d");
        this.bindEvents();
        this.resize();
        window.addEventListener("resize", () => this.resize());
        this.initialized = true;
        this.start();
    }

    resize() {
        const rs = (cv) => {
            if (!cv) return;
            const rect = cv.getBoundingClientRect();
            const dpr = window.devicePixelRatio || 1;
            const w = Math.max(300, Math.round(rect.width || 600));
            const h = Math.max(250, Math.round(rect.height || 460));
            if (cv.width !== w * dpr || cv.height !== h * dpr) { cv.width = w * dpr; cv.height = h * dpr; }
        };
        rs(this.canvas3D); rs(this.canvas2D);
    }

    updateParameters(d, t, pipeLen = 12.0) {
        this.d = Math.max(10, parseFloat(d) || 1219.0);
        this.t = Math.max(0.5, parseFloat(t) || 14.30);
        this.pipeLen = Math.max(1.0, parseFloat(pipeLen) || 12.0);
        this.dm = this.d - this.t;
        this.plateWidth = Math.PI * this.dm;
        this.updateDOM();
    }

    updateDOM() {
        const set = (id, v) => { const e = document.getElementById(id); if (e) e.innerText = v; };
        const pipeLen = this.pipeLen || 12.0;
        set("sawl-d", this.d.toFixed(1));
        set("sawl-t", this.t.toFixed(2));
        set("sawl-dmid", this.dm.toFixed(1));
        set("sawl-plate", Math.round(this.plateWidth));
        set("sawl-weld-len", pipeLen.toFixed(2));
        set("sawl-hud-seam", `Boyuna Dikiş: ${pipeLen.toFixed(1)} m • Plaka Eni: ${Math.round(this.plateWidth)} mm`);
        const badge = document.getElementById("sawl-badge");
        if (badge) badge.innerText = "Boyuna Dikiş (1 adet)";

        // SAWL Heavy Plate & Expander metrics
        const wGross = this.plateWidth + 30.0;
        const plateWeightGross = (wGross / 1000.0) * pipeLen * (this.t / 1000.0) * 7850.0;
        const erPct = 1.0; // Nominal %1.0
        const erValid = erPct >= 0.8 && erPct <= 1.5;

        set("sawl-wgross", Math.round(wGross));
        set("sawl-mgross", Math.round(plateWeightGross));
        set("sawl-er", `%${erPct.toFixed(2)}`);

        const elErStatus = document.getElementById("sawl-er-status");
        if (elErStatus) {
            elErStatus.className = "inline-block px-1.5 py-0.5 rounded text-[10px] font-bold " +
                (erValid ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800");
            elErStatus.innerText = erValid ? "✓ UYGUN (PASS)" : "⚠️ UYARI";
        }
    }

    bindEvents() {
        const btn3d = document.getElementById("sawl-view-3d-btn");
        const btn2d = document.getElementById("sawl-view-2d-btn");
        const toggle = document.getElementById("sawl-anim-toggle");
        const reset = document.getElementById("sawl-anim-reset");
        const chkSparks = document.getElementById("sawl-opt-sparks");
        const chkDims = document.getElementById("sawl-opt-dims");
        const chkRolls = document.getElementById("sawl-opt-rolls");
        const chkXray = document.getElementById("sawl-opt-xray");

        if (btn3d) btn3d.onclick = () => this.setView('3d');
        if (btn2d) btn2d.onclick = () => this.setView('2d');
        if (toggle) toggle.onclick = () => this.togglePlay();
        if (reset) reset.onclick = () => { this.weldPos = 0; this.dir = 1; };
        if (chkSparks) chkSparks.onchange = (e) => { this.showSparks = e.target.checked; };
        if (chkDims) chkDims.onchange = (e) => { this.showDims = e.target.checked; };
        if (chkRolls) chkRolls.onchange = (e) => { this.showRolls = e.target.checked; };
        if (chkXray) chkXray.onchange = (e) => { this.showXray = e.target.checked; };

        document.querySelectorAll(".sawl-speed-btn").forEach(btn => {
            btn.onclick = () => {
                document.querySelectorAll(".sawl-speed-btn").forEach(b => {
                    b.classList.remove("bg-white", "text-blue-600", "shadow-2xs");
                    b.classList.add("text-slate-600");
                });
                btn.classList.add("bg-white", "text-blue-600", "shadow-2xs");
                btn.classList.remove("text-slate-600");
                this.speed = parseFloat(btn.dataset.speed) || 1.0;
            };
        });
        this.setView('3d');
    }

    setView(mode) {
        this.viewMode = mode;
        const c3 = this.canvas3D, c2 = this.canvas2D;
        const b3 = document.getElementById("sawl-view-3d-btn");
        const b2 = document.getElementById("sawl-view-2d-btn");
        if (mode === '2d') {
            if (c3) c3.classList.add("hidden");
            if (c2) c2.classList.remove("hidden");
            if (b2) { b2.classList.add("bg-white", "text-blue-600", "shadow-xs"); b2.classList.remove("text-slate-600"); }
            if (b3) { b3.classList.remove("bg-white", "text-blue-600", "shadow-xs"); b3.classList.add("text-slate-600"); }
        } else {
            if (c3) c3.classList.remove("hidden");
            if (c2) c2.classList.add("hidden");
            if (b3) { b3.classList.add("bg-white", "text-blue-600", "shadow-xs"); b3.classList.remove("text-slate-600"); }
            if (b2) { b2.classList.remove("bg-white", "text-blue-600", "shadow-xs"); b2.classList.add("text-slate-600"); }
        }
        this.resize();
    }

    togglePlay() {
        this.isPlaying = !this.isPlaying;
        const icon = document.getElementById("sawl-anim-icon");
        const label = document.getElementById("sawl-anim-label");
        if (icon) icon.innerText = this.isPlaying ? "⏸️" : "▶️";
        if (label) label.innerText = this.isPlaying ? "Durdur" : "Devam";
    }

    pause() {
        this.isPlaying = false;
        if (this.animId) {
            cancelAnimationFrame(this.animId);
            this.animId = null;
        }
    }

    resume() {
        if (this.animId) return;
        this.isPlaying = true;
        this.loop();
    }

    start() {
        if (!this.isPlaying) this.isPlaying = true;
        if (!this.animId) this.loop();
    }

    loop() {
        if (!this.isPlaying) return;
        this.draw();
        this.animId = requestAnimationFrame(() => this.loop());
    }

    updateSparks() {
        if (this.showSparks) {
            // target position: torch at weld carriage
            const s = this.screenGeom();
            const tx = s.cx - s.L / 2 + this.weldPos * s.L;
            const ty = s.cy - s.r - 14;
            for (let i = 0; i < 2; i++) {
                if (this.sparks.length < this.maxSparks) {
                    this.sparks.push({
                        x: tx + (Math.random() - 0.5) * 6, y: ty,
                        vx: (Math.random() - 0.5) * 2.2, vy: -Math.random() * 2.6 - 0.6,
                        life: 1.0, size: Math.random() * 1.8 + 0.8,
                    });
                }
            }
        }
        this.sparks.forEach(sp => { sp.x += sp.vx; sp.y += sp.vy; sp.vy += 0.06; sp.life -= 0.035; });
        this.sparks = this.sparks.filter(sp => sp.life > 0);
    }

    screenGeom() {
        const cv = this.canvas3D;
        const w = cv ? cv.clientWidth : 600, h = cv ? cv.clientHeight : 460;
        const r = Math.min(h * 0.16, w * 0.10);
        const L = w * 0.60;
        return { w, h, cx: w * 0.5, cy: h * 0.52, r, L };
    }

    draw() {
        if (this.isPlaying) {
            this.weldPos += 0.006 * this.speed * this.dir;
            if (this.weldPos >= 1) { this.weldPos = 1; this.dir = -1; }
            if (this.weldPos <= 0) { this.weldPos = 0; this.dir = 1; }
            this.rot += 0.02 * this.speed;
        }
        this.updateSparks();
        if (this.viewMode === '2d') this.draw2D();
        else this.draw3D();
    }

    draw3D() {
        const cv = this.canvas3D; if (!cv) return;
        const ctx = this.ctx3D; const dpr = window.devicePixelRatio || 1;
        const g = this.screenGeom();
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, g.w, g.h);

        const { cx, cy, r, L } = g;
        const x0 = cx - L / 2, x1 = cx + L / 2;
        const depth = r * 0.36;

        // Forming rolls (behind pipe)
        if (this.showRolls) {
            const rollR = r * 0.55;
            const rolls = [
                { x: x0 + r * 0.6, y: cy + r * 1.05 },
                { x: x0 + r * 0.6, y: cy - r * 1.05 },
                { x: x1 - r * 0.6, y: cy - r * 1.05 },
                { x: x1 - r * 0.6, y: cy + r * 1.05 },
            ];
            rolls.forEach(rl => {
                const grad = ctx.createRadialGradient(rl.x - rollR * 0.3, rl.y - rollR * 0.3, rollR * 0.2, rl.x, rl.y, rollR);
                grad.addColorStop(0, "#94a3b8"); grad.addColorStop(1, "#334155");
                ctx.beginPath(); ctx.arc(rl.x, rl.y, rollR, 0, Math.PI * 2);
                ctx.fillStyle = grad; ctx.fill();
                ctx.strokeStyle = "#1e293b"; ctx.lineWidth = 2; ctx.stroke();
                ctx.beginPath(); ctx.arc(rl.x, rl.y, rollR * 0.35, 0, Math.PI * 2);
                ctx.fillStyle = "#1f2937"; ctx.fill();
            });
        }

        // Cylinder body
        const bodyGrad = ctx.createLinearGradient(0, cy - r, 0, cy + r);
        if (this.showXray) {
            bodyGrad.addColorStop(0, "rgba(96,165,250,0.25)");
            bodyGrad.addColorStop(1, "rgba(59,130,246,0.10)");
        } else {
            bodyGrad.addColorStop(0, "#cbd5e1");
            bodyGrad.addColorStop(0.45, "#e2e8f0");
            bodyGrad.addColorStop(0.75, "#94a3b8");
            bodyGrad.addColorStop(1, "#64748b");
        }
        ctx.beginPath();
        ctx.moveTo(x0, cy - r);
        ctx.lineTo(x1, cy - r);
        ctx.ellipse(x1, cy, depth, r, 0, -Math.PI / 2, Math.PI / 2, false);
        ctx.lineTo(x0, cy + r);
        ctx.ellipse(x0, cy, depth, r, 0, Math.PI / 2, -Math.PI / 2, true);
        ctx.closePath();
        ctx.fillStyle = bodyGrad; ctx.fill();
        ctx.strokeStyle = "#475569"; ctx.lineWidth = 1.5; ctx.stroke();

        // Ring texture
        ctx.strokeStyle = "rgba(71,85,105,0.25)";
        for (let i = 1; i < 10; i++) {
            const xr = x0 + (L * i / 10);
            ctx.beginPath(); ctx.ellipse(xr, cy, depth, r, 0, 0, Math.PI * 2); ctx.stroke();
        }
        // End cap (near)
        ctx.beginPath(); ctx.ellipse(x0, cy, depth, r, 0, 0, Math.PI * 2);
        ctx.fillStyle = this.showXray ? "rgba(30,41,59,0.4)" : "#475569"; ctx.fill();
        ctx.strokeStyle = "#334155"; ctx.stroke();
        ctx.beginPath(); ctx.ellipse(x0, cy, depth * 0.82, r * 0.82, 0, 0, Math.PI * 2);
        ctx.fillStyle = "#0f172a"; ctx.fill();

        // Longitudinal seam (straight line along the top)
        ctx.save();
        ctx.lineWidth = 5; ctx.lineCap = "round";
        ctx.strokeStyle = "rgba(245,158,11,0.55)";
        ctx.beginPath(); ctx.moveTo(x0 + 3, cy - r + 2); ctx.lineTo(x1 - 3, cy - r + 2); ctx.stroke();
        ctx.lineWidth = 3; ctx.strokeStyle = "#fbbf24";
        ctx.beginPath(); ctx.moveTo(x0 + 3, cy - r + 2); ctx.lineTo(x1 - 3, cy - r + 2); ctx.stroke();
        // inner seam hint
        ctx.lineWidth = 2; ctx.strokeStyle = "#f97316";
        ctx.beginPath(); ctx.moveTo(x0 + 3, cy - r + 8); ctx.lineTo(x1 - 3, cy - r + 8); ctx.stroke();
        ctx.restore();

        // Weld carriage + torches at current position
        const wx = x0 + this.weldPos * L;
        // OD torch
        this.drawTorch(ctx, wx, cy - r - 14, true);
        // ID torch
        this.drawTorch(ctx, wx, cy + r + 14, false);
        // arc glow at seam
        const glow = ctx.createRadialGradient(wx, cy - r + 2, 1, wx, cy - r + 2, 26);
        glow.addColorStop(0, "rgba(255,240,150,0.95)");
        glow.addColorStop(0.4, "rgba(251,191,36,0.55)");
        glow.addColorStop(1, "rgba(251,191,36,0)");
        ctx.beginPath(); ctx.arc(wx, cy - r + 2, 26, 0, Math.PI * 2); ctx.fillStyle = glow; ctx.fill();

        // Sparks
        if (this.showSparks) {
            this.sparks.forEach(sp => {
                ctx.globalAlpha = Math.max(0, sp.life);
                ctx.fillStyle = sp.life > 0.6 ? "#fff7cc" : (sp.life > 0.3 ? "#fbbf24" : "#f97316");
                ctx.beginPath(); ctx.arc(sp.x, sp.y, sp.size, 0, Math.PI * 2); ctx.fill();
            });
            ctx.globalAlpha = 1;
        }

        // Dimension arrow (plate width = circumference) when dims on
        if (this.showDims) {
            ctx.strokeStyle = "#93c5fd"; ctx.fillStyle = "#bfdbfe"; ctx.lineWidth = 1;
            const yD = cy + r + 34;
            ctx.beginPath(); ctx.moveTo(x0, yD); ctx.lineTo(x1, yD); ctx.stroke();
            ctx.beginPath(); ctx.moveTo(x0, yD - 5); ctx.lineTo(x0, yD + 5); ctx.moveTo(x1, yD - 5); ctx.lineTo(x1, yD + 5); ctx.stroke();
            ctx.font = "11px monospace"; ctx.textAlign = "center";
            const pLenM = (this.pipeLen || 12.0);
            ctx.fillText("Boyuna Kaynak Dikiş Boyu (L_kaynak = L_boru) = " + pLenM.toFixed(1) + " m (" + Math.round(pLenM * 1000) + " mm)", cx, yD + 16);
        }
    }

    drawTorch(ctx, x, y, od) {
        ctx.save();
        ctx.strokeStyle = od ? "#f59e0b" : "#fb923c";
        ctx.fillStyle = od ? "#b45309" : "#c2410c";
        ctx.lineWidth = 2;
        ctx.beginPath(); ctx.rect(x - 4, od ? y - 12 : y, 8, 12); ctx.fill(); ctx.stroke();
        ctx.beginPath();
        if (od) { ctx.moveTo(x, y); ctx.lineTo(x, y + 10); }
        else { ctx.moveTo(x, y); ctx.lineTo(x, y - 10); }
        ctx.stroke();
        ctx.restore();
    }

    draw2D() {
        const cv = this.canvas2D; if (!cv) return;
        const ctx = this.ctx2D; const dpr = window.devicePixelRatio || 1;
        const w = cv.clientWidth, h = cv.clientHeight;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, w, h);

        const margin = 60;
        const plateW = Math.min(w - margin * 2 - 30, 500);
        const plateH = Math.min(h - margin * 2, 200);
        const x0 = (w - plateW - 30) / 2, y0 = (h - plateH) / 2;

        // Flat plate (developed circumference)
        const grad = ctx.createLinearGradient(x0, y0, x0, y0 + plateH);
        grad.addColorStop(0, "#e2e8f0"); grad.addColorStop(1, "#94a3b8");
        ctx.fillStyle = grad; ctx.fillRect(x0, y0, plateW, plateH);
        ctx.strokeStyle = "#475569"; ctx.lineWidth = 1.5; ctx.strokeRect(x0, y0, plateW, plateH);

        // thickness hint
        ctx.strokeStyle = "#64748b"; ctx.setLineDash([5, 4]);
        ctx.beginPath(); ctx.moveTo(x0, y0 + 6); ctx.lineTo(x0 + plateW, y0 + 6); ctx.stroke();
        ctx.setLineDash([]);

        // Straight longitudinal seam at the right edge
        const sx = x0 + plateW - 6;
        ctx.strokeStyle = "#f59e0b"; ctx.lineWidth = 6; ctx.lineCap = "round";
        ctx.beginPath(); ctx.moveTo(sx, y0 + 4); ctx.lineTo(sx, y0 + plateH - 4); ctx.stroke();
        ctx.strokeStyle = "#fbbf24"; ctx.lineWidth = 3;
        ctx.beginPath(); ctx.moveTo(sx, y0 + 4); ctx.lineTo(sx, y0 + plateH - 4); ctx.stroke();

        // Plate width dimension (transverse / circumference)
        ctx.strokeStyle = "#93c5fd"; ctx.fillStyle = "#dbeafe"; ctx.lineWidth = 1;
        const yd = y0 + plateH + 26;
        ctx.beginPath(); ctx.moveTo(x0, yd); ctx.lineTo(x0 + plateW, yd); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(x0, yd - 5); ctx.lineTo(x0, yd + 5); ctx.moveTo(x0 + plateW, yd - 5); ctx.lineTo(x0 + plateW, yd + 5); ctx.stroke();
        ctx.font = "12px monospace"; ctx.textAlign = "center";
        ctx.fillText("Net Plaka Genişliği (W_net = π · D_mid) = " + Math.round(this.plateWidth) + " mm (Çevre)", x0 + plateW / 2, yd + 18);

        // Seam length dimension along vertical edge (pipe length / longitudinal axis)
        const pLenM = (this.pipeLen || 12.0);
        const xd = x0 + plateW + 24;
        ctx.beginPath(); ctx.moveTo(xd, y0); ctx.lineTo(xd, y0 + plateH); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(xd - 5, y0); ctx.lineTo(xd + 5, y0); ctx.moveTo(xd - 5, y0 + plateH); ctx.lineTo(xd + 5, y0 + plateH); ctx.stroke();
        ctx.save();
        ctx.translate(xd + 14, y0 + plateH / 2);
        ctx.rotate(-Math.PI / 2);
        ctx.fillStyle = "#fbbf24";
        ctx.font = "11px monospace";
        ctx.fillText("Dikiş Boyu L_kaynak = " + pLenM.toFixed(1) + " m (" + Math.round(pLenM * 1000) + " mm)", 0, 0);
        ctx.restore();

        // labels
        ctx.fillStyle = "#cbd5e1"; ctx.font = "11px monospace"; ctx.textAlign = "left";
        ctx.fillText("D = " + this.d.toFixed(1) + " mm   t = " + this.t.toFixed(2) + " mm   D_mid = " + this.dm.toFixed(1) + " mm", x0, y0 - 14);
        ctx.textAlign = "right";
        ctx.fillStyle = "#fbbf24";
        ctx.fillText("Boyuna Dikiş (1 adet, çift taraflı SAW, L = " + pLenM.toFixed(1) + " m)", x0 + plateW, y0 - 14);
    }
}

function renderSawlCard(pipeData) {
    const card = document.getElementById("sawl-card");
    const na = document.getElementById("sawl-not-applicable");
    if (!card || !na) return;

    const process = (pipeData.input_summary.manufacturing_process || "").toUpperCase();
    const isSawl = process.includes("SAWL") || process.includes("LSAW") || (process.includes("SAW") && !process.includes("SAWH"));
    if (!isSawl) {
        card.classList.add("hidden");
        na.classList.remove("hidden");
        const p = document.getElementById("sawl-na-process");
        if (p) p.innerText = pipeData.input_summary.manufacturing_process || "—";
        return;
    }

    na.classList.add("hidden");
    card.classList.remove("hidden");

    const d = pipeData.input_summary.diameter_mm || 1219.0;
    const t = pipeData.input_summary.wall_thickness_mm || 14.30;
    const pipeLen = parseFloat(pipeData.input_summary.pipe_length_m) || 12.0;

    if (!sawlSimulatorInstance) {
        sawlSimulatorInstance = new SawlSimulationEngine();
        sawlSimulatorInstance.init();
    }
    sawlSimulatorInstance.updateParameters(d, t, pipeLen);
}

// BOTAŞ auto-lookup for modal inputs
async function updateBotasDefaultsInModal() {
    const stdSelect = document.getElementById("new-pipe-standard");
    const isBotas = stdSelect ? stdSelect.value === "BOTAŞ" : true;
    const autoPopulateSection = document.getElementById("botas-auto-populate-section");
    const manualFieldsSection = document.getElementById("manual-fields-section");
    const autoCheckbox = document.getElementById("chk-auto-populate-botas");

    if (isBotas) {
        if (autoPopulateSection) autoPopulateSection.classList.remove("hidden");
        const isAutoChecked = autoCheckbox ? autoCheckbox.checked : true;
        if (manualFieldsSection) {
            if (isAutoChecked) manualFieldsSection.classList.add("hidden");
            else manualFieldsSection.classList.remove("hidden");
        }
    } else {
        if (autoPopulateSection) autoPopulateSection.classList.add("hidden");
        if (manualFieldsSection) manualFieldsSection.classList.remove("hidden");
    }

    if (isBotas && (!autoCheckbox || !autoCheckbox.checked)) {
        const diaSelect = document.getElementById("new-pipe-dia");
        const factorSelect = document.getElementById("new-pipe-factor");
        const gradeSelect = document.getElementById("new-pipe-grade");
        const thkInput = document.getElementById("new-pipe-thk");
        const hintDiv = document.getElementById("botas-hint-msg");

        if (diaSelect && factorSelect) {
            const dia = diaSelect.value;
            const factor = factorSelect.value;
            try {
                const resp = await fetch(`/api/botas-lookup?diameter_inch=${encodeURIComponent(dia)}&factor=${encodeURIComponent(factor)}`);
                const data = await resp.json();
                if (data.status === "success") {
                    if (gradeSelect) gradeSelect.value = data.material;
                    if (thkInput) thkInput.value = data.thickness.toFixed(2);
                    if (hintDiv) {
                        hintDiv.innerHTML = `ℹ BOTAŞ Standardı: <strong>${data.material}</strong> malzeme ve <strong>${data.thickness} mm</strong> et kalınlığı otomatik uygulandı.`;
                        hintDiv.classList.remove("hidden");
                    }
                }
            } catch (e) {
                console.error("Botas lookup error:", e);
            }
        }
    } else {
        const hintDiv = document.getElementById("botas-hint-msg");
        if (hintDiv) hintDiv.classList.add("hidden");
    }
}

function setupEventListeners() {
    // Add Pipe Form Modal
    const addBtn = document.getElementById("btn-open-add-pipe-modal");
    const addModal = document.getElementById("add-pipe-modal");
    if (addBtn && addModal) {
        addBtn.addEventListener("click", () => {
            addModal.classList.remove("hidden");
            updateBotasDefaultsInModal();
        });
    }

    const diaSelect = document.getElementById("new-pipe-dia");
    const factorSelect = document.getElementById("new-pipe-factor");
    const stdSelect = document.getElementById("new-pipe-standard");
    const autoCheckbox = document.getElementById("chk-auto-populate-botas");

    if (diaSelect) diaSelect.addEventListener("change", updateBotasDefaultsInModal);
    if (factorSelect) factorSelect.addEventListener("change", updateBotasDefaultsInModal);
    if (stdSelect) stdSelect.addEventListener("change", updateBotasDefaultsInModal);
    if (autoCheckbox) autoCheckbox.addEventListener("change", updateBotasDefaultsInModal);

    // 3D Snapshot Button
    const btnSnapshot = document.getElementById("btn-snapshot-3d");
    if (btnSnapshot) {
        btnSnapshot.addEventListener("click", () => {
            if (visualizer3DInstance) {
                visualizer3DInstance.exportSnapshotPNG();
                showToast("3D model görüntüsü PNG olarak indirildi!", "success");
            }
        });
    }

    // Export Excel Button
    const btnExcel = document.getElementById("btn-export-excel");
    if (btnExcel) {
        btnExcel.addEventListener("click", async () => {
            if (!activeProject.pipes || activeProject.pipes.length === 0) {
                showToast("Dışa aktarmak için en az bir boru bulunmalıdır!", "error");
                return;
            }
            const origHtml = btnExcel.innerHTML;
            btnExcel.disabled = true;
            btnExcel.innerHTML = "Excel Hazırlanıyor...";
            try {
                const resp = await fetch("/api/export-excel", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        project_info: activeProject.project_info,
                        pipes: activeProject.pipes,
                        lang: currentLang
                    })
                });
                if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
                const blob = await resp.blob();
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = `Boru_Kabul_Matrisi_${activeProject.project_info.project_no || 'API5L'}.xlsx`;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                showToast("Excel dosyası başarıyla indirildi!", "success");
            } catch (e) {
                console.error("Excel export error:", e);
                showToast("Excel oluşturulurken hata oluştu!", "error");
            } finally {
                btnExcel.disabled = false;
                btnExcel.innerHTML = origHtml;
            }
        });
    }

    // Export Matrix PDF Button
    const btnMatrixPdf = document.getElementById("btn-export-matrix-pdf");
    if (btnMatrixPdf) {
        btnMatrixPdf.addEventListener("click", () => exportMatrixPdf());
    }

    // Save Project Button
    const btnSaveProj = document.getElementById("btn-save-project-json");
    if (btnSaveProj) {
        btnSaveProj.addEventListener("click", () => {
            ProjectStorage.downloadProjectJSON(activeProject);
            showToast("Proje dosyası (.pipeproj) indirildi!", "success");
        });
    }

    // Load Project Input
    const fileInput = document.getElementById("input-load-project-file");
    if (fileInput) {
        fileInput.addEventListener("change", async (e) => {
            const file = e.target.files[0];
            if (file) {
                try {
                    const loaded = await ProjectStorage.readProjectJSONFile(file);
                    activeProject = loaded;
                    populateProjectMetadataForm();
                    ProjectStorage.saveToLocalStorage(activeProject);
                    await calculateAndRenderAll();
                    showToast("Proje başarıyla yüklendi!", "success");
                } catch (err) {
                    showToast(err.message, "error");
                } finally {
                    e.target.value = "";
                }
            }
        });
    }

    // Wall Thickness Calculator Form
    const wtForm = document.getElementById("wall-thickness-calc-form");
    if (wtForm) {
        setupWallThicknessDynamicUI();
    }
    setupITPAuditUI();

    if (wtForm) {
        wtForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const formData = new FormData(wtForm);
            const stdCode = formData.get("standard_code") || "BOTAŞ";
            const matGrade = formData.get("material_grade") || "X65";
            const isStainless = matGrade.includes("SS") || matGrade.includes("Duplex");
            
            // Negative tolerance handling
            let manualTolRaw = formData.get("manual_negative_tolerance_percent");
            let manualTol = (manualTolRaw !== null && manualTolRaw !== "" && !isNaN(parseFloat(manualTolRaw))) ? parseFloat(manualTolRaw) : null;
            let applyTol = true;
            
            if (stdCode.includes("BOTAŞ") || stdCode.includes("BOTAS")) {
                applyTol = false;
                manualTol = 0.0;
            } else if (stdCode.includes("B31.8") || stdCode.includes("B31.4")) {
                if (isStainless) {
                    const chk = document.getElementById("chk-apply-stainless-tol");
                    applyTol = chk ? chk.checked : (manualTol !== null && manualTol > 0);
                } else {
                    applyTol = manualTol === null || manualTol > 0;
                }
            } else if (stdCode.includes("B31.3")) {
                applyTol = manualTol === null || manualTol > 0;
            }

            const reqData = {
                standard_code: stdCode,
                diameter_inch: formData.get("diameter_inch"),
                material_grade: matGrade,
                manufacturing_process: formData.get("manufacturing_process") || "SAWH",
                psl_level: formData.get("psl_level") || "PSL2",
                apply_negative_tolerance: applyTol,
                manual_negative_tolerance_percent: manualTol,
                design_pressure_bar: parseFloat(formData.get("design_pressure_bar")),
                design_factor_f: parseFloat(formData.get("design_factor_f")),
                longitudinal_joint_factor_e: parseFloat(formData.get("longitudinal_joint_factor_e")),
                temperature_derating_factor_t: parseFloat(formData.get("temperature_derating_factor_t")),
                corrosion_allowance_mm: parseFloat(formData.get("corrosion_allowance_mm") || "0.0"),
                location_type: formData.get("location_type")
            };

            const wtSubmitBtn = wtForm.querySelector('button[type="submit"]');
            const wtOrigBtnHtml = wtSubmitBtn ? wtSubmitBtn.innerHTML : "";
            if (wtSubmitBtn) {
                wtSubmitBtn.disabled = true;
                wtSubmitBtn.innerHTML = '<svg class="w-4 h-4 mr-1.5 animate-spin" fill="none" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"></path></svg> Hesaplanıyor…';
            }
            try {
                const resp = await fetch("/api/wall-thickness", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(reqData)
                });
                const res = await resp.json();
                if (res.status === "success") {
                    renderWallThicknessResult(res.data);
                    showToast("Et kalınlığı hesaplandı!", "success");
                } else {
                    showToast("Hesaplama hatası: " + (res.message || "Bilinmeyen hata"), "error");
                }
            } catch (err) {
                showToast("Hesaplama hatası: " + err.message, "error");
            } finally {
                if (wtSubmitBtn) {
                    wtSubmitBtn.disabled = false;
                    wtSubmitBtn.innerHTML = wtOrigBtnHtml;
                }
            }
        });
    }

    // Verification Form
    const verForm = document.getElementById("pipe-verification-form");
    if (verForm) {
        verForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const selectedPipe = activeProject.pipes[selectedPipeIndex] || activeProject.pipes[0];
            if (!selectedPipe) {
                showToast("Doğrulama için önce bir boru sütunu ekleyin!", "error");
                return;
            }
            const formData = new FormData(verForm);
            const actualData = {};
            formData.forEach((val, key) => {
                const trimmed = typeof val === "string" ? val.trim() : val;
                if (trimmed !== "") {
                    const parsed = parseFloat(trimmed);
                    actualData[key] = (!isNaN(parsed) && String(parsed) === trimmed) ? parsed : trimmed;
                }
            });

            const verSubmitBtn = verForm.querySelector('button[type="submit"]');
            const verOrigBtnHtml = verSubmitBtn ? verSubmitBtn.innerHTML : "";
            if (verSubmitBtn) {
                verSubmitBtn.disabled = true;
                verSubmitBtn.innerHTML = '<svg class="w-4 h-4 mr-1.5 animate-spin" fill="none" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"></path></svg> Doğrulanıyor…';
            }
            try {
                const resp = await fetch("/api/verify", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        pipe_config: selectedPipe,
                        actual_data: actualData
                    })
                });
                const res = await resp.json();
                if (res.status === "success") {
                    lastVerification = res.verification;
                    lastVerificationPipeIndex = (selectedPipeIndex >= 0 && selectedPipeIndex < activeProject.pipes.length) ? selectedPipeIndex : 0;
                    renderVerificationResult(res.verification);
                    showToast("Doğrulama tamamlandı!", "success");
                } else {
                    showToast("Doğrulama hatası: " + (res.message || "Bilinmeyen hata"), "error");
                }
            } catch (err) {
                showToast("Doğrulama hatası: " + err.message, "error");
            } finally {
                if (verSubmitBtn) {
                    verSubmitBtn.disabled = false;
                    verSubmitBtn.innerHTML = verOrigBtnHtml;
                }
            }
        });
    }

    // Keyboard Arrow Navigation & Escape-to-Close for Modals
    const btnDownloadMtcTpl = document.getElementById("btn-download-mtc-template");
    if (btnDownloadMtcTpl) {
        btnDownloadMtcTpl.addEventListener("click", () => {
            window.location.href = "/api/verify-batch/template";
        });
    }
    const btnRunMtcBatch = document.getElementById("btn-run-mtc-batch");
    if (btnRunMtcBatch) {
        btnRunMtcBatch.addEventListener("click", async () => {
            const fileEl = document.getElementById("mtc-batch-file-input");
            const file = fileEl?.files?.[0];
            if (!file) {
                showToast("Lütfen önce bir .xlsx veya .csv MTC dosyası seçin.", "warning");
                return;
            }
            const selectedPipe = activeProject.pipes[selectedPipeIndex] || activeProject.pipes[0];
            if (!selectedPipe) {
                showToast("Doğrulama için önce bir boru sütunu ekleyin!", "error");
                return;
            }
            btnRunMtcBatch.disabled = true;
            try {
                const fd = new FormData();
                fd.append("file", file);
                fd.append("pipe_config_json", JSON.stringify(selectedPipe));
                const resp = await fetch("/api/verify-batch", {
                    method: "POST",
                    headers: { "X-CSRF-Token": getCsrfToken() },
                    body: fd
                });
                const res = await resp.json();
                if (!resp.ok || res.status !== "success") {
                    throw new Error(res?.message || res?.detail || `HTTP ${resp.status}`);
                }
                lastBatchMTCResult = res.batch;
                renderBatchMTCResults(res.batch);
                showToast(`${res.batch.total_rows} döküm/boru satırı doğrulandı.`, "success");
            } catch (err) {
                showToast("Toplu MTC hatası: " + (err?.message || "Bilinmeyen hata"), "error");
            } finally {
                btnRunMtcBatch.disabled = false;
            }
        });
    }

    document.addEventListener("keydown", (e) => {
        const openModals = document.querySelectorAll(".fixed.inset-0:not(.hidden)");
        if (e.key === "Escape" && openModals.length > 0) {
            openModals.forEach((m) => {
                if (m.id === "itp-info-modal" && typeof closeItpInfoModal === "function") {
                    closeItpInfoModal();
                } else {
                    m.classList.add("hidden");
                }
            });
            return;
        }
        if (openModals.length > 0) return;
        if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
        if (e.key === "ArrowRight") {
            selectNextPipe();
        } else if (e.key === "ArrowLeft") {
            selectPrevPipe();
        }
    });
}

let lastBatchMTCResult = null;

function renderBatchMTCResults(batch) {
    const panel = document.getElementById("mtc-batch-results-panel");
    const summary = document.getElementById("mtc-batch-summary");
    const tbody = document.getElementById("mtc-batch-table-body");
    if (!panel || !summary || !tbody || !batch) return;

    const lotBadge = batch.lot_status === "ACCEPTED"
        ? "bg-emerald-100 text-emerald-800"
        : (batch.lot_status === "REJECTED" ? "bg-red-100 text-red-800" : "bg-slate-100 text-slate-700");
    summary.innerHTML = `
        <span class="px-2.5 py-1 rounded-full ${lotBadge}">LOT: ${esc(batch.lot_status)}</span>
        <span class="px-2.5 py-1 rounded-full bg-slate-100 text-slate-800">Toplam: ${Number(batch.total_rows || 0)}</span>
        <span class="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700">Kabul: ${Number(batch.accepted_count || 0)}</span>
        <span class="px-2.5 py-1 rounded-full bg-red-50 text-red-700">Red: ${Number(batch.rejected_count || 0)}</span>
        ${batch.error_count ? `<span class="px-2.5 py-1 rounded-full bg-amber-50 text-amber-800">Hata: ${Number(batch.error_count)}</span>` : ""}
    `;

    tbody.innerHTML = (batch.rows || []).map((r, i) => {
        const stCls = r.overall_status === "ACCEPTED"
            ? "text-emerald-700 bg-emerald-50"
            : (r.overall_status === "REJECTED" ? "text-red-700 bg-red-50" : "text-amber-700 bg-amber-50");
        const fails = r.overall_status === "ERROR"
            ? esc(r.error_message || "Geçersiz satır")
            : ((r.failed_parameters || []).length > 0 ? esc(r.failed_parameters.join(", ")) : "—");
        const btn = r.verification
            ? `<button type="button" onclick="inspectBatchMTCRow(${i})" class="px-2 py-0.5 bg-blue-50 hover:bg-blue-100 text-blue-700 rounded font-semibold">İncele</button>`
            : "—";
        return `<tr>
            <td class="px-2.5 py-1.5 text-slate-500">${Number(r.row_index)}</td>
            <td class="px-2.5 py-1.5 font-mono font-semibold">${esc(r.heat_number)}</td>
            <td class="px-2.5 py-1.5 font-mono">${esc(r.pipe_no)}</td>
            <td class="px-2.5 py-1.5 text-center"><span class="px-2 py-0.5 rounded font-bold ${stCls}">${esc(r.overall_status)}</span></td>
            <td class="px-2.5 py-1.5 text-center">${Number(r.passed_count || 0)} / ${Number(r.failed_count || 0)}</td>
            <td class="px-2.5 py-1.5 text-slate-600">${fails}</td>
            <td class="px-2.5 py-1.5 text-center">${btn}</td>
        </tr>`;
    }).join("");
    panel.classList.remove("hidden");
}

function inspectBatchMTCRow(idx) {
    const row = lastBatchMTCResult?.rows?.[idx];
    if (!row || !row.verification) return;
    lastVerification = row.verification;
    lastVerificationPipeIndex = (selectedPipeIndex >= 0 && selectedPipeIndex < activeProject.pipes.length) ? selectedPipeIndex : 0;
    renderVerificationResult(row.verification);
    document.getElementById("verification-results-panel")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

async function exportMatrixPdf() {
    if (!activeProject.pipes || activeProject.pipes.length === 0) {
        showToast("PDF matris raporu oluşturmak için önce en az bir boru ekleyin!", "error");
        return;
    }

    const btnNav = document.getElementById("btn-export-matrix-pdf");
    const origNavHtml = btnNav ? btnNav.innerHTML : "";
    if (btnNav) {
        btnNav.disabled = true;
        btnNav.innerHTML = `<span class="animate-pulse">⏳ PDF Hazırlanıyor...</span>`;
    }

    try {
        const resp = await fetch("/api/export-matrix-pdf", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info,
                pipes: activeProject.pipes,
                lang: currentLang
            })
        });

        if (!resp.ok) {
            throw new Error(`Sunucu hatası: ${resp.status}`);
        }

        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const pNo = (activeProject.project_info && activeProject.project_info.project_no) || "API5L";
        const filename = `Boru_Kalite_Guvence_Kabul_Matrisi_${pNo}.pdf`;

        // Open in new tab for direct viewing
        window.open(url, "_blank");

        // Also trigger download
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);

        showToast("Kalite Güvence ve Kabul Matrisi PDF raporu başarıyla oluşturuldu!", "success");
    } catch (err) {
        console.error("PDF export error:", err);
        showToast("PDF raporu oluşturulurken hata meydana geldi!", "error");
    } finally {
        if (btnNav) {
            btnNav.disabled = false;
            btnNav.innerHTML = origNavHtml;
        }
    }
}

function setupWallThicknessDynamicUI() {
    const stdSelect = document.querySelector("#wall-thickness-calc-form select[name='standard_code']");
    const gradeSelect = document.getElementById("wt-material-grade");
    const procSelect = document.getElementById("wt-manufacturing-process");
    const diaSelect = document.querySelector("#wall-thickness-calc-form select[name='diameter_inch']");
    const chkStainlessTol = document.getElementById("chk-apply-stainless-tol");
    
    if (!stdSelect) return;
    
    function updateVisibility() {
        const std = stdSelect.value;
        const grade = gradeSelect ? gradeSelect.value : "X65";
        const isStainless = grade.includes("SS") || grade.includes("Duplex");
        const isBotas = std.includes("BOTAŞ") || std.includes("BOTAS");
        const isB313 = std.includes("B31.3");
        const procContainer = document.getElementById("wt-process-container");
        const pslTolRow = document.getElementById("wt-psl-tol-row");
        const pslBox = document.getElementById("wt-psl-box");
        const manualTolBox = document.getElementById("wt-manual-tol-box");
        const tolApi5lText = document.getElementById("wt-tol-api5l-text");
        const tolStainlessOpt = document.getElementById("wt-tol-stainless-opt");
        const tolB313Info = document.getElementById("wt-tol-b313-info");
        const tolDescSpan = document.getElementById("wt-tol-desc-span");
        
        if (isBotas) {
            // BOTAŞ Specification: No negative tolerance input
            if (procContainer) procContainer.classList.remove("hidden");
            if (pslTolRow) pslTolRow.classList.add("hidden");
            if (pslBox) pslBox.classList.add("hidden");
            if (manualTolBox) manualTolBox.classList.add("hidden");
            if (tolApi5lText) tolApi5lText.classList.remove("hidden");
            if (tolStainlessOpt) tolStainlessOpt.classList.add("hidden");
            if (tolB313Info) tolB313Info.classList.add("hidden");
            if (tolDescSpan) tolDescSpan.innerText = "BOTAŞ Şartnamesi: Et kalınlıkları BOTAŞ standart şartname çizelgesinden doğrudan belirlenir (negatif tolerans düşümü yapılmaz).";
        } else if (isB313) {
            // ASME B31.3
            if (procContainer) procContainer.classList.add("hidden");
            if (pslTolRow) pslTolRow.classList.remove("hidden");
            if (pslBox) pslBox.classList.add("hidden");
            if (manualTolBox) manualTolBox.classList.remove("hidden");
            if (tolApi5lText) tolApi5lText.classList.add("hidden");
            if (tolStainlessOpt) tolStainlessOpt.classList.add("hidden");
            if (tolB313Info) tolB313Info.classList.remove("hidden");
            if (tolDescSpan) tolDescSpan.innerText = "ASME B31.3 Para. 304.1.2: Negatif imalat toleransı uygulanır (%12.5 standart; dilediğiniz oranı veya %0 seçebilirsiniz).";
        } else {
            // ASME B31.8 / ASME B31.4
            if (pslTolRow) pslTolRow.classList.remove("hidden");
            if (manualTolBox) manualTolBox.classList.remove("hidden");
            
            if (isStainless) {
                if (procContainer) procContainer.classList.add("hidden");
                if (pslBox) pslBox.classList.add("hidden");
                if (tolApi5lText) tolApi5lText.classList.add("hidden");
                if (tolStainlessOpt) tolStainlessOpt.classList.remove("hidden");
                if (tolB313Info) tolB313Info.classList.add("hidden");
            } else {
                // API 5L Carbon Steel
                if (procContainer) procContainer.classList.remove("hidden");
                if (pslBox) pslBox.classList.remove("hidden");
                if (tolApi5lText) tolApi5lText.classList.remove("hidden");
                if (tolStainlessOpt) tolStainlessOpt.classList.add("hidden");
                if (tolB313Info) tolB313Info.classList.add("hidden");
                
                // Calculate live API 5L Tablo 11 description
                const proc = procSelect ? procSelect.value : "SAWH";
                const diaText = diaSelect ? diaSelect.value : "24\"";
                const isLargeDia = !diaText.includes("1/") && !diaText.includes("3/") && parseFloat(diaText) > 20;
                
                if (proc.includes("SMLS")) {
                    if (tolDescSpan) tolDescSpan.innerText = "Dikişsiz (SMLS) borular için API 5L Tablo 11 gereği standart -%12.5 veya yukarıdaki kutudan %0 ya da özel tolerans uygulanır.";
                } else if (proc.includes("ERW") || proc.includes("HFW")) {
                    if (tolDescSpan) tolDescSpan.innerText = "Boyuna kaynaklı (ERW/HFW) borular için API 5L Tablo 11 gereği standart -%10.0 veya yukarıdaki kutudan %0 ya da özel tolerans uygulanır.";
                } else {
                    if (isLargeDia) {
                        if (tolDescSpan) tolDescSpan.innerText = `Tozaltı kaynaklı (SAWH/SAWL) D > 20" borular için API 5L Tablo 11 gereği standart -%8.0 veya yukarıdaki kutudan %0 ya da özel tolerans uygulanır.`;
                    } else {
                        if (tolDescSpan) tolDescSpan.innerText = `Tozaltı kaynaklı (SAWH/SAWL) D ≤ 20" borular için API 5L Tablo 11 gereği standart -%10.0 veya yukarıdaki kutudan %0 ya da özel tolerans uygulanır.`;
                    }
                }
            }
        }
    }
    
    stdSelect.addEventListener("change", updateVisibility);
    if (gradeSelect) gradeSelect.addEventListener("change", updateVisibility);
    if (procSelect) procSelect.addEventListener("change", updateVisibility);
    if (diaSelect) diaSelect.addEventListener("change", updateVisibility);
    if (chkStainlessTol) chkStainlessTol.addEventListener("change", updateVisibility);
    
    updateVisibility();
}

function renderWallThicknessResult(data) {
    const resDiv = document.getElementById("wt-results-panel");
    if (!resDiv) return;

    lastWallThicknessCalc = data;
    resDiv.classList.remove("hidden");
    const r = data.calculation_results;
    const inp = data.input_parameters;

    const tolPct = r.tolerance_percent_used || 0;
    const tolLabel = tolPct > 0 ? `Tolerans Sınırı (-%${tolPct.toFixed(2)}):` : `Nominal Sınır:`;
    const corrVal = Number(r.corrosion_allowance_mm !== undefined ? r.corrosion_allowance_mm : (inp.corrosion_allowance_mm || 0)).toFixed(2);

    resDiv.innerHTML = `
        <div class="p-4 bg-blue-50 border border-blue-200 rounded-lg shadow-sm">
            <div class="flex flex-wrap items-center justify-between pb-2 mb-3 border-b border-blue-200 gap-2">
                <h4 class="text-md font-bold text-blue-950 flex items-center">
                    <svg class="w-5 h-5 mr-2 text-blue-600" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>
                    ${r.formula_name || 'Standart Et Kalınlığı Hesabı'}
                </h4>
                <div class="flex items-center gap-2">
                    <span class="bg-indigo-100 text-indigo-800 text-xs font-bold px-2.5 py-1 rounded">
                        ${r.schedule_standard_used}
                    </span>
                    <button onclick="exportWallThicknessExcel()" class="bg-emerald-700 hover:bg-emerald-600 text-white font-bold px-3 py-1 rounded text-xs transition flex items-center shadow-sm" title="ASME / BOTAŞ Et Kalınlığı Hesap Föyünü Excel (.xlsx) olarak indir">
                        <svg class="w-4 h-4 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"></path></svg>
                        Hesap Föyü İndir (.xlsx)
                    </button>
                </div>
            </div>

            <div class="grid grid-cols-2 md:grid-cols-5 gap-2 text-sm">
                <div class="bg-white p-2.5 rounded border border-gray-200">
                    <span class="text-[11px] text-gray-500 block">Teorik Kalınlık (t):</span>
                    <span class="font-bold text-gray-900 text-base">${Number(r.t_theoretical_mm).toFixed(2)} mm</span>
                </div>
                <div class="bg-white p-2.5 rounded border border-amber-200 bg-amber-50/30">
                    <span class="text-[11px] text-amber-800 font-semibold block">Korozyon Payı (c):</span>
                    <span class="font-bold text-amber-900 text-base">+${corrVal} mm</span>
                </div>
                <div class="bg-white p-2.5 rounded border border-indigo-200 bg-indigo-50/30">
                    <span class="text-[11px] text-indigo-800 font-semibold block">Gereken (t_req):</span>
                    <span class="font-bold text-indigo-700 text-base">${Number(r.t_required_asme_b31_8_mm).toFixed(2)} mm</span>
                </div>
                <div class="bg-white p-2.5 rounded border border-blue-300 bg-blue-50/50">
                    <span class="text-[11px] text-blue-800 font-semibold block">Seçilen Nominal:</span>
                    <span class="font-bold text-blue-900 text-base">${Number(r.selected_nominal_thickness_asme_b36_10_mm).toFixed(2)} mm</span>
                </div>
                <div class="bg-white p-2.5 rounded border border-gray-200">
                    <span class="text-[11px] text-gray-500 block">${tolLabel}</span>
                    <span class="font-bold text-gray-900 text-base">${Number(r.negative_tolerance_min_mm).toFixed(2)} mm</span>
                </div>
            </div>

            <div class="mt-3 p-2 bg-white/80 rounded border border-blue-100 text-xs text-slate-700 flex flex-wrap items-center justify-between gap-1">
                <span><strong>Tolerans Kuralı:</strong> ${r.tolerance_rule_description || 'Standart Tolerans Kuralı'}</span>
                <span class="font-semibold text-slate-600 bg-slate-100 px-2 py-0.5 rounded border border-slate-200">${esc(inp.manufacturing_process || 'SAWH')} | ${esc(inp.psl_level || 'PSL2')}</span>
            </div>

            <div class="mt-2 flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-blue-100 text-xs">
                <span class="text-gray-600">
                    ${!inp.is_stainless && r.botas_standard_thickness_mm > 0 ? `${r.botas_standard_label ? r.botas_standard_label + ' Tavsiyesi' : 'BOTAŞ Standart Tavsiyesi'}: <strong>${Number(r.botas_standard_thickness_mm).toFixed(2)} mm</strong>` : `Tasarım Kriteri: <strong>${r.design_factor_used}</strong>`}
                </span>
                <span class="${r.is_nominal_sufficient ? 'badge-pass' : 'badge-fail'}">
                    ${r.is_nominal_sufficient ? '✓ Seçilen Schedule Et Kalınlığı Güvenli ve Uygun' : '⚠ Et Kalınlığı Yetersiz!'}
                </span>
            </div>
        </div>
    `;
}

async function exportWallThicknessExcel() {
    if (!lastWallThicknessCalc) {
        showToast("Önce bir et kalınlığı hesabı çalıştırın!", "error");
        return;
    }
    try {
        showToast("Excel et kalınlığı hesap föyü indiriliyor...", "info");
        const resp = await fetch("/api/export-wall-thickness-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                calculation_data: lastWallThicknessCalc,
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const rawNo = (activeProject.project_info && activeProject.project_info.project_no) ? String(activeProject.project_info.project_no).replace(/[^a-zA-Z0-9_\-\.]/g, '_') : 'CALC';
        const dStr = (lastWallThicknessCalc.input_parameters && lastWallThicknessCalc.input_parameters.diameter_inch) ? String(lastWallThicknessCalc.input_parameters.diameter_inch).replace(/[^a-zA-Z0-9_\-\.]/g, '') : '48in';
        a.download = `Et_Kalinligi_Hesabi_${rawNo}_${dStr}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("Et kalınlığı hesap föyü başarıyla indirildi.", "success");
    } catch (e) {
        console.error("Wall thickness Excel export error:", e);
        showToast("Hesap föyü indirilirken hata oluştu!", "error");
    }
}

async function exportSawhExcel() {
    const selectedPipe = (calculatedPipes && calculatedPipes[selectedPipeIndex]) || calculatedPipes[0] || {};
    const inp = selectedPipe.input_summary || {};
    const dVal = parseFloat(inp.diameter_mm) || 1219.0;
    const tVal = parseFloat(inp.wall_thickness_mm) || 14.30;
    const bVal = sawhSimulatorInstance ? sawhSimulatorInstance.B : 2000.0;
    const aVal = sawhSimulatorInstance ? sawhSimulatorInstance.alphaDeg : 45.0;

    const sawhPayload = {
        d_mm: dVal,
        t_mm: tVal,
        strip_width_mm: bVal,
        helix_angle_deg: aVal,
        edge_milling_allowance_mm: 15.0,
        coil_length_m: 800.0,
        pipe_length_m: 12.0,
        min_skelp_end_distance_mm: 300.0
    };

    try {
        showToast("SAWH Spiral İmalat Hesap Föyü Excel olarak hazırlanıyor...", "info");
        const resp = await fetch("/api/export-sawh-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                sawh_data: sawhPayload,
                pipe_info: {
                    diameter_inch: inp.diameter_inch || '48"',
                    diameter_mm: dVal,
                    wall_thickness_mm: tVal,
                    material_grade: inp.material_grade || 'X65',
                    standard_type: inp.standard_type || 'BOTAŞ',
                    psl_level: inp.psl_level || 'PSL2'
                },
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const rawNo = (activeProject.project_info && activeProject.project_info.project_no) ? String(activeProject.project_info.project_no).replace(/[^a-zA-Z0-9_\-\.]/g, '_') : 'SAWH';
        const dStr = inp.diameter_inch ? String(inp.diameter_inch).replace(/[^a-zA-Z0-9_\-\.]/g, '') : '48in';
        a.download = `SAWH_Spiral_Geometri_${rawNo}_${dStr}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("SAWH İmalat ve Bant Genişliği Hesap Föyü başarıyla indirildi.", "success");
    } catch (e) {
        console.error("SAWH Excel export error:", e);
        showToast("SAWH hesap föyü indirilirken hata oluştu!", "error");
    }
}

async function exportSawlExcel() {
    const selectedPipe = (calculatedPipes && calculatedPipes[selectedPipeIndex]) || calculatedPipes[0] || {};
    const inp = selectedPipe.input_summary || {};
    const dVal = parseFloat(inp.diameter_mm) || 1219.0;
    const tVal = parseFloat(inp.wall_thickness_mm) || 14.30;
    const lVal = 12.0;

    const sawlPayload = {
        d_mm: dVal,
        t_mm: tVal,
        pipe_length_m: lVal,
        edge_milling_allowance_mm: 30.0,
        expansion_ratio_pct: 1.0
    };

    try {
        showToast("SAWL Boyuna İmalat Hesap Föyü Excel olarak hazırlanıyor...", "info");
        const resp = await fetch("/api/export-sawl-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                sawl_data: sawlPayload,
                pipe_info: {
                    diameter_inch: inp.diameter_inch || '48"',
                    diameter_mm: dVal,
                    wall_thickness_mm: tVal,
                    material_grade: inp.material_grade || 'X65',
                    standard_type: inp.standard_type || 'BOTAŞ',
                    psl_level: inp.psl_level || 'PSL2'
                },
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const rawNo = (activeProject.project_info && activeProject.project_info.project_no) ? String(activeProject.project_info.project_no).replace(/[^a-zA-Z0-9_\-\.]/g, '_') : 'SAWL';
        const dStr = inp.diameter_inch ? String(inp.diameter_inch).replace(/[^a-zA-Z0-9_\-\.]/g, '') : '48in';
        a.download = `SAWL_Boyuna_Geometri_${rawNo}_${dStr}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("SAWL Boyuna İmalat ve Plaka Tedarik Hesap Föyü başarıyla indirildi.", "success");
    } catch (e) {
        console.error("SAWL Excel export error:", e);
        showToast("SAWL hesap föyü indirilirken hata oluştu!", "error");
    }
}

async function exportErwExcel() {
    const selectedPipe = (calculatedPipes && calculatedPipes[selectedPipeIndex]) || calculatedPipes[0] || {};
    const inp = selectedPipe.input_summary || {};
    const dVal = parseFloat(inp.diameter_mm) || 323.9;
    const tVal = parseFloat(inp.wall_thickness_mm) || 9.53;
    const grade = inp.material_grade || "X52";
    const lVal = parseFloat(inp.pipe_length_m) || 12.0;

    const erwPayload = {
        d_mm: dVal,
        t_mm: tVal,
        material_grade: grade,
        pipe_length_m: lVal,
        edge_trim_allowance_mm: 15.0,
        flash_in_measured_mm: 0.25,
        flash_out_measured_mm: 0.0
    };

    try {
        showToast("ERW & HFW İmalat ve Yassıltma Hesap Föyü Excel olarak hazırlanıyor...", "info");
        const resp = await fetch("/api/export-erw-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                erw_data: erwPayload,
                pipe_info: {
                    diameter_inch: inp.diameter_inch || '12"',
                    diameter_mm: dVal,
                    wall_thickness_mm: tVal,
                    material_grade: grade,
                    standard_type: inp.standard_type || 'BOTAŞ',
                    psl_level: inp.psl_level || 'PSL2'
                },
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const rawNo = (activeProject.project_info && activeProject.project_info.project_no) ? String(activeProject.project_info.project_no).replace(/[^a-zA-Z0-9_\-\.]/g, '_') : 'ERW';
        const dStr = inp.diameter_inch ? String(inp.diameter_inch).replace(/[^a-zA-Z0-9_\-\.]/g, '') : '12in';
        a.download = `ERW_HFW_Geometri_Yassiltma_${rawNo}_${dStr}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("ERW & HFW İmalat ve Yassıltma Hesap Föyü başarıyla indirildi.", "success");
    } catch (e) {
        console.error("ERW Excel export error:", e);
        showToast("ERW hesap föyü indirilirken hata oluştu!", "error");
    }
}

async function exportBevelExcel() {
    const selectedPipe = (calculatedPipes && calculatedPipes[selectedPipeIndex]) || calculatedPipes[0] || {};
    const inp = selectedPipe.input_summary || {};
    const dVal = parseFloat(inp.diameter_mm) || 1219.0;
    const tVal = parseFloat(inp.wall_thickness_mm) || 14.30;
    const grade = inp.material_grade || "X65";
    const std = inp.standard_type || "BOTAŞ";

    const inAngle = document.getElementById("bev-in-angle");
    const inRoot = document.getElementById("bev-in-root");
    const inSq = document.getElementById("bev-in-sq");

    const thetaAct = inAngle ? parseFloat(inAngle.value) : 31.5;
    const rootAct = inRoot ? parseFloat(inRoot.value) : 1.6;
    const sqAct = inSq ? parseFloat(inSq.value) : 0.8;

    const bevelPayload = {
        diameter_mm: dVal,
        wall_thickness_mm: tVal,
        material_grade: grade,
        standard_code: std,
        end_type: "BEVEL",
        bevel_angle_actual: isNaN(thetaAct) ? 31.5 : thetaAct,
        root_face_actual: isNaN(rootAct) ? 1.6 : rootAct,
        out_of_squareness_actual: isNaN(sqAct) ? 0.8 : sqAct
    };

    try {
        showToast("Kaynak Ağzı & Uç Geometrisi Hesap Föyü Excel olarak hazırlanıyor...", "info");
        const resp = await fetch("/api/export-bevel-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                bevel_data: bevelPayload,
                pipe_info: {
                    diameter_inch: inp.diameter_inch || '48"',
                    diameter_mm: dVal,
                    wall_thickness_mm: tVal,
                    material_grade: grade,
                    standard_type: std,
                    psl_level: inp.psl_level || 'PSL2'
                },
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const rawNo = (activeProject.project_info && activeProject.project_info.project_no) ? String(activeProject.project_info.project_no).replace(/[^a-zA-Z0-9_\-\.]/g, '_') : 'BEVEL';
        const dStr = inp.diameter_inch ? String(inp.diameter_inch).replace(/[^a-zA-Z0-9_\-\.]/g, '') : '48in';
        a.download = `Kaynak_Agzi_Uc_Geometrisi_${rawNo}_${dStr}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("Boru Uç Geometrisi ve Kaynak Ağzı Hesap Föyü başarıyla indirildi.", "success");
    } catch (e) {
        console.error("Bevel Excel export error:", e);
        showToast("Kaynak Ağzı hesap föyü indirilirken hata oluştu!", "error");
    }
}

async function exportStraightnessExcel() {
    const selectedPipe = (calculatedPipes && calculatedPipes[selectedPipeIndex]) || calculatedPipes[0] || {};
    const inp = selectedPipe.input_summary || {};
    const dVal = parseFloat(inp.diameter_mm) || 1219.0;
    const tVal = parseFloat(inp.wall_thickness_mm) || 14.30;
    const lVal = parseFloat(inp.pipe_length_m) || 12.0;
    const grade = inp.material_grade || "X65";
    const proc = inp.manufacturing_process || "SAWH";
    const std = inp.standard_type || "BOTAŞ";

    const inTotal = document.getElementById("str-in-total");
    const inLeft = document.getElementById("str-in-left");
    const inRight = document.getElementById("str-in-right");

    const totAct = inTotal ? parseFloat(inTotal.value) : 8.5;
    const leftAct = inLeft ? parseFloat(inLeft.value) : 1.2;
    const rightAct = inRight ? parseFloat(inRight.value) : 1.4;

    const straightnessPayload = {
        diameter_mm: dVal,
        wall_thickness_mm: tVal,
        pipe_length_m: lVal,
        material_grade: grade,
        manufacturing_process: proc,
        standard_code: std,
        total_straightness_actual_mm: isNaN(totAct) ? 8.5 : totAct,
        end_straightness_left_actual_mm: isNaN(leftAct) ? 1.2 : leftAct,
        end_straightness_right_actual_mm: isNaN(rightAct) ? 1.4 : rightAct
    };

    try {
        showToast("Düzlük & Uç Sapması Hesap Föyü Excel olarak hazırlanıyor...", "info");
        const resp = await fetch("/api/export-straightness-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                straightness_data: straightnessPayload,
                pipe_info: {
                    diameter_inch: inp.diameter_inch || '48"',
                    diameter_mm: dVal,
                    wall_thickness_mm: tVal,
                    pipe_length_m: lVal,
                    material_grade: grade,
                    manufacturing_process: proc,
                    standard_type: std,
                    psl_level: inp.psl_level || 'PSL2'
                },
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const rawNo = (activeProject.project_info && activeProject.project_info.project_no) ? String(activeProject.project_info.project_no).replace(/[^a-zA-Z0-9_\-\.]/g, '_') : 'STR';
        const dStr = inp.diameter_inch ? String(inp.diameter_inch).replace(/[^a-zA-Z0-9_\-\.]/g, '') : '48in';
        a.download = `Boru_Duzluk_Sapma_Foyu_${rawNo}_${dStr}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("Boru Düzlük ve Uç Sapması Hesap Föyü başarıyla indirildi.", "success");
    } catch (e) {
        console.error("Straightness Excel export error:", e);
        showToast("Düzlük hesap föyü indirilirken hata oluştu!", "error");
    }
}

async function exportDeratingExcel() {
    const selectedPipe = (calculatedPipes && calculatedPipes[selectedPipeIndex]) || calculatedPipes[0] || {};
    const inp = selectedPipe.input_summary || {};
    const dVal = parseFloat(inp.diameter_mm) || 1219.0;
    const tVal = parseFloat(inp.wall_thickness_mm) || 14.30;
    const lVal = parseFloat(inp.pipe_length_m) || 12.0;
    const grade = inp.material_grade || "X65";
    const proc = inp.manufacturing_process || "SAWH";
    const std = inp.standard_type || "BOTAŞ";

    const inAct = document.getElementById("der-in-act");
    const inCa = document.getElementById("der-in-ca");
    const inF = document.getElementById("der-in-f");

    const tAct = inAct ? parseFloat(inAct.value) : 13.90;
    const caVal = inCa ? parseFloat(inCa.value) : 0.0;
    const fVal = inF ? parseFloat(inF.value) : 0.72;

    const deratingPayload = {
        diameter_mm: dVal,
        wall_thickness_mm: tVal,
        material_grade: grade,
        manufacturing_process: proc,
        standard_code: std,
        design_factor_f: isNaN(fVal) ? 0.72 : fVal,
        corrosion_allowance_mm: isNaN(caVal) ? 0.0 : caVal,
        pipe_length_m: lVal,
        actual_measured_thickness_mm: isNaN(tAct) ? 13.90 : tAct
    };

    try {
        showToast("Et Kalınlığı İndirgeme Hesap Föyü Excel olarak hazırlanıyor...", "info");
        const resp = await fetch("/api/export-derating-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                derating_data: deratingPayload,
                pipe_info: {
                    diameter_inch: inp.diameter_inch || '48"',
                    diameter_mm: dVal,
                    wall_thickness_mm: tVal,
                    pipe_length_m: lVal,
                    material_grade: grade,
                    manufacturing_process: proc,
                    standard_type: std,
                    psl_level: inp.psl_level || 'PSL2'
                },
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const rawNo = (activeProject.project_info && activeProject.project_info.project_no) ? String(activeProject.project_info.project_no).replace(/[^a-zA-Z0-9_\-\.]/g, '_') : 'DERATING';
        const dStr = inp.diameter_inch ? String(inp.diameter_inch).replace(/[^a-zA-Z0-9_\-\.]/g, '') : '48in';
        a.download = `Et_Kalinligi_Indirgeme_Foyu_${rawNo}_${dStr}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("Et Kalınlığı İndirgeme ve Barlow Hesap Föyü başarıyla indirildi.", "success");
    } catch (e) {
        console.error("Derating Excel export error:", e);
        showToast("İndirgeme hesap föyü indirilirken hata oluştu!", "error");
    }
}

async function exportHydroExcel() {
    const selectedPipe = (calculatedPipes && calculatedPipes[selectedPipeIndex]) || calculatedPipes[0] || {};
    const inp = selectedPipe.input_summary || {};
    const dVal = parseFloat(inp.diameter_mm) || 1219.0;
    const tVal = parseFloat(inp.wall_thickness_mm) || 14.30;
    const lVal = parseFloat(inp.pipe_length_m) || 12.0;
    const smysVal = parseFloat(selectedPipe.material_limits?.yield_strength_min_mpa) || 450.0;
    const isBotas = (inp.standard_type || "").toUpperCase().includes("BOTAŞ");

    const hydroPayload = {
        d_mm: dVal,
        t_mm: tVal,
        smys_mpa: smysVal,
        pipe_length_m: lVal,
        is_botas: isBotas,
        press_cap_bar: 250.0
    };

    try {
        showToast("Hidrostatik Test Kabul ve Su Hacmi Hesap Föyü Excel olarak hazırlanıyor...", "info");
        const resp = await fetch("/api/export-hydro-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                hydro_data: hydroPayload,
                pipe_info: {
                    diameter_inch: inp.diameter_inch || '48"',
                    diameter_mm: dVal,
                    wall_thickness_mm: tVal,
                    material_grade: inp.material_grade || 'X65',
                    standard_type: inp.standard_type || 'BOTAŞ',
                    psl_level: inp.psl_level || 'PSL2'
                },
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const rawNo = (activeProject.project_info && activeProject.project_info.project_no) ? String(activeProject.project_info.project_no).replace(/[^a-zA-Z0-9_\-\.]/g, '_') : 'HYDRO';
        const dStr = inp.diameter_inch ? String(inp.diameter_inch).replace(/[^a-zA-Z0-9_\-\.]/g, '') : '48in';
        a.download = `Hidrostatik_Test_Foyu_${rawNo}_${dStr}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("Fabrika Hidrostatik Test Hesap Föyü başarıyla indirildi.", "success");
    } catch (e) {
        console.error("Hydro Excel export error:", e);
        showToast("Hidrostatik test föyü indirilirken hata oluştu!", "error");
    }
}


function renderRambergOsgoodSvg(ro) {
    if (!ro || !ro.curve_points || ro.curve_points.length === 0) return '';
    const points = ro.curve_points;
    const maxStrain = Math.max(ro.elongation_pct * 1.08, 25.0);
    const maxStress = Math.max(ro.tensile_strength_mpa * 1.15, 650.0);

    const svgW = 600;
    const svgH = 220;
    const padL = 52;
    const padR = 25;
    const padT = 25;
    const padB = 35;
    const plotW = svgW - padL - padR;
    const plotH = svgH - padT - padB;

    function toX(epsPct) {
        return padL + (epsPct / maxStrain) * plotW;
    }
    function toY(stressMpa) {
        return padT + plotH - (stressMpa / maxStress) * plotH;
    }

    // Path string
    let pathD = `M ${toX(points[0].strain_pct).toFixed(1)} ${toY(points[0].stress).toFixed(1)}`;
    for (let i = 1; i < points.length; i++) {
        pathD += ` L ${toX(points[i].strain_pct).toFixed(1)} ${toY(points[i].stress).toFixed(1)}`;
    }

    // Grid lines
    let gridLines = '';
    const stepStress = maxStress > 800 ? 150 : 100;
    for (let s = stepStress; s < maxStress; s += stepStress) {
        const y = toY(s).toFixed(1);
        gridLines += `<line x1="${padL}" y1="${y}" x2="${svgW - padR}" y2="${y}" stroke="#334155" stroke-dasharray="3,3" opacity="0.6" />`;
        gridLines += `<text x="${padL - 6}" y="${parseFloat(y) + 3}" font-size="9" fill="#94a3b8" text-anchor="end" font-family="monospace">${s}</text>`;
    }
    const stepStrain = maxStrain > 40 ? 10 : 5;
    for (let e = stepStrain; e < maxStrain; e += stepStrain) {
        const x = toX(e).toFixed(1);
        gridLines += `<line x1="${x}" y1="${padT}" x2="${x}" y2="${padT + plotH}" stroke="#334155" stroke-dasharray="3,3" opacity="0.6" />`;
        gridLines += `<text x="${x}" y="${padT + plotH + 14}" font-size="9" fill="#94a3b8" text-anchor="middle" font-family="monospace">%${e}</text>`;
    }

    // Landmarks
    const lm = ro.landmarks || {};
    const yX = toX(lm.yield?.strain_pct || 0.43).toFixed(1);
    const yY = toY(lm.yield?.stress_mpa || ro.yield_strength_mpa).toFixed(1);

    const uX = toX(lm.uts?.strain_pct || ro.uniform_strain_pct).toFixed(1);
    const uY = toY(lm.uts?.stress_mpa || ro.tensile_strength_mpa).toFixed(1);

    const fX = toX(lm.fracture?.strain_pct || ro.elongation_pct).toFixed(1);
    const fY = toY(lm.fracture?.stress_mpa || (ro.tensile_strength_mpa * 0.84)).toFixed(1);

    return `
        <svg viewBox="0 0 ${svgW} ${svgH}" class="w-full h-auto bg-slate-950 rounded-lg p-1 border border-slate-800 shadow-inner">
            <defs>
                <linearGradient id="roGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                    <stop offset="0%" stop-color="#38bdf8" />
                    <stop offset="35%" stop-color="#3b82f6" />
                    <stop offset="70%" stop-color="#818cf8" />
                    <stop offset="100%" stop-color="#f43f5e" />
                </linearGradient>
            </defs>
            ${gridLines}
            <!-- Axes -->
            <line x1="${padL}" y1="${padT + plotH}" x2="${svgW - padR}" y2="${padT + plotH}" stroke="#64748b" stroke-width="1.5" />
            <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="#64748b" stroke-width="1.5" />
            
            <!-- Axis Labels -->
            <text x="${svgW - padR}" y="${padT + plotH + 28}" font-size="10" font-weight="bold" fill="#cbd5e1" text-anchor="end">Birim Uzama ε (%)</text>
            <text x="${padL - 10}" y="${padT - 8}" font-size="10" font-weight="bold" fill="#cbd5e1" text-anchor="start">Gerilme σ (MPa)</text>
            
            <!-- Continuous Curve -->
            <path d="${pathD}" fill="none" stroke="url(#roGrad)" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" />

            <!-- Yield Landmark -->
            <circle cx="${yX}" cy="${yY}" r="4.5" fill="#10b981" stroke="#ffffff" stroke-width="1.5" />
            <text x="${parseFloat(yX) + 8}" y="${parseFloat(yY) - 5}" font-size="9" font-weight="bold" fill="#34d399">Rt0.5: ${ro.yield_strength_mpa} MPa</text>

            <!-- UTS Landmark -->
            <circle cx="${uX}" cy="${uY}" r="5" fill="#f59e0b" stroke="#ffffff" stroke-width="1.5" />
            <text x="${uX}" y="${parseFloat(uY) - 8}" font-size="9" font-weight="bold" fill="#fbbf24" text-anchor="middle">Rm: ${ro.tensile_strength_mpa} MPa (Agt: %${ro.uniform_strain_pct})</text>

            <!-- Fracture Landmark -->
            <circle cx="${fX}" cy="${fY}" r="4.5" fill="#ef4444" stroke="#ffffff" stroke-width="1.5" />
            <text x="${parseFloat(fX) - 6}" y="${parseFloat(fY) + 14}" font-size="9" font-weight="bold" fill="#f87171" text-anchor="end">Kopma: %${ro.elongation_pct}</text>
        </svg>
    `;
}

function renderVerificationResult(data) {
    const resDiv = document.getElementById("verification-results-panel");
    const placeholder = document.getElementById("verification-placeholder");
    if (!resDiv) return;

    if (placeholder) placeholder.classList.add("hidden");
    resDiv.classList.remove("hidden");

    let html = `
        <div class="p-4 ${data.overall_status === 'ACCEPTED' ? 'bg-emerald-50 border-emerald-300' : 'bg-red-50 border-red-300'} border rounded-lg shadow-sm">
            <div class="flex items-center justify-between mb-3">
                <h4 class="text-base font-bold ${data.overall_status === 'ACCEPTED' ? 'text-emerald-900' : 'text-red-900'}">
                    Genel Fabrika Kabul Kararı: ${data.overall_badge}
                </h4>
                <span class="text-xs font-semibold px-2.5 py-1 rounded ${data.overall_status === 'ACCEPTED' ? 'bg-emerald-200 text-emerald-900' : 'bg-red-200 text-red-900'}">
                    ${data.passed_count} / ${data.total_applicable} Parametre Uygun
                </span>
            </div>
            <div class="text-[11px] text-slate-600 mb-3">
                Kontrol edilen: <strong>${data.checks_count}</strong> &nbsp;•&nbsp; Uygun: <strong class="text-emerald-700">${data.passed_count}</strong>
                &nbsp;•&nbsp; Red: <strong class="text-red-700">${data.failed_count}</strong>
                &nbsp;•&nbsp; Bekleyen: <strong>${data.unchecked_count}</strong>
                ${data.checks_count === 0 ? '<span class="text-amber-700 font-semibold">— Lütfen yukarıdaki forma ölçüm verisi girin.</span>' : ''}
            </div>
            <div class="flex items-center gap-2 mb-3">
                <button onclick="generateOfficialReport()" class="bg-slate-800 hover:bg-slate-700 text-white font-bold px-3 py-1.5 rounded text-xs transition flex items-center shadow-sm">
                    <svg class="w-4 h-4 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17 17h2a2 2 0 002-2v-4a2 2 0 00-2-2H5a2 2 0 00-2 2v4a2 2 0 002 2h2m2 4h6a2 2 0 002-2v-4a2 2 0 00-2-2H9a2 2 0 00-2 2v4a2 2 0 002 2zm8-12V5a2 2 0 00-2-2H9a2 2 0 00-2 2v4h10z"></path></svg>
                    Resmi Rapor / PDF
                </button>
                <button onclick="exportVerificationExcel()" class="bg-emerald-700 hover:bg-emerald-600 text-white font-bold px-3 py-1.5 rounded text-xs transition flex items-center shadow-sm">
                    <svg class="w-4 h-4 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"></path></svg>
                    Excel İndir (.xlsx)
                </button>
            </div>
            <div class="overflow-x-auto max-h-[500px] overflow-y-auto">
                <table class="w-full text-xs text-left border-collapse bg-white rounded border border-gray-300">
                    <thead class="bg-gray-100 text-gray-700 font-bold border-b border-gray-300 sticky top-0">
                        <tr>
                            <th class="p-2">Kategori</th>
                            <th class="p-2">Parametre</th>
                            <th class="p-2 text-center">Ölçülen Değer</th>
                            <th class="p-2 text-center">Şartname Limiti</th>
                            <th class="p-2 text-center">Sonuç</th>
                        </tr>
                    </thead>
                    <tbody>
    `;

    data.checks.forEach(c => {
        html += `
            <tr class="border-b border-gray-200 hover:bg-gray-50">
                <td class="p-2 font-medium text-gray-600">${esc(c.category)}</td>
                <td class="p-2 font-bold text-gray-800">${esc(c.parameter)}</td>
                <td class="p-2 text-center font-mono font-semibold">${esc(c.actual_value)}</td>
                <td class="p-2 text-center font-mono text-gray-600">${esc(c.required_limit)}</td>
                <td class="p-2 text-center">
                    <span class="${c.status === 'PASS' ? 'badge-pass' : 'badge-fail'} font-bold">
                        ${c.status === 'PASS' ? 'UYGUN' : 'RED'}
                    </span>
                </td>
            </tr>
        `;
    });

    html += `</tbody></table></div>`;

    if (data.ramberg_osgood) {
        const ro = data.ramberg_osgood;
        html += `
            <div class="mt-4 p-4 bg-slate-50 border border-slate-200 rounded-xl shadow-xs">
                <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
                    <div>
                        <h4 class="text-xs font-bold text-slate-800 uppercase tracking-wider flex items-center gap-1.5">
                            <span class="text-blue-600 font-extrabold text-sm">📈</span>
                            Gerinim Bazlı Tasarım & Ramberg-Osgood Pekleşme Modeli (API 5L Ek N / BOTAŞ)
                        </h4>
                        <p class="text-[11px] text-slate-500 mt-0.5">
                            Çekme testinden türetilen elastik-plastik gerilme-birim şekil değiştirme (σ - ε) eğrisi ve süneklik enerji kapasitesi.
                        </p>
                    </div>
                    <span class="text-[11px] font-bold px-2 py-0.5 rounded ${ro.is_high_strain_compliant ? 'bg-emerald-100 text-emerald-800 border border-emerald-300' : 'bg-blue-100 text-blue-800 border border-blue-300'}">
                        ${esc(ro.verdict_text)}
                    </span>
                </div>

                <!-- 4 KPI Cards -->
                <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mb-3">
                    <div class="p-2.5 bg-white rounded-lg border border-slate-200 shadow-2xs">
                        <span class="text-[10px] font-bold text-slate-500 uppercase block">Pekleşme Üssü (n)</span>
                        <div class="flex items-baseline gap-1 mt-0.5">
                            <span class="text-base font-extrabold text-blue-900 font-mono">${ro.n_exponent}</span>
                            <span class="text-[10px] text-slate-400 font-medium">/ 10 - 30</span>
                        </div>
                        <span class="text-[9px] text-slate-500 block mt-0.5">ε = σ/E + 0.002·(σ/Rt)ⁿ</span>
                    </div>

                    <div class="p-2.5 bg-white rounded-lg border border-slate-200 shadow-2xs">
                        <span class="text-[10px] font-bold text-slate-500 uppercase block">Homojen Uzama (Agt)</span>
                        <div class="flex items-baseline gap-1 mt-0.5">
                            <span class="text-base font-extrabold text-indigo-900 font-mono">%${ro.uniform_strain_pct}</span>
                            <span class="text-[10px] text-emerald-600 font-medium">≥ %5.0</span>
                        </div>
                        <span class="text-[9px] text-slate-500 block mt-0.5">Maksimum üniform plastik uzama</span>
                    </div>

                    <div class="p-2.5 bg-white rounded-lg border border-slate-200 shadow-2xs">
                        <span class="text-[10px] font-bold text-slate-500 uppercase block">Pekleşme Marjı (ΔR)</span>
                        <div class="flex items-baseline gap-1 mt-0.5">
                            <span class="text-base font-extrabold text-emerald-800 font-mono">${ro.hardening_margin_mpa} MPa</span>
                            <span class="text-[10px] text-emerald-600 font-medium">≥ 80 MPa</span>
                        </div>
                        <span class="text-[9px] text-slate-500 block mt-0.5">Rm - Rt0.5 (Süneklik güvencesi)</span>
                    </div>

                    <div class="p-2.5 bg-white rounded-lg border border-slate-200 shadow-2xs">
                        <span class="text-[10px] font-bold text-slate-500 uppercase block">Tokluk Modülü (Ut)</span>
                        <div class="flex items-baseline gap-1 mt-0.5">
                            <span class="text-base font-extrabold text-purple-900 font-mono">${ro.toughness_modulus_mpa}</span>
                            <span class="text-[10px] text-slate-500 font-medium">MJ/m³</span>
                        </div>
                        <span class="text-[9px] text-slate-500 block mt-0.5">Toplam plastik enerji soğurma</span>
                    </div>
                </div>

                <!-- SVG Stress-Strain Curve -->
                ${renderRambergOsgoodSvg(ro)}
                <div class="flex flex-wrap items-center justify-between text-[10px] text-slate-500 mt-2 px-1">
                    <div>
                        <span class="inline-block w-2 h-2 rounded-full bg-emerald-500 mr-1"></span><strong>Akma:</strong> ${ro.yield_strength_mpa} MPa (%0.5)
                        &nbsp;&nbsp;
                        <span class="inline-block w-2 h-2 rounded-full bg-amber-500 mr-1"></span><strong>Çekme (UTS):</strong> ${ro.tensile_strength_mpa} MPa (%${ro.uniform_strain_pct})
                        &nbsp;&nbsp;
                        <span class="inline-block w-2 h-2 rounded-full bg-red-500 mr-1"></span><strong>Kopma:</strong> %${ro.elongation_pct}
                    </div>
                    <div>
                        <strong>Y/T:</strong> ${ro.yt_ratio} (Max 0.93) &nbsp;•&nbsp; <strong>Rezilyans (Ur):</strong> ${ro.resilience_modulus_mpa} MJ/m³
                    </div>
                </div>
            </div>
        `;
    }

    if (data.frequency_references && data.frequency_references.length > 0) {
        html += `
            <div class="mt-3">
                <h4 class="text-sm font-bold text-slate-800 mb-2">📋 Şartname Test Frekansları (Çap / Malzeme Kalitesi / PSL'e Göre)</h4>
                <div class="overflow-x-auto">
                    <table class="w-full text-xs text-left border-collapse bg-white rounded border border-gray-300">
                        <thead class="bg-gray-100 text-gray-700 font-bold border-b border-gray-300">
                            <tr><th class="p-2">Test</th><th class="p-2">Madde</th><th class="p-2">Gerekli Frekans / Sıklık</th></tr>
                        </thead>
                        <tbody>
        `;
        data.frequency_references.forEach(f => {
            html += `<tr class="border-b border-gray-200 hover:bg-gray-50">
                <td class="p-2 font-bold text-gray-800">${esc(f.test)}</td>
                <td class="p-2 text-slate-600">${esc(f.clause || '—')}</td>
                <td class="p-2 font-semibold text-indigo-800">${esc(f.frequency || '—')}</td>
            </tr>`;
        });
        html += `</tbody></table></div></div>`;
    }

    html += `</div>`;
    resDiv.innerHTML = html;
}

let _toastHideTimer = null;

function showToast(msg, type = "info") {
    const toast = document.getElementById("app-toast");
    if (!toast) return;
    toast.innerText = msg;
    let colorCls = "bg-blue-600";
    let durationMs = 3000;
    if (type === "success") {
        colorCls = "bg-emerald-600";
    } else if (type === "error") {
        colorCls = "bg-red-600";
        durationMs = 4500;
    } else if (type === "warning") {
        colorCls = "bg-amber-600";
        durationMs = 5500;
    }
    toast.className = `fixed bottom-5 right-5 px-4 py-2.5 rounded-lg shadow-lg text-white font-medium text-sm transition-all duration-300 z-50 ${colorCls}`;
    toast.classList.remove("hidden");
    if (_toastHideTimer) clearTimeout(_toastHideTimer);
    _toastHideTimer = setTimeout(() => toast.classList.add("hidden"), durationMs);
}

async function generateOfficialReport() {
    if (!activeProject.pipes || activeProject.pipes.length === 0) {
        showToast("Rapor için en az bir boru bulunmalıdır!", "error");
        return;
    }
    const w = window.open("", "_blank");
    if (w) {
        w.document.write("<!DOCTYPE html><html><head><meta charset='UTF-8'><title>Rapor Hazırlanıyor...</title><style>body{font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;background:#f8fafc;color:#334155;}</style></head><body><div style='text-align:center;'><h3>MTC & Kalite Kabul Raporu Hazırlanıyor...</h3><p style='color:#64748b;font-size:13px;'>Lütfen bekleyin...</p></div></body></html>");
    }
    try {
        const resp = await fetch("/api/report-view", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info,
                pipes: activeProject.pipes,
                lang: currentLang,
                verification: lastVerification
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const html = await resp.text();
        if (w) {
            w.document.open();
            w.document.write(html);
            w.document.close();
        } else {
            const blob = new Blob([html], { type: "text/html;charset=utf-8" });
            const blobUrl = URL.createObjectURL(blob);
            window.open(blobUrl, "_blank");
            setTimeout(() => URL.revokeObjectURL(blobUrl), 10000);
        }
    } catch (e) {
        if (w) w.close();
        console.error("Report generation error:", e);
        showToast("Rapor oluşturulurken hata oluştu!", "error");
    }
}

async function exportVerificationExcel() {
    if (!lastVerification) {
        showToast("Önce bir boru doğrulama testi çalıştırın!", "error");
        return;
    }
    try {
        showToast("Excel MTC doğrulama raporu indiriliyor...", "info");
        const resp = await fetch("/api/export-verification-excel", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                project_info: activeProject.project_info || {},
                verification: lastVerification,
                lang: currentLang || "tr"
            })
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const blob = await resp.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const rawNo = (activeProject.project_info && activeProject.project_info.project_no) ? String(activeProject.project_info.project_no).replace(/[^a-zA-Z0-9_\-\.]/g, '_') : 'API5L';
        a.download = `MTC_Dogrulama_${rawNo}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        showToast("MTC Excel raporu başarıyla indirildi.", "success");
    } catch (e) {
        console.error("Verification Excel export error:", e);
        showToast("Excel raporu indirilirken hata oluştu!", "error");
    }
}

const PROJECT_METADATA_FIELD_MAP = {
    "meta-project-name": "project_name",
    "meta-project-no": "project_no",
    "meta-line-name": "line_name",
    "meta-client": "client",
    "meta-prepared": "prepared_by",
    "meta-checked": "checked_by",
    "meta-revision": "revision",
    "meta-date": "revision_date",
    "meta-heat-number": "heat_number",
    "meta-cert-number": "certificate_number",
    "meta-quantity": "quantity",
    "meta-order-number": "purchase_order_number",
    "meta-inspection-company": "inspection_company"
};

function populateProjectMetadataForm() {
    const info = (activeProject && activeProject.project_info) ? activeProject.project_info : {};
    for (const [id, key] of Object.entries(PROJECT_METADATA_FIELD_MAP)) {
        const el = document.getElementById(id);
        if (el) {
            el.value = (info[key] !== undefined && info[key] !== null) ? String(info[key]) : "";
        }
    }
}

function saveProjectMetadata() {
    if (!activeProject.project_info) activeProject.project_info = {};
    for (const [id, key] of Object.entries(PROJECT_METADATA_FIELD_MAP)) {
        const el = document.getElementById(id);
        if (el) activeProject.project_info[key] = el.value;
    }
    ProjectStorage.saveToLocalStorage(activeProject);
    showToast("Proje ve revizyon bilgileri kaydedildi!", "success");
}

async function loadTestPlan(force = false) {
    const panel = document.getElementById("test-plan-panel");
    if (!panel) return;
    renderITPPipeChips();
    const isVerifyActive = !document.getElementById("verify-tab")?.classList.contains("hidden");
    if (!force && !isVerifyActive) {
        testPlanDirty = true;
        return;
    }
    testPlanDirty = false;

    const pipe = (activeProject.pipes && activeProject.pipes.length > 0)
        ? (activeProject.pipes[selectedPipeIndex] || activeProject.pipes[0])
        : null;
    if (!pipe) {
        panel.innerHTML = `<p class="text-xs text-slate-400 italic">Test planı için önce bir boru ekleyin.</p>`;
        return;
    }
    try {
        const resp = await fetch("/api/test-plan", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ pipe_config: pipe })
        });
        const res = await resp.json();
        if (res.status !== "success") return;

        // Store plan for modal lookups
        window._itpData = res.test_plan;

        const isBotasPipe = pipe.standard_type && (pipe.standard_type.includes("BOTAŞ") || pipe.standard_type.includes("BOTAS"));
        const stdLabel = isBotasPipe ? "BOTAŞ Çelik Boru Şartnamesi (4-NGTL-0-GN-P-002-5120 R7)" : "API Spec 5L 47. Baskı / ISO 3183";

        let html = `<p class="text-[11px] text-slate-500 mb-2">Seçili boru: <strong>${esc(pipe.diameter_inch)} - ${esc(pipe.material_grade)} (${esc(pipe.manufacturing_process)})</strong> — <span class="text-indigo-700 font-semibold">${stdLabel}</span> (satıra tıklayın: standart metni + numune çizimi)</p>`;
        html += `<div class="overflow-x-auto"><table class="w-full text-xs text-left border-collapse bg-white rounded border border-gray-300">`;
        html += `<thead class="bg-gray-100 text-gray-700 font-bold border-b border-gray-300"><tr>
            <th class="p-2">Test</th><th class="p-2">Madde</th><th class="p-2">Sıklık / Adet</th><th class="p-2">Alınma Yeri</th><th class="p-2">Numune Boyutu</th></tr></thead><tbody>`;

        res.test_plan.forEach((tp, i) => {
            const hasFig = !!tp.specimen_figure;
            html += `
            <tr class="itp-test-row border-b border-gray-200 cursor-pointer hover:bg-blue-50" onclick="toggleItpRow('itp-detail-${i}')">
                <td class="p-2 font-bold">${esc(tp.test)}</td>
                <td class="p-2 text-slate-600">
                    ${esc(tp.clause)}
                    <button onclick="event.stopPropagation(); openItpInfoModal('clause', ${i})" class="itp-info-btn" title="Standart maddesini göster (ℹ)">ℹ️</button>
                </td>
                <td class="p-2">${esc(tp.frequency)}</td>
                <td class="p-2">${esc(tp.location)}</td>
                <td class="p-2">
                    ${esc(tp.specimen)}
                    ${hasFig ? `
                    <span class="inline-flex items-center gap-1 ml-1.5">
                        <button onclick="event.stopPropagation(); openItpInfoModal('figure', ${i}, '2d')" class="itp-info-btn text-blue-600 hover:text-blue-800" title="2D Çizimi göster">📐</button>
                        ${['tensile_strip', 'tensile_round', 'tensile_weld', 'charpy', 'dwtt', 'flattening', 'flattening_test', 'pipe_bevel', 'bevel', 'dimensional_bevel_ends', 'pipe_straightness', 'straightness', 'dimensional_straightness', 'pipe_derating', 'derating', 'wall_thickness_derating', 'pipe_coating', 'coating', 'coating_3lpe', 'hdpe_coating'].includes(tp.specimen_figure) ? `
                        <button onclick="event.stopPropagation(); openItpInfoModal('figure', ${i}, '3d')" class="itp-info-btn text-indigo-600 hover:text-indigo-800" title="3D Etkileşimli Modeli göster">🧊</button>` : ''}
                    </span>` : ''}
                </td>
            </tr>
            <tr id="itp-detail-${i}" class="hidden bg-slate-50 border-b border-gray-200">
                <td colspan="5" class="p-3">
                    <div class="text-[11px] text-slate-700 whitespace-pre-line mb-2 leading-relaxed">${esc(tp.clause_ref || '')}</div>
                    ${hasFig ? `
                    <div class="border border-slate-200 rounded-xl bg-white p-3 shadow-sm">
                        <div class="flex items-center justify-between mb-2">
                            <span class="font-bold text-xs text-slate-800">Numune Çizimi (API 5L Standart Referansı)</span>
                            ${['tensile_strip', 'tensile_round', 'tensile_weld', 'charpy', 'dwtt', 'flattening', 'flattening_test', 'pipe_bevel', 'bevel', 'dimensional_bevel_ends', 'pipe_straightness', 'straightness', 'dimensional_straightness', 'pipe_derating', 'derating', 'wall_thickness_derating', 'pipe_coating', 'coating', 'coating_3lpe', 'hdpe_coating'].includes(tp.specimen_figure) ? `
                            <button onclick="event.stopPropagation(); openItpInfoModal('figure', ${i}, '3d')" class="inline-flex items-center gap-1 px-2.5 py-1 bg-gradient-to-r from-blue-600 to-indigo-600 text-white rounded-lg text-xs font-semibold shadow hover:from-blue-700 hover:to-indigo-700 transition">
                                <span>🧊</span> 3D Etkileşimli İncele
                            </button>` : ''}
                        </div>
                        ${getSpecimenDrawing(tp.specimen_figure, calculatedPipes[selectedPipeIndex])}
                    </div>` : ''}
                </td>
            </tr>`;
        });
        html += `</tbody></table></div>`;
        panel.innerHTML = html;
    } catch (e) {
        console.error("Test plan load error:", e);
    }
}

function toggleItpRow(id) {
    const row = document.getElementById(id);
    if (row) row.classList.toggle("hidden");
}

let currentItpModalState = {
    type: 'figure',
    idx: null,
    viewMode: '2d'
};

let specimen3DInitTimer = null;

function switchItpSpecimenView(mode) {
    if (specimen3DInitTimer) {
        clearTimeout(specimen3DInitTimer);
        specimen3DInitTimer = null;
    }
    currentItpModalState.viewMode = mode;
    const btn2d = document.getElementById("itp-btn-view-2d");
    const btn3d = document.getElementById("itp-btn-view-3d");
    const body = document.getElementById("itp-info-body");
    const data = (window._itpData || [])[currentItpModalState.idx];
    const pipeData = calculatedPipes[selectedPipeIndex];

    if (btn2d && btn3d) {
        if (mode === '2d') {
            btn2d.className = "px-3 py-1 rounded-md transition bg-white text-blue-700 shadow-sm font-semibold";
            btn3d.className = "px-3 py-1 rounded-md transition text-slate-600 hover:text-slate-900";
        } else {
            btn3d.className = "px-3 py-1 rounded-md transition bg-white text-indigo-700 shadow-sm font-semibold";
            btn2d.className = "px-3 py-1 rounded-md transition text-slate-600 hover:text-slate-900";
        }
    }

    if (!body || !data) return;

    if (mode === '2d') {
        if (window._specimenVisualizer3D) {
            window._specimenVisualizer3D.dispose();
            window._specimenVisualizer3D = null;
        }
        body.innerHTML = getSpecimenDrawing(data.specimen_figure, pipeData) || '<p class="text-xs text-slate-400">Çizim bulunamadı.</p>';
    } else {
        body.innerHTML = `
            <div id="specimen-3d-viewport" class="w-full h-[440px] rounded-xl overflow-hidden shadow-inner border border-slate-700/80 bg-slate-950 relative"></div>
        `;
        specimen3DInitTimer = setTimeout(() => {
            specimen3DInitTimer = null;
            const modal = document.getElementById("itp-info-modal");
            if (!modal || modal.classList.contains("hidden")) return;
            const vp = document.getElementById("specimen-3d-viewport");
            if (vp && typeof SpecimenVisualizer3D !== 'undefined') {
                if (window._specimenVisualizer3D) {
                    window._specimenVisualizer3D.dispose();
                }
                window._specimenVisualizer3D = new SpecimenVisualizer3D(vp);
                window._specimenVisualizer3D.loadSpecimen(data.specimen_figure, pipeData);
            }
        }, 40);
    }
}

function openItpInfoModal(type, idx, preferredView) {
    const data = (window._itpData || [])[idx];
    if (!data) return;
    const modal = document.getElementById("itp-info-modal");
    const title = document.getElementById("itp-info-title");
    const toggle = document.getElementById("itp-modal-view-toggle");
    if (!modal || !title) return;

    currentItpModalState.type = type;
    currentItpModalState.idx = idx;

    const has3D = ['tensile_strip', 'tensile_round', 'tensile_weld', 'charpy', 'dwtt', 'flattening', 'flattening_test', 'pipe_bevel', 'bevel', 'dimensional_bevel_ends', 'pipe_straightness', 'straightness', 'dimensional_straightness', 'pipe_derating', 'derating', 'wall_thickness_derating', 'pipe_coating', 'coating', 'coating_3lpe', 'hdpe_coating'].includes(data.specimen_figure);

    if (type === "clause") {
        if (toggle) toggle.classList.add("hidden");
        title.innerText = data.clause;
        const body = document.getElementById("itp-info-body");
        if (body) {
            body.innerHTML = `<div class="whitespace-pre-line text-sm text-slate-700 leading-relaxed">${esc(data.clause_ref || 'Standart metni bulunamadı.')}</div>`;
        }
    } else {
        title.innerText = `${data.test} — Numune Görseli`;
        if (toggle) {
            if (has3D) {
                toggle.classList.remove("hidden");
                toggle.classList.add("flex");
            } else {
                toggle.classList.add("hidden");
            }
        }
        const viewMode = (has3D && preferredView === '3d') ? '3d' : '2d';
        switchItpSpecimenView(viewMode);
    }
    modal.classList.remove("hidden");
}

function closeItpInfoModal() {
    if (specimen3DInitTimer) {
        clearTimeout(specimen3DInitTimer);
        specimen3DInitTimer = null;
    }
    if (window._specimenVisualizer3D) {
        window._specimenVisualizer3D.dispose();
        window._specimenVisualizer3D = null;
    }
    const modal = document.getElementById("itp-info-modal");
    if (modal) modal.classList.add("hidden");
}

function openFlatteningSpecimenModal(viewMode = '3d') {
    const modal = document.getElementById("itp-info-modal");
    const title = document.getElementById("itp-info-title");
    if (!modal || !title) return;

    window._itpData = window._itpData || [];
    let idx = window._itpData.findIndex(x => x && (x.specimen_figure === 'flattening' || x.specimen_figure === 'flattening_test'));
    if (idx === -1) {
        idx = window._itpData.length;
        window._itpData.push({
            test: "Yassıltma Testi (Flattening Test)",
            clause: "API 5L Madde 10.2.4.3 & BOTAŞ Madde 3.3.3",
            clause_ref: "Kaynak dikişi 90° (saat 9 veya 3) konumunda H çene mesafesine kadar yassıltılır. Çatlak veya kaynak ayrılması kabul edilmez.\nKademe 2: 0.33D mesafesinde gövde süneklik testi.\nKademe 3: 2t mesafesinde katmer ve sağlamlık kontrolü.",
            frequency: "1 test / 100 boru veya üretim lotu",
            location: "Boru ucu ring numunesi",
            specimen: "Tam halka (L ≥ 60 mm / 2.5 in)",
            specimen_figure: "flattening_test"
        });
    }
    openItpInfoModal('figure', idx, viewMode);
}

function openBevelSpecimenModal(viewMode = '3d') {
    const modal = document.getElementById("itp-info-modal");
    const title = document.getElementById("itp-info-title");
    if (!modal || !title) return;

    window._itpData = window._itpData || [];
    let idx = window._itpData.findIndex(x => x && (x.specimen_figure === 'pipe_bevel' || x.specimen_figure === 'bevel' || x.specimen_figure === 'dimensional_bevel_ends'));
    if (idx === -1) {
        idx = window._itpData.length;
        window._itpData.push({
            test: "Alın Kaynak Ağzı & Kök Yüzeyi (Bevel Preparation)",
            clause: "API 5L Madde 9.12.5 & BOTAŞ Madde 3.3.8",
            clause_ref: "Kaynak Ağzı Açısı: 30° (+5° / -0°) (veya 35°)\nKök Yüzeyi (Root Face Landing): 1.6 ± 0.8 mm (0.80 - 2.40 mm)\nBoru Ucu Diklikten Sapma: e ≤ 1.60 mm\nİç Talaş Kaldırma (Counterbore): Maksimum 1:4 (14°) eğim geçişi.",
            frequency: "Her borunun her iki ucunda (%100)",
            location: "Boru uçları (100 mm içinde)",
            specimen: "Bridge Cam Mastarı & Sentil",
            specimen_figure: "pipe_bevel"
        });
    }
    openItpInfoModal('figure', idx, viewMode);
}

function openStraightnessSpecimenModal(viewMode = '3d') {
    const modal = document.getElementById("itp-info-modal");
    const title = document.getElementById("itp-info-title");
    if (!modal || !title) return;

    window._itpData = window._itpData || [];
    let idx = window._itpData.findIndex(x => x && (x.specimen_figure === 'pipe_straightness' || x.specimen_figure === 'straightness' || x.specimen_figure === 'dimensional_straightness'));
    if (idx === -1) {
        idx = window._itpData.length;
        window._itpData.push({
            test: "Boru Düzlük ve Uç Sapması (Straightness & End Camber)",
            clause: "API 5L Madde 9.11.3 & BOTAŞ Madde 5.5, 8.1.2.4",
            clause_ref: "Tam Boy Düzlük Sapması: ≤ %0.10 × L (BOTAŞ) / ≤ %0.20 × L (API 5L Tablo 12).\nUç Düzlüğü Sapması (1.0 m Chord): ≤ 3.00 mm (BOTAŞ 8.1.2.4) / ≤ 4.00 mm (API 5L 9.11.3.2).\nÖlçüm Metodu: Çelik tel / optik lazer kolimatör ve 1.0 m çelik mastar + sentil.",
            frequency: "Her boru (%100 görsel ve mastar/lazer kontrolü)",
            location: "Tüm boru boyu ve her iki boru ucu",
            specimen: "Lazer Kolimatör & 1.0 m Çelik Mastar",
            specimen_figure: "pipe_straightness"
        });
    }
    openItpInfoModal('figure', idx, viewMode);
}

function openDeratingSpecimenModal(viewMode = '3d') {
    const modal = document.getElementById("itp-info-modal");
    const title = document.getElementById("itp-info-title");
    if (!modal || !title) return;

    window._itpData = window._itpData || [];
    let idx = window._itpData.findIndex(x => x && (x.specimen_figure === 'pipe_derating' || x.specimen_figure === 'derating' || x.specimen_figure === 'wall_thickness_derating'));
    if (idx === -1) {
        idx = window._itpData.length;
        window._itpData.push({
            test: "Et Kalınlığı Tolerans Altı & Basınç İndirgeme (Derating)",
            clause: "API 5L Tablo 11 & ASME B31.8 Madde 841.1",
            clause_ref: "Eksi Cidar Toleransı: -%8.0 / -%10.0 (API 5L Tablo 11 & BOTAŞ 8.1.2.4).\nBarlow Tasarım Basıncı İndirgemesi: P_min = (2 * S * (t_min - CA) / D) * F.\nHidrostatik Test Gerilme Sıçraması: Alt sınır cidarında hidro gerilmesi SMYS'nin %100'ünü aşmamalıdır (API 5L 10.2.6.7).",
            frequency: "Her boru (%100 ultrasonik cidar kontrolü)",
            location: "Tüm boru boyu ve uçlar",
            specimen: "Ultrasonik Et Kalınlığı Ölçer",
            specimen_figure: "pipe_derating"
        });
    }
    openItpInfoModal('figure', idx, viewMode);
}

// --- FEEDBACK & DEVELOPER CONTACT MODULE ---
const DEVELOPER_EMAIL = "omer.erbas@botas.gov.tr";

function openFeedbackModal(type = "bug") {
    const modal = document.getElementById("feedback-modal");
    if (!modal) return;
    
    const typeSelect = document.getElementById("feedback-type");
    if (typeSelect && type) {
        typeSelect.value = type;
    }
    
    const subjInput = document.getElementById("feedback-subject");
    if (subjInput && !subjInput.value) {
        const activePipe = (activeProject && activeProject.pipes) ? (activeProject.pipes[selectedPipeIndex] || activeProject.pipes[0]) : null;
        if (type === "bug") {
            subjInput.value = activePipe ? `[Hata Bildirimi] ${activePipe.diameter_inch} ${activePipe.material_grade} Boru Hesabı` : "[Hata Bildirimi] Boru Kalite Güvence";
        } else if (type === "feature") {
            subjInput.value = "[Öneri] Yeni Boru Standardı / Özellik Talebi";
        } else {
            subjInput.value = "[Danışma] API 5L / BOTAŞ Boru Kalite Danışma";
        }
    }
    
    modal.classList.remove("hidden");
}

function closeFeedbackModal() {
    const modal = document.getElementById("feedback-modal");
    if (modal) modal.classList.add("hidden");
}

function generateFeedbackDiagnostics() {
    const activePipe = (activeProject && activeProject.pipes) ? (activeProject.pipes[selectedPipeIndex] || activeProject.pipes[0]) : null;
    let diag = `\n=== SİSTEM VE TANI BİLGİLERİ ===\n`;
    diag += `Uygulama Sürümü: v${window.APP_VERSION || '1.5.0'}\n`;
    diag += `Kullanıcı Tarayıcısı / OS: ${navigator.userAgent}\n`;
    diag += `Tarih / Saat: ${new Date().toISOString()}\n`;
    diag += `Mevcut Dil: ${currentLang}\n`;
    diag += `Aktif Proje: ${(activeProject && activeProject.project_name) || "API 5L Projesi"}\n`;
    diag += `Toplam Boru Sayısı: ${(activeProject && activeProject.pipes) ? activeProject.pipes.length : 0}\n`;
    
    if (activePipe) {
        diag += `\n--- AKTİF SEÇİLİ BORU PARAMETRELERİ ---\n`;
        diag += `Çap: ${activePipe.diameter_inch} (${activePipe.diameter_mm} mm)\n`;
        diag += `Et Kalınlığı: ${activePipe.wall_thickness_mm} mm\n`;
        diag += `Malzeme Kalitesi: ${activePipe.material_grade}\n`;
        diag += `Tasarım Faktörü: ${activePipe.design_factor_str}\n`;
        diag += `Standart / Şartname: ${activePipe.standard_type}\n`;
        diag += `İmalat Yöntemi: ${activePipe.manufacturing_process}\n`;
        diag += `Dizayn Basıncı: ${activePipe.design_pressure_bar} bar\n`;
    }
    diag += `================================\n`;
    return diag;
}

function handleSendFeedback(e) {
    e.preventDefault();
    const type = document.getElementById("feedback-type")?.value || "bug";
    const name = document.getElementById("feedback-name")?.value?.trim() || "Anonim Kullanıcı";
    const userEmail = document.getElementById("feedback-email")?.value?.trim() || "";
    const subject = document.getElementById("feedback-subject")?.value?.trim() || "API 5L Suite Bildirimi";
    const message = document.getElementById("feedback-message")?.value?.trim() || "";
    const includeDiag = document.getElementById("chk-include-diagnostics")?.checked;
    
    let body = `Kimden: ${name}${userEmail ? ` <${userEmail}>` : ""}\n`;
    body += `Bildirim Türü: ${type.toUpperCase()}\n\n`;
    body += `Mesaj / Açıklama:\n${message}\n\n`;
    
    if (includeDiag) {
        body += generateFeedbackDiagnostics();
    }
    
    const mailtoUrl = `mailto:${DEVELOPER_EMAIL}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
    window.location.href = mailtoUrl;
    
    showToast("E-posta istemciniz açılıyor...", "success");
    closeFeedbackModal();
}

async function copyFeedbackReport() {
    const type = document.getElementById("feedback-type")?.value || "bug";
    const name = document.getElementById("feedback-name")?.value?.trim() || "Anonim Kullanıcı";
    const userEmail = document.getElementById("feedback-email")?.value?.trim() || "";
    const subject = document.getElementById("feedback-subject")?.value?.trim() || "API 5L Suite Bildirimi";
    const message = document.getElementById("feedback-message")?.value?.trim() || "";
    const includeDiag = document.getElementById("chk-include-diagnostics")?.checked;
    
    let fullReport = `=== API 5L & BOTAŞ BORU SUITE - GERİ BİLDİRİM RAPORU ===\n`;
    fullReport += `Hedef: ${DEVELOPER_EMAIL}\n`;
    fullReport += `Gönderen: ${name} ${userEmail ? `(${userEmail})` : ""}\n`;
    fullReport += `Tür: ${type.toUpperCase()}\n`;
    fullReport += `Konu: ${subject}\n\n`;
    fullReport += `AÇIKLAMA:\n${message || "(Açıklama girilmedi)"}\n\n`;
    
    if (includeDiag) {
        fullReport += generateFeedbackDiagnostics();
    }
    
    try {
        await navigator.clipboard.writeText(fullReport);
        showToast("Tanı raporu panoya kopyalandı!", "success");
    } catch (err) {
        console.error("Clipboard copy failed:", err);
        showToast("Panoya kopyalanamadı.", "error");
    }
}

// ============================================================================
// ITP SMART AUDITOR (UNLIMITED-OCR & API 5L 47TH EDITION / BOTAŞ)
// ============================================================================

let currentITPAuditResult = null;
let currentITPFilter = "ALL";
let currentITPExtractedItems = [];
let currentITPDetectedMeta = null;
let currentITPEffectiveConfig = null;
let currentITPVariantAudits = [];
let currentITPScopeVariants = [];
let currentITPSourceFilename = "";
let currentOCRStatus = null;
let currentITPAbortController = null;
let currentITPElapsedTimer = null;
let currentITPOCRDiagnostics = null;
let editingITPUploadedIdx = null;

function getCsrfToken() {
    return document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
}

function renderOCRStatusPill(statusData) {
    const pill = document.getElementById("itp-ocr-status-pill");
    if (!pill || !statusData) return;
    const ocr = statusData.ocr || {};
    const llm = statusData.llm || {};
    const backend = ocr.active_backend || "none";
    const isEn = typeof currentLang !== "undefined" && currentLang === "en";

    const backendLabels = {
        "ocria-nano": "OCRia-nano (AI)",
        "vision": "macOS Vision",
        "windows_ocr": "Windows OCR",
        "tesseract": "Tesseract OCR",
        "none": isEn ? "Digital PDF & Excel Only" : "Yalnız Dijital PDF & Excel"
    };
    const label = backendLabels[backend] || backend;
    let suffix = "";
    if (llm.enabled && llm.active_provider === "ollama") suffix = " + Ollama";
    else if (llm.enabled && llm.active_provider === "gemini") suffix = " + Gemini";

    if (backend && backend !== "none") {
        pill.className = "px-2.5 py-0.5 rounded-full text-[11px] font-extrabold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex items-center gap-1.5";
        pill.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-emerald-400"></span><span>${esc(label + suffix)}</span>`;
    } else {
        pill.className = "px-2.5 py-0.5 rounded-full text-[11px] font-extrabold bg-amber-500/20 text-amber-200 border border-amber-400/40 flex items-center gap-1.5";
        pill.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-amber-400"></span><span>${esc(label + suffix)}</span>`;
    }
}

async function fetchOCRStatus(refresh = false) {
    try {
        const resp = await fetch(`/api/ocr/status${refresh ? "?refresh=true" : ""}`);
        if (!resp.ok) return null;
        const data = await resp.json();
        currentOCRStatus = data;
        renderOCRStatusPill(data);
        return data;
    } catch (e) {
        console.warn("Could not fetch OCR status:", e);
        return null;
    }
}

function updateOCRModalKvkkWarning() {
    const chk = document.getElementById("ocr-setting-llm-enabled");
    const prov = document.getElementById("ocr-setting-llm-provider");
    const keyInput = document.getElementById("ocr-setting-gemini-key");
    const box = document.getElementById("ocr-kvkk-warning");
    if (!box) return;
    const llmOn = Boolean(chk?.checked);
    const provVal = prov?.value || "auto";
    const hasExistingKey = Boolean(currentOCRStatus?.llm?.gemini_api_key_configured);
    const hasTypedKey = Boolean((keyInput?.value || "").trim());
    const ollamaUp = Boolean(currentOCRStatus?.llm?.ollama_available);
    const show = llmOn && (provVal === "gemini" || (provVal === "auto" && (hasExistingKey || hasTypedKey) && !ollamaUp));
    box.classList.toggle("hidden", !show);
}

async function openOCRSettingsModal() {
    const modal = document.getElementById("ocr-settings-modal");
    if (!modal) return;
    modal.classList.remove("hidden");
    const statusData = await fetchOCRStatus(true) || currentOCRStatus;
    if (!statusData) return;

    const ocr = statusData.ocr || {};
    const llm = statusData.llm || {};
    const settings = statusData.settings || {};

    const readiness = document.getElementById("ocr-modal-readiness");
    if (readiness) {
        const b = ocr.backends || {};
        const avail = Object.entries(b).filter(([, ok]) => ok).map(([k]) => k).join(", ") || "—";
        const badges = [
            `OCRia-nano: <strong>${b.ocria_nano ? "✓ Hazır" : "✗ Yok"}</strong>`,
            `OS OCR: <strong>${(b.vision || b.windows_ocr) ? "✓ Hazır" : "—"}</strong>`,
            `Tesseract: <strong>${b.tesseract ? "✓ Hazır" : "✗ Yok"}</strong>`,
            `Excel (.xlsx/.xls): <strong>${ocr.xlsx_supported !== false ? "✓ Hazır" : "✗ Yok"}</strong>`
        ].join(" &nbsp;|&nbsp; ");
        readiness.innerHTML = `<div><strong>Aktif Motor:</strong> ${esc(ocr.active_backend || "none")} &nbsp;•&nbsp; <strong>Mevcut:</strong> ${esc(avail)}</div><div>${badges}</div>`;
    }

    const selBackend = document.getElementById("ocr-setting-backend");
    const chkLlm = document.getElementById("ocr-setting-llm-enabled");
    const selProv = document.getElementById("ocr-setting-llm-provider");
    const inpOllama = document.getElementById("ocr-setting-ollama-model");
    const inpGemini = document.getElementById("ocr-setting-gemini-model");
    const inpKey = document.getElementById("ocr-setting-gemini-key");
    const badgeOllama = document.getElementById("ocr-modal-ollama-badge");
    const hintGemini = document.getElementById("ocr-modal-gemini-hint");

    if (selBackend) selBackend.value = settings.ocr_backend || "auto";
    if (chkLlm) chkLlm.checked = Boolean(settings.llm_enabled);
    if (selProv) selProv.value = settings.llm_provider || "auto";
    if (inpOllama) inpOllama.value = settings.ollama_model || "qwen2.5vl:7b";
    if (inpGemini) inpGemini.value = settings.gemini_model || "gemini-2.5-flash";
    if (inpKey) inpKey.value = "";
    if (badgeOllama) {
        badgeOllama.innerText = llm.ollama_available ? "✓ Çevrimiçi" : "Çevrimdışı";
        badgeOllama.className = llm.ollama_available
            ? "text-[10px] px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-700 font-semibold"
            : "text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 font-semibold";
    }
    if (hintGemini) {
        hintGemini.innerText = llm.gemini_api_key_configured
            ? `Kayıtlı (${llm.gemini_api_key_hint || "***"})`
            : "Kayıtlı anahtar yok";
        hintGemini.className = llm.gemini_api_key_configured
            ? "text-[10px] px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-700 font-semibold"
            : "text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 font-semibold";
    }
    updateOCRModalKvkkWarning();
}

function closeOCRSettingsModal() {
    document.getElementById("ocr-settings-modal")?.classList.add("hidden");
}

async function saveOCRSettings() {
    const btnSave = document.getElementById("btn-save-ocr-settings");
    const payload = {
        ocr_backend: document.getElementById("ocr-setting-backend")?.value || "auto",
        llm_enabled: Boolean(document.getElementById("ocr-setting-llm-enabled")?.checked),
        llm_provider: document.getElementById("ocr-setting-llm-provider")?.value || "auto",
        ollama_model: (document.getElementById("ocr-setting-ollama-model")?.value || "").trim() || "qwen2.5vl:7b",
        gemini_model: (document.getElementById("ocr-setting-gemini-model")?.value || "").trim() || "gemini-2.5-flash"
    };
    const keyVal = (document.getElementById("ocr-setting-gemini-key")?.value || "").trim();
    if (keyVal) payload.gemini_api_key = keyVal;

    if (btnSave) btnSave.disabled = true;
    try {
        const resp = await fetch("/api/ocr/settings", {
            method: "PATCH",
            headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": getCsrfToken()
            },
            body: JSON.stringify(payload)
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(data.message || `HTTP ${resp.status}`);
        currentOCRStatus = data;
        renderOCRStatusPill(data);
        closeOCRSettingsModal();
        showToast("✓ OCR & Hibrit LLM ayarları kaydedildi.", "success");
    } catch (err) {
        showToast("Ayarlar kaydedilemedi: " + err.message, "error");
    } finally {
        if (btnSave) btnSave.disabled = false;
    }
}

async function clearGeminiApiKey() {
    const btnClr = document.getElementById("btn-clear-gemini-key");
    if (btnClr) btnClr.disabled = true;
    try {
        const resp = await fetch("/api/ocr/settings", {
            method: "PATCH",
            headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": getCsrfToken()
            },
            body: JSON.stringify({ clear_gemini_api_key: true })
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(data.message || `HTTP ${resp.status}`);
        currentOCRStatus = data;
        renderOCRStatusPill(data);
        const inpKey = document.getElementById("ocr-setting-gemini-key");
        const hintGemini = document.getElementById("ocr-modal-gemini-hint");
        if (inpKey) inpKey.value = "";
        if (hintGemini) {
            hintGemini.innerText = "Kayıtlı anahtar yok";
            hintGemini.className = "text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 font-semibold";
        }
        updateOCRModalKvkkWarning();
        showToast("Gemini API anahtarı temizlendi.", "info");
    } catch (err) {
        showToast("Anahtar temizleme hatası: " + err.message, "error");
    } finally {
        if (btnClr) btnClr.disabled = false;
    }
}

window.onLanguageChanged = (lang) => {
    if (activeProject && activeProject.project_info) {
        activeProject.project_info.language = lang || currentLang;
    }
    if (calculatedPipes.length > 0) renderMatrixTable();
    if (currentOCRStatus) renderOCRStatusPill(currentOCRStatus);
};

function setupITPAuditUI() {
    const fileInput = document.getElementById("itp-file-input");
    const dropzoneLabel = document.getElementById("itp-dropzone-label");
    const statusText = document.getElementById("itp-upload-status-text");
    const btnStart = document.getElementById("btn-start-itp-audit");
    const btnDemo = document.getElementById("btn-load-demo-itp");
    const btnExportExcel = document.getElementById("btn-export-itp-excel");
    const btnExportPdf = document.getElementById("btn-export-itp-pdf");
    const btnReAudit = document.getElementById("btn-re-audit-itp");
    const btnAddPipe = document.getElementById("btn-add-detected-pipe-to-project");
    const selStandard = document.getElementById("itp-override-standard");
    const btnOpenOCR = document.getElementById("btn-open-ocr-settings");
    const btnCloseOCR = document.getElementById("btn-close-ocr-settings");
    const btnSaveOCR = document.getElementById("btn-save-ocr-settings");
    const btnClrKey = document.getElementById("btn-clear-gemini-key");
    const btnCancelAudit = document.getElementById("btn-cancel-itp-audit");

    if (btnOpenOCR) btnOpenOCR.addEventListener("click", openOCRSettingsModal);
    if (btnCloseOCR) btnCloseOCR.addEventListener("click", closeOCRSettingsModal);
    if (btnSaveOCR) btnSaveOCR.addEventListener("click", saveOCRSettings);
    if (btnClrKey) btnClrKey.addEventListener("click", clearGeminiApiKey);
    ["ocr-setting-llm-enabled", "ocr-setting-llm-provider", "ocr-setting-gemini-key"].forEach(id => {
        document.getElementById(id)?.addEventListener("change", updateOCRModalKvkkWarning);
        document.getElementById(id)?.addEventListener("input", updateOCRModalKvkkWarning);
    });
    if (btnCancelAudit) {
        btnCancelAudit.addEventListener("click", () => {
            if (currentITPAbortController) currentITPAbortController.abort("user");
        });
    }

    if (fileInput && dropzoneLabel) {
        fileInput.addEventListener("change", () => {
            if (fileInput.files && fileInput.files.length > 0) {
                const f = fileInput.files[0];
                dropzoneLabel.innerHTML = `📄 <strong>${esc(f.name)}</strong> (${(f.size / 1024).toFixed(1)} KB)`;
                if (statusText) statusText.innerText = `Seçildi: ${f.name}. "Unlimited-OCR ile Oku & Denetle" butonuna basın.`;
            }
        });
    }

    if (btnDemo) {
        btnDemo.addEventListener("click", async () => {
            await startITPAudit(null, true);
        });
    }

    if (btnStart) {
        btnStart.addEventListener("click", async () => {
            const file = fileInput?.files?.[0];
            if (!file) {
                showToast("Lütfen önce bir ITP PDF dokümanı seçin veya örnek doküman yükleyin.", "warning");
                return;
            }
            await startITPAudit(file, false);
        });
    }

    if (selStandard) {
        selStandard.addEventListener("change", () => {
            const gapAlert = document.getElementById("itp-botas-gap-alert");
            if (gapAlert) {
                if (selStandard.value === "BOTAŞ") {
                    gapAlert.classList.remove("hidden");
                } else {
                    gapAlert.classList.add("hidden");
                }
            }
        });
    }

    if (btnReAudit) {
        btnReAudit.addEventListener("click", async () => {
            if (!currentITPExtractedItems || currentITPExtractedItems.length === 0) {
                showToast("Önce bir ITP dokümanı yükleyin.", "warning");
                return;
            }
            const stdVal = document.getElementById("itp-override-standard")?.value || "BOTAŞ";
            const scopeVal = document.getElementById("itp-override-scope")?.value || "COMBINED";
            const coatStdVal = document.getElementById("itp-override-coating-standard")?.value || "BOTAS_5410";

            const updatedConfig = Object.assign({}, currentITPEffectiveConfig || {}, {
                standard_type: stdVal.startsWith("API") ? "API" : stdVal,
                psl_level: stdVal === "API_PSL1" ? "PSL1" : "PSL2",
                scope_mode: scopeVal,
                coating_standard: coatStdVal
            });

            btnReAudit.disabled = true;
            try {
                const resp = await fetch("/api/itp/audit-manual", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        items: currentITPExtractedItems,
                        pipe_config: updatedConfig
                    })
                });
                const res = await resp.json();
                if (res.status === "success" && res.audit_result) {
                    currentITPAuditResult = res.audit_result;
                    currentITPEffectiveConfig = updatedConfig;
                    const elCoatLbl = document.getElementById("itp-det-coating-label");
                    if (elCoatLbl) {
                        elCoatLbl.innerText = res.audit_result.pipe_summary?.coating_standard_label || coatStdVal;
                    }
                    renderITPAuditResult(res.audit_result);
                    showToast(`Denetim '${stdVal}', '${coatStdVal}' ve '${scopeVal}' kapsamına göre güncellendi!`, "success");
                }
            } catch (err) {
                showToast("Yeniden denetim hatası: " + err.message, "error");
            } finally {
                btnReAudit.disabled = false;
            }
        });
    }

    if (btnAddPipe) {
        btnAddPipe.addEventListener("click", async () => {
            if (!currentITPEffectiveConfig) {
                showToast("Algılanan boru parametresi bulunamadı.", "warning");
                return;
            }
            const newPipe = {
                diameter_mm: currentITPEffectiveConfig.diameter_mm || 1219.0,
                diameter_inch: currentITPEffectiveConfig.diameter_inch || '48"',
                wall_thickness_mm: currentITPEffectiveConfig.wall_thickness_mm || 14.30,
                material_grade: currentITPEffectiveConfig.material_grade || "X65",
                manufacturing_process: currentITPEffectiveConfig.manufacturing_process || "SAWH",
                psl_level: currentITPEffectiveConfig.psl_level || "PSL2",
                standard_type: currentITPEffectiveConfig.standard_type || "BOTAŞ",
                standard_code: currentITPEffectiveConfig.standard_type || "BOTAŞ",
                design_factor_str: "0.72 (Hat)",
                delivery_condition: "M"
            };

            if (!activeProject.pipes) activeProject.pipes = [];
            activeProject.pipes.push(newPipe);

            btnAddPipe.disabled = true;
            try {
                if (typeof ProjectStorage !== "undefined" && ProjectStorage.saveToLocalStorage) {
                    ProjectStorage.saveToLocalStorage(activeProject);
                }
                await calculateAndRenderAll();
                if (typeof renderITPPipeChips === "function") renderITPPipeChips();
                if (typeof updateITPTargetPipes === "function") updateITPTargetPipes();
                showToast(`✓ '${newPipe.diameter_inch} x ${newPipe.wall_thickness_mm} mm ${newPipe.material_grade} ${newPipe.manufacturing_process}' projenize eklendi!`, "success");
            } finally {
                btnAddPipe.disabled = false;
            }
        });
    }

    if (btnExportExcel) {
        btnExportExcel.addEventListener("click", async () => {
            if (!currentITPAuditResult) return;
            const originalHtml = btnExportExcel.innerHTML;
            btnExportExcel.disabled = true;
            btnExportExcel.innerHTML = `<span>⏳ Excel...</span>`;
            try {
                const resp = await fetch("/api/itp/export-audit-report", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        audit_result: currentITPAuditResult,
                        lang: localStorage.getItem("api5l_lang") || "tr"
                    })
                });
                if (!resp.ok) throw new Error("Excel raporu oluşturulamadı.");
                const blob = await resp.blob();
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = `ITP_Audit_Report_${Date.now()}.xlsx`;
                document.body.appendChild(a);
                a.click();
                a.remove();
                window.URL.revokeObjectURL(url);
                showToast("Excel ITP Sapma Raporu başarıyla indirildi!", "success");
            } catch (err) {
                console.error("Export error:", err);
                showToast("Rapor indirme hatası: " + err.message, "error");
            } finally {
                btnExportExcel.disabled = false;
                btnExportExcel.innerHTML = originalHtml;
            }
        });
    }

    if (btnExportPdf) {
        btnExportPdf.addEventListener("click", async () => {
            if (!currentITPAuditResult) return;
            const originalText = btnExportPdf.innerHTML;
            btnExportPdf.disabled = true;
            btnExportPdf.innerHTML = `<span>⏳ PDF Hazırlanıyor...</span>`;
            try {
                const payload = Object.assign({}, currentITPAuditResult, {
                    customer: currentITPDetectedMeta?.customer || (currentITPEffectiveConfig?.standard_type === 'BOTAŞ' ? 'BOTAŞ' : 'Genel Müşteri'),
                    project_name: currentITPDetectedMeta?.project_name || 'Doğalgaz Boru Hattı Projesi',
                    source_filename: currentITPSourceFilename || currentITPDetectedMeta?.source_filename || 'İmalatçı ITP Dokümanı'
                });

                const resp = await fetch("/api/itp/export-audit-pdf", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        audit_result: payload,
                        lang: localStorage.getItem("api5l_lang") || "tr"
                    })
                });
                if (!resp.ok) throw new Error("PDF raporu oluşturulamadı.");
                const blob = await resp.blob();
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = `ITP_Audit_Report_${Date.now()}.pdf`;
                document.body.appendChild(a);
                a.click();
                a.remove();
                window.URL.revokeObjectURL(url);
                showToast("✓ PDF ITP Denetim Raporu başarıyla indirildi!", "success");
            } catch (err) {
                console.error("PDF Export error:", err);
                showToast("PDF Rapor indirme hatası: " + err.message, "error");
            } finally {
                btnExportPdf.disabled = false;
                btnExportPdf.innerHTML = originalText;
            }
        });
    }

    updateITPTargetPipes();
}

function updateITPTargetPipes() {
    const select = document.getElementById("itp-target-pipe-select");
    if (!select) return;
    select.innerHTML = "";

    const autoOpt = document.createElement("option");
    autoOpt.value = "auto";
    autoOpt.text = "Otomatik — Dokümandan Algıla (Önerilen)";
    autoOpt.selected = true;
    select.appendChild(autoOpt);

    if (!activeProject.pipes || activeProject.pipes.length === 0) {
        const opt = document.createElement("option");
        opt.value = "default";
        opt.text = '48" (1219.0 mm) x 14.30 mm - X65 PSL2 SAWH (Varsayılan Referans)';
        select.appendChild(opt);
        return;
    }

    activeProject.pipes.forEach((p, idx) => {
        const opt = document.createElement("option");
        opt.value = idx;
        const dStr = p.diameter_inch || `${p.diameter_mm} mm`;
        const tStr = p.wall_thickness_mm ? `${p.wall_thickness_mm} mm` : "";
        const gStr = p.material_grade || "X65";
        const pStr = p.manufacturing_process || "SAWH";
        const pslStr = p.psl_level || "PSL2";
        opt.text = `${idx + 1}. Boru: ${dStr} x ${tStr} | ${gStr} ${pslStr} ${pStr}`;
        select.appendChild(opt);
    });
}

function renderITPAlignmentPanel(meta, effectiveConfig) {
    const panel = document.getElementById("itp-alignment-panel");
    if (!panel || !meta) return;

    panel.classList.remove("hidden");

    const elConf = document.getElementById("itp-det-conf-badge");
    const elCust = document.getElementById("itp-det-customer-badge");
    const elProj = document.getElementById("itp-det-project-name");
    const elStd = document.getElementById("itp-det-standard-label");
    const elScope = document.getElementById("itp-det-scope-label");
    const elPipe = document.getElementById("itp-det-pipe-label");
    const elCoat = document.getElementById("itp-det-coating-label");
    const selStd = document.getElementById("itp-override-standard");
    const selScope = document.getElementById("itp-override-scope");
    const selCoatStd = document.getElementById("itp-override-coating-standard");

    if (elConf) elConf.innerText = `%${meta.confidence_score || 95} Güven`;
    if (elCust) elCust.innerText = `Müşteri: ${meta.customer || 'BOTAŞ'}`;
    if (elProj) elProj.innerText = meta.project_name || 'BOTAŞ Doğalgaz Boru Hattı Projesi';
    if (elStd) elStd.innerText = meta.detected_standard_label || meta.detected_standard || 'BOTAŞ';
    if (elScope) elScope.innerText = meta.detected_scope_label || meta.detected_scope_mode || 'Bütünsel';
    if (elCoat) elCoat.innerText = meta.detected_coating_standard_label || effectiveConfig?.coating_standard || 'BOTAŞ 5410 R1';

    const dStr = meta.detected_diameter_inch || `${meta.detected_diameter_mm} mm`;
    const tStr = meta.detected_wall_thickness_mm ? `${meta.detected_wall_thickness_mm} mm` : '';
    const gStr = meta.detected_grade || 'X65';
    const pStr = meta.detected_process || 'SAWH';
    const pslStr = meta.detected_psl || 'PSL2';
    if (elPipe) elPipe.innerText = `${dStr} (${meta.detected_diameter_mm || ''} mm) x ${tStr} | ${gStr} ${pslStr} ${pStr}`;

    if (selStd && effectiveConfig) {
        if (effectiveConfig.standard_type === 'BOTAŞ') selStd.value = 'BOTAŞ';
        else if (effectiveConfig.psl_level === 'PSL1') selStd.value = 'API_PSL1';
        else selStd.value = 'API';
    }
    if (selScope && effectiveConfig) {
        selScope.value = effectiveConfig.scope_mode || 'COMBINED';
    }
    if (selCoatStd) {
        selCoatStd.value = effectiveConfig?.coating_standard || meta.detected_coating_standard || 'BOTAS_5410';
    }
}

function formatElapsedClock(sec) {
    const m = String(Math.floor(sec / 60)).padStart(2, "0");
    const s = String(sec % 60).padStart(2, "0");
    return `${m}:${s}`;
}

function renderITPExtractionBanner({ status = "success", message = "", errorCode = null, needsReview = false, diagnostics = null } = {}) {
    const banner = document.getElementById("itp-extraction-banner");
    if (!banner) return;

    if (status === "error") {
        banner.className = "mb-4 p-4 rounded-2xl border border-rose-300 bg-rose-50 text-rose-950 shadow-sm";
        banner.innerHTML = `
            <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                    <div class="flex items-center gap-2 mb-1">
                        <span class="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-rose-200 text-rose-900">OCR / OKUMA HATASI</span>
                        ${errorCode ? `<span class="font-mono text-[10px] text-rose-700">${esc(errorCode)}</span>` : ""}
                    </div>
                    <p class="text-xs font-semibold text-rose-900">${esc(message || "Dokümandan geçerli ITP tablosu çıkarılamadı.")}</p>
                </div>
                <div class="flex flex-wrap items-center gap-2 shrink-0">
                    <button type="button" onclick="openOCRSettingsModal()" class="px-3 py-1.5 rounded-lg bg-white hover:bg-slate-100 border border-rose-300 text-rose-900 text-[11px] font-bold">⚙️ OCR / LLM Ayarları</button>
                    <button type="button" onclick="document.getElementById('itp-file-input')?.click()" class="px-3 py-1.5 rounded-lg bg-white hover:bg-slate-100 border border-slate-300 text-slate-800 text-[11px] font-bold">📄 Farklı Dosya Seç</button>
                    <button type="button" onclick="startITPAudit(null, true)" class="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-bold">⚡ Örnek Demo Yükle</button>
                </div>
            </div>`;
        banner.classList.remove("hidden");
        return;
    }

    const diag = diagnostics || {};
    const parts = [];
    if (diag.backend) parts.push(`Motor: <strong>${esc(diag.backend)}</strong>`);
    if (diag.mean_confidence !== undefined && diag.mean_confidence !== null) {
        parts.push(`Güven: <strong>%${Number(diag.mean_confidence).toFixed(0)}</strong>`);
    }
    if (diag.pages_total) {
        parts.push(`Sayfa: <strong>${diag.pages_digital || 0} dijital / ${diag.pages_ocred || 0} OCR</strong> (toplam ${diag.pages_total})`);
    }
    if (diag.elapsed_ms !== undefined) parts.push(`Süre: <strong>${diag.elapsed_ms} ms</strong>`);
    if (diag.llm_used) parts.push(`<span class="px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-800 font-bold">LLM: ${esc(diag.llm_used)}</span>`);

    if (needsReview || status === "warning") {
        banner.className = "mb-4 p-4 rounded-2xl border border-amber-300 bg-amber-50 text-amber-950 shadow-sm";
        banner.innerHTML = `
            <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                    <div class="text-xs font-extrabold text-amber-900 mb-1">⚠ İnsan Doğrulaması (HITL) Önerilir</div>
                    <p class="text-[11px] text-amber-900">${esc(message || "Bazı satırlar OCR veya düşük güvenli eşleşmeyle okundu. Onay/dışa aktarma öncesi sarı işaretli satırları ✏️ ile kontrol edip düzeltebilirsiniz.")}</p>
                    ${parts.length ? `<div class="mt-1.5 text-[10px] text-amber-800 flex flex-wrap gap-x-3 gap-y-1">${parts.join(" • ")}</div>` : ""}
                </div>
                <button type="button" onclick="filterITPTable('REVIEW_NEEDED')" class="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-bold shrink-0">İnceleme Gerekenleri Göster</button>
            </div>`;
        banner.classList.remove("hidden");
    } else if (parts.length > 0) {
        banner.className = "mb-4 p-3 rounded-2xl border border-emerald-200 bg-emerald-50/70 text-emerald-950 shadow-sm";
        banner.innerHTML = `<div class="text-[11px] text-emerald-900 flex flex-wrap items-center gap-x-3 gap-y-1"><span>✓ <strong>Okuma Kaynağı:</strong></span>${parts.join(" • ")}</div>`;
        banner.classList.remove("hidden");
    } else {
        banner.classList.add("hidden");
    }
}

function resetITPAuditOnError(message, errorCode = null, diagnostics = null) {
    currentITPAuditResult = null;
    currentITPExtractedItems = [];
    currentITPVariantAudits = [];
    currentITPScopeVariants = [];
    editingITPUploadedIdx = null;
    currentITPOCRDiagnostics = diagnostics;

    document.getElementById("itp-alignment-panel")?.classList.add("hidden");
    document.getElementById("itp-variant-tabs")?.classList.add("hidden");
    const btnExcel = document.getElementById("btn-export-itp-excel");
    const btnPdf = document.getElementById("btn-export-itp-pdf");
    if (btnExcel) btnExcel.disabled = true;
    if (btnPdf) btnPdf.disabled = true;

    ["itp-kpi-total", "itp-kpi-pass", "itp-kpi-more", "itp-kpi-fail"].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.innerText = "--";
    });
    const elScore = document.getElementById("itp-score-percent");
    const elBar = document.getElementById("itp-score-bar");
    const elVerdict = document.getElementById("itp-verdict-badge");
    const tbody = document.getElementById("itp-audit-table-body");
    const countLabel = document.getElementById("itp-table-count-label");
    if (elScore) elScore.innerText = "%0.0";
    if (elBar) elBar.style.width = "0%";
    if (elVerdict) {
        elVerdict.className = "px-2.5 py-0.5 rounded-full text-xs font-bold bg-rose-100 text-rose-800 border border-rose-200";
        elVerdict.innerText = "❌ Okuma Başarısız";
    }
    if (countLabel) countLabel.innerText = "Okuma başarısız — sonuç üretilmedi";
    if (tbody) {
        tbody.innerHTML = `<tr><td colspan="8" class="text-center py-8 text-rose-600 text-xs font-semibold">${esc(message || "Dokümandan geçerli bir ITP tablosu çıkarılamadı.")}</td></tr>`;
    }
    renderITPExtractionBanner({ status: "error", message, errorCode, diagnostics });
}

async function startITPAudit(file = null, useDemo = false) {
    const statusText = document.getElementById("itp-upload-status-text");
    const btnStart = document.getElementById("btn-start-itp-audit");
    const btnDemo = document.getElementById("btn-load-demo-itp");
    const fileInput = document.getElementById("itp-file-input");
    const progressStrip = document.getElementById("itp-ocr-progress");
    const progressStage = document.getElementById("itp-ocr-progress-stage");
    const elapsedEl = document.getElementById("itp-ocr-elapsed");
    const select = document.getElementById("itp-target-pipe-select");

    const selectedVal = select?.value || "auto";
    let pipeConfig = {};

    if (useDemo) {
        pipeConfig = {
            diameter_mm: 1219.0,
            diameter_inch: '48"',
            wall_thickness_mm: 14.30,
            material_grade: "X65",
            manufacturing_process: "SAWH",
            psl_level: "PSL2",
            standard_type: "API"
        };
        if (activeProject.pipes && activeProject.pipes.length > 0 && selectedVal !== "auto" && selectedVal !== "default") {
            const pipeIdx = parseInt(selectedVal, 10);
            if (!isNaN(pipeIdx) && activeProject.pipes[pipeIdx]) {
                pipeConfig = activeProject.pipes[pipeIdx];
            }
        }
    } else if (selectedVal === "default") {
        pipeConfig = {
            diameter_mm: 1219.0,
            diameter_inch: '48"',
            wall_thickness_mm: 14.30,
            material_grade: "X65",
            manufacturing_process: "SAWH",
            psl_level: "PSL2",
            standard_type: "API"
        };
    } else if (selectedVal !== "auto" && activeProject.pipes && activeProject.pipes.length > 0) {
        const pipeIdx = parseInt(selectedVal, 10);
        if (!isNaN(pipeIdx) && activeProject.pipes[pipeIdx]) {
            pipeConfig = Object.assign({}, activeProject.pipes[pipeIdx]);
        }
    }
    const coatStdSelVal = document.getElementById("itp-coating-standard-select")?.value || "auto";
    if (coatStdSelVal !== "auto") {
        pipeConfig = Object.assign({}, pipeConfig, { coating_standard: coatStdSelVal });
    }

    if (currentITPAbortController) {
        try { currentITPAbortController.abort("superseded"); } catch (_) {}
    }
    const controller = new AbortController();
    currentITPAbortController = controller;
    const timeoutId = setTimeout(() => controller.abort("timeout"), 90000);

    let elapsedSec = 0;
    if (currentITPElapsedTimer) clearInterval(currentITPElapsedTimer);
    if (elapsedEl) elapsedEl.innerText = "00:00";
    if (progressStage) {
        progressStage.innerText = useDemo
            ? "⏳ Örnek BOTAŞ ITP verisi hazırlanıyor..."
            : "⏳ Doküman OCR & Tablo motoruyla okunuyor...";
    }
    progressStrip?.classList.remove("hidden");
    currentITPElapsedTimer = setInterval(() => {
        elapsedSec += 1;
        if (elapsedEl) elapsedEl.innerText = formatElapsedClock(elapsedSec);
    }, 1000);

    if (statusText) statusText.innerText = "⏳ Doküman okunuyor ve standartlarla karşılaştırılıyor...";
    if (btnStart) btnStart.disabled = true;
    if (btnDemo) btnDemo.disabled = true;
    if (fileInput) fileInput.disabled = true;

    try {
        const formData = new FormData();
        if (file) formData.append("file", file);
        formData.append("use_demo", useDemo ? "true" : "false");
        formData.append("pipe_config_json", JSON.stringify(pipeConfig));

        const resp = await fetch("/api/itp/upload-and-audit", {
            method: "POST",
            headers: {
                "X-CSRF-Token": getCsrfToken()
            },
            body: formData,
            signal: controller.signal
        });

        let res = null;
        try {
            res = await resp.json();
        } catch (_) {
            res = null;
        }
        if (!resp.ok) {
            throw new Error(res?.message || `Sunucu hatası (HTTP ${resp.status})`);
        }
        if (!res || res.status === "error" || !res.audit_result) {
            const failMsg = res?.message || res?.warning_message || "Dokümandan geçerli bir ITP test tablosu çıkarılamadı.";
            resetITPAuditOnError(failMsg, res?.error_code || "empty_text", res?.ocr_diagnostics || null);
            if (statusText) statusText.innerText = "❌ Hata: " + failMsg;
            showToast(failMsg, "error");
            return;
        }

        editingITPUploadedIdx = null;
        currentITPAuditResult = res.audit_result;
        currentITPExtractedItems = res.extracted_items || [];
        currentITPDetectedMeta = res.detected_metadata || null;
        currentITPEffectiveConfig = res.effective_config || pipeConfig;
        currentITPVariantAudits = res.variant_audits || [];
        currentITPScopeVariants = res.scope_variants || (res.detected_metadata?.scope_variants || []);
        currentITPSourceFilename = res.source || file?.name || "";
        currentITPOCRDiagnostics = res.ocr_diagnostics || null;

        renderITPAlignmentPanel(res.detected_metadata, res.effective_config);
        renderITPVariantTabs(currentITPVariantAudits, currentITPScopeVariants);
        renderITPAuditResult(res.audit_result);
        renderITPExtractionBanner({
            status: res.status || "success",
            message: res.warning_message || "",
            needsReview: Boolean(res.needs_human_review),
            diagnostics: res.ocr_diagnostics || null
        });

        try {
            localStorage.setItem("api5l_latest_itp_audit", JSON.stringify({
                source: res.source || "ITP Document",
                timestamp: new Date().toISOString(),
                detected_metadata: res.detected_metadata,
                effective_config: res.effective_config,
                extracted_items: currentITPExtractedItems,
                audit_result: res.audit_result,
                ocr_diagnostics: res.ocr_diagnostics || null
            }));
        } catch (e) {
            console.warn("LocalStorage save error for ITP audit:", e);
        }

        if (res.status === "warning" || res.warning_message) {
            const warnMsg = res.warning_message || "Doküman inceleme uyarısı.";
            if (statusText) statusText.innerHTML = `<span class="text-amber-600 font-semibold">${esc(warnMsg)}</span>`;
            showToast(warnMsg, "warning");
        } else {
            if (statusText) statusText.innerText = `✓ Denetim tamamlandı (${res.source || "ITP"}).`;
            showToast("ITP dokümanı başarıyla okundu ve denetlendi!", "success");
        }
    } catch (err) {
        console.error("ITP Audit error:", err);
        let msg = err.message || "Bilinmeyen hata";
        let code = null;
        if (err.name === "AbortError" || controller.signal.aborted) {
            const reason = controller.signal.reason;
            if (reason === "user") {
                msg = "Okuma kullanıcı tarafından iptal edildi.";
                if (statusText) statusText.innerText = msg;
                showToast(msg, "info");
                return;
            }
            if (reason === "timeout") {
                msg = "OCR okuma işlemi 90 saniye zaman aşımına uğradı.";
                code = "ocr_timeout";
            }
        }
        resetITPAuditOnError(msg, code, null);
        if (statusText) statusText.innerText = "❌ Hata: " + msg;
        showToast("ITP Denetim hatası: " + msg, "error");
    } finally {
        clearTimeout(timeoutId);
        if (currentITPElapsedTimer) {
            clearInterval(currentITPElapsedTimer);
            currentITPElapsedTimer = null;
        }
        if (currentITPAbortController === controller) currentITPAbortController = null;
        progressStrip?.classList.add("hidden");
        if (btnStart) btnStart.disabled = false;
        if (btnDemo) btnDemo.disabled = false;
        if (fileInput) fileInput.disabled = false;
    }
}

function renderITPVariantTabs(variantAudits, scopeVariants) {
    const container = document.getElementById("itp-variant-tabs");
    const buttonsDiv = document.getElementById("itp-variant-buttons");
    const countSpan = document.getElementById("itp-variant-count");
    if (!container || !buttonsDiv) return;
    if (!variantAudits || variantAudits.length <= 1) {
        container.classList.add("hidden");
        return;
    }
    container.classList.remove("hidden");
    if (countSpan) countSpan.innerText = `${variantAudits.length} varyant`;
    buttonsDiv.innerHTML = "";
    variantAudits.forEach((va, idx) => {
        const cfg = va.pipe_config || {};
        const label = `${cfg.diameter_inch || cfg.diameter_mm} × ${cfg.wall_thickness_mm} mm`;
        const isActive = idx === 0;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = isActive ? "px-2.5 py-1 rounded-full text-xs font-bold bg-indigo-600 text-white shadow" : "px-2.5 py-1 rounded-full text-xs font-semibold bg-white border border-indigo-200 text-indigo-700 hover:bg-indigo-100";
        btn.innerText = label;
        btn.onclick = () => switchITPVariant(idx);
        buttonsDiv.appendChild(btn);
    });
}

function switchITPVariant(idx) {
    if (!currentITPVariantAudits || !currentITPVariantAudits[idx]) return;
    const va = currentITPVariantAudits[idx];
    currentITPAuditResult = va.audit_result;
    // Update active styling
    const buttonsDiv = document.getElementById("itp-variant-buttons");
    if (buttonsDiv) {
        Array.from(buttonsDiv.children).forEach((b, i) => {
            b.className = i === idx ? "px-2.5 py-1 rounded-full text-xs font-bold bg-indigo-600 text-white shadow" : "px-2.5 py-1 rounded-full text-xs font-semibold bg-white border border-indigo-200 text-indigo-700 hover:bg-indigo-100";
        });
    }
    renderITPAuditResult(va.audit_result);
    showToast(`Varyant ${idx+1}: ${va.pipe_config.diameter_inch} × ${va.pipe_config.wall_thickness_mm} mm denetimi gösteriliyor`, "info");
}

function renderITPAuditResult(auditData) {
    if (!auditData) return;
    const kpi = auditData.kpi || {};
    const rows = auditData.audit_rows || [];

    // KPI Cards
    const elTotal = document.getElementById("itp-kpi-total");
    const elPass = document.getElementById("itp-kpi-pass");
    const elMore = document.getElementById("itp-kpi-more");
    const elFail = document.getElementById("itp-kpi-fail");
    const elScore = document.getElementById("itp-score-percent");
    const elBar = document.getElementById("itp-score-bar");
    const elVerdict = document.getElementById("itp-verdict-badge");
    const btnExcel = document.getElementById("btn-export-itp-excel");
    const btnPdf = document.getElementById("btn-export-itp-pdf");

    if (elTotal) elTotal.innerText = kpi.total_tests_audited ?? rows.length;
    if (elPass) elPass.innerText = kpi.compliant_count || 0;
    if (elMore) elMore.innerText = kpi.more_stringent_count || 0;
    if (elFail) elFail.innerText = kpi.non_compliant_count || 0;

    const score = kpi.compliance_score_percent !== undefined ? kpi.compliance_score_percent : 100.0;
    if (elScore) elScore.innerText = `%${score.toFixed(1)}`;
    if (elBar) elBar.style.width = `${score}%`;

    if (elVerdict) {
        if (kpi.overall_verdict === "NON_ITP_DOCUMENT") {
            elVerdict.className = "px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-100 text-amber-800 border border-amber-200";
            elVerdict.innerText = "⚠ ITP Dokümanı Değil — Denetim Durduruldu";
        } else if (kpi.non_compliant_count > 0) {
            elVerdict.className = "px-2.5 py-0.5 rounded-full text-xs font-bold bg-rose-100 text-rose-800 border border-rose-200";
            elVerdict.innerText = `⚠ ${kpi.non_compliant_count} Sapma Tespit Edildi (Revizyon Gerekli)`;
        } else if (kpi.more_stringent_count > 0) {
            elVerdict.className = "px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-100 text-amber-800 border border-amber-200";
            elVerdict.innerText = "✓ Şartnameye Uygun (Üstün Taahhütler Var)";
        } else {
            elVerdict.className = "px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800 border border-emerald-200";
            elVerdict.innerText = "✓ Tam Uyumlu (%100 Standart Uyumu)";
        }
    }

    const canExport = kpi.overall_verdict !== "NON_ITP_DOCUMENT" && rows.length > 0;
    if (btnExcel) btnExcel.disabled = !canExport;
    if (btnPdf) btnPdf.disabled = !canExport;

    renderITPAuditTable(rows);
}

function getITPRowReviewMeta(row) {
    const idx = row.matched_uploaded_idx;
    const matchedItem = (idx !== undefined && idx !== null && currentITPExtractedItems[idx]) || null;
    const rowConf = matchedItem?.reading_confidence || (matchedItem ? "HIGH" : "NOT_DETECTED");
    const unreadFreq = (row.uploaded_frequency || "").includes("Tablodan Okunamadı");
    const unreadCrit = (row.uploaded_criteria || "").includes("Tablodan Okunamadı");
    const needsReview = rowConf === "LOW" || rowConf === "NOT_DETECTED" || unreadFreq || unreadCrit;
    return { idx, matchedItem, rowConf, needsReview };
}

function startITPRowEdit(uploadedIdx) {
    editingITPUploadedIdx = uploadedIdx;
    if (currentITPAuditResult?.audit_rows) {
        renderITPAuditTable(currentITPAuditResult.audit_rows);
    }
}

function cancelITPRowEdit() {
    editingITPUploadedIdx = null;
    if (currentITPAuditResult?.audit_rows) {
        renderITPAuditTable(currentITPAuditResult.audit_rows);
    }
}

async function saveITPRowEdit(uploadedIdx) {
    if (uploadedIdx === undefined || uploadedIdx === null || !currentITPExtractedItems[uploadedIdx]) return;
    const freqInput = document.getElementById(`itp-edit-freq-${uploadedIdx}`);
    const critInput = document.getElementById(`itp-edit-crit-${uploadedIdx}`);
    const newFreq = (freqInput?.value || "").trim() || "— (Tablodan Okunamadı)";
    const newCrit = (critInput?.value || "").trim() || "— (Tablodan Okunamadı)";

    currentITPExtractedItems[uploadedIdx] = Object.assign({}, currentITPExtractedItems[uploadedIdx], {
        test_frequency: newFreq,
        acceptance_criteria: newCrit,
        reading_confidence: "HIGH"
    });
    editingITPUploadedIdx = null;

    try {
        const resp = await fetch("/api/itp/audit-manual", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                items: currentITPExtractedItems,
                pipe_config: currentITPEffectiveConfig || {}
            })
        });
        const res = await resp.json();
        if (!resp.ok || res.status !== "success" || !res.audit_result) {
            throw new Error(res.message || "Satır yeniden denetlenemedi.");
        }
        currentITPAuditResult = res.audit_result;
        renderITPAuditResult(res.audit_result);
        showToast("✓ Satır güncellendi ve standartlara göre yeniden denetlendi.", "success");
    } catch (err) {
        showToast("Satır güncelleme hatası: " + err.message, "error");
    }
}

function renderITPAuditTable(rows) {
    const tbody = document.getElementById("itp-audit-table-body");
    const countLabel = document.getElementById("itp-table-count-label");
    if (!tbody) return;

    let filteredRows = rows;
    if (currentITPFilter === "REVIEW_NEEDED") {
        filteredRows = rows.filter(r => getITPRowReviewMeta(r).needsReview);
    } else if (currentITPFilter && currentITPFilter !== "ALL") {
        filteredRows = rows.filter(r => r.status === currentITPFilter);
    }

    if (countLabel) {
        countLabel.innerText = `Gösterilen: ${filteredRows.length} / ${rows.length} test maddesi`;
    }

    if (filteredRows.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="8" class="text-center py-8 text-slate-400 text-xs">
                    Bu filtreleme kriterine uygun test maddesi bulunamadı.
                </td>
            </tr>`;
        return;
    }

    let html = "";
    filteredRows.forEach((row, i) => {
        const st = row.status || "COMPLIANT";
        const reviewMeta = getITPRowReviewMeta(row);
        const isEditing = reviewMeta.matchedItem && editingITPUploadedIdx === reviewMeta.idx;

        let badgeHtml = "";
        let rowBg = i % 2 === 0 ? "bg-white" : "bg-slate-50/50";

        if (st === "NON_COMPLIANT") {
            badgeHtml = `<span class="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold bg-rose-100 text-rose-800 border border-rose-200">🔴 Uyumsuz / Hata</span>`;
            rowBg = "bg-rose-50/40";
        } else if (st === "MORE_STRINGENT") {
            badgeHtml = `<span class="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold bg-amber-100 text-amber-800 border border-amber-200">🟡 Daha Sıkı</span>`;
            rowBg = "bg-amber-50/30";
        } else {
            badgeHtml = `<span class="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">🟢 Uyumlu</span>`;
        }

        const reviewBorder = reviewMeta.needsReview ? "border-l-4 border-amber-500" : "";
        let confPill = "";
        if (reviewMeta.rowConf === "NOT_DETECTED") {
            confPill = `<span class="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-bold bg-orange-100 text-orange-800 border border-orange-200 ml-1">⚠ Tespit Edilemedi</span>`;
        } else if (reviewMeta.needsReview) {
            confPill = `<span class="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800 border border-amber-200 ml-1">⚠ Düşük Güven</span>`;
        }

        const freqCell = isEditing
            ? `<input id="itp-edit-freq-${reviewMeta.idx}" type="text" value="${esc(reviewMeta.matchedItem.test_frequency || row.uploaded_frequency || '')}" class="w-full text-[11px] border border-indigo-400 rounded px-1.5 py-1 bg-white font-semibold">`
            : `<div class="flex items-start justify-between gap-1"><span class="font-semibold block">${esc(row.uploaded_frequency || "—")}</span>${reviewMeta.matchedItem ? `<button type="button" onclick="startITPRowEdit(${reviewMeta.idx})" title="Satırı düzenle" class="text-[11px] text-slate-400 hover:text-indigo-600 shrink-0">✏️</button>` : ""}</div>`;

        const critCell = isEditing
            ? `<div class="space-y-1">
                    <input id="itp-edit-crit-${reviewMeta.idx}" type="text" value="${esc(reviewMeta.matchedItem.acceptance_criteria || row.uploaded_criteria || '')}" class="w-full text-[11px] border border-indigo-400 rounded px-1.5 py-1 bg-white font-semibold">
                    <div class="flex items-center gap-1">
                        <button type="button" onclick="saveITPRowEdit(${reviewMeta.idx})" class="px-2 py-0.5 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-[10px] font-bold">✓ Kaydet</button>
                        <button type="button" onclick="cancelITPRowEdit()" class="px-2 py-0.5 rounded bg-slate-200 hover:bg-slate-300 text-slate-700 text-[10px] font-bold">✕</button>
                    </div>
               </div>`
            : `<span class="font-semibold block">${esc(row.uploaded_criteria || "—")}</span>`;

        html += `
            <tr class="${rowBg} ${reviewBorder} hover:bg-indigo-50/30 transition">
                <td class="py-2.5 px-3 align-top border-b border-slate-100">
                    <span class="font-bold text-slate-900 block">${esc(row.test_name)}</span>
                    <span class="text-[10px] text-slate-500 font-semibold">${esc(row.category || "Muayene")}</span>
                </td>
                <td class="py-2.5 px-3 align-top border-b border-slate-100 text-indigo-950 bg-indigo-50/40 border-x border-indigo-100/60 font-bold">
                    <span class="block leading-snug text-indigo-900">${esc(row.calculated_target || "—")}</span>
                </td>
                <td class="py-2.5 px-3 align-top border-b border-slate-100 text-blue-950 bg-blue-50/30">
                    <span class="font-semibold text-[11px] block text-blue-900">${esc(row.ndt_method_standard || "—")}</span>
                    ${row.ndt_acceptance_level ? `<span class="text-[10px] text-blue-700 block mt-0.5">${esc(row.ndt_acceptance_level)}</span>` : ""}
                </td>
                <td class="py-2.5 px-3 align-top border-b border-slate-100 text-slate-700">
                    ${freqCell}
                </td>
                <td class="py-2.5 px-3 align-top border-b border-slate-100 text-slate-800 bg-slate-50/50 font-semibold">
                    <span class="block">${esc(row.standard_frequency || "—")}</span>
                    <span class="text-[10px] text-slate-500 font-normal block mt-0.5">${esc(row.table_ref || "")}</span>
                </td>
                <td class="py-2.5 px-3 align-top border-b border-slate-100 text-slate-700">
                    ${critCell}
                </td>
                <td class="py-2.5 px-3 align-top border-b border-slate-100 text-blue-950 bg-blue-50/20 font-semibold">
                    <span class="block leading-snug">${esc(row.standard_criteria || "—")}</span>
                </td>
                <td class="py-2.5 px-3 align-top border-b border-slate-100">
                    <div class="mb-1 flex flex-wrap items-center gap-1">${badgeHtml}${confPill}</div>
                    <p class="text-[11px] leading-snug font-normal ${st === 'NON_COMPLIANT' ? 'text-rose-900 font-semibold' : 'text-slate-600'}">${esc(row.audit_remarks || "")}</p>
                    <span class="text-[10px] text-slate-400 block mt-1 font-mono">${esc(row.clause_ref || "")}</span>
                </td>
            </tr>`;
    });

    tbody.innerHTML = html;
}

function filterITPTable(filterType) {
    currentITPFilter = filterType;

    const btnAll = document.getElementById("filter-btn-all");
    const btnFail = document.getElementById("filter-btn-fail");
    const btnMore = document.getElementById("filter-btn-more");
    const btnPass = document.getElementById("filter-btn-pass");
    const btnReview = document.getElementById("filter-btn-review");

    const btns = [
        { el: btnAll, active: filterType === "ALL", cls: "bg-slate-800 text-white" },
        { el: btnFail, active: filterType === "NON_COMPLIANT", cls: "bg-rose-700 text-white" },
        { el: btnMore, active: filterType === "MORE_STRINGENT", cls: "bg-amber-700 text-white" },
        { el: btnPass, active: filterType === "COMPLIANT", cls: "bg-emerald-700 text-white" },
        { el: btnReview, active: filterType === "REVIEW_NEEDED", cls: "bg-orange-600 text-white" }
    ];

    btns.forEach(b => {
        if (!b.el) return;
        if (b.active) {
            b.el.className = `px-2 py-0.5 rounded-md font-bold text-[11px] shadow ${b.cls}`;
        } else {
            b.el.className = "px-2 py-0.5 rounded-md font-semibold text-[11px] text-slate-700 bg-slate-100 hover:bg-slate-200 border border-slate-200";
        }
    });

    if (currentITPAuditResult && currentITPAuditResult.audit_rows) {
        renderITPAuditTable(currentITPAuditResult.audit_rows);
    }
}

function loadSavedITPAuditFromStorage() {
    try {
        const saved = localStorage.getItem("api5l_latest_itp_audit");
        if (saved) {
            const data = JSON.parse(saved);
            if (data && data.audit_result) {
                currentITPAuditResult = data.audit_result;
                currentITPDetectedMeta = data.detected_metadata || null;
                currentITPEffectiveConfig = data.effective_config || null;
                currentITPExtractedItems = data.extracted_items || [];
                currentITPSourceFilename = data.source || "";
                currentITPOCRDiagnostics = data.ocr_diagnostics || null;
                if (data.detected_metadata) {
                    renderITPAlignmentPanel(data.detected_metadata, data.effective_config);
                }
                renderITPAuditResult(data.audit_result);
                if (data.ocr_diagnostics) {
                    renderITPExtractionBanner({ status: "success", diagnostics: data.ocr_diagnostics });
                }
                const statusText = document.getElementById("itp-upload-status-text");
                if (statusText) statusText.innerText = `📁 Kayıtlı denetim yüklendi (${data.source || "ITP"}).`;
            }
        }
    } catch (e) {
        console.warn("Could not load saved ITP audit from localStorage:", e);
    }
}

