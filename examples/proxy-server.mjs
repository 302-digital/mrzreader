// Example host application backend (Node 18+, no dependencies).
//
// The browser never talks to the MRZ service directly: the page posts the frame to
// this backend, which checks the user, limits the rate and forwards the request to
// the MRZ service on the internal network.
//
//   MRZ_URL=http://localhost:8000 node examples/proxy-server.mjs
//   open http://localhost:3000
//
// Env:
//   MRZ_URL      internal URL of the MRZ service             (default http://localhost:8000)
//   WIDGET_URL   where the page loads the widget script from  (default $MRZ_URL/widget/mrz-scanner.js)
//   PORT         port of this server                          (default 3000)

import { createServer } from "node:http";
import { readFile } from "node:fs/promises";

const MRZ_URL = (process.env.MRZ_URL || "http://localhost:8000").replace(/\/$/, "");
const WIDGET_URL = process.env.WIDGET_URL || `${MRZ_URL}/widget/mrz-scanner.js`;
const PORT = Number(process.env.PORT || 3000);
const MAX_BYTES = 10 * 1024 * 1024;
const RATE = { limit: 30, windowMs: 60_000 };   // requests per client per minute

const page = (await readFile(new URL("./embed.html", import.meta.url), "utf8"))
  .replaceAll("{{WIDGET_URL}}", WIDGET_URL);

// Replace with your real authentication (session cookie, JWT, ...).
function authorize(req) {
  return true;
}

const hits = new Map();
function rateLimited(key) {
  const now = Date.now();
  const recent = (hits.get(key) || []).filter((t) => now - t < RATE.windowMs);
  recent.push(now);
  hits.set(key, recent);
  return recent.length > RATE.limit;
}

function json(res, status, detail) {
  res.writeHead(status, { "content-type": "application/json", "cache-control": "no-store" });
  res.end(JSON.stringify({ detail }));
}

async function recognize(req, res) {
  if (!authorize(req)) return json(res, 401, { error: "unauthorized", message: "Sign in first" });
  if (rateLimited(req.socket.remoteAddress)) {
    return json(res, 429, { error: "rate_limited", message: "Too many requests" });
  }
  if (Number(req.headers["content-length"] || 0) > MAX_BYTES) {
    return json(res, 413, { error: "too_large", message: "File is too large" });
  }
  try {
    // Stream the multipart body through untouched; nothing is buffered to disk.
    const upstream = await fetch(`${MRZ_URL}/api/v1/mrz/recognize`, {
      method: "POST",
      headers: { "content-type": req.headers["content-type"] || "" },
      body: req,
      duplex: "half",
    });
    res.writeHead(upstream.status, {
      "content-type": upstream.headers.get("content-type") || "application/json",
      "cache-control": "no-store",
    });
    res.end(Buffer.from(await upstream.arrayBuffer()));
  } catch (e) {
    json(res, 502, { error: "upstream_unavailable", message: "MRZ service is not reachable" });
  }
}

createServer((req, res) => {
  const { pathname } = new URL(req.url, "http://localhost");
  if (req.method === "POST" && pathname === "/api/mrz/recognize") return recognize(req, res);
  if (req.method === "GET" && pathname === "/") {
    res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
    return res.end(page);
  }
  res.writeHead(404).end();
}).listen(PORT, () => {
  console.log(`host app on http://localhost:${PORT}, forwarding to ${MRZ_URL}`);
});
