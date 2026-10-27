// Build (and optionally watch + serve) the dashboard with esbuild. No other tooling needed.
//   node scripts/build.mjs           -> production build into dist/
//   node scripts/build.mjs --serve   -> rebuild on change and serve on http://localhost:5173
import * as esbuild from "esbuild";
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { createHash } from "node:crypto";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const serve = process.argv.includes("--serve");
const root = fileURLToPath(new URL("..", import.meta.url)); // safe for Windows paths and folders with spaces or #
const dist = join(root, "dist");

async function build() {
  rmSync(dist, { recursive: true, force: true });
  mkdirSync(join(dist, "assets"), { recursive: true });
  const result = await esbuild.build({
    entryPoints: [join(root, "src/main.tsx")],
    bundle: true,
    minify: !serve,
    sourcemap: serve ? "inline" : false,
    format: "esm",
    target: ["es2020"],
    outdir: join(dist, "assets"),
    entryNames: "app-[hash]",
    assetNames: "[name]-[hash]",
    metafile: true,
    loader: { ".woff": "file", ".woff2": "file" },
    define: { "process.env.NODE_ENV": JSON.stringify(serve ? "development" : "production") },
    logLevel: "warning",
  });
  const outs = Object.keys(result.metafile.outputs).map((p) => p.split("/").pop());
  const js = outs.find((f) => f.endsWith(".js"));
  const css = outs.find((f) => f.endsWith(".css"));
  cpSync(join(root, "public"), dist, { recursive: true });
  const version = createHash("sha1").update(js + css).digest("hex").slice(0, 8);
  const html = readFileSync(join(root, "index.html"), "utf8")
    .replace("%CSS%", `./assets/${css}`)
    .replace("%JS%", `./assets/${js}`)
    .replace("%BUILD%", version);
  writeFileSync(join(dist, "index.html"), html);
  writeFileSync(join(dist, "404.html"), html);
  writeFileSync(join(dist, ".nojekyll"), "");
  const kb = (f) => (readFileSync(join(dist, "assets", f)).length / 1024).toFixed(0);
  console.log(`built dist/  js ${js} (${kb(js)} KB)  css ${css} (${kb(css)} KB)`);
}

await build();
if (serve) {
  const { startServer } = await import("./serve.mjs");
  startServer(dist, 5173);
  const { watch } = await import("node:fs");
  let t;
  watch(join(root, "src"), { recursive: true }, () => { clearTimeout(t); t = setTimeout(() => build().catch((e) => console.error(e.message)), 150); });
  console.log("watching src/ ...");
}
