// Follow the Money: Virginia campaign finance explorer.
// Summary pages read small JSON files; record-level pages query Parquet files in the browser with DuckDB-WASM.
import * as duckdb from "@duckdb/duckdb-wasm";
import { connectionsModule } from "./connections.js";
import { registryModule } from "./registry.js";
import { groupsModule } from "./groups.js";

const DATA = "data/";
const SBE = "https://cfreports.elections.virginia.gov/Report/";
// One page design serves several states. Which one this copy shows comes from its folder (/il/, /pa/), Virginia otherwise.
const STATES = {
  va: { code: "va", abbr: "VA", name: "Virginia", agency: "Virginia Department of Elections", since: "1999", full: true,
        source: "https://www.elections.virginia.gov/candidatepac-info/reporting/", sourceText: "the download center of report files from 1999 to today, and the report viewer for 2012 onward",
        link: (r, sched) => r.report_id > 0 ? `${SBE}Schedule${sched || "A"}/${r.report_id}` : null },
  il: { code: "il", abbr: "IL", name: "Illinois", agency: "Illinois State Board of Elections", since: "1994",
        source: "https://elections.il.gov/CampaignDisclosure/DownloadCampaignDisclosureData.aspx", sourceText: "the Board's disclosure data files, refreshed daily", link: () => null },
  tx: { code: "tx", abbr: "TX", name: "Texas", agency: "Texas Ethics Commission", since: "2000",
        source: "https://www.ethics.texas.gov/data-reports/campaign-finance/downloadable-database/", sourceText: "the Commission's full campaign finance database, refreshed nightly", link: () => null },
  co: { code: "co", abbr: "CO", name: "Colorado", agency: "Colorado Secretary of State", since: "2000",
        source: "https://tracer.sos.colorado.gov/PublicSite/DataDownload.aspx", sourceText: "TRACER bulk data files by year", link: () => null },
  wa: { code: "wa", abbr: "WA", name: "Washington", agency: "Washington Public Disclosure Commission", since: "2007",
        source: "https://www.pdc.wa.gov/political-disclosure-reporting-data/open-data", sourceText: "the Commission's open data tables of contributions, expenditures and loans, refreshed daily", link: () => null },
  pa: { code: "pa", abbr: "PA", name: "Pennsylvania", agency: "Pennsylvania Department of State", since: "2000",
        source: "https://www.pa.gov/agencies/dos/resources/voting-and-elections-resources/campaign-finance-data", sourceText: "the Department's yearly full exports of campaign finance reports", link: () => null },
  ca: { code: "ca", abbr: "CA", name: "California", agency: "California Secretary of State", since: "2000",
        source: "https://www.sos.ca.gov/campaign-lobbying/helpful-resources/raw-data-campaign-finance-and-lobbying-activity", sourceText: "the Cal-Access raw data export, refreshed daily (city, state and ZIP for donors; no street addresses)", link: () => null },
  in: { code: "in", abbr: "IN", name: "Indiana", agency: "Indiana Election Division", since: "2000",
        source: "https://campaignfinance.in.gov/PublicSite/Reporting/DataDownload.aspx", sourceText: "the Division's yearly bulk files of contributions and expenditures, grouped by committee and year", link: () => null },
  ok: { code: "ok", abbr: "OK", name: "Oklahoma", agency: "Oklahoma Ethics Commission", since: "2015",
        source: "https://guardian.ok.gov/PublicSite/DataDownload.aspx", sourceText: "the Commission's yearly Guardian data extracts, grouped by committee and filing day", link: () => null },
  ne: { code: "ne", abbr: "NE", name: "Nebraska", agency: "Nebraska Accountability and Disclosure Commission", since: "2021",
        source: "https://nadc-e.nebraska.gov/PublicSite/DataDownload.aspx", sourceText: "the Commission's yearly data extracts (its current system starts in 2021), grouped by committee and filing day", link: () => null },
  hi: { code: "hi", abbr: "HI", name: "Hawaii", agency: "Hawaii Campaign Spending Commission", since: "2008",
        source: "https://opendata.hawaii.gov/organization/campaign-spending-commission", sourceText: "the Commission's files on the state open data portal, grouped by committee and election period", link: () => null },
  nm: { code: "nm", abbr: "NM", name: "New Mexico", agency: "New Mexico Secretary of State", since: "2020",
        source: "https://login.cfis.sos.state.nm.us/#/dataDownload", sourceText: "the Campaign Finance Information System's data download (its current system starts in 2020)", link: () => null },
  mi: { code: "mi", abbr: "MI", name: "Michigan", agency: "Michigan Department of State", since: "1998",
        source: "https://mi-boe.entellitrak.com/etk-mi-boe-prod/page.request.do?page=gov.mi.boe.component.cfrexport.page.cfrexportdownload", sourceText: "the Department's yearly CFR export files of contributions, expenditures and other receipts, grouped by campaign statement", link: () => null },
  ga: { code: "ga", abbr: "GA", name: "Georgia", agency: "Georgia State Ethics Commission", since: "2025",
        source: "https://peachfile.ethics.ga.gov/public/cf/downloads", sourceText: "the Commission's PeachFile bulk downloads (its current system starts in 2025), grouped by committee and report", link: () => null },
  nc: { code: "nc", abbr: "NC", name: "North Carolina", agency: "North Carolina State Board of Elections", since: "1995",
        source: "https://cf.ncsbe.gov/CFTxnLkup/AdvancedSearch", sourceText: "the State Board's transaction search, exported month by month, grouped by committee and report", link: () => null },
  mn: { code: "mn", abbr: "MN", name: "Minnesota", agency: "Minnesota Campaign Finance Board", since: "2015",
        source: "https://cfb.mn.gov/reports-and-data/self-help/data-downloads/campaign-finance/", sourceText: "the Board's downloads of itemized contributions and spending over $200, grouped by committee and year", link: () => null },
};
const ST = STATES[(location.pathname.match(/\/(il|pa|tx|wa|co|ca|mn|in|ok|ne|hi|nm|mi|ga|nc)\//) || [])[1] || "va"];
if (ST.code !== "va") {
  document.title = `Follow the Money: ${ST.name} campaign finance`;
  document.querySelector(".brand small").textContent = ST.name;
  for (const h of ["#/registry", "#/groups", "#/elections"]) document.querySelector(`nav a[href="${h}"]`)?.remove();
  const f = document.querySelector("footer p"); if (f) f.firstChild.textContent = `Personal project, not official. Data from the ${ST.agency}'s campaign finance reports. `;
}
const app = document.getElementById("app");

// ---------- formatting ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (v, d = 0) => v == null || isNaN(v) ? "—" : (v < 0 ? "-$" : "$") + Math.abs(Number(v)).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });
const short$ = (v) => { if (v == null) return "—"; const a = Math.abs(v); const s = a >= 1e9 ? (a / 1e9).toFixed(1) + "B" : a >= 1e6 ? (a / 1e6).toFixed(1) + "M" : a >= 1e3 ? (a / 1e3).toFixed(0) + "K" : a.toFixed(0); return (v < 0 ? "-$" : "$") + s; };
const num = (v) => v == null ? "—" : Number(v).toLocaleString("en-US");
const toDate = (v) => { if (v == null) return null; if (v instanceof Date) return v; if (typeof v === "number" || typeof v === "bigint") return new Date(Number(v)); const d = new Date(String(v).length === 10 ? v + "T12:00:00" : v); return isNaN(d) ? null : d; };
const date = (v) => { const d = toDate(v); return d ? d.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" }) : "—"; };
const partyClass = (p) => { p = (p || "").toLowerCase(); return p.startsWith("dem") ? "party-D" : p.startsWith("rep") ? "party-R" : p ? "party-I" : ""; };
const normKey = (s) => (s || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
const sqlStr = (s) => "'" + String(s).replace(/'/g, "''") + "'";
const SCHED = { A: "Contribution", B: "In-kind contribution", C: "Refund, rebate or interest", D: "Expenditure", E: "Loan", F: "Debt", I: "Surplus funds" };
const MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
const cycleLabel = (c) => { const m = String(c || "").match(/^(\d{1,2})\/(\d{4})$/); return m ? `${MONTHS[+m[1] - 1] || m[1]} ${m[2]}` : String(c || ""); };
const cycleYear = (c) => { const m = String(c || "").match(/(\d{4})/); return m ? +m[1] : null; };
const set = (html) => { app.innerHTML = html; window.scrollTo(0, 0); };
const loading = (msg = "Loading…") => `<p class="loading">${esc(msg)}</p>`;

// ---------- data ----------
const cache = {};
const json = (name) => cache[name] ??= fetch(DATA + name, { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(name + " " + r.status); return r.json(); });
let committeeMap = null;
async function committees() {
  const list = await json("committees.json");
  if (!committeeMap) committeeMap = new Map(list.map((c) => [c.code, c]));
  return list;
}
const cname = (code) => committeeMap?.get(code)?.name || code || "Unknown committee";
const clink = (code) => `<a href="#/committee/${encodeURIComponent(code)}">${esc(cname(code))}</a>`;

// ---------- DuckDB ----------
let dbp = null;
function db() {
  return dbp ??= (async () => {
    const bundles = duckdb.getJsDelivrBundles();
    const bundle = await duckdb.selectBundle(bundles);
    const workerUrl = URL.createObjectURL(new Blob([`importScripts("${bundle.mainWorker}");`], { type: "text/javascript" }));
    const worker = new Worker(workerUrl);
    const d = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), worker);
    await d.instantiate(bundle.mainModule, bundle.pthreadWorker);
    URL.revokeObjectURL(workerUrl);
    const conn = await d.connect();
    return { d, conn, registered: new Set() };
  })();
}
async function files(names) {
  const { d, registered } = await db();
  const base = new URL(DATA + "pq/", location.href).href;
  for (const n of names) {
    if (!registered.has(n)) { await d.registerFileURL(n, base + n, duckdb.DuckDBDataProtocol.HTTP, false); registered.add(n); }
  }
  return "[" + names.map(sqlStr).join(",") + "]";
}
async function query(sql) {
  const { conn } = await db();
  const t = await conn.query(sql);
  return t.toArray().map((r) => r.toJSON());
}
const plain = (v) => typeof v === "bigint" ? Number(v) : v;

// ---------- charts (plain SVG) ----------
function barChart(data, { x, y, y2, h = 220, fmt = short$, label2 } = {}) {
  if (!data.length) return `<p class="muted">No data.</p>`;
  const W = 760, P = { l: 52, r: 10, t: 10, b: 26 };
  const max = Math.max(1, ...data.map((d) => Math.max(+d[y] || 0, y2 ? +d[y2] || 0 : 0)));
  const bw = (W - P.l - P.r) / data.length;
  const sy = (v) => P.t + (h - P.t - P.b) * (1 - (v || 0) / max);
  const ticks = [0, .25, .5, .75, 1].map((f) => max * f);
  const every = Math.ceil(data.length / 14);
  let s = `<svg viewBox="0 0 ${W} ${h}" role="img"><g class="grid">`;
  for (const t of ticks) s += `<line x1="${P.l}" x2="${W - P.r}" y1="${sy(t)}" y2="${sy(t)}"/><text x="${P.l - 6}" y="${sy(t) + 4}" text-anchor="end">${esc(fmt(t))}</text>`;
  s += `</g>`;
  data.forEach((d, i) => {
    const x0 = P.l + i * bw;
    const w = y2 ? bw * 0.4 : bw * 0.72;
    s += `<rect class="bar1" x="${x0 + bw * 0.12}" y="${sy(d[y])}" width="${w}" height="${Math.max(0, h - P.b - sy(d[y]))}"><title>${esc(d[x])}: ${esc(money(d[y]))}</title></rect>`;
    if (y2) s += `<rect class="bar2" x="${x0 + bw * 0.12 + w}" y="${sy(d[y2])}" width="${w}" height="${Math.max(0, h - P.b - sy(d[y2]))}"><title>${esc(d[x])}: ${esc(money(d[y2]))}</title></rect>`;
    if (i % every === 0) s += `<text x="${x0 + bw / 2}" y="${h - 8}" text-anchor="middle">${esc(d[x])}</text>`;
  });
  s += `</svg>`;
  const legend = y2 ? `<div class="legend"><span><i style="background:var(--accent)"></i>${esc(label2?.[0] || y)}</span><span><i style="background:var(--accent-2);opacity:.55"></i>${esc(label2?.[1] || y2)}</span></div>` : "";
  return `<div class="chart">${s}${legend}</div>`;
}
const COLORS = ["#0f766e", "#2563eb", "#dc2626", "#7c3aed", "#d97706", "#0891b2", "#65a30d", "#db2777", "#64748b"];
function stackChart(rows, { x, key, val, h = 240 }) {
  const xs = [...new Set(rows.map((r) => r[x]))].sort();
  const keys = Object.entries(rows.reduce((a, r) => (a[r[key]] = (a[r[key]] || 0) + (+r[val] || 0), a), {})).sort((a, b) => b[1] - a[1]).map((e) => e[0]);
  const top = keys.slice(0, 8);
  const grid = xs.map((xv) => { const o = { [x]: xv }; for (const r of rows) if (r[x] === xv) { const k = top.includes(r[key]) ? r[key] : "Other"; o[k] = (o[k] || 0) + (+r[val] || 0); } return o; });
  const all = [...top, ...(keys.length > 8 ? ["Other"] : [])];
  const W = 760, P = { l: 52, r: 10, t: 10, b: 26 };
  const max = Math.max(1, ...grid.map((g) => all.reduce((s, k) => s + (g[k] || 0), 0)));
  const bw = (W - P.l - P.r) / grid.length, sy = (v) => (h - P.t - P.b) * (v / max);
  let s = `<svg viewBox="0 0 ${W} ${h}"><g class="grid">`;
  for (const f of [0, .5, 1]) { const yy = P.t + (h - P.t - P.b) * (1 - f); s += `<line x1="${P.l}" x2="${W - P.r}" y1="${yy}" y2="${yy}"/><text x="${P.l - 6}" y="${yy + 4}" text-anchor="end">${esc(short$(max * f))}</text>`; }
  s += `</g>`;
  const every = Math.ceil(grid.length / 14);
  grid.forEach((g, i) => {
    let base = h - P.b;
    all.forEach((k, j) => { const hh = Math.max(0, sy(Math.max(0, g[k] || 0))); base -= hh; s += `<rect x="${P.l + i * bw + bw * .12}" y="${base}" width="${bw * .76}" height="${hh}" fill="${COLORS[j % COLORS.length]}"><title>${esc(g[x])} · ${esc(k)}: ${esc(money(g[k]))}</title></rect>`; });
    if (i % every === 0) s += `<text x="${P.l + i * bw + bw / 2}" y="${h - 8}" text-anchor="middle">${esc(g[x])}</text>`;
  });
  s += `</svg>`;
  return `<div class="chart">${s}<div class="legend">${all.map((k, j) => `<span><i style="background:${COLORS[j % COLORS.length]}"></i>${esc(k)}</span>`).join("")}</div></div>`;
}

// ---------- tables ----------
function table(cols, rows, { empty = "No records." } = {}) {
  if (!rows.length) return `<p class="muted">${esc(empty)}</p>`;
  return `<div class="scroll"><table><thead><tr>${cols.map((c) => `<th class="${c.n ? "n" : ""}">${esc(c.h)}</th>`).join("")}</tr></thead><tbody>` +
    rows.map((r) => `<tr>${cols.map((c) => `<td class="${c.n ? "n" : ""}">${c.f(r)}</td>`).join("")}</tr>`).join("") + `</tbody></table></div>`;
}
function toCSV(rows) {
  if (!rows.length) return "";
  const cols = Object.keys(rows[0]);
  const cell = (v) => { v = v instanceof Date ? v.toISOString().slice(0, 10) : plain(v); if (v == null) return ""; v = String(v); return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v; };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => cell(r[c])).join(","))].join("\n");
}
function download(name, rows) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([toCSV(rows)], { type: "text/csv" }));
  a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
const address = (r) => [r.address1, r.address2, [r.city, r.state].filter(Boolean).join(", "), r.zip].filter(Boolean).map(esc).join(", ");
const sbeLink = (r) => { const u = ST.link(r, r.sched); return u ? `<a class="small" href="${esc(u)}" target="_blank" rel="noopener">${ST.code === "va" ? "SBE" : "Source"} ↗</a>` : ST.code === "va" ? `<span class="muted small">pre-2012</span>` : ""; };
const verTag = (r) => !r.latest ? ` <span class="tag gray" title="A newer version of this report replaced it">earlier version</span>` : r.kind === "large" ? ` <span class="tag warn" title="24-hour report of a large gift or expense; it is also listed on the next regular report">24-hour report</span>` : "";

// ---------- pages ----------
async function home() {
  set(loading());
  const [meta, list, top, latest, trends] = await Promise.all([json("meta.json"), committees(), json("top.json"), json("latest.json"), json("trends.json")]);
  const years = meta.years || [];
  const yr = String(years.find((y) => top[y]?.recipients?.length > 5) || years[0]);
  const t = top[yr] || { recipients: [], donors: [] };
  const recordCount = Object.values(meta.counts || {}).reduce((a, b) => a + b, 0);
  const byYear = (trends.by_year || []).filter((r) => r.year >= 2005);
  const maxR = Math.max(1, ...t.recipients.map((r) => r.a));
  set(`
  <section class="hero">
    <h1>Follow the money in ${esc(ST.name)} politics</h1>
    <p class="sub">Every campaign finance record filed with the ${esc(ST.agency)}, from ${esc(ST.since)} to today. Nothing filtered out.</p>
    <form class="searchbar" onsubmit="event.preventDefault(); location.hash='#/find?q='+encodeURIComponent(this.q.value)">
      <input type="search" name="q" placeholder="Search a candidate, committee, donor or vendor" autofocus>
      <button>Search</button>
    </form>
  </section>
  <div class="grid g4" style="margin-bottom:18px">
    <div class="stat"><div class="v">${num(recordCount)}</div><div class="l">records filed</div></div>
    <div class="stat"><div class="v">${num(meta.committees)}</div><div class="l">committees</div></div>
    <div class="stat"><div class="v">${num(meta.donors)}</div><div class="l">donors</div></div>
    <div class="stat"><div class="v">${date(meta.latest_submitted)}</div><div class="l">newest filing</div></div>
  </div>
  <div class="card"><h2>Money raised and spent each year</h2>${barChart(byYear, { x: "year", y: "raised", y2: "spent", label2: ["Raised", "Spent"] })}
    <p class="small muted">Adds up every committee's newest regular reports, so money passed from one committee to another counts at each step. <a href="#/trends">More trends</a></p></div>
  <div class="grid g2">
    <div class="card"><h2>Top recipients in ${esc(yr)}</h2>
      ${table([{ h: "Committee", f: (r) => clink(r.c) + `<div class="bar-inline" style="width:${(r.a / maxR * 100).toFixed(1)}%"></div>` }, { h: "Raised", n: 1, f: (r) => money(r.a) }],
        t.recipients.slice(0, 12))}
    </div>
    <div class="card"><h2>Top donors in ${esc(yr)}</h2>
      ${table([{ h: "Donor", f: (r) => `<a href="#/donor/${encodeURIComponent(r.k)}">${esc(r.name)}</a><div class="small muted">${esc([r.city, r.state].filter(Boolean).join(", "))}</div>` }, { h: "Recipients", n: 1, f: (r) => num(r.rc) }, { h: "Given", n: 1, f: (r) => money(r.a) }],
        t.donors.slice(0, 12))}
    </div>
  </div>
  <div class="card"><h2>Latest filings</h2>
    ${table([{ h: "Filed", f: (r) => date(r.submitted) }, { h: "Committee", f: (r) => clink(r.committee_code) + (r.is_amendment ? ' <span class="tag gray">amendment</span>' : "") + (r.kind === "large" ? ' <span class="tag warn">24-hour report</span>' : "") },
      { h: "Period", f: (r) => `${date(r.start_date)} – ${date(r.end_date)}` }, { h: "Raised", n: 1, f: (r) => money(r.raised) }, { h: "Spent", n: 1, f: (r) => money(r.spent) },
      { h: "", f: (r) => sbeLink(r) }], latest.slice(0, 15))}
  </div>`);
}

async function find(params) {
  const q = params.get("q") || "";
  set(`<h1>Search results</h1><p class="sub">for “${esc(q)}”</p><div id="r1" class="card"><h2>Committees and candidates</h2>${loading()}</div>
    <div id="r2" class="card"><h2>Donors</h2>${loading()}</div><div id="r3" class="card"><h2>Vendors and payees</h2>${loading()}</div>`);
  const list = await committees();
  const words = normKey(q).split(" ").filter(Boolean);
  const hits = list.filter((c) => { const h = normKey([c.name, c.candidate, c.code, c.office, c.district].join(" ")); return words.every((w) => h.includes(w)); }).slice(0, 50);
  document.getElementById("r1").innerHTML = `<h2>Committees and candidates</h2>` + committeeTable(hits) + (hits.length === 50 ? `<p class="small"><a href="#/committees?q=${encodeURIComponent(q)}">See all matching committees</a></p>` : "");
  const [d, p] = await Promise.all([peopleSearch("donors", q, 25).catch((e) => e), peopleSearch("payees", q, 25).catch((e) => e)]);
  document.getElementById("r2").innerHTML = `<h2>Donors</h2>` + (d instanceof Error ? `<p class="err">${esc(d.message)}</p>` : donorTable(d)) + `<p class="small"><a href="#/donors?q=${encodeURIComponent(q)}">Open donor search</a></p>`;
  document.getElementById("r3").innerHTML = `<h2>Vendors and payees</h2>` + (p instanceof Error ? `<p class="err">${esc(p.message)}</p>` : payeeTable(p)) + `<p class="small"><a href="#/spending?q=${encodeURIComponent(q)}">Open spending search</a></p>`;
}

function committeeTable(rows) {
  return table([
    { h: "Committee", f: (c) => `<a href="#/committee/${encodeURIComponent(c.code)}">${esc(c.name)}</a><div class="small muted">${esc(c.type || "")}${c.terminated ? " · closed" : ""}</div>` },
    { h: "Candidate / office", f: (c) => c.candidate ? `<span class="${partyClass(c.party)}">${esc(c.candidate)}</span><div class="small muted">${esc([c.office, c.district].filter(Boolean).join(", "))}</div>` : `<span class="muted small">${esc(c.party || "")}</span>` },
    { h: "Years", f: (c) => esc([c.first_year, c.last_year].filter(Boolean).join("–")) },
    { h: "Raised (all reports)", n: 1, f: (c) => money(c.raised) },
    { h: "Cash on hand", n: 1, f: (c) => money(c.cash) + (c.cash_date ? `<div class="small muted">${date(c.cash_date)}</div>` : "") },
  ], rows, { empty: "No matching committees." });
}

async function committeesPage(params) {
  set(loading());
  const list = await committees();
  const types = [...new Set(list.map((c) => c.type).filter(Boolean))].sort();
  const q0 = params.get("q") || "", t0 = params.get("type") || "";
  set(`<h1>Committees</h1><p class="sub">Candidate campaigns, PACs, party and referendum committees that have filed with the state.</p>
    <div class="card"><div class="filters">
      <label>Name, candidate or code<input type="search" id="fq" value="${esc(q0)}" placeholder="e.g. Youngkin"></label>
      <label>Type<select id="ft"><option value="">All types</option>${types.map((t) => `<option ${t === t0 ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>
      <label>Active since<select id="fy"><option value="">Any year</option>${[...new Set(list.map((c) => c.last_year).filter(Boolean))].sort((a, b) => b - a).map((y) => `<option>${y}</option>`).join("")}</select></label>
      <label>Sort<select id="fs"><option value="raised">Most raised</option><option value="cash">Most cash on hand</option><option value="recent">Most recent filing</option><option value="name">Name</option></select></label>
    </div><div id="res"></div></div>`);
  let page = 0;
  const draw = () => {
    const words = normKey(fq.value).split(" ").filter(Boolean);
    let rows = list.filter((c) => (!ft.value || c.type === ft.value) && (!fy.value || (c.last_year || 0) >= +fy.value) &&
      (!words.length || words.every((w) => normKey([c.name, c.candidate, c.code, c.office, c.district].join(" ")).includes(w))));
    const s = fs.value;
    rows.sort(s === "name" ? (a, b) => (a.name || "").localeCompare(b.name || "") : s === "cash" ? (a, b) => (b.cash || 0) - (a.cash || 0) :
      s === "recent" ? (a, b) => String(b.last_period_end || "").localeCompare(String(a.last_period_end || "")) : (a, b) => (b.raised || 0) - (a.raised || 0));
    const per = 50, pages = Math.ceil(rows.length / per); page = Math.min(page, Math.max(0, pages - 1));
    res.innerHTML = `<p class="small muted">${num(rows.length)} committees</p>` + committeeTable(rows.slice(page * per, page * per + per)) +
      `<div class="pager"><button class="ghost" id="pv" ${page ? "" : "disabled"}>Previous</button><span class="small muted">Page ${page + 1} of ${Math.max(1, pages)}</span><button class="ghost" id="nx" ${page < pages - 1 ? "" : "disabled"}>Next</button></div>`;
    pv.onclick = () => { page--; draw(); }; nx.onclick = () => { page++; draw(); };
  };
  const [fq, ft, fy, fs, res] = ["fq", "ft", "fy", "fs", "res"].map((id) => document.getElementById(id));
  for (const el of [fq, ft, fy, fs]) el.oninput = () => { page = 0; draw(); };
  draw();
}

async function racesPage(params) {
  set(loading());
  const list = await committees();
  const cand = list.filter((c) => c.candidate && c.cycles?.length);
  const cycles = [...new Set(cand.flatMap((c) => c.cycles.map((x) => x.c)).filter((c) => c && c !== "0" && (cycleYear(c) || 0) > 1990))]
    .sort((a, b) => (cycleYear(b) || 0) - (cycleYear(a) || 0) || (parseInt(b) || 0) - (parseInt(a) || 0));
  const thisYear = new Date().getFullYear();
  const defaultCycle = cycles.find((c) => (cycleYear(c) || 0) <= thisYear + 1) || cycles[0];
  const c0 = params.get("cycle") || defaultCycle;
  set(`<h1>Races</h1><p class="sub">Candidate committees grouped by office and district for each election cycle. Totals come from each campaign's reports for that cycle.</p>
    <div class="card"><div class="filters">
      <label>Election<select id="cy">${cycles.map((c) => `<option value="${esc(c)}" ${c === c0 ? "selected" : ""}>${esc(cycleLabel(c))}</option>`).join("")}</select></label>
      <label>Office or district<input type="search" id="of" placeholder="e.g. Senate, District 12"></label>
    </div><div id="res"></div></div>`);
  const cy = document.getElementById("cy"), of = document.getElementById("of"), res = document.getElementById("res");
  const draw = () => {
    const words = normKey(of.value).split(" ").filter(Boolean);
    const groups = new Map();
    for (const c of cand) {
      const x = c.cycles.find((y) => y.c === cy.value); if (!x) continue;
      const g = [c.office || "Office not listed", c.district || ""].filter(Boolean).join(" · ");
      if (words.length && !words.every((w) => normKey(g).includes(w))) continue;
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push({ ...c, r: x.r, s: x.s });
    }
    const sorted = [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0], undefined, { numeric: true }));
    history.replaceState(null, "", `#/races?cycle=${encodeURIComponent(cy.value)}`);
    res.innerHTML = sorted.length ? sorted.map(([g, rows]) => `<h3 style="margin-top:18px">${esc(g)}</h3>` + table([
      { h: "Candidate", f: (c) => `<a href="#/committee/${encodeURIComponent(c.code)}"><span class="${partyClass(c.party)}">${esc(c.candidate)}</span></a><div class="small muted">${esc(c.name)}</div>` },
      { h: "Party", f: (c) => esc(c.party || "") }, { h: "Raised", n: 1, f: (c) => money(c.r) }, { h: "Spent", n: 1, f: (c) => money(c.s) },
      { h: "Cash on hand", n: 1, f: (c) => money(c.cash) }], rows.sort((a, b) => (b.r || 0) - (a.r || 0)))).join("") : `<p class="muted">No races match.</p>`;
  };
  cy.oninput = draw; of.oninput = draw; draw();
}

async function committeePage(code, params) {
  set(loading());
  const [meta, list] = await Promise.all([json("meta.json"), committees()]);
  const c = committeeMap.get(code);
  if (!c) return set(`<h1>Committee not found</h1><p class="muted">No committee with code ${esc(code)}.</p>`);
  const tab = params.get("tab") || "summary";
  const tabs = [["summary", "Summary"], ["contributions", "Contributions"], ["spending", "Spending"], ["other", "Loans, debts and other"], ["reports", "Reports"], ["connections", "Connections"], ...(ST.code === "va" ? [["registration", "Registration"]] : [])];
  set(`<p class="small"><a href="#/committees">Committees</a></p>
    <h1>${esc(c.name)}</h1>
    <p class="sub">${esc(c.type || "")}${c.candidate ? ` · <span class="${partyClass(c.party)}">${esc(c.candidate)}</span>` : ""}${c.party ? ` · ${esc(c.party)}` : ""}${c.office ? ` · ${esc([c.office, c.district].filter(Boolean).join(", "))}` : ""} · Code ${esc(c.code)}${c.terminated ? ' · <span class="tag gray">final report filed</span>' : ""}</p>
    <div class="grid g4" style="margin-bottom:18px">
      <div class="stat"><div class="v">${short$(c.raised)}</div><div class="l">raised, all reports</div></div>
      <div class="stat"><div class="v">${short$(c.spent)}</div><div class="l">spent, all reports</div></div>
      <div class="stat"><div class="v">${short$(c.cash)}</div><div class="l">cash on hand${c.cash_date ? " as of " + date(c.cash_date) : ""}</div></div>
      <div class="stat"><div class="v">${num(c.reports)}</div><div class="l">reports filed, ${esc([c.first_year, c.last_year].filter(Boolean).join("–"))}</div></div>
    </div>
    <div class="tabs">${tabs.map(([k, l]) => `<a class="${k === tab ? "on" : ""}" href="${k === "connections" || k === "registration" ? "#/" + k + "/" + encodeURIComponent(code) : "#/committee/" + encodeURIComponent(code) + "?tab=" + k}">${l}</a>`).join("")}</div>
    <div id="body">${loading("Loading this committee's records…")}</div>`);
  const body = document.getElementById("body");
  try {
    const txFiles = (meta.files.tx || []).filter((f) => f.cmin != null && f.cmin <= code && f.cmax >= code).map((f) => f.file);
    const tx = txFiles.length ? await files(txFiles) : null;
    const where = `committee_code = ${sqlStr(code)}`;
    if (tab === "summary") {
      const cyc = (c.cycles || []).map((x) => ({ cycle: cycleLabel(x.c).replace(/^(\w{3})\w* /, "$1 "), raised: x.r, spent: x.s }));
      let topD = [], topP = [];
      if (tx) [topD, topP] = await Promise.all([
        query(`select any_value(name) AS name, any_value(city) AS city, any_value(state) AS state, name_key || '|' || zip5 k, sum(amount) a, count(*) n from read_parquet(${tx}) where ${where} and sched in ('A','B') and latest and kind <> 'large' and name_key is not null group by name_key, zip5 order by a desc limit 25`),
        query(`select any_value(name) AS name, name_key || '|' || zip5 k, sum(amount) a, count(*) n, any_value(detail) AS p from read_parquet(${tx}) where ${where} and sched = 'D' and latest and name_key is not null group by name_key, zip5 order by a desc limit 25`)]);
      body.innerHTML = `<div class="card"><h2>By election cycle</h2>${barChart(cyc, { x: "cycle", y: "raised", y2: "spent", label2: ["Raised", "Spent"] })}</div>
        <div class="grid g2"><div class="card"><h2>Top donors</h2>${donorMini(topD)}</div><div class="card"><h2>Top payees</h2>${table([
          { h: "Payee", f: (r) => `<a href="#/payee/${encodeURIComponent(r.k)}">${esc(r.name)}</a><div class="small muted">${esc(r.p || "")}</div>` },
          { h: "Payments", n: 1, f: (r) => num(plain(r.n)) }, { h: "Total", n: 1, f: (r) => money(r.a) }], topP)}</div></div>`;
    } else if (tab === "reports") {
      const rp = await files([].concat(meta.files.reports));
      const rows = await query(`select * from read_parquet(${rp}) where ${where} order by end_date desc nulls last, submitted desc nulls last`);
      body.innerHTML = `<div class="card">${table([
        { h: "Period", f: (r) => `${date(r.start_date)} – ${date(r.end_date)}` },
        { h: "Type", f: (r) => esc(r.filing_type || "") + (r.is_amendment ? ` <span class="tag gray">amendment ${esc(r.amendment_count ?? "")}</span>` : "") + (r.latest ? "" : ' <span class="tag gray">replaced</span>') + (r.kind === "large" ? ' <span class="tag warn">24-hour report</span>' : "") },
        { h: "Filed", f: (r) => date(r.submitted || r.filing_date) },
        { h: "Raised", n: 1, f: (r) => money(r.contributions_total) }, { h: "Spent", n: 1, f: (r) => money(r.expenditures) },
        { h: "Ending cash", n: 1, f: (r) => money(r.ending_balance ?? r.ending_balance_h) },
        { h: "Original", f: (r) => ST.code !== "va" ? "" : r.report_id > 0 ? `<a class="small" href="${SBE}ScheduleA/${esc(r.report_id)}" target="_blank" rel="noopener">SBE ↗</a> <a class="small" href="${SBE}ReportXML/${esc(r.report_id)}" target="_blank" rel="noopener">XML ↗</a>` : '<span class="muted small">pre-2012</span>' }], rows)}
        <div class="pager"><button class="ghost" id="dl">Download CSV</button></div></div>`;
      document.getElementById("dl").onclick = () => download(`${code}-reports.csv`, rows);
    } else {
      const sch = tab === "contributions" ? ["A", "B"] : tab === "spending" ? ["D"] : ["C", "E", "F", "I"];
      if (!tx) { body.innerHTML = `<div class="card"><p class="muted">No itemized records.</p></div>`; return; }
      await recordBrowser(body, { tx, base: `${where} and sched in (${sch.map(sqlStr).join(",")})`, fname: `${code}-${tab}`, showCommittee: false });
    }
  } catch (e) { body.innerHTML = `<div class="card err">Couldn't load records: ${esc(e.message)}</div>`; }
}

function donorMini(rows) {
  return table([{ h: "Donor", f: (r) => `<a href="#/donor/${encodeURIComponent(r.k)}">${esc(r.name)}</a><div class="small muted">${esc([r.city, r.state].filter(Boolean).join(", "))}</div>` },
    { h: "Gifts", n: 1, f: (r) => num(plain(r.n)) }, { h: "Total", n: 1, f: (r) => money(r.a) }], rows);
}

// A filterable, paged list of transaction records with CSV download.
async function recordBrowser(el, { tx, base, fname, showCommittee }) {
  el.innerHTML = `<div class="card"><div class="filters">
      <label>Name, employer, occupation, purpose or place<input type="search" id="rq" placeholder="Filter these records"></label>
      <label>From<input type="number" id="ry1" placeholder="year" style="width:90px"></label>
      <label>To<input type="number" id="ry2" placeholder="year" style="width:90px"></label>
      <label>Minimum $<input type="number" id="ram" style="width:110px"></label>
      <label>Sort<select id="rs"><option value="date desc">Newest first</option><option value="date asc">Oldest first</option><option value="amount desc">Largest first</option><option value="name asc">Name</option></select></label>
      <label class="toggle"><input type="checkbox" id="rall"> Include earlier report versions and 24-hour reports</label>
    </div><div id="rres">${loading()}</div></div>`;
  const g = (id) => el.querySelector("#" + id);
  let page = 0, timer;
  const per = 100;
  const draw = async () => {
    const parts = [base];
    if (!g("rall").checked) parts.push("latest and kind <> 'large'");
    const words = normKey(g("rq").value).split(" ").filter(Boolean);
    for (const w of words) parts.push(`lower(concat_ws(' ', name, employer, occupation, detail, city, state, zip, address1)) like ${sqlStr("%" + w + "%")}`);
    if (g("ry1").value) parts.push(`year >= ${+g("ry1").value}`);
    if (g("ry2").value) parts.push(`year <= ${+g("ry2").value}`);
    if (g("ram").value) parts.push(`amount >= ${+g("ram").value}`);
    const w = parts.join(" and ");
    const box = g("rres");
    box.innerHTML = loading();
    try {
      const [{ n, total, hidden }] = await query(`select count(*) n, sum(amount) total, (select count(*) from read_parquet(${tx}) where ${base} and not (latest and kind <> 'large')) hidden from read_parquet(${tx}) where ${w}`);
      const rows = await query(`select * from read_parquet(${tx}) where ${w} order by ${g("rs").value} nulls last, record_id limit ${per} offset ${page * per}`);
      const pages = Math.ceil(plain(n) / per);
      box.innerHTML = `<p class="small muted">${num(plain(n))} records · ${money(total)}${!g("rall").checked && plain(hidden) ? ` · ${num(plain(hidden))} records from earlier report versions or 24-hour reports are hidden; tick the box above to show them` : ""}</p>` +
        recordTable(rows, showCommittee) +
        `<div class="pager"><button class="ghost" id="dl">Download CSV (up to 100,000 rows)</button><button class="ghost" id="pv" ${page ? "" : "disabled"}>Previous</button><span class="small muted">Page ${page + 1} of ${Math.max(1, pages)}</span><button class="ghost" id="nx" ${page < pages - 1 ? "" : "disabled"}>Next</button></div>`;
      g("pv").onclick = () => { page--; draw(); }; g("nx").onclick = () => { page++; draw(); };
      g("dl").onclick = async () => { g("dl").disabled = true; const all = await query(`select * exclude (name_key) from read_parquet(${tx}) where ${w} order by ${g("rs").value} nulls last limit 100000`); download(fname + ".csv", all); g("dl").disabled = false; };
    } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  };
  for (const id of ["rq", "ry1", "ry2", "ram", "rs", "rall"]) g(id).oninput = () => { page = 0; clearTimeout(timer); timer = setTimeout(draw, 350); };
  draw();
}

function recordTable(rows, showCommittee) {
  return table([
    { h: "Date", f: (r) => r.date == null && r.date_as_filed ? `${esc(r.date_as_filed)} <span class="tag gray" title="Shown as written in the filing">as filed</span>` : date(r.date) },
    ...(showCommittee ? [{ h: "Committee", f: (r) => clink(r.committee_code) }] : []),
    { h: "Type", f: (r) => `<span class="small">${esc(SCHED[r.sched] || r.sched)}</span>${verTag(r)}` },
    { h: "Name and address", f: (r) => `<strong>${r.sched === "D" ? `<a href="#/payee/${encodeURIComponent((r.name_key || "") + "|" + (r.zip5 || ""))}">${esc(r.name)}</a>` : (r.sched === "A" || r.sched === "B") && r.name_key ? `<a href="#/donor/${encodeURIComponent(r.name_key + "|" + (r.zip5 || ""))}">${esc(r.name)}</a>` : esc(r.name)}</strong><div class="small muted">${address(r)}</div>` },
    { h: "Details", f: (r) => [r.employer && `Employer: ${esc(r.employer)}`, r.occupation && `Occupation: ${esc(r.occupation)}`, r.employment_place && `Works in: ${esc(r.employment_place)}`, r.detail && esc(r.detail),
      r.valuation_basis && `Valued by: ${esc(r.valuation_basis)}`, r.authorizing_name && `Authorized by: ${esc(r.authorizing_name)}`, r.loan_balance != null && `Loan balance: ${money(r.loan_balance)}`, r.coborrower && `Co-borrower: ${esc(r.coborrower)}`]
      .filter(Boolean).map((x) => `<div class="small">${x}</div>`).join("") },
    { h: "Amount", n: 1, f: (r) => (r.amount == null && r.amount_as_filed ? esc(r.amount_as_filed) : money(r.amount, 2)) + (r.total_to_date != null ? `<div class="small muted">${money(r.total_to_date)} to date</div>` : "") },
    { h: "", f: sbeLink },
  ], rows);
}

// ---------- donors & payees (sorted Parquet, searched by name prefix) ----------
async function peopleSearch(kind, q, limit = 50) {
  const meta = await json("meta.json");
  const key = normKey(q);
  if (key.length < 2) return [];
  const parts = key.split(" ");
  // Names are stored last name first. Try the words as typed and with the last word moved to the front.
  const keys = [...new Set([key, parts.length > 1 ? [parts[parts.length - 1], ...parts.slice(0, -1)].join(" ") : key])];
  const fl = (meta.files[kind] || []).filter((f) => keys.some((k) => f.min <= k + "\uffff" && f.max >= k)).map((f) => f.file);
  if (!fl.length) return [];
  const src = await files(fl);
  const cols = kind === "donors" ? "donor_key k, name, city, state, zip, employer, occupation, total, gifts n, recipients, first_date, last_date"
    : "payee_key k, name, city, state, total, payments n, payers, first_date, last_date";
  return query(`select ${cols} from read_parquet(${src}) where ${keys.map((k) => `name_key like ${sqlStr(k + "%")}`).join(" or ")} order by total desc nulls last limit ${limit}`);
}
function donorTable(rows) {
  return table([{ h: "Donor", f: (r) => `<a href="#/donor/${encodeURIComponent(r.k)}">${esc(r.name)}</a><div class="small muted">${esc([r.city, r.state, r.zip].filter(Boolean).join(", "))}</div>` },
    { h: "Employer / occupation", f: (r) => esc([r.employer, r.occupation].filter(Boolean).join(" · ")) },
    { h: "Years", f: (r) => esc([toDate(r.first_date)?.getUTCFullYear(), toDate(r.last_date)?.getUTCFullYear()].filter(Boolean).join("–")) },
    { h: "Recipients", n: 1, f: (r) => num(plain(r.recipients)) }, { h: "Total given", n: 1, f: (r) => money(r.total) }], rows, { empty: "No matching donors." });
}
function payeeTable(rows) {
  return table([{ h: "Payee", f: (r) => `<a href="#/payee/${encodeURIComponent(r.k)}">${esc(r.name)}</a><div class="small muted">${esc([r.city, r.state].filter(Boolean).join(", "))}</div>` },
    { h: "Paid by", n: 1, f: (r) => num(plain(r.payers)) + " committees" },
    { h: "Years", f: (r) => esc([toDate(r.first_date)?.getUTCFullYear(), toDate(r.last_date)?.getUTCFullYear()].filter(Boolean).join("–")) },
    { h: "Total received", n: 1, f: (r) => money(r.total) }], rows, { empty: "No matching payees." });
}

async function peoplePage(kind, params) {
  const top = await json("top.json"), meta = await json("meta.json");
  await committees();
  const isD = kind === "donors";
  const yr = String(meta.years.find((y) => top[y]?.[isD ? "donors" : "payees"]?.length > 5) || meta.years[0]);
  const q0 = params.get("q") || "";
  set(`<h1>${isD ? "Donors" : "Spending"}</h1>
    <p class="sub">${isD ? `Everyone itemized as giving to a ${esc(ST.name)} committee, as listed in the filings. Donors are grouped by name and ZIP code.` : `Every vendor and payee that ${esc(ST.name)} committees reported paying. Payees are grouped by name and ZIP code.`}</p>
    <div class="card"><form class="searchbar" id="f"><input type="search" name="q" value="${esc(q0)}" placeholder="${isD ? "Last name, first name (e.g. Smith John) or company" : "Vendor name (e.g. Facebook)"}"><button>Search</button></form><div id="res" style="margin-top:14px"></div></div>
    <div class="card"><h2>Top ${isD ? "donors" : "payees"} in ${esc(yr)}</h2>${isD ? table([{ h: "Donor", f: (r) => `<a href="#/donor/${encodeURIComponent(r.k)}">${esc(r.name)}</a><div class="small muted">${esc([r.city, r.state].filter(Boolean).join(", "))}</div>` }, { h: "Recipients", n: 1, f: (r) => num(r.rc) }, { h: "Given", n: 1, f: (r) => money(r.a) }], top[yr]?.donors || [])
      : table([{ h: "Payee", f: (r) => `<a href="#/payee/${encodeURIComponent(r.k)}">${esc(r.name)}</a><div class="small muted">${esc([r.city, r.state].filter(Boolean).join(", "))}</div>` }, { h: "Committees", n: 1, f: (r) => num(r.pc) }, { h: "Received", n: 1, f: (r) => money(r.a) }], top[yr]?.payees || [])}</div>
    ${isD ? `<div class="card"><h2>Top employers of donors in ${esc(yr)}</h2>${table([{ h: "Employer", f: (r) => `<a href="#/search?q=${encodeURIComponent(r.e)}&s=A&y1=${yr}&y2=${yr}">${esc(r.e)}</a>` }, { h: "People", n: 1, f: (r) => num(r.people) }, { h: "Given", n: 1, f: (r) => money(r.a) }], top[yr]?.employers || [])}</div>` : ""}`);
  const f = document.getElementById("f"), res = document.getElementById("res");
  const run = async (q) => {
    if (!q) { res.innerHTML = ""; return; }
    history.replaceState(null, "", `#/${isD ? "donors" : "spending"}?q=${encodeURIComponent(q)}`);
    res.innerHTML = loading("Searching…");
    try { const rows = await peopleSearch(kind, q, 100); res.innerHTML = isD ? donorTable(rows) : payeeTable(rows); }
    catch (e) { res.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  };
  f.onsubmit = (e) => { e.preventDefault(); run(f.q.value.trim()); };
  if (q0) run(q0);
}

async function personPage(kind, key) {
  set(loading());
  const meta = await json("meta.json"); await committees();
  const isD = kind === "donors";
  const nk = key.split("|")[0];
  const fl = (meta.files[kind] || []).filter((f) => f.min <= nk && f.max >= nk).map((f) => f.file);
  const src = await files(fl);
  const [p] = await query(`select * from read_parquet(${src}) where ${isD ? "donor_key" : "payee_key"} = ${sqlStr(key)} limit 1`);
  if (!p) return set(`<h1>Not found</h1><p class="muted">No ${isD ? "donor" : "payee"} matches this link.</p>`);
  const list = (isD ? p.gifts_list : p.pay_list) || [];
  const items = (list.toArray ? list.toArray() : list).map((x) => x.toJSON ? x.toJSON() : x);
  const counted = items.filter((x) => x.l);
  const byC = new Map();
  for (const x of counted) byC.set(x.c, (byC.get(x.c) || 0) + (x.a || 0));
  const byY = new Map();
  for (const x of counted) { const y = toDate(x.d)?.getUTCFullYear(); if (y) byY.set(y, (byY.get(y) || 0) + (x.a || 0)); }
  const yrs = [...byY.entries()].sort((a, b) => a[0] - b[0]).map(([year, a]) => ({ year, a }));
  const topC = [...byC.entries()].sort((a, b) => b[1] - a[1]);
  set(`<p class="small"><a href="#/${isD ? "donors" : "spending"}">${isD ? "Donors" : "Spending"}</a></p>
    <h1>${esc(p.name)}</h1>
    <p class="sub">${isD ? address(p) : esc([p.city, p.state].filter(Boolean).join(", "))}${isD && (p.employer || p.occupation) ? ` · ${esc([p.employer, p.occupation].filter(Boolean).join(", "))}` : ""}</p>
    <div class="grid g4" style="margin-bottom:18px">
      <div class="stat"><div class="v">${short$(p.total)}</div><div class="l">${isD ? "given" : "received"}</div></div>
      <div class="stat"><div class="v">${num(counted.length)}</div><div class="l">${isD ? "gifts" : "payments"}</div></div>
      <div class="stat"><div class="v">${num(byC.size)}</div><div class="l">committees</div></div>
      <div class="stat"><div class="v">${esc([toDate(p.first_date)?.getUTCFullYear(), toDate(p.last_date)?.getUTCFullYear()].filter(Boolean).join("–"))}</div><div class="l">years active</div></div>
    </div>
    <div class="grid g2"><div class="card"><h2>By year</h2>${barChart(yrs, { x: "year", y: "a" })}</div>
      <div class="card"><h2>${isD ? "Recipients" : "Paid by"}</h2>${table([{ h: "Committee", f: (r) => clink(r[0]) }, { h: "Total", n: 1, f: (r) => money(r[1]) }], topC.slice(0, 15))}</div></div>
    <div class="card"><h2>Every ${isD ? "gift" : "payment"}</h2>
      <p class="small muted">Grouped by name and ZIP code as written in the filings, so one person can appear under more than one entry. Totals leave out earlier report versions and 24-hour reports, which repeat items listed on regular reports; they are still shown below.</p>
      ${table([{ h: "Date", f: (r) => date(r.d) }, { h: "Committee", f: (r) => clink(r.c) }, ...(isD ? [{ h: "Type", f: (r) => esc(SCHED[r.s] || r.s) }] : [{ h: "Purpose", f: (r) => esc(r.p || "") }]),
        { h: "Amount", n: 1, f: (r) => money(r.a, 2) + (r.l ? "" : ' <span class="tag gray">not counted</span>') }, { h: "", f: (r) => sbeLink({ report_id: r.r, sched: isD ? r.s : "D" }) }], items)}
      <div class="pager"><button class="ghost" id="dl">Download CSV</button></div></div>`);
  if (isD && ST.code === "va") grp().donorBadges(key).then((h) => { if (h) document.querySelector("#app .grid.g2")?.insertAdjacentHTML("beforebegin", h); }).catch(() => {});
  document.getElementById("dl").onclick = () => download(`${normKey(p.name).replace(/ /g, "-")}.csv`, items.map((x) => ({ date: toDate(x.d)?.toISOString().slice(0, 10), committee_code: x.c, committee: cname(x.c), amount: x.a, report_id: x.r, schedule: x.s, purpose: x.p, counted_in_totals: x.l })));
}

async function searchPage(params) {
  const meta = await json("meta.json"); await committees();
  const years = meta.years.filter((y) => y > 0);
  const y2d = params.get("y2") || years[0], y1d = params.get("y1") || years[0];
  set(`<h1>Search all records</h1><p class="sub">Look through every itemized record across all committees. Pick a span of years to keep searches quick.</p>
    <div class="card"><div class="filters">
      <label>Words to find (name, employer, occupation, purpose, address)<input type="search" id="sq" value="${esc(params.get("q") || "")}" style="min-width:280px"></label>
      <label>Record type<select id="ss"><option value="">All types</option>${Object.entries(SCHED).map(([k, v]) => `<option value="${k}" ${params.get("s") === k ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
      <label>From<select id="sy1">${years.map((y) => `<option ${String(y) === String(y1d) ? "selected" : ""}>${y}</option>`).join("")}</select></label>
      <label>To<select id="sy2">${years.map((y) => `<option ${String(y) === String(y2d) ? "selected" : ""}>${y}</option>`).join("")}</select></label>
      <label>State<input type="text" id="st" maxlength="2" style="width:70px" placeholder="${ST.abbr}"></label>
      <label>ZIP<input type="text" id="sz" maxlength="5" style="width:90px"></label>
      <button id="go">Search</button>
    </div><div id="out"></div></div>`);
  const g = (id) => document.getElementById(id);
  g("go").onclick = async () => {
    const a = Math.min(+g("sy1").value, +g("sy2").value), b = Math.max(+g("sy1").value, +g("sy2").value);
    const fl = meta.files.tx.filter((f) => f.year >= a && f.year <= b).map((f) => f.file);
    if (!fl.length) { g("out").innerHTML = `<p class="muted">No records for those years.</p>`; return; }
    const parts = [`year between ${a} and ${b}`];
    if (g("ss").value) parts.push(`sched = ${sqlStr(g("ss").value)}`);
    if (g("st").value.trim()) parts.push(`upper(state) = ${sqlStr(g("st").value.trim().toUpperCase())}`);
    if (g("sz").value.trim()) parts.push(`zip5 = ${sqlStr(g("sz").value.trim())}`);
    history.replaceState(null, "", `#/search?q=${encodeURIComponent(g("sq").value)}&s=${g("ss").value}&y1=${a}&y2=${b}`);
    g("out").innerHTML = loading(`Reading ${fl.length} data files…`);
    const tx = await files(fl);
    const words = normKey(g("sq").value).split(" ").filter(Boolean);
    const base = parts.join(" and ") + words.map((w) => ` and lower(concat_ws(' ', name, employer, occupation, detail, city, state, zip, address1)) like ${sqlStr("%" + w + "%")}`).join("");
    await recordBrowser(g("out"), { tx, base, fname: "va-campaign-finance-search", showCommittee: true });
  };
  if (params.get("q")) g("go").click();
}

async function trendsPage() {
  set(loading());
  const t = await json("trends.json");
  const inState = (t.in_state || []).filter((r) => r.year >= 2005).map((r) => ({ year: r.year, va: r.va || 0, other: r.other || 0 }));
  const sizes = (t.size || []).filter((r) => r.year >= 2005);
  set(`<h1>Trends</h1><p class="sub">How ${esc(ST.name)} campaign money has changed over time.</p>
    <div class="card"><h2>Raised and spent by year</h2>${barChart((t.by_year || []).filter((r) => r.year >= 2000), { x: "year", y: "raised", y2: "spent", label2: ["Raised", "Spent"] })}</div>
    <div class="card"><h2>Money raised by type of committee</h2>${stackChart((t.by_type || []).filter((r) => r.year >= 2000), { x: "year", key: "type", val: "raised" })}</div>
    <div class="grid g2">
      <div class="card"><h2>Itemized gifts from ${esc(ST.name)} vs. elsewhere</h2>${barChart(inState, { x: "year", y: "va", y2: "other", label2: [`From ${ST.name} addresses`, "From other states"] })}</div>
      <div class="card"><h2>Gifts by size</h2>${stackChart(sizes, { x: "year", key: "bucket", val: "amount" })}</div>
    </div>
    <div class="card"><h2>Itemized contributions by month since 2012</h2>${barChart((t.by_month || []).map((r) => ({ ...r, m: r.month })), { x: "m", y: "amount" })}</div>
    <p class="small muted">Yearly totals add up every committee, so money passed between committees (for example from a PAC or party to a campaign, or through ActBlue or WinRed) counts at each step. They use each committee's newest regular report for that period, so amended reports and 24-hour reports aren't counted twice. Gift-level charts use itemized gifts over $100, which are the ones listed by name.</p>`);
}

async function about() {
  const meta = await json("meta.json");
  set(`<h1>About Follow the Money</h1>
    <div class="card"><h2>Where the data comes from</h2>
      <p>Every record comes from the campaign finance reports that committees file with the ${esc(ST.agency)}. The site downloads the agency's published files and rebuilds from them:</p>
      <ul>
        <li><a href="${esc(ST.source)}" target="_blank" rel="noopener">${esc(ST.agency)}, campaign finance data</a>: ${esc(ST.sourceText)}.</li>
      </ul>
      <p>Last rebuilt ${date(meta.built)}${meta.sbe_latest_folder ? ` from files through ${esc(meta.sbe_latest_folder)}` : ""}.</p></div>
    <div class="card"><h2>How it's put together</h2>
      <ul>
        <li><strong>Nothing is removed.</strong> Every row in the agency's files is kept and searchable, including amended and replaced reports and every field the filings contain.</li>
        <li><strong>Totals avoid double counting.</strong> When a committee amends a report, totals use the newest version. 24-hour reports of large gifts and expenses, which repeat items that appear on the next regular report, are left out of totals but still shown.</li>
        <li><strong>Donors and payees</strong> are grouped by the name and ZIP code written in the filings. The same person may appear more than once if their name or ZIP was written differently.</li>
        ${ST.code === "va" ? `<li><strong>Reports from 1999 to 2011</strong> use the state's older file layout, which has no link to an online report.</li>
        <li>Each record from 2012 on links to the original report on the Department's site.</li>` : ""}
      </ul></div>`);
}

let connMod = null, regMod = null, grpMod = null;
const grp = () => grpMod ??= groupsModule({ esc, money, short$, num, set, loading, json, committees, cmap: () => committeeMap, cname, clink, files, query, sqlStr, table, normKey, date, partyClass });
const reg = () => regMod ??= registryModule({ esc, num, set, loading, json, committees, cmap: () => committeeMap, files, query, sqlStr, table, normKey });
const conn = () => connMod ??= connectionsModule({ esc, money, short$, num, set, loading, json, committees, cmap: () => committeeMap, cname, files, query, sqlStr, plain, partyClass, table });

// ---------- router ----------
async function route() {
  const h = location.hash.slice(1) || "/";
  const [path, qs] = h.split("?");
  const params = new URLSearchParams(qs || "");
  const seg = path.split("/").filter(Boolean).map(decodeURIComponent);
  document.body.classList.remove("nav-open");
  document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("on", a.getAttribute("href") === "#/" + (seg[0] || "")));
  try {
    if (!seg.length) return await home();
    switch (seg[0]) {
      case "find": return await find(params);
      case "committees": return await committeesPage(params);
      case "races": return await racesPage(params);
      case "committee": return await committeePage(seg[1], params);
      case "donors": return await peoplePage("donors", params);
      case "donor": return await personPage("donors", seg.slice(1).join("/"));
      case "spending": return await peoplePage("payees", params);
      case "payee": return await personPage("payees", seg.slice(1).join("/"));
      case "connections": return await conn().page(seg[1], params);
      case "registry": return await reg().search(params);
      case "groups": return await grp().page(params);
      case "group": return await grp().group(seg[1]);
      case "elections": return await grp().elections(params);
      case "registration": return await reg().detail(seg.slice(1).join("/"));
      case "search": return await searchPage(params);
      case "trends": return await trendsPage();
      case "about": return await about();
      default: set(`<h1>Page not found</h1><p><a href="#/">Go home</a></p>`);
    }
  } catch (e) { console.error(e); set(`<h1>Something went wrong</h1><p class="err">${esc(e.message)}</p>`); }
}
window.addEventListener("hashchange", route);
json("meta.json").then((m) => { document.getElementById("updated").textContent = `Last updated ${date(m.built)}.`; }).catch(() => {});
committees().catch(() => {});
route();
