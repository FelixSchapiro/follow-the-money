// Smoke test: open each page of the built site in Chromium and print what it shows (first lines) and any errors.
import { chromium } from "playwright";
import { readFileSync, existsSync } from "node:fs";
const base = process.argv[2] || "http://127.0.0.1:8080/";
const DIR = process.argv[3] || "site";   // folder the base URL serves, for reading committees.json from disk
const VA = !process.argv[3];
const committees = existsSync(`${DIR}/data/committees.json`) ? JSON.parse(readFileSync(`${DIR}/data/committees.json`, "utf8")) : await (await fetch(base + "data/committees.json")).json();
const top = committees[0].code;
let pages = ["#/", "#/committees", "#/races", `#/committee/${top}`, `#/committee/${top}?tab=contributions`, `#/committee/${top}?tab=spending`,
  `#/committee/${top}?tab=other`, `#/committee/${top}?tab=reports`, "#/donors?q=smith john", "#/spending?q=facebook", "#/trends",
  "#/search?q=dominion&s=A&y1=2025&y2=2025", "#/about", "#/find?q=youngkin", "#/registry?q=republican", "#/registration/PP-12-00458", "#/groups", "#/groups?tab=nonprofits", "#/groups?tab=contractors", "#/elections", "#/connections", `#/connections/${top}`, `#/connections/${top}?k=money,staff&n=10`];
if (!VA) pages = pages.filter((p) => !/registry|registration|groups|elections|connections|youngkin|dominion/.test(p)).concat(["#/search?q=bank&s=A"]);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
const errors = [];
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
page.on("pageerror", (e) => errors.push(String(e)));
let failed = 0;
for (const p of [...pages, "DONOR", "PAYEE"]) {
  let url = base + p;
  if (p === "DONOR" || p === "PAYEE") {
    await page.goto(base + (p === "DONOR" ? "#/donors?q=smith john" : "#/spending?q=facebook"));
    await page.waitForFunction(() => !document.querySelector("#app .loading"), null, { timeout: 120000 }).catch(() => {});
    const href = await page.locator(`#res a[href^="#/${p === "DONOR" ? "donor" : "payee"}/"]`).first().getAttribute("href").catch(() => null);
    if (!href) { console.log(`== ${p}: no link found`); failed++; continue; }
    url = base + href;
  }
  errors.length = 0;
  const t0 = Date.now();
  await page.goto(url);
  await page.waitForTimeout(300);
  const ok = await page.waitForFunction(() => !document.querySelector("#app .loading"), null, { timeout: 120000 }).then(() => true).catch(() => false);
  const text = (await page.locator("#app").innerText()).replace(/\s+/g, " ").slice(0, 700);
  const bad = !ok || /Something went wrong|Couldn't load|Error/.test(text) || errors.length;
  if (bad) failed++;
  console.log(`== ${bad ? "FAIL" : "ok"} ${url.replace(base, "")} (${((Date.now() - t0) / 1000).toFixed(1)}s)${ok ? "" : " [still loading]"}\n${text}\n${errors.length ? "ERRORS: " + errors.join(" | ").slice(0, 800) : ""}`);
}
await browser.close();
console.log(failed ? `${failed} page(s) had problems` : "All pages loaded");
