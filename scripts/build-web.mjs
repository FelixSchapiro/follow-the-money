// Bundle the front end into site/ (data lives in site/data, built by build.py).
import { build } from "esbuild";
import { mkdirSync, copyFileSync, readFileSync, writeFileSync } from "node:fs";
mkdirSync("site", { recursive: true });
await build({
  entryPoints: ["web/src/app.js"], bundle: true, format: "esm", minify: true,
  outfile: "site/app.js", target: "es2020", logLevel: "info",
  define: { DUCKDB_VERSION: JSON.stringify(JSON.parse(readFileSync("node_modules/@duckdb/duckdb-wasm/package.json")).version) },
});
copyFileSync("web/src/style.css", "site/style.css");
const stamp = Date.now().toString(36);
writeFileSync("site/index.html", readFileSync("web/index.html", "utf8").replaceAll("__V__", stamp));
writeFileSync("site/.nojekyll", "");
