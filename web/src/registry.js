// Registrations: each committee's Statement of Organization (treasurer, officers, bank, addresses) as filed with SBE.
export function registryModule(h) {
  const { esc, num, set, loading, json, committees, cmap, files, query, sqlStr, table, normKey } = h;
  const SBE_COMMITTEE = "https://cfreports.elections.virginia.gov/Committee/Index/";
  const SBE_STATEMENT = (g) => `https://cf.elections.virginia.gov/Printable/StatementOfOrganization/${g}/pdf/cfreports`;
  const TITLES = { candidate: "Candidate", treasurer: "Treasurer", custodian: "Custodian of the books", officers: "Officer",
    committee: "Committee contact", affiliated: "Affiliated organization", election: "Election", bank: "Bank (depository)",
    books: "Where the books are kept", agencies: "Other registrations", scope: "Area and scope", filing: "Filing method", activity: "Activity" };
  const ORDER = Object.keys(TITLES);
  const FIELD_LABELS = { committee_name: "Name on statement", email: "Email", phone: "Phone", fax: "Fax", website: "Website", county: "County or city of residence",
    office: "Office sought", district: "District", party: "Party", year: "Year of election", election_type: "Type of election", title: "Title",
    bank: "Bank", bank_other: "Other bank", purpose: "Purpose", business_address: "Business address", name: "Name" };
  const SKIP = new Set(["role", "person", "salutation", "first", "middle", "last", "suffix"]);
  const addrKinds = [["home_", "Home address"], ["business_", "Business address"], ["", "Address"], ["2_", "Second address"], ["other_", "Other bank location"]];

  function addresses(b) {
    const out = [];
    for (const [p, label] of addrKinds) {
      const parts = [b[p + "street"], b[p + "suite"], [b[p + "city"], b[p + "state"]].filter(Boolean).join(", "), b[p + "zip"]].filter(Boolean);
      if (parts.length) out.push([label, parts.join(", ")]);
    }
    return out;
  }
  const isAddr = (k) => /^(home_|business_|2_|other_)?(street|suite|city|state|zip)$/.test(k);

  function blockCard(b) {
    const rows = [];
    if (b.person) rows.push(["Name", b.person]);
    for (const [k, v] of Object.entries(b)) if (!SKIP.has(k) && !isAddr(k) && v) rows.push([FIELD_LABELS[k] || k.replace(/_/g, " "), v]);
    rows.push(...addresses(b));
    return `<div class="card reg"><h3>${esc(TITLES[b.role] || b.role)}</h3><dl>${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>`;
  }

  async function search(params) {
    set(loading());
    const [idx] = await Promise.all([json("registry_index.json").catch(() => null), committees()]);
    if (!idx) return set(`<h1>Registrations</h1><p class="muted">Registration records are still being collected from SBE. Check back soon.</p>`);
    const types = [...new Set(idx.map((r) => r.type).filter(Boolean))].sort();
    const q = params.get("q") || "", ty = params.get("type") || "";
    set(`<h1>Registrations</h1>
      <p class="sub">Search every committee registered with the Virginia Department of Elections by name, candidate, treasurer, custodian of the books or city. Details come from each committee's Statement of Organization.</p>
      <div class="filters"><label style="flex:1">Search<input id="rq" type="search" value="${esc(q)}" placeholder="Committee, candidate, treasurer or city"></label>
        <label>Type<select id="rt"><option value="">All types</option>${types.map((t) => `<option ${t === ty ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label></div>
      <div id="rr"></div>
      <p class="small muted">${num(idx.length)} registrations. Voter ID and taxpayer ID numbers on the statements are left out. Everything else is shown as SBE published it.</p>`);
    const rq = document.getElementById("rq"), rt = document.getElementById("rt"), rr = document.getElementById("rr");
    const draw = () => {
      const k = normKey(rq.value), t = rt.value;
      history.replaceState(null, "", "#/registry?" + new URLSearchParams({ ...(rq.value ? { q: rq.value } : {}), ...(t ? { type: t } : {}) }).toString());
      if (k.length < 2 && !t) { rr.innerHTML = `<p class="muted">Type at least two letters, or pick a type.</p>`; return; }
      const terms = k.split(" ").filter(Boolean);
      const hits = idx.filter((r) => (!t || r.type === t) && terms.every((w) => normKey([r.name, r.cand, r.treasurer, r.custodian, r.city, r.code].join(" ")).includes(w)));
      rr.innerHTML = table([
        { h: "Committee", f: (r) => `<a href="#/registration/${encodeURIComponent(r.code || r.guid)}">${esc(r.name)}</a><div class="small muted">${esc(r.type || "")}${r.code ? " · " + esc(r.code) : ""}</div>` },
        { h: "Candidate", f: (r) => esc(r.cand || "") },
        { h: "Treasurer", f: (r) => r.treasurer ? `<a href="#/registry?q=${encodeURIComponent(r.treasurer)}">${esc(r.treasurer)}</a>` : `<span class="muted">not read</span>` },
        { h: "Where", f: (r) => esc([r.city, r.state].filter(Boolean).join(", ")) },
      ], hits.slice(0, 300), { empty: "No registrations match." }) + (hits.length > 300 ? `<p class="small muted">Showing 300 of ${num(hits.length)}. Add a word to narrow it down.</p>` : "");
    };
    let timer; rq.oninput = () => { clearTimeout(timer); timer = setTimeout(draw, 150); }; rt.onchange = draw; draw();
  }

  async function detail(id) {
    set(loading());
    const [meta, idx] = await Promise.all([json("meta.json"), json("registry_index.json").catch(() => []), committees()]);
    if (!meta.files?.registry) return set(`<h1>Registration</h1><p class="muted">Registration records are still being collected from SBE. Check back soon.</p>`);
    const src = await files([meta.files.registry]);
    const rows = await query(`select * from read_parquet(${src}) where code = ${sqlStr(id)} or guid = ${sqlStr(id)} limit 1`);
    if (!rows.length) return set(`<h1>Registration not found</h1><p class="muted">No Statement of Organization on file for ${esc(id)}.</p><p><a href="#/registry">Search registrations</a></p>`);
    const r = rows[0];
    const P = (s) => { try { return JSON.parse(s || "null"); } catch { return null; } };
    const blocks = (P(r.blocks) || []).sort((a, b) => ORDER.indexOf(a.role) - ORDER.indexOf(b.role));
    const checked = P(r.checked) || [], dates = P(r.dates) || {}, supports = P(r.supports) || [];
    const c = r.code ? cmap().get(r.code) : null;
    const sameT = r.treasurer ? idx.filter((x) => x.treasurer && normKey(x.treasurer) === normKey(r.treasurer) && x.guid !== r.guid) : [];
    set(`<p class="small"><a href="#/registry">Registrations</a></p>
      <h1>${esc(r.name)}</h1>
      <p class="sub">${esc(r.type || r.form || "")}${r.code ? " · " + esc(r.code) : ""}${r.statement ? " · " + esc(r.statement === "amended" ? "amended statement" : "original statement") : ""}${r.effective ? ", effective " + esc(r.effective) : ""}</p>
      <p class="small">${c ? `<a href="#/committee/${encodeURIComponent(r.code)}">Money raised and spent</a> · <a href="#/connections/${encodeURIComponent(r.code)}">Connections</a> · ` : ""}<a href="${SBE_COMMITTEE}${esc(r.guid)}" target="_blank" rel="noopener">SBE committee page ↗</a> · <a href="${SBE_STATEMENT(esc(r.guid))}" target="_blank" rel="noopener">Statement of Organization (PDF) ↗</a></p>
      <div class="grid g2">${blocks.filter((b) => !["scope", "filing", "activity"].includes(b.role)).map(blockCard).join("") || `<p class="muted">This statement's layout could not be read field by field. The full text is below.</p>`}</div>
      ${sameT.length ? `<div class="card"><h2>Other committees with treasurer ${esc(r.treasurer)}</h2><p class="small muted">Matched by name only.</p><ul class="plain">${sameT.slice(0, 50).map((x) => `<li><a href="#/registration/${encodeURIComponent(x.code || x.guid)}">${esc(x.name)}</a> <span class="small muted">${esc(x.type || "")}</span></li>`).join("")}</ul></div>` : ""}
      ${checked.length || Object.keys(dates).length ? `<div class="card"><h2>Other details</h2>
        ${checked.length ? `<p class="small muted">Boxes checked on the statement</p><ul class="plain">${checked.map((x) => `<li>☑ ${esc(x.option)}</li>`).join("")}</ul>` : ""}
        ${Object.keys(dates).length ? `<dl>${Object.entries(dates).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : ""}</div>` : ""}
      ${supports.length ? `<div class="card"><h2>Candidates it supports or opposes</h2><ul class="plain">${supports.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></div>` : ""}
      <details class="card"><summary>Full statement text</summary><pre class="stmt">${esc(r.text || "")}</pre></details>
      <p class="small muted">Read from SBE's Statement of Organization${r.fetched ? " on " + esc(String(r.fetched).slice(0, 10)) : ""}. Voter ID and taxpayer ID numbers are left out.</p>`);
  }
  return { search, detail };
}
