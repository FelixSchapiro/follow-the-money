// Outside groups and other sources: IRS 527 groups, tax-exempt donors, state contractors, election results.
export function groupsModule(h) {
  const { esc, money, short$, num, set, loading, json, committees, cmap, cname, clink, files, query, sqlStr, table, normKey, date, partyClass } = h;
  const NOTE = `<p class="small muted">Matched by organization name after leaving out words like Inc, LLC and The, so a match means the names agree, not that it is proven to be the same organization.</p>`;
  const dlink = (k, name) => `<a href="#/donor/${encodeURIComponent(k)}">${esc(name)}</a>`;
  const arr = (v) => v == null ? [] : Array.isArray(v) ? v : typeof v.toArray === "function" ? [...v.toArray()] : [...v];

  async function page(params) {
    set(loading());
    const tab = params.get("tab") || "527";
    const tabs = [["527", "527 political groups"], ["nonprofits", "Nonprofit donors"], ["contractors", "State contractors who give"]];
    const [groups, np, cs] = await Promise.all([json("groups.json").catch(() => []), json("nonprofit_donors.json").catch(() => []), json("contractors.json").catch(() => []), committees()]);
    let body = "";
    if (tab === "527") body = `<p class="sub">National and out-of-state political groups that file with the IRS instead of SBE (Forms 8871 and 8872), and that either gave to Virginia committees or were paid by them. Their IRS reports show who funds them.</p>${NOTE}` +
      table([{ h: "Group", f: (g) => `<a href="#/group/${encodeURIComponent(g.ein)}">${esc(g.name)}</a><div class="small muted">${esc([g.city, g.state].filter(Boolean).join(", "))}</div>` },
             { h: "Given in Virginia (SBE)", n: 1, f: (g) => g.sbe_total ? money(g.sbe_total) : "—" },
             { h: "Paid to Virginia committees (IRS)", n: 1, f: (g) => g.to_va ? money(g.to_va) : "—" },
             { h: "Its own donors (IRS)", n: 1, f: (g) => g.donations ? money(g.donations) : "—" }], groups, { empty: "No 527 groups matched yet." });
    if (tab === "nonprofits") body = `<p class="sub">Donors to Virginia committees whose names match a tax-exempt organization registered in Virginia with the IRS. 501(c)(4) groups don't have to name their donors.</p>${NOTE}` +
      table([{ h: "Donor", f: (r) => dlink(r.donor_key, r.name) + `<div class="small muted">IRS: ${esc(r.irs_name)}, ${esc(r.city || "")}</div>` },
             { h: "Type", f: (r) => esc(r.kind) },
             { h: "Given", n: 1, f: (r) => money(r.total) }, { h: "Committees", n: 1, f: (r) => num(r.recipients) }], np, { empty: "No nonprofit donors matched yet." });
    if (tab === "contractors") body = `<p class="sub">Donors to Virginia committees whose names match a vendor paid through eVA, the state's purchasing system, fiscal year 2016 on.</p>${NOTE}` +
      table([{ h: "Donor", f: (r) => dlink(r.donor_key, r.name) + `<div class="small muted">eVA vendor: ${esc(r.vendor)}${r.city ? ", " + esc(r.city) : ""}</div>` },
             { h: "State purchases", n: 1, f: (r) => money(r.contracts_total) + `<div class="small muted">FY${esc(r.fy0)}${r.fy1 !== r.fy0 ? "–" + esc(r.fy1) : ""}</div>` },
             { h: "Top buyers", f: (r) => `<span class="small">${arr(r.agencies).slice(0, 3).map((a) => esc(a.e) + " " + esc(short$(a.a))).join("; ")}</span>` },
             { h: "Political giving", n: 1, f: (r) => money(r.political_total) }], cs, { empty: "No state contractors matched yet." });
    set(`<h1>Outside groups and contractors</h1>
      <div class="tabs">${tabs.map(([k, l]) => `<a class="${k === tab ? "on" : ""}" href="#/groups?tab=${k}">${l}</a>`).join("")}</div>${body}`);
  }

  async function group(ein) {
    set(loading());
    const [groups, meta] = await Promise.all([json("groups.json"), json("meta.json"), committees()]);
    const g = groups.find((x) => x.ein === ein);
    if (!g) return set(`<h1>Group not found</h1><p><a href="#/groups">Outside groups</a></p>`);
    let donors = [], pays = [];
    if (meta.files?.irs_donors) donors = await query(`select * from read_parquet(${await files([meta.files.irs_donors])}) where ein = ${sqlStr(ein)} order by total desc limit 500`);
    if (meta.files?.irs_va_payments) pays = await query(`select * from read_parquet(${await files([meta.files.irs_va_payments])}) where ein = ${sqlStr(ein)} limit 500`);
    set(`<p class="small"><a href="#/groups">Outside groups</a></p><h1>${esc(g.name)}</h1>
      <p class="sub">527 political organization · EIN ${esc(g.ein)} · ${esc([g.city, g.state].filter(Boolean).join(", "))}</p>
      <div class="grid g4" style="margin-bottom:18px">
        <div class="stat"><div class="v">${short$(g.sbe_total)}</div><div class="l">given in Virginia (SBE)</div></div>
        <div class="stat"><div class="v">${short$(g.to_va)}</div><div class="l">paid to Virginia committees (IRS)</div></div>
        <div class="stat"><div class="v">${short$(g.donations)}</div><div class="l">raised, all IRS reports</div></div>
        <div class="stat"><div class="v">${num(g.donation_count)}</div><div class="l">itemized donations</div></div></div>
      <div class="grid g2">
        <div class="card"><h2>About</h2><dl>${[["Purpose", g.purpose], ["Custodian of records", g.custodian], ["Contact", g.contact], ["Email", g.email], ["Established", g.established]].filter((x) => x[1]).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
          ${arr(g.officers).length ? `<h3>Officers and directors (IRS Form 8871)</h3><ul class="plain small">${arr(g.officers).map((o) => `<li>${esc(o)}</li>`).join("")}</ul>` : ""}
          ${arr(g.donor_keys).length ? `<h3>As a donor in SBE records</h3><ul class="plain small">${arr(g.donor_keys).map((k) => `<li>${dlink(k, k.split("|")[0])}</li>`).join("")}</ul>` : ""}</div>
        <div class="card"><h2>Virginia committees it paid (IRS)</h2>${table([{ h: "Committee", f: (r) => clink(r.c) }, { h: "Amount", n: 1, f: (r) => money(r.a) }], arr(g.recips))}</div></div>
      <div class="card"><h2>Its largest donors (IRS Form 8872)</h2><p class="small muted">Grouped by name and ZIP code. Up to 500 shown.</p>
        ${table([{ h: "Donor", f: (r) => `<strong>${esc(r.name)}</strong><div class="small muted">${esc([r.city, r.state].filter(Boolean).join(", "))}${r.employer || r.occupation ? " · " + esc([r.employer, r.occupation].filter(Boolean).join(", ")) : ""}</div>` },
                 { h: "Years", f: (r) => esc([String(r.first_date || "").slice(0, 4), String(r.last_date || "").slice(0, 4)].filter((v, i, a) => v && a.indexOf(v) === i).join("–")) },
                 { h: "Total", n: 1, f: (r) => money(r.total) }], donors)}</div>
      <div class="card"><h2>Payments to Virginia recipients (IRS)</h2>
        ${table([{ h: "Date", f: (r) => esc(String(r.date || "").slice(0, 10)) }, { h: "Recipient", f: (r) => `${esc(r.name)}<div class="small muted">${esc(r.city || "")}</div>` }, { h: "Purpose", f: (r) => esc(r.purpose || "") }, { h: "Amount", n: 1, f: (r) => money(r.amount) }], pays)}</div>`);
  }

  async function elections(params) {
    set(loading());
    const [yrs, meta] = await Promise.all([json("elections_years.json").catch(() => []), json("meta.json"), committees()]);
    if (!yrs.length || !meta.files?.elections) return set(`<h1>Election results</h1><p class="muted">Results are still being collected. Check back soon.</p>`);
    const y = +(params.get("y") || yrs.find((x) => x.contests > 20)?.year || yrs[0].year);
    const q = params.get("q") || "";
    set(`<h1>Election results</h1><p class="sub">Official results from the Virginia Department of Elections, with each winner's and challenger's campaign money where the candidate matches an SBE committee.</p>
      <div class="filters"><label>Year<select id="ey">${yrs.map((x) => `<option ${x.year === y ? "selected" : ""}>${x.year}</option>`).join("")}</select></label>
        <label style="flex:1">Filter<input id="eq" type="search" value="${esc(q)}" placeholder="Office, district or candidate"></label></div><div id="er">${loading()}</div>`);
    const go = () => { location.hash = "#/elections?" + new URLSearchParams({ y: document.getElementById("ey").value, ...(document.getElementById("eq").value ? { q: document.getElementById("eq").value } : {}) }); };
    document.getElementById("ey").onchange = go; document.getElementById("eq").onchange = go;
    const rows = await query(`select * replace (strftime(date, '%Y-%m-%d') as date) from read_parquet(${await files([meta.files.elections])}) where "year" = ${y} order by date desc, office, district, votes desc`);
    const k = normKey(q);
    const contests = new Map();
    for (const r of rows) { if (k && !normKey([r.office, r.district, r.candidate].join(" ")).includes(k)) continue; const id = r.contest_id; if (!contests.has(id)) contests.set(id, []); contests.get(id).push(r); }
    document.getElementById("er").innerHTML = [...contests.values()].slice(0, 400).map((cs) => {
      const c0 = cs[0], tot = cs.reduce((s, r) => s + (Number(r.votes) || 0), 0);
      return `<div class="card"><h3>${esc(c0.office)}${c0.district ? " · " + esc(c0.district) : ""}</h3><p class="small muted">${esc(date(c0.date))} · ${esc(c0.election_type || "")}${c0.primary_party ? " · " + esc(c0.primary_party) + " primary" : ""}</p>
        ${table([{ h: "Candidate", f: (r) => `${r.winner ? "<strong>" : ""}${esc(r.candidate)}${r.winner ? "</strong> ✓" : ""}<div class="small ${partyClass(r.party)}">${esc(r.party || "")}</div>` },
                 { h: "Votes", n: 1, f: (r) => num(Number(r.votes)) + `<div class="small muted">${tot ? ((Number(r.votes) / tot) * 100).toFixed(1) + "%" : ""}</div>` },
                 { h: "Raised (all reports)", n: 1, f: (r) => r.code && cmap().get(r.code) ? `<a href="#/committee/${encodeURIComponent(r.code)}">${esc(short$(cmap().get(r.code).raised))}</a>` : `<span class="muted">—</span>` }], cs)}</div>`;
    }).join("") || `<p class="muted">No contests match.</p>`;
  }

  async function donorBadges(key) {
    const [g, np, cs] = await Promise.all([json("groups.json").catch(() => []), json("nonprofit_donors.json").catch(() => []), json("contractors.json").catch(() => [])]);
    const out = [];
    for (const x of g) if (arr(x.donor_keys).includes(key)) out.push(`This donor's name matches <a href="#/group/${encodeURIComponent(x.ein)}">${esc(x.name)}</a>, a 527 political group that reports its own donors to the IRS.`);
    for (const x of np) if (x.donor_key === key) out.push(`This donor's name matches ${esc(x.irs_name)}, a ${esc(x.kind)} registered with the IRS (EIN ${esc(x.ein)}).`);
    for (const x of cs) if (x.donor_key === key) out.push(`This donor's name matches eVA vendor ${esc(x.vendor)}, paid ${esc(money(x.contracts_total))} by state agencies since FY${esc(x.fy0)}.`);
    return out.length ? `<div class="card"><h2>Also found in other records</h2><ul class="plain">${out.map((s) => `<li>${s}</li>`).join("")}</ul>${NOTE}</div>` : "";
  }
  return { page, group, elections, donorBadges };
}
