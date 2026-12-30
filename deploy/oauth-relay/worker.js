// Kadrix OAuth relay (Cloudflare Worker, free *.workers.dev).
// Google always returns to this fixed address; the panel's current public URL (it changes with every
// cloudflared quick tunnel) travels inside `state` as "<random>.<base64url(panel_url)>".
// We forward the browser to <panel_url>/oauth/callback with the same query — no copy-paste.
// The authorization code alone is useless without the PKCE verifier kept on the notebook.

const ALLOWED = [
  /^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/,
  /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/,
  /^http:\/\/(10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?$/,
];

function decodeBase(state) {
  const part = (state || "").split(".")[1];
  if (!part) return null;
  try {
    const b64 = part.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((part.length + 3) % 4);
    return atob(b64).replace(/\/+$/, "");
  } catch {
    return null;
  }
}

function page(title, text) {
  return new Response(
    `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kadrix</title><body style="margin:0;min-height:100vh;display:grid;place-items:center;background:#0B1220;color:#EAF0F7;font:16px/1.5 system-ui,sans-serif;padding:24px">
<div style="max-width:420px;text-align:center;background:#121C2E;border:1px solid rgba(150,175,210,.14);border-radius:24px;padding:30px">
<div style="font-size:42px;color:#FF6B6B">✕</div><h1 style="font-size:20px;margin:8px 0">${title}</h1><p style="color:#93A4BC">${text}</p></div></body>`,
    { status: 400, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } },
  );
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/" || url.pathname === "/health") return new Response("kadrix oauth relay: ok");
    if (url.pathname !== "/oauth/callback") return new Response("not found", { status: 404 });
    const base = decodeBase(url.searchParams.get("state"));
    const extra = (env.ALLOWED_ORIGINS || "").split(",").map((s) => s.trim().replace(/\/+$/, "")).filter(Boolean);
    if (!base || !(ALLOWED.some((re) => re.test(base)) || extra.includes(base))) {
      return page("Panel manzili topilmadi", "Kadrix panelida «Qayta ulash» ni yana bir bor bosing.");
    }
    return Response.redirect(`${base}/oauth/callback${url.search}`, 302);
  },
};
