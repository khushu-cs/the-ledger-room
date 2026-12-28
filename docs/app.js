(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const NS = "http://www.w3.org/2000/svg";
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const longDate = (d) => (d ? `${MON[+d.slice(5, 7) - 1]} ${+d.slice(8)}, ${d.slice(0, 4)}` : "");
  const qLabel = (q) => `Q${q[5]} ${q.slice(0, 4)}`;
  const money = (v) => {
    const a = Math.abs(v), s = v < 0 ? "−" : "";
    if (a >= 1e12) return `${s}$${(a / 1e12).toFixed(2)}T`;
    if (a >= 1e9) return `${s}$${(a / 1e9).toFixed(a >= 1e11 ? 0 : 1)}B`;
    return `${s}$${(a / 1e6).toFixed(0)}M`;
  };
  const moneyWords = (v) => {
    const a = Math.abs(v), s = v < 0 ? "minus " : "";
    if (a >= 1e12) return `${s}$${(a / 1e12).toFixed(3)} trillion`;
    if (a >= 1e9) return `${s}$${(a / 1e9).toFixed(2)} billion`;
    return `${s}$${(a / 1e6).toFixed(1)} million`;
  };
  const full = (v) => (v < 0 ? "−" : "") + "$" + Math.round(Math.abs(v)).toLocaleString("en-US");
  // Arrows, not red and green: a rise in deposits is good news, a rise in loan-loss provisions is not.
  const arrow = (v) => (v > 0.0005 ? '<i class="ar" aria-hidden="true">▲</i>' : v < -0.0005 ? '<i class="ar" aria-hidden="true">▼</i>' : '<i class="ar" aria-hidden="true">■</i>');
  const pct = (v) => (v == null ? null : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v * 100).toFixed(1) + "%");

  let D, Q, bank = null, peerMetric = "deposits", lastFocus = null;

  Promise.all([fetch("data/ledger.json").then((r) => r.json()), fetch("data/quality.json").then((r) => r.json())])
    .then(([d, q]) => { D = d; Q = q; init(); })
    .catch(() => { $("#ledger").innerHTML = '<p class="gap-note">The data didn\'t load. If you opened this file from disk, serve the folder with a local web server.</p>'; });

  const byTicker = (t) => D.banks.find((b) => b.ticker === t);
  const filingUrl = (cik, accn) => `https://www.sec.gov/Archives/edgar/data/${cik}/${accn.replace(/-/g, "")}/${accn}-index.htm`;

  function init() {
    const fails = Q.checks.filter((c) => c.level === "fail").length;
    $("#stampLine").innerHTML = `Data through <b>${qLabel(D.latest_quarter)}</b>, from filings up to <b>${longDate(latestFiling())}</b>. Last checked ${longDate(D.built.slice(0, 10))}${fails ? "" : ", all checks passed"}.`;
    $("#built").textContent = `Last built ${longDate(D.built.slice(0, 10))}.`;
    buildTabs();
    buildPeerPick();
    buildDesk();
    window.addEventListener("hashchange", route);
    route();
    $("#slipWrap").addEventListener("click", (e) => { if (e.target.id === "slipWrap") closeSlip(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#slipWrap").hidden) closeSlip(); });
  }

  function latestFiling() {
    let m = "";
    D.banks.forEach((b) => b.filings.forEach((f) => { if ((f[0] === "10-Q" || f[0] === "10-K") && f[1] > m) m = f[1]; }));
    return m;
  }

  function route() {
    const t = (location.hash.match(/^#\/([A-Z]+)/) || [])[1];
    const pick = t && byTicker(t) ? t : bank || "JPM";
    if (pick !== bank) { bank = pick; renderLedger(); renderPeers(); }
    document.querySelectorAll(".tab").forEach((b) => { const on = b.dataset.t === bank; b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1; });
  }

  /* ---------- tabs ---------- */
  function buildTabs() {
    $("#tabs").innerHTML = D.banks.map((b) => `<button class="tab" role="tab" id="tab-${b.ticker}" data-t="${b.ticker}" aria-controls="ledger" title="${esc(b.short)}">${b.ticker}</button>`).join("");
    $("#tabs").addEventListener("click", (e) => { const b = e.target.closest(".tab"); if (b) location.hash = `#/${b.dataset.t}`; });
    $("#tabs").addEventListener("keydown", (e) => {
      if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(e.key)) return;
      const list = [...document.querySelectorAll(".tab")], i = list.findIndex((b) => b.dataset.t === bank);
      const j = e.key === "Home" ? 0 : e.key === "End" ? list.length - 1 : (i + (e.key === "ArrowRight" ? 1 : -1) + list.length) % list.length;
      location.hash = `#/${list[j].dataset.t}`; list[j].focus(); e.preventDefault();
    });
  }

  /* ---------- one bank's ledger ---------- */
  function renderLedger() {
    const b = byTicker(bank);
    const lastFiling = b.filings.find((f) => f[0] === "10-Q" || f[0] === "10-K");
    const flags = Q.checks.filter((c) => c.ticker === bank && c.level === "warn" && c.check === "freshness" && !c.metric);
    const rows = Object.keys(D.metrics).map((k) => lineHtml(b, k)).join("");
    $("#ledger").setAttribute("aria-labelledby", `tab-${bank}`);
    $("#ledger").innerHTML = `
      <div class="ledger-head">
        <div><h2>${esc(b.short)}</h2><p class="sub">${esc(b.name)}, ticker ${b.ticker}, SEC ID ${b.cik}</p></div>
        <p class="filed">Latest report: ${lastFiling ? `${lastFiling[0]} for ${qLabel(quarterOf(lastFiling[2]))}, filed ${longDate(lastFiling[1])}` : "none found"}</p>
      </div>
      ${flags.map((f) => `<p class="flag">${esc(f.message)}</p>`).join("")}
      <div class="cols cols-head" aria-hidden="true"><span>Number</span><span>Latest quarter</span><span>Change</span><span>Since 2021</span><span></span></div>
      ${rows}
      <p class="later">Coming in a later stage, read from the filing text: ${Object.values(D.coming_later).map((s, i) => (i ? s.charAt(0).toLowerCase() + s.slice(1) : s)).join(" and ")}.</p>`;
    $("#ledger").querySelectorAll(".rbtn").forEach((btn) => btn.addEventListener("click", () => openSlip(btn.dataset.m, btn.dataset.q, btn)));
    $("#ledger").querySelectorAll("svg.spark").forEach(drawSpark);
  }

  function quarterOf(d) { return `${d.slice(0, 4)}Q${Math.ceil(+d.slice(5, 7) / 3)}`; }

  function lineHtml(b, k) {
    const meta = D.metrics[k], v = b.metrics[k] || { points: [] }, pts = v.points;
    if (!pts.length) {
      return `<div class="cols line"><div class="lname"><b>${meta.label}</b><small>${esc(meta.plain)}</small></div>
        <div class="gap-note" style="grid-column: span 4">${esc(b.short)} doesn't report this in the SEC's standardized data, so it's left blank rather than guessed.</div></div>`;
    }
    const p = pts[pts.length - 1];
    const ch = (label, x) => { const s = pct(x); return s ? `<span>${arrow(x)} ${s} ${label}</span>` : `<span class="na">no ${label} figure</span>`; };
    return `<div class="cols line">
      <div class="lname"><b>${meta.label}</b><small>${esc(meta.plain)}</small></div>
      <div class="lval num">${money(p.val)}<small>${qLabel(p.q)}${p.source === "filing" ? ", read from filing" : ""}</small></div>
      <div class="chg num">${ch("on quarter", p.qoq)}${ch("on year", p.yoy)}</div>
      <div class="spark-cell"><svg class="spark" data-m="${k}" viewBox="0 0 240 46" preserveAspectRatio="none" role="img" aria-label="${meta.label} for ${esc(b.short)}, ${qLabel(pts[0].q)} to ${qLabel(p.q)}"></svg></div>
      <div class="rcell"><button class="rbtn" type="button" data-m="${k}" data-q="${p.q}" aria-haspopup="dialog">Receipt</button></div>
    </div>`;
  }

  function drawSpark(svg) {
    const k = svg.dataset.m, pts = byTicker(bank).metrics[k].points;
    const el = (t, a) => { const n = document.createElementNS(NS, t); for (const x in a) n.setAttribute(x, a[x]); svg.appendChild(n); return n; };
    const W = 240, H = 46, P = 4, vals = pts.map((p) => p.val);
    let lo = Math.min(...vals), hi = Math.max(...vals);
    if (D.metrics[k].kind === "instant") lo = Math.min(lo, hi * 0.6);
    if (lo === hi) { lo -= 1; hi += 1; }
    const x = (i) => P + (i * (W - 2 * P)) / Math.max(1, pts.length - 1), y = (v) => H - P - ((v - lo) / (hi - lo)) * (H - 2 * P);
    if (lo < 0 && hi > 0) el("line", { class: "base", x1: 0, x2: W, y1: y(0), y2: y(0) });
    el("path", { class: "ln", d: pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.val).toFixed(1)}`).join(""), "vector-effect": "non-scaling-stroke" });
    const hov = el("line", { class: "hov", y1: 0, y2: H, opacity: 0, "vector-effect": "non-scaling-stroke" });
    const dot = el("circle", { class: "dot", r: 3.5, cx: x(pts.length - 1), cy: y(pts[pts.length - 1].val), "vector-effect": "non-scaling-stroke" });
    const hit = el("rect", { class: "hit", x: 0, y: 0, width: W, height: H });
    const tip = $("#tip");
    const at = (ev) => { const r = svg.getBoundingClientRect(); return Math.max(0, Math.min(pts.length - 1, Math.round(((ev.clientX - r.left) / r.width * W - P) / (W - 2 * P) * (pts.length - 1)))); };
    hit.addEventListener("mousemove", (ev) => {
      const i = at(ev), p = pts[i];
      hov.setAttribute("x1", x(i)); hov.setAttribute("x2", x(i)); hov.setAttribute("opacity", 1);
      dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(p.val));
      tip.textContent = `${qLabel(p.q)}: ${money(p.val)}`; tip.hidden = false;
      tip.style.left = Math.min(ev.clientX + 12, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = ev.clientY - 34 + "px";
    });
    hit.addEventListener("mouseleave", () => { tip.hidden = true; hov.setAttribute("opacity", 0); dot.setAttribute("cx", x(pts.length - 1)); dot.setAttribute("cy", y(pts[pts.length - 1].val)); });
    hit.addEventListener("click", (ev) => openSlip(k, pts[at(ev)].q, svg));
  }

  /* ---------- the receipt ---------- */
  function openSlip(k, q, from) {
    const b = byTicker(bank), v = b.metrics[k], p = v.points.find((x) => x.q === q), meta = D.metrics[k];
    lastFocus = from || document.activeElement;
    const how = p.derived === "ytd"
      ? `Worked out from year-to-date totals: this filing's figure minus the one from the quarter before (<a href="${filingUrl(b.cik, p.parts[1])}" target="_blank" rel="noopener">earlier filing</a>).`
      : p.derived === "sum" ? `Loans after the allowance plus the allowance, both from this filing.`
      : p.source === "filing" ? "Read straight from the filing's own data file, because the SEC's data service didn't have it yet."
      : "Reported directly in the filing.";
    const rows = [
      ["Period", `${qLabel(p.q)} (${meta.kind === "instant" ? `balance on ${longDate(p.end)}` : `three months to ${longDate(p.end)}`})`],
      ["Filing", `${p.form || "Filing"}${p.filed ? `, filed ${longDate(p.filed)}` : ""}`],
      ["Accession", `<code>${p.accn}</code>`],
      ["Data label", `<code>${esc(p.tag || v.tag)}</code>${v.note ? `<br><small>${esc(v.note)}</small>` : ""}`],
      ["How", how],
    ];
    $("#slip").innerHTML = `
      <button class="x" type="button" aria-label="Close receipt">×</button>
      <h3 id="slipTitle">RECEIPT</h3>
      <p class="sbank">${esc(b.short)}: ${meta.label.toLowerCase()}</p>
      <p class="big num">${money(p.val)}</p>
      <p class="full num">${full(p.val)}, or ${moneyWords(p.val)}</p>
      <dl>${rows.map(([a, c]) => `<div><dt>${a}</dt><dd>${c}</dd></div>`).join("")}</dl>
      ${p.restated ? `<p class="note">${esc(b.short)} later revised this number. It was first reported as ${full(p.first_val)}; the revised figure is shown.</p>` : ""}
      <div class="actions"><a class="open" href="${filingUrl(b.cik, p.accn)}" target="_blank" rel="noopener">Open the filing on SEC.gov</a><button class="close" type="button">Close</button></div>`;
    $("#slipWrap").hidden = false;
    $("#slip").querySelector(".x").addEventListener("click", closeSlip);
    $("#slip").querySelector(".close").addEventListener("click", closeSlip);
    $("#slip").focus();
    $("#slip").addEventListener("keydown", trap);
  }
  function trap(e) {
    if (e.key !== "Tab") return;
    const f = [...$("#slip").querySelectorAll("a, button")], first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { last.focus(); e.preventDefault(); }
    else if (!e.shiftKey && document.activeElement === last) { first.focus(); e.preventDefault(); }
  }
  function closeSlip() { $("#slipWrap").hidden = true; $("#slip").removeEventListener("keydown", trap); if (lastFocus) lastFocus.focus(); }

  /* ---------- side by side ---------- */
  function buildPeerPick() {
    $("#peerPick").innerHTML = Object.entries(D.metrics).map(([k, m]) => `<button type="button" data-m="${k}">${m.label}</button>`).join("");
    $("#peerPick").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { peerMetric = b.dataset.m; renderPeers(); } });
  }
  function renderPeers() {
    document.querySelectorAll("#peerPick button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.m === peerMetric));
    const rows = D.banks.map((b) => { const pts = b.metrics[peerMetric]?.points || []; const p = pts[pts.length - 1]; return { b, p: p && p.q === D.latest_quarter ? p : null }; });
    const have = rows.filter((r) => r.p).sort((a, c) => c.p.val - a.p.val), missing = rows.filter((r) => !r.p);
    const mx = Math.max(...have.map((r) => Math.abs(r.p.val)));
    const cls = (x) => (x == null ? "na" : "");
    $("#peerList").innerHTML = have.map(({ b, p }) => `<div class="prow${b.ticker === bank ? " sel" : ""}">
        <button class="pb" type="button" data-t="${b.ticker}">${esc(b.short)}</button>
        <div class="bar${p.val < 0 ? " neg" : ""}" style="width:${(Math.abs(p.val) / mx) * 100}%" aria-hidden="true"></div>
        <span class="pv num">${money(p.val)}</span>
        <span class="pc num ${cls(p.yoy)}">${pct(p.yoy) ? `${arrow(p.yoy)} ${pct(p.yoy)} yr` : "n/a"}</span>
      </div>`).join("") +
      (missing.length ? `<p class="peer-foot">No ${qLabel(D.latest_quarter)} figure in the standardized data for ${missing.map((r) => esc(r.b.short)).join(", ")}.</p>` : "");
    $("#peerList").querySelectorAll(".pb").forEach((b) => b.addEventListener("click", () => { location.hash = `#/${b.dataset.t}`; $("#banks").scrollIntoView(); }));
  }

  /* ---------- the data desk ---------- */
  function buildDesk() {
    const n = (l) => Q.checks.filter((c) => c.level === l).length;
    $("#deskSum").innerHTML = [["fail", "failed checks"], ["warn", "warnings"], ["info", "notes"]].map(([l, t]) => `<span class="dchip ${l}"><b class="num">${n(l)}</b>${t}</span>`).join("");
    const order = { fail: 0, warn: 1, info: 2 };
    const list = Q.checks.slice().sort((a, b) => order[a.level] - order[b.level]);
    const name = { fail: "Failed", warn: "Warning", info: "Note" };
    const row = (c) => `<div class="dfind"><span class="lvl ${c.level}">${name[c.level]}</span><span class="dcheck">${esc(c.check)}</span><span>${esc(c.message)}</span></div>`;
    const SHOW = 8;
    $("#deskList").innerHTML = list.slice(0, SHOW).map(row).join("");
    if (list.length > SHOW) {
      const more = document.createElement("button");
      more.className = "desk-more"; more.type = "button"; more.textContent = `Show all ${list.length} findings`;
      more.addEventListener("click", () => { $("#deskList").innerHTML = list.map(row).join(""); more.remove(); });
      $("#deskList").after(more);
    }
  }
})();
