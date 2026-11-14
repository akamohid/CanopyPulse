// Tiny static server. `node scripts/serve.mjs dist [port] [basePath]`
// basePath (e.g. /canopypulse-dashboard/) mimics a GitHub Pages project site.
import { createServer } from "node:http";
import { readFile, stat } from "node:fs/promises";
import { extname, join, normalize, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".svg": "image/svg+xml", ".woff": "font/woff", ".woff2": "font/woff2", ".bin": "application/octet-stream",
  ".txt": "text/plain", ".ico": "image/x-icon", ".csv": "text/csv" };

export function startServer(dir, port = 4173, base = "/") {
  if (!base.startsWith("/")) base = "/" + base;
  if (!base.endsWith("/")) base += "/";
  createServer(async (req, res) => {
    let path = decodeURIComponent(new URL(req.url, "http://x").pathname);
    if (path === base.slice(0, -1)) { res.writeHead(301, { location: base }); return res.end(); }
    if (!path.startsWith(base)) { res.writeHead(404); return res.end("not under base " + base); }
    path = path.slice(base.length - 1) || "/";
    let file = normalize(join(dir, path));
    if (!file.startsWith(normalize(dir))) { res.writeHead(403); return res.end(); }
    try { if ((await stat(file)).isDirectory()) file = join(file, "index.html"); } catch {}
    try {
      const body = await readFile(file);
      res.writeHead(200, { "content-type": TYPES[extname(file)] || "application/octet-stream" });
      res.end(body);
    } catch { res.writeHead(404); res.end("not found"); }
  }).listen(port, () => console.log(`serving ${dir} at http://localhost:${port}${base}`));
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  startServer(process.argv[2] || "dist", Number(process.argv[3] || 4173), process.argv[4] || "/");
}
