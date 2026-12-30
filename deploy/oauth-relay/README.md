# Kadrix OAuth relay

Google only returns to redirect URIs registered in advance, but the quick-tunnel URL changes on every restart.
This free Cloudflare Worker is the fixed address Google returns to; it forwards the browser to the panel's
current address (carried in `state`), so "Google bilan ulash / Qayta ulash" finishes by itself on any device.

1. `cd deploy/oauth-relay && npx wrangler login && npx wrangler deploy` → prints `https://kadrix-oauth.<you>.workers.dev`
2. console.cloud.google.com → APIs & Services → Credentials → Create OAuth client ID → **Web application**
   - Authorized redirect URI: `https://kadrix-oauth.<you>.workers.dev/oauth/callback`
   - Download JSON → `secrets/client_secret_web.json`
3. `.env`: `OAUTH_RELAY_URL=https://kadrix-oauth.<you>.workers.dev`
4. `systemctl --user restart factory-panel`

Only `*.trycloudflare.com`, localhost and LAN addresses are forwarded (add your own domain in `wrangler.toml` →
`ALLOWED_ORIGINS`). The code alone is useless: the PKCE verifier never leaves the notebook.
