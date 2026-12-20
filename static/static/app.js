const $ = (id) => document.getElementById(id);
const FIELDS = ["heating","room_temp_c","temp_source","answered_by","food_today","meds_taken","mobility","last_seen_days","power_hours_off","alone"];

function bandChip(band) { return `<span class="chip chip-${band}">${band}</span>`; }

function fmt(ts) {
  if (!ts) return "never";
  const d = new Date(ts);
  return d.toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

async function loadState() {
  const r = await fetch("/api/state");
  const s = await r.json();
  renderHouseholdOptions(s.households);
  renderHouseholds(s.households);
  renderAws(s.stats);
  return s;
}

let householdOptionsRendered = false;
function renderHouseholdOptions(households) {
  const sel = $("household");
  const current = sel.value;
  if (!householdOptionsRendered) {
    sel.innerHTML = households.map((h) =>
      `<option value="${h.household_id}">${h.name}, ${h.age} - ${h.area}</option>`
    ).join("");
    householdOptionsRendered = true;
  }
  if (current) sel.value = current;
}

function renderHouseholds(households) {
  const tbody = document.querySelector("#households tbody");
  tbody.innerHTML = households.map((h) => {
    const last = h.last_checkin;
    return `<tr>
      <td class="name">${h.name}</td>
      <td class="dim">${h.age}</td>
      <td class="dim">${h.area}</td>
      <td class="dim">${last ? fmt(last.created_at) : "never"}</td>
      <td class="dim">${h.quiet_days >= 90 ? "-" : h.quiet_days + "d"}</td>
      <td>${last ? bandChip(last.band) : '<span class="dim">-</span>'}</td>
      <td class="dim">${last ? last.decision_label : "-"}</td>
      <td><span class="status ${h.status.split(" ")[0]}"><span class="dot"></span>${h.status}</span></td>
    </tr>`;
  }).join("");
}

function renderAws(stats) {
  const wrap = $("aws-tables");
  if (!stats) return;
  $("aws-table-count").textContent = Object.keys(stats.tables).length;
  $("aws-endpoint").textContent = `endpoint ${stats.endpoint} - region ${stats.region} - live scans`;
  wrap.innerHTML = Object.entries(stats.tables).map(([name, t]) => {
    const sample = t.sample ? JSON.stringify(t.sample, null, 1) : "{}";
    return `<div class="tile">
      <div class="tname">${name}</div>
      <div class="tstats"><span><b>${t.count}</b> items</span><span>scan <b>${t.scan_ms}</b> ms</span></div>
      <pre>${sample.replace(/</g, "&lt;")}</pre>
    </div>`;
  }).join("");
}

function readAnswers() {
  const a = {};
  for (const f of FIELDS) {
    const el = $(f);
    a[f] = el.value === "" ? null : el.value;
  }
  return a;
}

function renderResult(payload) {
  const s = payload.score;
  const hh = payload.household_name || "";
  const confPct = Math.round(s.confidence * 100);
  const reasons = s.reasons.map((r) => `<li>${r}</li>`).join("");
  const questions = s.questions.length
    ? `<div class="block questions"><h4>Ask before you decide</h4><ol>${s.questions.map((q) => `<li>${q}</li>`).join("")}</ol></div>`
    : "";
  const esc = payload.escalation
    ? `<div class="saved">escalation ${payload.escalation.escalation_id} -> ${payload.escalation.source} (status ${payload.escalation.status})</div>`
    : (payload.resolved_escalations
        ? `<div class="saved">${payload.resolved_escalations} open escalation(s) resolved by this check-in</div>`
        : "");
  $("result").innerHTML = `
    <div class="result-top">
      <div class="who">${hh ? `<b>${hh}</b> - ` : ""}${payload.checkin.volunteer} - ${fmt(payload.checkin.created_at)}</div>
      ${bandChip(s.band)}
    </div>
    <div class="meters">
      <div class="meter">
        <div class="meter-label"><span>Risk score</span><b>${s.risk}/100</b></div>
        <div class="bar"><i style="width:${Math.min(100, s.risk)}%"></i></div>
      </div>
      <div class="meter">
        <div class="meter-label"><span>Confidence</span><b>${s.confidence.toFixed(2)}</b></div>
        <div class="bar conf ${s.confidence >= 0.75 ? "good" : s.confidence >= 0.5 ? "mid" : "low"}"><i style="width:${confPct}%"></i></div>
      </div>
    </div>
    <h3 class="decision">${s.decision_label}</h3>
    <p class="action">${s.action}</p>
    <div class="block"><h4>Why</h4><ul>${reasons}</ul></div>
    ${questions}
    <div class="saved">PutItem -> warmline-checkins in ${payload.checkin.write_ms ?? "?"} ms &middot; ${payload.checkin.checkin_id}</div>
    ${esc}
  `;
}

async function submitCheckin() {
  const btn = $("submit-btn");
  btn.disabled = true;
  btn.textContent = "Writing to DynamoDB...";
  try {
    const body = {
      household_id: $("household").value,
      volunteer: $("volunteer").value || "Volunteer",
      answers: readAnswers(),
    };
    const r = await fetch("/api/checkin", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await r.json();
    const s = await loadState();
    const hh = s.households.find((h) => h.household_id === body.household_id);
    renderResult({ ...data, household_name: hh ? hh.name : "" });
  } finally {
    btn.disabled = false;
    btn.textContent = "Send check-in";
  }
}

async function runSweep() {
  const btn = $("sweep-btn");
  btn.disabled = true;
  btn.textContent = "Sweeping...";
  try {
    const r = await fetch("/api/sweep", { method: "POST" });
    const data = await r.json();
    await loadState();
    const note = data.created.length
      ? `Nightly sweep checked ${data.swept_households} households and opened ${data.created.length} escalation(s): ${data.created.map((c) => c.household_name + " (" + c.quiet_days + "d quiet)").join(", ")}`
      : `Nightly sweep checked ${data.swept_households} households; nobody had gone quiet.`;
    $("sweep-note").textContent = note;
    $("sweep-note").style.color = data.created.length ? "#b42318" : "#667085";
  } finally {
    btn.disabled = false;
    btn.textContent = "Run nightly sweep";
  }
}

$("submit-btn").addEventListener("click", submitCheckin);
$("sweep-btn").addEventListener("click", runSweep);
$("reset-btn").addEventListener("click", async () => {
  await fetch("/api/reset", { method: "POST" });
  await loadState();
  $("result").innerHTML = `<div class="empty"><div class="empty-mark">&#10052;</div><h3>Demo data reset</h3><p>Six households are back in DynamoDB. Pick one and send a check-in.</p></div>`;
});
loadState();
