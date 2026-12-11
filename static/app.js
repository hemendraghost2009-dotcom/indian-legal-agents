const $ = (id) => document.getElementById(id);

let allTemplates = [];
let currentUser = null;
let activeCaseId = null;
let authMode = "login"; // "login" | "register"

const FORM_INPUT_IDS = [
  "cfClientName", "cfClientRelation", "cfClientAddress", "cfClientMobile",
  "cfGuarantorName", "cfGuarantorRelation", "cfGuarantorAddress", "cfGuarantorMobile",
  "cfOppositeName", "cfOppositeAddress",
  "cfApplicantName", "cfApplicantAddress", "cfCourtName", "cfDistrictState",
  "cfPoliceStation", "cfAdvocateName",
  "cfAoName", "cfAoAge", "cfAoDesig", "cfAoAddress",
  "cfOrigLender", "cfTrustName", "cfAssignDate", "cfAssignRegDate",
  "cfLoanNo", "cfLoanProduct", "cfSanctionDate", "cfSanctionAmt",
  "cfSanctionWords", "cfNetDisbursal", "cfNpaDate", "cfClaimAmt",
  "cfClaimWords", "cfCutoffDate", "cfInterestFrom", "cfMortgageDate",
  "cfPropertyOwner", "cf132Date", "cf132Served", "cf134Date", "cf134Served",
  "cfPropertyDetails", "cfEast", "cfWest", "cfNorth", "cfSouth",
  "cfSubject", "cfPlace", "cfFacts", "cfRelief",
];

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmtTime(unixTs) {
  if (!unixTs) return "—";
  return new Date(unixTs * 1000).toLocaleString();
}

// ---------------------------------------------------------------------------
// HEALTH & AUTHENTICATION
// ---------------------------------------------------------------------------

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    const badges = [];
    badges.push(`<span class="badge ok">Server Ready</span>`);
    badges.push(
      data.chrome_available
        ? `<span class="badge ok">PDF Export Ready</span>`
        : `<span class="badge warn">Chrome PDF Unavailable</span>`
    );
    badges.push(
      data.krutidev_ttf_installed
        ? `<span class="badge ok">Kruti Dev TTF Installed</span>`
        : `<span class="badge warn">Kruti Dev: DOCX Ready (PDF uses Unicode)</span>`
    );
    $("healthBadges").innerHTML = badges.join("");
  } catch (e) {
    $("healthBadges").innerHTML = `<span class="badge warn">Health check failed</span>`;
  }
}

function setAuthMode(mode) {
  authMode = mode;
  $("authError").textContent = "";
  if (mode === "register") {
    $("authFullNameGroup").classList.remove("hidden");
    $("authSubmitBtn").textContent = "Create Account & Sign In";
    $("authTabRegister").className = "btn btn-secondary btn-sm";
    $("authTabLogin").className = "btn btn-ghost btn-sm";
  } else {
    $("authFullNameGroup").classList.add("hidden");
    $("authSubmitBtn").textContent = "Sign In";
    $("authTabLogin").className = "btn btn-secondary btn-sm";
    $("authTabRegister").className = "btn btn-ghost btn-sm";
  }
}

$("authTabLogin").addEventListener("click", () => setAuthMode("login"));
$("authTabRegister").addEventListener("click", () => setAuthMode("register"));

$("authForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("authError").textContent = "";
  const url = authMode === "register" ? "/api/auth/register" : "/api/auth/login";
  const payload = {
    username: $("authUsername").value.trim(),
    password: $("authPassword").value,
    full_name: $("authFullName").value.trim(),
  };
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Authentication failed");
    currentUser = data.user;
    $("authPassword").value = "";
    await onAuthenticated();
  } catch (err) {
    $("authError").textContent = err.message;
  }
});

$("logoutBtn").addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  currentUser = null;
  activeCaseId = null;
  clearClientForm();
  $("topNavControls").style.display = "none";
  $("dashboardView").classList.add("hidden");
  $("caseWorkspaceWrap").classList.add("hidden");
  $("authSection").classList.remove("hidden");
  window.history.pushState({}, "", "/");
});

async function bootstrapAuth() {
  try {
    const res = await fetch("/api/auth/me");
    if (res.ok) {
      const data = await res.json();
      currentUser = data.user;
      await onAuthenticated();
      return;
    }
  } catch (e) {
    // stay on auth screen
  }
  $("authSection").classList.remove("hidden");
  $("dashboardView").classList.add("hidden");
  $("caseWorkspaceWrap").classList.add("hidden");
}

async function onAuthenticated() {
  $("authSection").classList.add("hidden");
  $("topNavControls").style.display = "flex";
  $("userBadge").textContent = `User: ${currentUser.full_name || currentUser.username}`;
  await loadTemplates();
  await routeFromUrl();
}

// ---------------------------------------------------------------------------
// ROUTING (/ , /dashboard , /cases/<case_id>)
// ---------------------------------------------------------------------------

async function routeFromUrl() {
  if (!currentUser) return;
  const path = window.location.pathname;
  const m = path.match(/^\/cases\/(case_[a-f0-9]{12})$/);
  if (m) {
    await openCaseById(m[1], false);
  } else {
    await showDashboard(false);
  }
}

window.addEventListener("popstate", () => {
  routeFromUrl();
});

$("navDashboardBtn").addEventListener("click", () => showDashboard(true));
$("backToDashBtn").addEventListener("click", () => showDashboard(true));
$("navNewCaseBtn").addEventListener("click", () => startNewCaseWorkspace());
$("dashCreateCaseBtn").addEventListener("click", () => startNewCaseWorkspace());

$("quickOpenCaseBtn").addEventListener("click", async () => {
  const cid = $("quickCaseIdInput").value.trim();
  if (!cid) return;
  await openCaseById(cid, true);
  $("quickCaseIdInput").value = "";
});

// ---------------------------------------------------------------------------
// DASHBOARD (LIST, SEARCH, FILTER)
// ---------------------------------------------------------------------------

async function showDashboard(pushUrl = true) {
  if (pushUrl) window.history.pushState({}, "", "/dashboard");
  activeCaseId = null;
  $("caseWorkspaceWrap").classList.add("hidden");
  $("dashboardView").classList.remove("hidden");
  await refreshDashboard();
}

async function refreshDashboard() {
  const payload = {
    query: $("dashSearch").value.trim(),
    doc_type: $("dashFilterType").value,
    status: $("dashFilterStatus").value,
    sort: $("dashSort").value,
  };
  try {
    const res = await fetch("/api/cases/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.status === 401) {
      $("authSection").classList.remove("hidden");
      return;
    }
    const data = await res.json();
    const stats = data.stats || {};
    $("kpiTotal").textContent = String(stats.total || 0);
    $("kpiDraft").textContent = String(stats.draft || 0);
    $("kpiReview").textContent = String(stats.in_review || 0);
    $("kpiFiled").textContent = String((stats.ready_for_filing || 0) + (stats.filed || 0));

    const cases = data.cases || [];
    const tbody = $("casesTableBody");
    if (!cases.length) {
      tbody.innerHTML = `<tr><td colspan="8">No matching cases found. Click "+ Create New Case" to start.</td></tr>`;
      return;
    }
    tbody.innerHTML = cases
      .map(
        (c) => `
      <tr>
        <td class="mono"><a href="${escapeHtml(c.case_url)}" class="case-link" data-cid="${escapeHtml(c.case_id)}">${escapeHtml(c.case_id)}</a></td>
        <td><strong>${escapeHtml(c.client_name)}</strong></td>
        <td class="mono">${escapeHtml(c.loan_account_no)}</td>
        <td>${escapeHtml(c.doc_type)}</td>
        <td><span class="status-pill status-${escapeHtml(c.status)}">${escapeHtml(c.status)}</span></td>
        <td>${escapeHtml(c.doc_count)}</td>
        <td>${escapeHtml(fmtTime(c.updated_at))}</td>
        <td>
          <div class="tpl-actions">
            <button type="button" class="btn btn-secondary btn-sm open-case-btn" data-cid="${escapeHtml(c.case_id)}">Open / Edit</button>
            <button type="button" class="btn btn-ghost btn-sm copy-url-btn" data-url="${escapeHtml(c.case_url)}">Copy URL</button>
            <button type="button" class="btn btn-danger btn-sm del-case-btn" data-cid="${escapeHtml(c.case_id)}">Delete</button>
          </div>
        </td>
      </tr>
    `
      )
      .join("");

    tbody.querySelectorAll(".case-link, .open-case-btn").forEach((el) => {
      el.addEventListener("click", (ev) => {
        ev.preventDefault();
        openCaseById(el.dataset.cid, true);
      });
    });
    tbody.querySelectorAll(".copy-url-btn").forEach((el) => {
      el.addEventListener("click", () => {
        navigator.clipboard?.writeText(window.location.origin + el.dataset.url);
        el.textContent = "Copied!";
        setTimeout(() => (el.textContent = "Copy URL"), 1200);
      });
    });
    tbody.querySelectorAll(".del-case-btn").forEach((el) => {
      el.addEventListener("click", async () => {
        const cid = el.dataset.cid;
        if (!confirm(`Permanently delete case ${cid} and all its documents/history?`)) return;
        const delRes = await fetch(`/api/cases/${encodeURIComponent(cid)}`, { method: "DELETE" });
        if (delRes.ok) await refreshDashboard();
      });
    });
  } catch (err) {
    $("casesTableBody").innerHTML = `<tr><td colspan="8">Error: ${escapeHtml(err.message)}</td></tr>`;
  }
}

$("dashRefreshBtn").addEventListener("click", refreshDashboard);
$("dashFilterType").addEventListener("change", refreshDashboard);
$("dashFilterStatus").addEventListener("change", refreshDashboard);
$("dashSort").addEventListener("change", refreshDashboard);
$("dashSearch").addEventListener("keydown", (e) => {
  if (e.key === "Enter") refreshDashboard();
});

// ---------------------------------------------------------------------------
// REUSABLE TEMPLATES
// ---------------------------------------------------------------------------

async function loadTemplates(selectId = "") {
  try {
    const res = await fetch("/api/templates");
    const data = await res.json();
    allTemplates = data.templates || [];
    renderTemplateOptions(selectId);
  } catch (e) {
    console.error("Failed to load templates:", e);
  }
}

function renderTemplateOptions(preferredId = "") {
  const docType = $("docType").value;
  const select = $("templateSelect");
  const matching = allTemplates.filter((t) => t.doc_type === docType || !t.is_builtin);
  const pool = matching.length ? matching : allTemplates;

  select.innerHTML = pool
    .map((t) => {
      const tag = t.is_builtin ? "Reference Template" : "Uploaded Template";
      return `<option value="${escapeHtml(t.id)}">[${tag}] ${escapeHtml(t.name)}</option>`;
    })
    .join("");

  if (preferredId && pool.some((t) => t.id === preferredId)) {
    select.value = preferredId;
  } else {
    const def = pool.find((t) => t.doc_type === docType);
    if (def) select.value = def.id;
  }
  updateDeleteButtonState();
}

function updateDeleteButtonState() {
  const sel = allTemplates.find((t) => t.id === $("templateSelect").value);
  if (sel && !sel.is_builtin) {
    $("deleteTplBtn").classList.remove("hidden");
  } else {
    $("deleteTplBtn").classList.add("hidden");
  }
}

$("docType").addEventListener("change", () => renderTemplateOptions());
$("templateSelect").addEventListener("change", updateDeleteButtonState);

$("tplFile").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  $("tplStatus").textContent = `Parameterizing ${file.name} as a reusable template...`;
  try {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("doc_type", $("docType").value);
    fd.append("name", $("tplName").value.trim() || file.name.replace(/\.[^.]+$/, ""));
    const res = await fetch("/api/templates/upload", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Template upload failed");
    const tpl = data.template;
    $("tplStatus").textContent = `Saved template "${tpl.name}" (${data.page_count} pages).`;
    if (tpl.detected_krutidev) $("fontMode").value = "krutidev10";
    $("tplName").value = "";
    e.target.value = "";
    await loadTemplates(tpl.id);
  } catch (err) {
    $("tplStatus").textContent = `Error: ${err.message}`;
  }
});

$("deleteTplBtn").addEventListener("click", async () => {
  const id = $("templateSelect").value;
  if (!id || !confirm("Delete this uploaded template?")) return;
  const res = await fetch(`/api/templates/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (res.ok) await loadTemplates();
});

// ---------------------------------------------------------------------------
// CASE WORKSPACE: CREATE, OPEN, EDIT, DELETE, DOCUMENTS & HISTORY
// ---------------------------------------------------------------------------

function startNewCaseWorkspace() {
  activeCaseId = null;
  clearClientForm();
  window.history.pushState({}, "", "/");
  $("dashboardView").classList.add("hidden");
  $("caseWorkspaceWrap").classList.remove("hidden");
  $("activeCaseIdLabel").textContent = "(New Unsaved Case)";
  $("activeCaseUrlLabel").textContent = "";
  $("copyCaseUrlBtn").classList.add("hidden");
  $("deleteCaseBtn").classList.add("hidden");
  $("saveCaseBtn").textContent = "Create Case & Get URL";
  $("caseStatusSelect").value = "draft";
  renderTemplateOptions();
}

async function openCaseById(caseId, pushUrl = true) {
  try {
    const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}`);
    const data = await res.json();
    if (!res.ok) {
      alert(data.error || "Could not open case.");
      await showDashboard(true);
      return;
    }
    const c = data.case;
    clearClientForm();
    activeCaseId = c.case_id;
    if (pushUrl) window.history.pushState({}, "", c.case_url);

    $("dashboardView").classList.add("hidden");
    $("caseWorkspaceWrap").classList.remove("hidden");

    renderCaseState(c);
  } catch (err) {
    alert("Error opening case: " + err.message);
  }
}

function renderCaseState(c) {
  activeCaseId = c.case_id;
  $("activeCaseIdLabel").textContent = c.case_id;
  $("activeCaseUrlLabel").textContent = c.case_url;
  $("copyCaseUrlBtn").classList.remove("hidden");
  $("deleteCaseBtn").classList.remove("hidden");
  $("saveCaseBtn").textContent = "Save Changes";

  $("docType").value = c.doc_type || "sarfaesi_14";
  renderTemplateOptions(c.template_id || "");
  $("language").value = c.language || "formal_hindi";
  $("fontMode").value = c.font_mode || "krutidev10";
  $("leavePhysicalBlank").checked = Boolean(c.leave_physical_dates_blank);
  $("caseStatusSelect").value = c.status || "draft";

  populateCaseForm(c.case_form || {});
  $("draftOutput").value = c.last_generated_draft || "";

  if (c.last_analysis && Object.keys(c.last_analysis).length) {
    renderAnalysisPanels(c.last_analysis);
  }

  // Case Documents
  const docs = c.documents || [];
  $("caseDocsCount").textContent = String(docs.length);
  $("caseDocsTableBody").innerHTML = docs.length
    ? docs
        .map(
          (d) => `
      <tr>
        <td>${escapeHtml(d.display_name)}</td>
        <td>${escapeHtml(d.kind)}</td>
        <td>${escapeHtml(d.font_mode || "—")}</td>
        <td><a class="btn btn-secondary btn-sm" href="${escapeHtml(d.download_url)}">Download</a></td>
      </tr>
    `
        )
        .join("")
    : `<tr><td colspan="4">No documents attached or exported for this case yet.</td></tr>`;

  // Case History
  const hist = c.history || [];
  $("caseHistoryList").innerHTML = hist.length
    ? hist
        .map(
          (h) => `
      <li>
        <strong>${escapeHtml(h.action)}</strong> — ${escapeHtml(h.summary)}
        <div class="history-meta">${escapeHtml(fmtTime(h.created_at))}</div>
      </li>
    `
        )
        .join("")
    : "<li>No activity recorded yet.</li>";
}

$("copyCaseUrlBtn").addEventListener("click", () => {
  if (!activeCaseId) return;
  const fullUrl = `${window.location.origin}/cases/${activeCaseId}`;
  navigator.clipboard?.writeText(fullUrl);
  $("copyCaseUrlBtn").textContent = "Copied!";
  setTimeout(() => ($("copyCaseUrlBtn").textContent = "Copy Secure URL"), 1200);
});

async function saveCurrentCase() {
  const payload = {
    doc_type: $("docType").value,
    template_id: $("templateSelect").value,
    language: $("language").value,
    font_mode: $("fontMode").value,
    leave_physical_dates_blank: $("leavePhysicalBlank").checked,
    status: $("caseStatusSelect").value,
    case_form: collectCaseForm(),
    last_generated_draft: $("draftOutput").value,
  };

  if (!activeCaseId) {
    const res = await fetch("/api/cases", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to create case");
    window.history.pushState({}, "", data.case.case_url);
    renderCaseState(data.case);
    return data.case;
  }

  const res = await fetch(`/api/cases/${encodeURIComponent(activeCaseId)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Failed to update case");
  renderCaseState(data.case);
  return data.case;
}

$("saveCaseBtn").addEventListener("click", async () => {
  try {
    const c = await saveCurrentCase();
    $("metaBanner").classList.remove("hidden");
    $("metaBanner").innerHTML = `<strong>Saved Case:</strong> <span class="mono">${escapeHtml(c.case_id)}</span> | <strong>Secure URL:</strong> <span class="mono">${escapeHtml(c.case_url)}</span>`;
  } catch (err) {
    alert(err.message);
  }
});

$("deleteCaseBtn").addEventListener("click", async () => {
  if (!activeCaseId) return;
  if (!confirm(`Permanently delete case ${activeCaseId}?`)) return;
  const res = await fetch(`/api/cases/${encodeURIComponent(activeCaseId)}`, { method: "DELETE" });
  if (res.ok) await showDashboard(true);
});

// ---------------------------------------------------------------------------
// FORM HELPERS & PRE-FILL (ISOLATED TO CURRENT CASE)
// ---------------------------------------------------------------------------

function addCoBorrowerRow(item = {}) {
  const container = $("coBorrowersList");
  const row = document.createElement("div");
  row.className = "co-row";
  row.innerHTML = `
    <input type="text" class="co-name" placeholder="Co-Borrower Name" value="${escapeHtml(item.name || "")}" />
    <input type="text" class="co-rel" placeholder="W/o or S/o ..." value="${escapeHtml(item.relation || "")}" />
    <input type="text" class="co-addr" placeholder="Address" value="${escapeHtml(item.address || "")}" />
    <button type="button" class="btn btn-danger btn-sm co-del" title="Remove">✕</button>
  `;
  row.querySelector(".co-del").addEventListener("click", () => row.remove());
  container.appendChild(row);
}

$("addCoBorrowerBtn").addEventListener("click", () => addCoBorrowerRow());

function collectCaseForm() {
  const coBorrowers = [];
  document.querySelectorAll("#coBorrowersList .co-row").forEach((row) => {
    const name = row.querySelector(".co-name").value.trim();
    const relation = row.querySelector(".co-rel").value.trim();
    const address = row.querySelector(".co-addr").value.trim();
    if (name || relation || address) coBorrowers.push({ name, relation, address });
  });

  return {
    client_name: $("cfClientName").value.trim(),
    client_relation: $("cfClientRelation").value.trim(),
    client_address: $("cfClientAddress").value.trim(),
    client_mobile: $("cfClientMobile").value.trim(),
    co_borrowers: coBorrowers,
    guarantor_name: $("cfGuarantorName").value.trim(),
    guarantor_relation: $("cfGuarantorRelation").value.trim(),
    guarantor_address: $("cfGuarantorAddress").value.trim(),
    guarantor_mobile: $("cfGuarantorMobile").value.trim(),
    opposite_party_name: $("cfOppositeName").value.trim(),
    opposite_party_address: $("cfOppositeAddress").value.trim(),
    applicant_name: $("cfApplicantName").value.trim(),
    applicant_address: $("cfApplicantAddress").value.trim(),
    court_name: $("cfCourtName").value.trim(),
    district_state: $("cfDistrictState").value.trim(),
    police_station: $("cfPoliceStation").value.trim(),
    advocate_name: $("cfAdvocateName").value.trim(),
    authorized_officer_name: $("cfAoName").value.trim(),
    authorized_officer_age: $("cfAoAge").value.trim(),
    authorized_officer_designation: $("cfAoDesig").value.trim(),
    authorized_officer_address: $("cfAoAddress").value.trim(),
    original_lender: $("cfOrigLender").value.trim(),
    trust_name: $("cfTrustName").value.trim(),
    assignment_date: $("cfAssignDate").value.trim(),
    assignment_reg_date: $("cfAssignRegDate").value.trim(),
    loan_account_no: $("cfLoanNo").value.trim(),
    loan_product: $("cfLoanProduct").value.trim(),
    sanction_date: $("cfSanctionDate").value.trim(),
    sanction_amount: $("cfSanctionAmt").value.trim(),
    sanction_amount_words: $("cfSanctionWords").value.trim(),
    net_disbursal_amount: $("cfNetDisbursal").value.trim(),
    npa_date: $("cfNpaDate").value.trim(),
    total_claim_amount: $("cfClaimAmt").value.trim(),
    total_claim_words: $("cfClaimWords").value.trim(),
    claim_cutoff_date: $("cfCutoffDate").value.trim(),
    interest_from_date: $("cfInterestFrom").value.trim(),
    mortgage_date: $("cfMortgageDate").value.trim(),
    property_owner: $("cfPropertyOwner").value.trim(),
    sec_13_2_date: $("cf132Date").value.trim(),
    sec_13_2_served: $("cf132Served").value.trim(),
    sec_13_4_date: $("cf134Date").value.trim(),
    sec_13_4_served: $("cf134Served").value.trim(),
    property_details: $("cfPropertyDetails").value.trim(),
    boundary_east: $("cfEast").value.trim(),
    boundary_west: $("cfWest").value.trim(),
    boundary_north: $("cfNorth").value.trim(),
    boundary_south: $("cfSouth").value.trim(),
    subject: $("cfSubject").value.trim(),
    place: $("cfPlace").value.trim(),
    facts_summary: $("cfFacts").value.trim(),
    relief_sought: $("cfRelief").value.trim(),
  };
}

function populateCaseForm(cf) {
  const map = {
    client_name: "cfClientName", client_relation: "cfClientRelation",
    client_address: "cfClientAddress", client_mobile: "cfClientMobile",
    guarantor_name: "cfGuarantorName", guarantor_relation: "cfGuarantorRelation",
    guarantor_address: "cfGuarantorAddress", guarantor_mobile: "cfGuarantorMobile",
    opposite_party_name: "cfOppositeName", opposite_party_address: "cfOppositeAddress",
    applicant_name: "cfApplicantName", applicant_address: "cfApplicantAddress",
    court_name: "cfCourtName", district_state: "cfDistrictState",
    police_station: "cfPoliceStation", advocate_name: "cfAdvocateName",
    authorized_officer_name: "cfAoName", authorized_officer_age: "cfAoAge",
    authorized_officer_designation: "cfAoDesig", authorized_officer_address: "cfAoAddress",
    original_lender: "cfOrigLender", trust_name: "cfTrustName",
    assignment_date: "cfAssignDate", assignment_reg_date: "cfAssignRegDate",
    loan_account_no: "cfLoanNo", loan_product: "cfLoanProduct",
    sanction_date: "cfSanctionDate", sanction_amount: "cfSanctionAmt",
    sanction_amount_words: "cfSanctionWords", net_disbursal_amount: "cfNetDisbursal",
    npa_date: "cfNpaDate", total_claim_amount: "cfClaimAmt",
    total_claim_words: "cfClaimWords", claim_cutoff_date: "cfCutoffDate",
    interest_from_date: "cfInterestFrom", mortgage_date: "cfMortgageDate",
    property_owner: "cfPropertyOwner", sec_13_2_date: "cf132Date",
    sec_13_2_served: "cf132Served", sec_13_4_date: "cf134Date",
    sec_13_4_served: "cf134Served", property_details: "cfPropertyDetails",
    boundary_east: "cfEast", boundary_west: "cfWest",
    boundary_north: "cfNorth", boundary_south: "cfSouth",
    subject: "cfSubject", place: "cfPlace",
    facts_summary: "cfFacts", relief_sought: "cfRelief",
  };
  Object.entries(map).forEach(([k, id]) => {
    if (cf[k]) $(id).value = cf[k];
  });
  $("coBorrowersList").innerHTML = "";
  if (Array.isArray(cf.co_borrowers)) {
    cf.co_borrowers.forEach((cb) => addCoBorrowerRow(cb));
  }
}

function clearClientForm() {
  FORM_INPUT_IDS.forEach((id) => ($(id).value = ""));
  $("coBorrowersList").innerHTML = "";
  $("prefillStatus").textContent = "";
  $("prefillFile").value = "";
  $("draftOutput").value = "";
  $("metaBanner").classList.add("hidden");
  $("warnCount").textContent = "0";
  $("caseDocsCount").textContent = "0";
  $("caseDocsTableBody").innerHTML = `<tr><td colspan="4">No documents yet.</td></tr>`;
  $("caseHistoryList").innerHTML = "<li>No activity yet.</li>";
  $("missingList").innerHTML = "<li>Enter client details in the Case Form and generate.</li>";
  $("warningsList").innerHTML = "<li>No warnings.</li>";
  $("factsTable").querySelector("tbody").innerHTML = `<tr><td colspan="2">No form data generated yet.</td></tr>`;
}

$("newClientBtn").addEventListener("click", clearClientForm);

$("prefillFile").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  $("prefillStatus").textContent = `Processing ${file.name}...`;
  try {
    const fd = new FormData();
    fd.append("file", file);
    if (activeCaseId) {
      const res = await fetch(`/api/cases/${encodeURIComponent(activeCaseId)}/documents`, {
        method: "POST",
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Upload failed");
      populateCaseForm(data.prefill_form || {});
      $("prefillStatus").textContent = `Attached ${data.document.display_name} to case ${activeCaseId} & pre-filled form.`;
      await openCaseById(activeCaseId, false);
    } else {
      const res = await fetch("/api/prefill-form", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Pre-fill failed");
      populateCaseForm(data.case_form || {});
      $("prefillStatus").textContent = `Pre-filled form from ${data.filename}. Save case to attach documents permanently.`;
    }
  } catch (err) {
    $("prefillStatus").textContent = `Error: ${err.message}`;
  }
});

// ---------------------------------------------------------------------------
// GENERATE & EXPORT (STRICTLY SCOPED TO ACTIVE CASE)
// ---------------------------------------------------------------------------

function renderAnalysisPanels(data) {
  $("metaBanner").classList.remove("hidden");
  $("metaBanner").innerHTML =
    `<strong>Template:</strong> ${escapeHtml(data.template_used || data.document_type || "")} &nbsp;|&nbsp; ` +
    `<strong>Engine:</strong> ${escapeHtml(data.engine_mode || "")} &nbsp;|&nbsp; ` +
    `<strong>Jurisdiction:</strong> ${escapeHtml(data.jurisdiction || "See draft")}`;

  const missing = data.missing_information || [];
  const warnings = data.discrepancies_and_warnings || [];
  $("warnCount").textContent = String(missing.length + warnings.length);

  $("missingList").innerHTML = missing.length
    ? missing.map((m) => `<li>${escapeHtml(m)}</li>`).join("")
    : "<li>All key Case Form fields provided.</li>";

  $("warningsList").innerHTML = warnings.length
    ? warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")
    : "<li>No warnings.</li>";

  const facts = data.extracted_facts || [];
  $("factsTable").querySelector("tbody").innerHTML = facts.length
    ? facts.map((f) => `<tr><td><strong>${escapeHtml(f.field)}</strong></td><td>${escapeHtml(f.value)}</td></tr>`).join("")
    : `<tr><td colspan="2">No form data provided.</td></tr>`;

  $("lawsList").innerHTML = (data.applicable_laws || []).map((l) => `<li>${escapeHtml(l)}</li>`).join("");
  $("annexureList").innerHTML = (data.annexure_list || []).map((a) => `<li>${escapeHtml(a)}</li>`).join("");
}

$("generateBtn").addEventListener("click", async () => {
  const btn = $("generateBtn");
  btn.disabled = true;
  btn.textContent = "Generating for This Case...";
  try {
    // Auto-create/save the case first so every generated draft belongs to an isolated Case ID
    await saveCurrentCase();
    const res = await fetch(`/api/cases/${encodeURIComponent(activeCaseId)}/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        api_key: $("apiKey").value.trim(),
        model: $("modelName").value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Generation failed");
    renderCaseState(data.case);
    renderAnalysisPanels(data.draft_result);
  } catch (err) {
    alert("Error generating draft: " + err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Generate Document (This Case Only)";
  }
});

async function exportCaseFile(format, fontMode) {
  const md = $("draftOutput").value.trim();
  if (!md) {
    alert("Please generate or enter a draft first.");
    return;
  }
  if (!activeCaseId) {
    await saveCurrentCase();
  }
  const res = await fetch(`/api/cases/${encodeURIComponent(activeCaseId)}/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      format,
      font_mode: fontMode,
      draft_markdown: md,
    }),
  });
  const data = await res.json();
  if (!res.ok) {
    alert("Export failed: " + (data.error || "Unknown error"));
    return;
  }
  if (format === "pdf" && fontMode === "krutidev10" && data.font_mode_used === "unicode_fallback") {
    alert("Note: KrutiDev010.ttf is not installed on this machine, so the PDF was exported cleanly in Unicode Hindi. Use 'Export DOCX (Kruti Dev 010)' for Kruti Dev 10 encoding.");
  }
  await openCaseById(activeCaseId, false);
  window.location.href = data.download_url;
}

$("exportDocxKdBtn").addEventListener("click", () => exportCaseFile("docx", "krutidev10"));
$("exportDocxUniBtn").addEventListener("click", () => exportCaseFile("docx", "unicode"));
$("exportPdfBtn").addEventListener("click", () => exportCaseFile("pdf", $("fontMode").value));

// Tabs
document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
    btn.classList.add("active");
    $(btn.dataset.tab).classList.add("active");
  });
});

// Restore saved API key in browser
const savedKey = localStorage.getItem("ilg_gemini_key");
if (savedKey) $("apiKey").value = savedKey;
$("apiKey").addEventListener("change", () => {
  localStorage.setItem("ilg_gemini_key", $("apiKey").value.trim());
});

$("toKrutiBtn").addEventListener("click", async () => {
  const res = await fetch("/api/convert-krutidev", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: $("kdInput").value, direction: "to_krutidev" }),
  });
  const data = await res.json();
  $("kdOutput").value = data.converted || "";
});

$("toUniBtn").addEventListener("click", async () => {
  const res = await fetch("/api/convert-krutidev", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: $("kdInput").value, direction: "to_unicode" }),
  });
  const data = await res.json();
  $("kdOutput").value = data.converted || "";
});

checkHealth();
bootstrapAuth();
