// Connections: links between committees from money they exchanged, payees they share, and filing contacts.
import { forceSimulation, forceLink, forceManyBody, forceCenter, forceCollide } from "d3-force";

export const KINDS = {
  money: { label: "Money between committees", kinds: ["gave", "got"], color: "#0f766e" },
  officer: { label: "Same treasurer or officer", kinds: ["officer"], color: "#be123c" },
  staff: { label: "Same people paid", kinds: ["staff"], color: "#7c3aed" },
  vendor: { label: "Same vendors paid", kinds: ["vendor"], color: "#2563eb" },
  contact: { label: "Same filing email, phone or address", kinds: ["email", "phone", "address"], color: "#d97706" },
  authorizer: { label: "Same name authorized spending", kinds: ["authorizer"], color: "#64748b" },
};
const arr = (v) => v == null ? [] : Array.isArray(v) ? v : typeof v.toArray === "function" ? [...v.toArray()] : [...v];
const groupOf = (kind) => Object.keys(KINDS).find((g) => KINDS[g].kinds.includes(kind));

export function connectionsModule(h) {
  const { esc, money, short$, num, set, loading, json, committees, cmap, cname, files, query, sqlStr, plain, partyClass, table } = h;

  function reasons(rows, code) {
    const out = [];
    for (const r of rows) {
      const items = arr(r.items).map((i) => (i.toJSON ? i.toJSON() : i));
      const years = r.y0 ? ` (${r.y0}${r.y1 && r.y1 !== r.y0 ? "–" + r.y1 : ""})` : "";
      const more = r.shared > items.length ? ` and ${num(r.shared - items.length)} more` : "";
      const payees = () => items.map((i) => `<a href="#/payee/${encodeURIComponent(i.k)}">${esc(i.label)}</a> <span class="muted">(${esc(short$(i.aa))} / ${esc(short$(i.ab))}, paid by ${num(plain(i.x))} committees)</span>`).join("; ");
      const vals = () => items.map((i) => esc(i.label)).join("; ");
      switch (r.kind) {
        case "gave": out.push(`Gave ${esc(money(r.amount))} in ${num(r.shared)} records${years}`); break;
        case "got": out.push(`Received ${esc(money(r.amount))} in ${num(r.shared)} records${years}`); break;
        case "staff": out.push(`Both paid ${num(r.shared)} of the same people: ${payees()}${more}`); break;
        case "vendor": out.push(`Both paid ${num(r.shared)} of the same businesses: ${payees()}${more}`); break;
        case "email": out.push(`Same filing email: ${vals()}`); break;
        case "phone": out.push(`Same filing phone: ${vals()}`); break;
        case "address": out.push(`Same committee address: ${vals()}`); break;
        case "officer": out.push(`Same treasurer or officer: ${vals()}`); break;
        case "authorizer": out.push(`Same name authorized spending: ${vals()} <span class="tag gray">name match only</span>`); break;
      }
    }
    return out;
  }

  function linkFiles(meta, codes) {
    const all = meta.files?.links || [];
    return all.filter((f) => codes.some((c) => f.min <= c && f.max >= c)).map((f) => f.file);
  }

  function nodeClass(c) {
    if (!c) return "n-other";
    const t = (c.type || "").toLowerCase();
    if (c.candidate || t.includes("candidate")) return "n-cand " + partyClass(c.party);
    if (t.includes("party")) return "n-party";
    if (t.includes("action") || t.includes("pac")) return "n-pac";
    if (t.includes("referendum")) return "n-ref";
    return "n-other";
  }

  function draw(center, nodes, edges) {
    const W = 760, H = 560;
    const ns = nodes.map((n) => ({ ...n, r: 4 + Math.min(11, Math.sqrt(Math.max(0, cmap().get(n.id)?.raised || 0)) / 1200) }));
    const maxS = Math.max(1, ...edges.map((e) => e.s));
    const es = edges.map((e) => ({ ...e }));
    const sim = forceSimulation(ns)
      .force("link", forceLink(es).id((d) => d.id).distance((e) => (e.center ? 230 : 160) - 110 * (e.s / maxS)).strength((e) => e.center ? 0.6 : 0.08))
      .force("charge", forceManyBody().strength(-500))
      .force("center", forceCenter(W / 2, H / 2))
      .force("collide", forceCollide().radius((d) => d.r + 16))
      .stop();
    for (let i = 0; i < 500; i++) sim.tick();
    // fit the layout to the frame
    const pad = 46, xs = ns.map((n) => n.x), ys = ns.map((n) => n.y);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const k = Math.min((W - 2 * pad) / Math.max(1, x1 - x0), (H - 2 * pad) / Math.max(1, y1 - y0));
    for (const n of ns) { n.x = pad + (n.x - x0) * k + ((W - 2 * pad) - (x1 - x0) * k) / 2; n.y = pad + (n.y - y0) * k + ((H - 2 * pad) - (y1 - y0) * k) / 2; }
    const labelled = new Set([center, ...[...ns].sort((a, b) => (b.strength || 0) - (a.strength || 0)).slice(0, 10).map((n) => n.id)]);
    let s = `<svg class="net" viewBox="0 0 ${W} ${H}" role="img" aria-label="Map of connected committees">`;
    for (const e of es) {
      const col = KINDS[e.g]?.color || "#94a3b8";
      s += `<line x1="${e.source.x.toFixed(1)}" y1="${e.source.y.toFixed(1)}" x2="${e.target.x.toFixed(1)}" y2="${e.target.y.toFixed(1)}" stroke="${col}" stroke-opacity="${e.center ? 0.7 : 0.16}" stroke-width="${(e.center ? 1.2 + 4 * e.s / maxS : 0.8 + 2 * e.s / maxS).toFixed(2)}"><title>${esc(cname(e.source.id))} and ${esc(cname(e.target.id))}: ${esc(e.kinds.map((k) => KINDS[groupOf(k)]?.label).filter((v, i, a) => v && a.indexOf(v) === i).join(", "))}</title></line>`;
    }
    for (const n of ns) {
      const c = cmap().get(n.id);
      const nm = cname(n.id);
      s += `<a href="#/connections/${encodeURIComponent(n.id)}"><g class="node ${nodeClass(c)}${n.id === center ? " center" : ""}">
        <circle cx="${n.x.toFixed(1)}" cy="${n.y.toFixed(1)}" r="${n.r.toFixed(1)}"><title>${esc(nm)}${c?.raised ? " · raised " + esc(short$(c.raised)) : ""}</title></circle>
        ${labelled.has(n.id) ? `<text x="${n.x.toFixed(1)}" y="${(n.y + n.r + 12).toFixed(1)}" text-anchor="middle">${esc(nm.length > 26 ? nm.slice(0, 24) + "…" : nm)}</text>` : ""}</g></a>`;
    }
    s += `</svg>`;
    const legend = `<div class="legend">${Object.values(KINDS).map((k) => `<span><i style="background:${k.color}"></i>${esc(k.label)}</span>`).join("")}</div>
      <div class="legend small"><span><i class="dot n-cand party-D"></i>Democratic candidate</span><span><i class="dot n-cand party-R"></i>Republican candidate</span><span><i class="dot n-cand"></i>Other candidate</span><span><i class="dot n-pac"></i>PAC</span><span><i class="dot n-party"></i>Party committee</span><span><i class="dot n-other"></i>Other</span></div>`;
    return `<div class="chart">${s}${legend}</div>`;
  }

  const CAVEAT = `<p class="small muted">A connection means two committees' reports share a record: money sent between them, the same payee (same name and ZIP code), the same filing contact, or the same treasurer or officer on their registration records (in Virginia, Statements of Organization). It does not show wrongdoing. Matching is by name, so different people or businesses with the same name can be joined by mistake, and payees or contacts shared by very many committees (like ad platforms or the post office) are left out of the map and listed on the <a href="#/connections">Connections</a> page instead.</p>`;

  async function landing(params) {
    set(loading());
    const [hubs, list] = await Promise.all([json("hubs.json"), committees()]);
    const caps = hubs.caps || {};
    set(`<h1>Connections</h1>
      <p class="sub">See how committees link to each other through money, shared consultants, vendors and staff, and shared filing contacts.</p>
      <div class="card"><label class="small muted" for="cq">Find a committee to map</label>
        <input id="cq" type="search" placeholder="Committee or candidate name" style="width:100%;margin-top:6px"><div id="cr"></div></div>
      ${CAVEAT}
      <div class="grid g2">
        <div class="card"><h2>Paid by the most committees</h2>
          <p class="small muted">Payees with more than ${num(caps.payees)} paying committees link too many committees to draw, so they are only listed here.</p>
          ${table([{ h: "Payee", f: (r) => `<a href="#/payee/${encodeURIComponent(r.k)}">${esc(r.name)}</a>${r.person ? ' <span class="tag gray">person</span>' : ""}` },
                   { h: "Committees", n: 1, f: (r) => num(r.committees) }, { h: "Paid", n: 1, f: (r) => short$(r.amount) }], (hubs.payees || []).slice(0, 60))}</div>
        <div class="card"><h2>Shared filing contacts</h2>
          <p class="small muted">The same email, phone, mailing address, authorizing name, or treasurer or officer on many committees' records, often a compliance firm.</p>
          ${table([{ h: "Contact", f: (r) => `<details><summary>${esc(r.label)} <span class="tag gray">${esc(r.kind)}</span></summary><div class="small">${r.codes.map((c) => `<a href="#/connections/${encodeURIComponent(c)}">${esc(cname(c))}</a>`).join(", ")}${r.committees > r.codes.length ? ` and ${num(r.committees - r.codes.length)} more` : ""}</div></details>` },
                   { h: "Committees", n: 1, f: (r) => num(r.committees) }], (hubs.contacts || []).slice(0, 60))}</div>
      </div>
      <div class="card"><h2>Largest transfers between committees</h2>
        ${table([{ h: "From", f: (r) => `<a href="#/connections/${encodeURIComponent(r.src)}">${esc(cname(r.src))}</a>` },
                 { h: "To", f: (r) => `<a href="#/connections/${encodeURIComponent(r.dst)}">${esc(cname(r.dst))}</a>` },
                 { h: "Years", f: (r) => esc([r.y0, r.y1].filter(Boolean).filter((v, i, a) => a.indexOf(v) === i).join("–")) },
                 { h: "Amount", n: 1, f: (r) => money(r.amount) }], (hubs.money || []).slice(0, 50))}</div>`);
    const cq = document.getElementById("cq"), cr = document.getElementById("cr");
    cq.oninput = () => {
      const k = cq.value.toLowerCase().trim();
      if (k.length < 2) { cr.innerHTML = ""; return; }
      const hits = list.filter((c) => (c.name || "").toLowerCase().includes(k) || (c.candidate || "").toLowerCase().includes(k)).slice(0, 15);
      cr.innerHTML = hits.length ? `<ul class="plain">${hits.map((c) => `<li><a href="#/connections/${encodeURIComponent(c.code)}">${esc(c.name)}</a> <span class="small muted">${esc(c.type || "")} · ${esc(short$(c.raised))}</span></li>`).join("")}</ul>` : `<p class="muted small">No committee matches.</p>`;
    };
  }

  async function page(code, params) {
    if (!code) return landing(params);
    set(loading());
    const [meta] = await Promise.all([json("meta.json"), committees()]);
    const c = cmap().get(code);
    const on = new Set((params.get("k") || Object.keys(KINDS).join(",")).split(",").filter((g) => KINDS[g]));
    const size = Math.min(60, Math.max(5, +params.get("n") || 25));
    const kindList = [...on].flatMap((g) => KINDS[g].kinds);
    const qs = (o) => { const p = new URLSearchParams(params); for (const [k, v] of Object.entries(o)) p.set(k, v); return "#/connections/" + encodeURIComponent(code) + "?" + p.toString(); };
    set(`<p class="small"><a href="#/connections">Connections</a></p>
      <h1>${esc(c?.name || code)}</h1>
      <p class="sub">${c ? `${esc(c.type || "")}${c.candidate ? ` · <span class="${partyClass(c.party)}">${esc(c.candidate)}</span>` : ""} · ` : ""}<a href="#/committee/${encodeURIComponent(code)}">Committee page</a></p>
      <div class="filters">${Object.entries(KINDS).map(([g, k]) => `<label class="chk"><input type="checkbox" data-g="${g}" ${on.has(g) ? "checked" : ""}><i style="background:${k.color}"></i>${esc(k.label)}</label>`).join("")}
        <label class="small">Show <select id="nsize">${[10, 25, 40, 60].map((v) => `<option ${v === size ? "selected" : ""}>${v}</option>`).join("")}</select> connections</label></div>
      <div id="net">${loading("Mapping connections…")}</div>
      ${CAVEAT}
      <div id="why"></div>`);
    const go = () => { const ks = [...document.querySelectorAll(".filters input[data-g]")].filter((x) => x.checked).map((x) => x.dataset.g); location.hash = qs({ k: ks.join(",") || "money", n: document.getElementById("nsize").value }); };
    document.querySelectorAll(".filters input[data-g]").forEach((x) => (x.onchange = go));
    document.getElementById("nsize").onchange = go;
    const net = document.getElementById("net"), why = document.getElementById("why");
    const own = linkFiles(meta, [code]);
    if (!own.length) { net.innerHTML = `<p class="muted">No connections found for this committee.</p>`; return; }
    const src = await files(own);
    const kin = kindList.map(sqlStr).join(",");
    const rows = (await query(`select b, kind, shared, amount, y0, y1, items, score from read_parquet(${src}) where a = ${sqlStr(code)} and kind in (${kin})`)).map((r) => ({ ...r, shared: plain(r.shared), y0: plain(r.y0), y1: plain(r.y1) }));
    const byB = new Map();
    for (const r of rows) { const o = byB.get(r.b) || { b: r.b, s: 0, rows: [] }; o.s += r.score; o.rows.push(r); byB.set(r.b, o); }
    const ranked = [...byB.values()].sort((a, b) => b.s - a.s);
    if (!ranked.length) { net.innerHTML = `<p class="muted">No connections of the kinds you picked.</p>`; return; }
    const top = ranked.slice(0, size);
    const ids = top.map((t) => t.b);
    const cross = ids.length > 1 ? await query(`select a, b, sum(score) s, list(distinct kind) kinds from read_parquet(${await files(linkFiles(meta, ids))})
       where a in (${ids.map(sqlStr).join(",")}) and b in (${ids.map(sqlStr).join(",")}) and a < b and kind in (${kin}) group by 1, 2`) : [];
    const domKind = (rs) => { const m = {}; for (const r of rs) { const g = groupOf(r.kind); m[g] = (m[g] || 0) + r.score; } return Object.entries(m).sort((a, b) => b[1] - a[1])[0][0]; };
    const nodes = [{ id: code, strength: Infinity }, ...top.map((t) => ({ id: t.b, strength: t.s }))];
    const edges = [...top.map((t) => ({ source: code, target: t.b, s: t.s, g: domKind(t.rows), kinds: t.rows.map((r) => r.kind), center: true })),
      ...cross.map((x) => { const ks = arr(x.kinds); const m = {}; ks.forEach((k) => (m[groupOf(k)] = 1)); return { source: x.a, target: x.b, s: x.s, g: Object.keys(m)[0], kinds: ks, center: false }; })];
    net.innerHTML = draw(code, nodes, edges);
    why.innerHTML = `<div class="card"><h2>${num(ranked.length)} connected committees${ranked.length > size ? `, strongest ${num(size)} on the map` : ""}</h2>
      ${table([{ h: "Committee", f: (t) => `<a href="#/connections/${encodeURIComponent(t.b)}">${esc(cname(t.b))}</a><div class="small muted">${esc(cmap().get(t.b)?.type || "")}</div>` },
               { h: "How they connect", f: (t) => `<ul class="plain small">${reasons(t.rows.sort((a, b) => b.score - a.score), code).map((x) => `<li>${x}</li>`).join("")}</ul>` }],
              ranked.slice(0, 200))}
      ${ranked.length > 200 ? `<p class="small muted">Showing the 200 strongest of ${num(ranked.length)}.</p>` : ""}</div>`;
  }
  return { page };
}
