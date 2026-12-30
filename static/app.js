let APP_STATE = null;
let OPEN_PROJECTS = new Set();
let OPEN_PEOPLE = new Set();

const $ = (id) => document.getElementById(id);

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => t.classList.add("hidden"), 3200);
}

function stageBadge(stage) {
  const s = (stage || "").toLowerCase();
  if (s === "escalate") return `<span class="badge badge-escalate">Escalate</span>`;
  if (s === "reminder 2") return `<span class="badge badge-reminder2">Reminder 2 · Firm</span>`;
  if (s === "reminder 1") return `<span class="badge badge-reminder1">Reminder 1 · Friendly</span>`;
  if (s === "wait") return `<span class="badge badge-wait">Wait (Cooldown)</span>`;
  if (s === "received") return `<span class="badge badge-received">Received</span>`;
  if (s === "cancelled") return `<span class="badge badge-wait">Cancelled</span>`;
  if (s === "heads-up") return `<span class="badge badge-amber">Heads-up</span>`;
  if (s === "due today") return `<span class="badge badge-amber">Due today</span>`;
  if (s === "data issue" || s === "no due date") return `<span class="badge badge-flag">${esc(stage)}</span>`;
  return `<span class="badge badge-neutral">${esc(stage || "On track")}</span>`;
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Request failed");
  }
  return res.json();
}

function renderAll(state) {
  APP_STATE = state;
  if (!state.loaded) {
    $("welcomeCard").classList.remove("hidden");
    $("appShell").classList.add("hidden");
    $("btnExport").disabled = true;
    return;
  }

  $("welcomeCard").classList.add("hidden");
  $("appShell").classList.remove("hidden");
  $("btnExport").disabled = false;
  $("loadedFilename").textContent = state.filename;
  $("engineBadge").textContent = state.llm_mode;

  const st = state.evaluated.settings;
  $("setToday").value = st.today;
  $("setDaysBetween").value = st.days_between_reminders;
  $("setEscThreshold").value = st.reminders_before_escalation;
  $("setHeadsUp").value = st.heads_up_window_days;

  // Populate default expanded top project & mixed-stage person on first load
  if (OPEN_PROJECTS.size === 0 && state.evaluated.projects.length > 0) {
    OPEN_PROJECTS.add(state.evaluated.projects[0].project);
  }
  if (OPEN_PEOPLE.size === 0 && state.evaluated.people.length > 0) {
    OPEN_PEOPLE.add(state.evaluated.people[0].owed_by);
  }

  renderKPIs(state);
  renderFlagBanner(state);
  populateFilters(state);
  renderProjects(state);
  renderPeople(state);
  renderEmails(state);
  renderCompare(state);
  renderFlags(state);
  renderExtras(state);
  renderOutbox(state);

  // Tab counts
  $("tabEmailCount").textContent = state.drafts.length;
  $("tabFlagCount").textContent = state.evaluated.data_flags.length;
  $("tabOutboxCount").textContent = state.approved_outbox.length;
}

function renderKPIs(state) {
  const k = state.evaluated.kpis;
  $("kpiGrid").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Overdue Items</div>
      <div class="kpi-value">${k.overdue_items}</div>
      <div class="kpi-sub">${k.open_items} open / ${k.total_items} total</div>
    </div>
    <div class="kpi-card kpi-red">
      <div class="kpi-label">Escalate</div>
      <div class="kpi-value">${k.escalate_items}</div>
      <div class="kpi-sub">≥${state.evaluated.settings.reminders_before_escalation} reminders sent</div>
    </div>
    <div class="kpi-card kpi-orange">
      <div class="kpi-label">Reminder 2 (Firm)</div>
      <div class="kpi-value">${k.reminder_2_items}</div>
      <div class="kpi-sub">Ask for firm ETA</div>
    </div>
    <div class="kpi-card kpi-amber">
      <div class="kpi-label">Reminder 1 (Friendly)</div>
      <div class="kpi-value">${k.reminder_1_items}</div>
      <div class="kpi-sub">${k.wait_items} in cooldown (Wait)</div>
    </div>
    <div class="kpi-card kpi-green">
      <div class="kpi-label">Emails to Draft</div>
      <div class="kpi-value">${k.emails_to_draft}</div>
      <div class="kpi-sub">1 per person (${k.mixed_stage_people} mixed)</div>
    </div>
    <div class="kpi-card kpi-indigo">
      <div class="kpi-label">Data Flags</div>
      <div class="kpi-value">${k.data_flags_count}</div>
      <div class="kpi-sub">${k.received_items} received · ${k.heads_up_items} heads-up</div>
    </div>
  `;
}

function renderFlagBanner(state) {
  const flags = state.evaluated.data_flags;
  const el = $("flagBanner");
  if (!flags.length) {
    el.classList.add("hidden");
    return;
  }
  el.classList.remove("hidden");
  el.innerHTML = `
    <div>
      <strong>${flags.length} data integrity &amp; escalation flag(s) detected</strong> — held for human review (missing email, missing due date, reversed due date, or missing escalation contact). Nothing was guessed.
    </div>
    <button class="btn btn-xs btn-secondary" onclick="switchTab('flags')">Inspect Flags →</button>
  `;
}

function populateFilters(state) {
  const reqSel = $("filterRequester");
  const curReq = reqSel.value;
  const reqs = Array.from(new Set(state.evaluated.items.map((i) => i.requested_by))).sort();
  reqSel.innerHTML = `<option value="ALL">All requesters (PMs)</option>` + reqs.map((r) => `<option value="${esc(r)}">${esc(r)}</option>`).join("");
  if (reqs.includes(curReq)) reqSel.value = curReq;
}

function renderProjects(state) {
  const onlyInteresting = $("chkOnlyOverdueProj").checked;
  const html = state.evaluated.projects.map((p) => {
    const items = onlyInteresting
      ? p.items.filter((i) => i.is_overdue || i.flags.length > 0 || i.stage === "Heads-up" || i.stage === "Due today")
      : p.items;
    const totalBar = Math.max(1, p.escalate + p.reminder_2 + p.reminder_1 + p.wait);
    const isOpen = OPEN_PROJECTS.has(p.project);
    const rows = items.map((it) => `
      <tr>
        <td><code>${esc(it.item_id)}</code></td>
        <td>
          <div class="item-title">${esc(it.item)}</div>
          <div class="item-meta">${esc(it.owed_by)} · ${esc(it.organisation)} · Req by ${esc(it.requested_by)}</div>
          ${it.blocking ? `<span class="blocking-pill">Blocking: ${esc(it.blocking)}</span>` : ""}
          ${it.flags.map((f) => `<div class="item-meta" style="color:#4338ca;font-weight:600;">⚠ ${esc(f.message)}</div>`).join("")}
        </td>
        <td>${esc(it.date_due || "Missing")} ${it.days_overdue ? `<div class="item-meta" style="color:#dc2626;font-weight:700;">${it.days_overdue}d overdue</div>` : ""}</td>
        <td>${stageBadge(it.stage)}<div class="item-meta">${it.reminders_sent} sent${it.last_reminder ? ` (${esc(it.last_reminder)})` : ""}</div></td>
        <td>
          ${it.is_open ? `<button class="btn btn-xs btn-success" onclick="markReceived('${esc(it.item_id)}')">Mark Received</button>` : `<span class="badge badge-received">${esc(it.status)}</span>`}
        </td>
      </tr>
    `).join("");

    return `
      <div class="card group-card">
        <div class="group-head" onclick="toggleProject('${esc(p.project)}')">
          <div class="group-title-row">
            <span class="group-title">${isOpen ? "▾" : "▸"} ${esc(p.project)}</span>
            <span class="badge badge-neutral">${p.overdue} overdue</span>
            ${p.escalate ? `<span class="badge badge-escalate">${p.escalate} escalate</span>` : ""}
            ${p.reminder_2 ? `<span class="badge badge-reminder2">${p.reminder_2} firm</span>` : ""}
            ${p.reminder_1 ? `<span class="badge badge-reminder1">${p.reminder_1} friendly</span>` : ""}
            ${p.flagged ? `<span class="badge badge-flag">${p.flagged} flagged</span>` : ""}
          </div>
          <div class="group-metrics">
            <div class="bar-track" title="Escalate / Reminder 2 / Reminder 1 / Wait">
              <div class="bar-esc" style="width:${(p.escalate / totalBar) * 100}%"></div>
              <div class="bar-r2" style="width:${(p.reminder_2 / totalBar) * 100}%"></div>
              <div class="bar-r1" style="width:${(p.reminder_1 / totalBar) * 100}%"></div>
              <div class="bar-wait" style="width:${(p.wait / totalBar) * 100}%"></div>
            </div>
            <span class="muted small">${p.max_days_overdue}d max</span>
          </div>
        </div>
        ${isOpen ? `
          <div class="group-body">
            <table class="data-table">
              <thead><tr><th>ID</th><th>Deliverable &amp; Owner</th><th>Due Date</th><th>Stage</th><th>Action</th></tr></thead>
              <tbody>${rows || `<tr><td colspan="5" class="muted">No items match current filter.</td></tr>`}</tbody>
            </table>
          </div>
        ` : ""}
      </div>
    `;
  }).join("");
  $("projectsContainer").innerHTML = html;
}

function renderPeople(state) {
  const reqFilter = $("filterRequester").value;
  const ptFilter = $("filterPartyType").value;
  const people = state.evaluated.people.filter((p) => {
    if (ptFilter !== "ALL" && p.party_type !== ptFilter) return false;
    if (reqFilter !== "ALL" && !p.all_items.some((i) => i.requested_by === reqFilter)) return false;
    return p.overdue_items.length > 0 || p.flagged_items.length > 0 || p.heads_up_items.length > 0;
  });

  $("peopleContainer").innerHTML = people.map((p) => {
    const isOpen = OPEN_PEOPLE.has(p.owed_by);
    const rows = p.all_items.filter((i) => i.is_open).map((it) => `
      <tr>
        <td><code>${esc(it.item_id)}</code></td>
        <td>
          <div class="item-title">${esc(it.item)}</div>
          <div class="item-meta">${esc(it.project)} · Req by ${esc(it.requested_by)}</div>
          ${it.blocking ? `<span class="blocking-pill">Blocking: ${esc(it.blocking)}</span>` : ""}
        </td>
        <td>${esc(it.date_due || "Missing")} ${it.days_overdue ? `<div class="item-meta" style="color:#dc2626;font-weight:700;">${it.days_overdue}d overdue</div>` : ""}</td>
        <td>${stageBadge(it.stage)}<div class="item-meta">${esc(it.stage_reason)}</div></td>
        <td><button class="btn btn-xs btn-success" onclick="markReceived('${esc(it.item_id)}')">Mark Received</button></td>
      </tr>
    `).join("");

    return `
      <div class="card group-card">
        <div class="group-head" onclick="togglePerson('${esc(p.owed_by)}')">
          <div class="group-title-row">
            <span class="group-title">${isOpen ? "▾" : "▸"} ${esc(p.owed_by)}</span>
            <span class="muted small">${esc(p.organisation)}</span>
            ${p.is_internal ? `<span class="badge badge-internal">Internal Tone</span>` : `<span class="badge badge-neutral">${esc(p.party_type)}</span>`}
            ${p.mixed_stages ? `<span class="badge badge-flag">Mixed Stages (${p.actionable_stages.join(" + ")})</span>` : ""}
            ${p.missing_escalation_on_escalate ? `<span class="badge badge-warn">No Escalation Contact</span>` : ""}
            ${!p.email ? `<span class="badge badge-escalate">No Email</span>` : ""}
          </div>
          <div class="group-metrics">
            ${stageBadge(p.highest_stage)}
            ${p.needs_email ? `<button class="btn btn-xs btn-primary" onclick="event.stopPropagation(); jumpToDraft('${esc(p.owed_by)}')">View Draft</button>` : ""}
          </div>
        </div>
        ${isOpen ? `
          <div class="group-body">
            <table class="data-table">
              <thead><tr><th>ID</th><th>Deliverable &amp; Project</th><th>Due Date</th><th>Rule Evaluation</th><th>Action</th></tr></thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
        ` : ""}
      </div>
    `;
  }).join("");
}

function renderEmails(state) {
  const drafts = state.drafts;
  if (!drafts.length) {
    $("emailsContainer").innerHTML = `<div class="card"><p class="muted">No actionable email drafts right now under the current rules.</p></div>`;
    return;
  }

  $("emailsContainer").innerHTML = drafts.map((d) => {
    const safeId = d.owed_by.replace(/[^a-zA-Z0-9]/g, "_");
    const stClass = `stage-${d.stage.replace(/\s+/g, "")}`;
    const v = d.verification || { verified: false, score: "0/0", checks: [] };
    const statusPill = d.status === "skipped" ? `<span class="badge badge-wait">Skipped</span>` : `<span class="badge badge-amber">Awaiting PM Approval</span>`;
    return `
      <div class="card draft-card ${stClass}" id="draft_${safeId}">
        <div class="draft-top">
          <div class="group-title-row">
            <strong style="font-size:16px;">${esc(d.owed_by)}</strong>
            <span class="muted small">${esc(d.organisation)}</span>
            ${stageBadge(d.stage)}
            <span class="badge ${d.is_internal ? "badge-internal" : "badge-neutral"}">${esc(d.tone_label)}</span>
            ${d.mixed_stages ? `<span class="badge badge-flag">Consolidated Mixed Stages</span>` : ""}
            ${statusPill}
          </div>
          <span class="badge ${v.verified ? "badge-ok" : "badge-warn"}" title="Automated Grounding & Fact-Check Gate">
            ${v.verified ? "✓" : "⚠"} Grounded ${esc(v.score)}
          </span>
        </div>

        ${d.escalation_warning ? `<div class="warning-callout">⚠ ${esc(d.escalation_warning)}</div>` : ""}

        <div class="draft-meta-grid">
          <div class="draft-meta-row"><span class="draft-meta-label">From:</span><span>${esc(d.from_name)} (Requested by)</span></div>
          <div class="draft-meta-row"><span class="draft-meta-label">To:</span><span>${esc(d.to_email || "Missing")}</span></div>
          ${d.cc.length ? `<div class="draft-meta-row"><span class="draft-meta-label">CC:</span><span>${esc(d.cc.join("; "))}</span></div>` : ""}
          <div class="draft-meta-row"><span class="draft-meta-label">Items:</span><span>${d.item_ids.map((id) => `<code>${esc(id)}</code>`).join(" ")}</span></div>
        </div>

        <input class="draft-subject-input" id="subj_${safeId}" value="${esc(d.subject)}" />
        <textarea class="draft-body-input" id="body_${safeId}" rows="9">${esc(d.body)}</textarea>

        <div class="guardrail-strip">
          <span class="muted small" style="font-weight:700;">Fact-Check Gate:</span>
          ${v.checks.map((c) => `<span class="check-chip ${c.passed ? "" : "fail"}" title="${esc(c.detail)}">${c.passed ? "✓" : "⚠"} ${esc(c.name)}</span>`).join("")}
        </div>
        ${d.pm_note ? `<div class="pm-note">${esc(d.pm_note)}</div>` : ""}

        <div class="draft-footer">
          <span class="muted small">Engine: ${esc(d.engine_used)}</span>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button class="btn btn-sm btn-ghost" onclick="draftAct('${esc(d.owed_by)}','${safeId}','save_edit')">Save Edit</button>
            <button class="btn btn-sm btn-danger-ghost" onclick="draftAct('${esc(d.owed_by)}','${safeId}','skip')">Skip</button>
            <button class="btn btn-sm btn-success" onclick="draftAct('${esc(d.owed_by)}','${safeId}','approve')">Approve &amp; Queue (Simulated)</button>
          </div>
        </div>
      </div>
    `;
  }).join("");
}

function renderCompare(state) {
  const drafts = state.drafts;
  const selL = $("compareLeft");
  const selR = $("compareRight");
  if (!drafts.length) {
    $("compareContainer").innerHTML = `<div class="card"><p class="muted">No drafts available to compare.</p></div>`;
    return;
  }
  const prevL = selL.value;
  const prevR = selR.value;
  const opts = drafts.map((d) => `<option value="${esc(d.owed_by)}">${esc(d.owed_by)} — ${esc(d.stage)}${d.is_internal ? " (Internal)" : ""}</option>`).join("");
  selL.innerHTML = opts;
  selR.innerHTML = opts;

  const friendlyDefault = drafts.find((d) => d.stage === "Reminder 1") || drafts[drafts.length - 1];
  const firmDefault = drafts.find((d) => d.stage === "Escalate") || drafts[0];
  selL.value = drafts.some((d) => d.owed_by === prevL) ? prevL : friendlyDefault.owed_by;
  selR.value = drafts.some((d) => d.owed_by === prevR) ? prevR : firmDefault.owed_by;
  updateCompareCards();
}

function updateCompareCards() {
  const left = APP_STATE.drafts.find((d) => d.owed_by === $("compareLeft").value);
  const right = APP_STATE.drafts.find((d) => d.owed_by === $("compareRight").value);
  const card = (d, label) => d ? `
    <div class="card draft-card stage-${d.stage.replace(/\s+/g, "")}">
      <div class="card-head">
        <div>
          <div class="eyebrow" style="margin-bottom:4px;">${label}</div>
          <h3>${esc(d.owed_by)} · ${esc(d.organisation)}</h3>
        </div>
        ${stageBadge(d.stage)}
      </div>
      <div class="item-meta"><strong>Tone:</strong> ${esc(d.tone_label)} &nbsp;|&nbsp; <strong>Grounded:</strong> ${esc(d.verification.score)}</div>
      <div class="item-meta" style="margin-top:4px;"><strong>To:</strong> ${esc(d.to_email)}${d.cc.length ? ` &nbsp;|&nbsp; <strong>CC:</strong> ${esc(d.cc.join(", "))}` : ""}</div>
      <div class="item-meta" style="margin-top:4px;"><strong>Subject:</strong> ${esc(d.subject)}</div>
      <div class="compare-body">${esc(d.body)}</div>
    </div>
  ` : "";
  $("compareContainer").innerHTML = card(left, "Friendly / Lower Urgency") + card(right, "Firm / Escalation");
}

function renderFlags(state) {
  const flags = state.evaluated.data_flags;
  if (!flags.length) {
    $("flagsContainer").innerHTML = `<div class="card"><span class="badge badge-ok">All clear</span> No data anomalies remaining.</div>`;
    return;
  }
  $("flagsContainer").innerHTML = flags.map((f) => `
    <div class="card flag-card ${f.severity}">
      <div style="flex:1;min-width:260px;">
        <div class="group-title-row" style="margin-bottom:6px;">
          <code>${esc(f.item_id)}</code>
          <strong>${esc(f.title)}</strong>
          <span class="badge ${f.severity === "error" ? "badge-escalate" : "badge-warn"}">${esc(f.code)}</span>
        </div>
        <p style="font-size:13px;">${esc(f.message)}</p>
        <div class="item-meta" style="margin-top:4px;"><strong>Recommended action:</strong> ${esc(f.action)}</div>
        ${f.code === "MISSING_DUE_DATE" || f.code === "DATE_ANOMALY" ? `
          <div class="fix-form">
            <label class="small muted">Set verified due date:</label>
            <input type="date" id="fixDue_${esc(f.item_id)}" />
            <button class="btn btn-xs btn-primary" onclick="fixItemDue('${esc(f.item_id)}')">Save Date</button>
          </div>
        ` : ""}
        ${f.code === "MISSING_EMAIL" ? `
          <div class="fix-form">
            <label class="small muted">Add verified email:</label>
            <input type="email" id="fixEmail_${esc(f.item_id)}" placeholder="name@company.example" />
            <button class="btn btn-xs btn-primary" onclick="fixItemEmail('${esc(f.item_id)}')">Save Email</button>
          </div>
        ` : ""}
      </div>
      <div class="muted small" style="text-align:right;">
        <div><strong>${esc(f.owed_by)}</strong></div>
        <div>${esc(f.project)}</div>
      </div>
    </div>
  `).join("");
}

function renderExtras(state) {
  const hu = state.evaluated.heads_up;
  $("headsUpCountBadge").textContent = `${hu.length} item(s)`;
  $("headsUpContainer").innerHTML = hu.length
    ? hu.map((it) => `
      <div class="summary-row">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong><code>${esc(it.item_id)}</code> ${esc(it.item)}</strong>
          ${stageBadge(it.stage)}
        </div>
        <div class="item-meta">${esc(it.owed_by)} · ${esc(it.project)} · Due ${esc(it.date_due)} (${it.days_until_due === 0 ? "today" : `in ${it.days_until_due}d`})</div>
      </div>
    `).join("")
    : `<p class="muted small">No items due in the heads-up window.</p>`;

  $("weeklySummaryContainer").innerHTML = state.weekly_summaries.map((ws) => `
    <div class="summary-row">${esc(ws.summary_line)}</div>
  `).join("");
}

function renderOutbox(state) {
  $("outboxContainer").innerHTML = state.approved_outbox.length
    ? state.approved_outbox.map((m) => `
      <div class="outbox-item">
        <div style="display:flex;justify-content:space-between;">
          <strong>To: ${esc(m.owed_by)} &lt;${esc(m.to)}&gt;</strong>
          ${stageBadge(m.stage)}
        </div>
        <div style="margin-top:3px;"><strong>Subject:</strong> ${esc(m.subject)}</div>
        <div class="item-meta">Approved ${esc(m.approved_at)} · Items: ${m.item_ids.join(", ")} · Simulated only</div>
      </div>
    `).join("")
    : `<p class="muted small">No emails approved yet. Go to <strong>Email Studio</strong> to approve a draft.</p>`;

  $("auditCountBadge").textContent = `${state.audit_log.length} events`;
  $("auditContainer").innerHTML = state.audit_log.length
    ? state.audit_log.map((a) => `
      <div class="audit-row">
        <div class="audit-time">${esc(a.timestamp)} · <strong>${esc(a.action)}</strong></div>
        <div>${esc(a.target)}${a.item_ids.length ? ` [${esc(a.item_ids.join(", "))}]` : ""} — ${esc(a.details)}</div>
      </div>
    `).join("")
    : `<p class="muted small">No events logged yet.</p>`;
}

// Actions
function switchTab(name) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
}

function toggleProject(name) {
  if (OPEN_PROJECTS.has(name)) OPEN_PROJECTS.delete(name);
  else OPEN_PROJECTS.add(name);
  renderProjects(APP_STATE);
}

function togglePerson(name) {
  if (OPEN_PEOPLE.has(name)) OPEN_PEOPLE.delete(name);
  else OPEN_PEOPLE.add(name);
  renderPeople(APP_STATE);
}

function jumpToDraft(personName) {
  switchTab("emails");
  const safeId = personName.replace(/[^a-zA-Z0-9]/g, "_");
  setTimeout(() => {
    const el = $(`draft_${safeId}`);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
  }, 60);
}

async function draftAct(owedBy, safeId, action) {
  try {
    const subject = $(`subj_${safeId}`).value;
    const body = $(`body_${safeId}`).value;
    const state = await api("/api/draft/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ owed_by: owedBy, subject, body, action }),
    });
    renderAll(state);
    if (action === "approve") showToast(`Approved simulated email to ${owedBy} — reminder count updated.`);
    else if (action === "skip") showToast(`Skipped draft for ${owedBy}.`);
    else showToast(`Saved edit for ${owedBy}.`);
  } catch (e) {
    showToast("Error: " + e.message);
  }
}

async function markReceived(itemId) {
  try {
    const state = await api("/api/item/receive", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ item_id: itemId, status: "Received" }),
    });
    renderAll(state);
    showToast(`${itemId} marked Received — removed from overdue list.`);
  } catch (e) {
    showToast("Error: " + e.message);
  }
}

async function fixItemDue(itemId) {
  const val = $(`fixDue_${itemId}`).value;
  if (!val) return showToast("Choose a due date first.");
  const state = await api("/api/item/update", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ item_id: itemId, date_due: val }),
  });
  renderAll(state);
  showToast(`Updated ${itemId} due date to ${val} and re-evaluated rules.`);
}

async function fixItemEmail(itemId) {
  const val = $(`fixEmail_${itemId}`).value.trim();
  if (!val) return showToast("Enter an email address first.");
  const state = await api("/api/item/update", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ item_id: itemId, email: val }),
  });
  renderAll(state);
  showToast(`Updated email for ${itemId} and re-evaluated drafts.`);
}

function loadSampleReply(kind) {
  if (kind === "received") {
    $("replyInput").value = "Hi Dana, apologies for the delay — attached is the revised grading plan sheet C-201 (OI-002). Please confirm you received it.";
  } else {
    $("replyInput").value = "Hi Dana, regarding OI-005 (geotech addendum), the lab results are still delayed. We will have the final addendum to you by January 5, 2027.";
  }
}

async function applyReplyUpdate(itemId, status, note) {
  if (status === "Received") {
    await markReceived(itemId);
  } else {
    const state = await api("/api/item/update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ item_id: itemId, notes: note }),
    });
    renderAll(state);
    showToast(`Updated note for ${itemId}.`);
  }
  $("replyResult").classList.add("hidden");
  $("replyInput").value = "";
}

async function uploadFile(file) {
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  try {
    const state = await api("/api/upload", { method: "POST", body: fd });
    OPEN_PROJECTS.clear();
    OPEN_PEOPLE.clear();
    renderAll(state);
    showToast(`Loaded ${file.name} (${state.evaluated.kpis.total_items} items).`);
  } catch (e) {
    showToast("Upload error: " + e.message);
  }
}

// Event bindings
document.querySelectorAll(".tab").forEach((btn) =>
  btn.addEventListener("click", () => switchTab(btn.dataset.tab))
);
$("btnLoadSample").addEventListener("click", async () => {
  const state = await api("/api/load-sample", { method: "POST" });
  OPEN_PROJECTS.clear();
  OPEN_PEOPLE.clear();
  renderAll(state);
  showToast("Loaded Project 1 sample data.xlsx (42 items, 18 contacts).");
});
$("btnReloadFile").addEventListener("click", async () => {
  const state = await api("/api/load-sample", { method: "POST" });
  OPEN_PROJECTS.clear();
  OPEN_PEOPLE.clear();
  renderAll(state);
  showToast("Reloaded sample workbook.");
});
$("fileInput").addEventListener("change", (e) => uploadFile(e.target.files[0]));
$("fileInputReplace").addEventListener("change", (e) => uploadFile(e.target.files[0]));

$("btnApplyRules").addEventListener("click", async () => {
  const state = await api("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      today: $("setToday").value,
      days_between_reminders: Number($("setDaysBetween").value),
      reminders_before_escalation: Number($("setEscThreshold").value),
      heads_up_window_days: Number($("setHeadsUp").value),
    }),
  });
  renderAll(state);
  showToast(`Rules updated — recalculated all stages & drafts instantly.`);
});

$("chkOnlyOverdueProj").addEventListener("change", () => APP_STATE && renderProjects(APP_STATE));
$("filterRequester").addEventListener("change", () => APP_STATE && renderPeople(APP_STATE));
$("filterPartyType").addEventListener("change", () => APP_STATE && renderPeople(APP_STATE));
$("compareLeft").addEventListener("change", updateCompareCards);
$("compareRight").addEventListener("change", updateCompareCards);

$("btnExport").addEventListener("click", () => {
  window.location.href = "/api/export";
  showToast("Exporting updated Excel workbook...");
});

$("btnCopySummary").addEventListener("click", () => {
  if (!APP_STATE) return;
  const txt = APP_STATE.weekly_summaries.map((w) => "• " + w.summary_line).join("\n");
  navigator.clipboard.writeText(txt).then(() => showToast("Weekly summary copied to clipboard."));
});

$("btnAnalyzeReply").addEventListener("click", async () => {
  const txt = $("replyInput").value.trim();
  if (!txt) return showToast("Paste a reply email first.");
  const res = await api("/api/reply/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reply_text: txt }),
  });
  const el = $("replyResult");
  el.classList.remove("hidden");
  const match = res.matched_items && res.matched_items[0];
  el.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
      <strong>Suggested Action: ${esc(res.intent)}</strong>
      <span class="badge ${res.confidence === "High" ? "badge-ok" : "badge-amber"}">${esc(res.confidence)} confidence</span>
    </div>
    <p class="small muted">${esc(res.rationale)}</p>
    ${match ? `
      <div class="item-meta" style="margin-top:6px;"><strong>Matched:</strong> <code>${esc(match.item_id)}</code> — ${esc(match.item)} (${esc(match.owed_by)})</div>
      <div class="row-actions">
        <button class="btn btn-xs btn-success" onclick='applyReplyUpdate(${JSON.stringify(match.item_id)}, ${JSON.stringify(res.suggested_status)}, ${JSON.stringify(res.suggested_note)})'>
          Apply Update (${esc(res.suggested_status)})
        </button>
      </div>
    ` : `<div class="item-meta" style="margin-top:6px;color:#b45309;">No matching Item ID found — include e.g. OI-002 to apply automatically.</div>`}
  `;
});

// Check initial state
api("/api/state").then(renderAll).catch(() => {});
