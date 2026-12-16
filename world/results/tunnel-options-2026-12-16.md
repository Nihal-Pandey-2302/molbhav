# Public link for the final: why quick tunnels failed, and a fixed-URL option (2026-12-16)

No tunnel was started for this (the user's condition: tunnels only for the dry run and the final). Everything below is
read-only: local DNS checks, `tailscale` status commands, and public docs.

## 1. Why the quick tunnels stayed NXDOMAIN
- Not our machine or resolver: `trycloudflare.com` resolves at 1.1.1.1 and 8.8.8.8 now (104.16.230.132/.231.132), and the
  failure was seen at both public resolvers, so a local DNS problem is ruled out.
- Not negative caching: the zone's negative TTL (SOA minimum) is 60 s, so an early lookup cannot explain 90+ s of NXDOMAIN.
- "Registered" means cloudflared's connection to the edge was up; the public hostname's DNS record is created separately by
  Cloudflare, and that step was late or missing. quic vs http2 only affects the connection, not that record.
- Cloudflare's own docs say a quick tunnel's name can take a while to become reachable and that quick tunnels are
  unsupported when a `~/.cloudflared/config.yaml` exists (there is none here: `ls ~/.cloudflared` is empty).
- I found no Cloudflare incident naming quick tunnels for tonight. The only December item is a tunnel-registration incident on Dec 3
  (about 1.3 h, aggregator pages disagree). So the cause is most likely Cloudflare-side lag in publishing quick-tunnel DNS; not proven.
  Quick tunnels have no SLA ("for testing"), and the name changes every run, which also forces a Meta callback edit each time.
- Conclusion: do not depend on a quick tunnel on Sunday.

## 2. Fixed-URL option found on this machine: Tailscale Funnel
Tailscale 1.106.4 is already installed and logged in on this laptop (node `digest-host`, HTTPS certs enabled). Findings:
- **Funnel is not enabled yet** for this node (no `funnel` attribute).
- **Port 443 is taken and must not be touched:** `tailscale serve` already publishes `/` to 127.0.0.1:8377 on 443, tailnet-only
  (the user's other project). Funnel makes a whole port public, so enabling it on 443 would expose that service. Use **8443**
  (Funnel allows 443, 8443 and 10000 only), and never run `tailscale funnel reset` or `serve reset`.
- URL would be `https://digest-host.<tailnet>.ts.net:8443`, fixed forever, valid TLS, no interstitial, no signup.
  Free on every plan; bandwidth cap is unpublished but not configurable (a few phones and one webhook are far below it).
- Commands (run by the session after the user approves once): `tailscale funnel --bg --https=8443 8780`, and to stop
  `tailscale funnel --https=8443 off`. Guard only: the target is 8780, never 8765.
- **Unverified:** whether Meta accepts a callback on port 8443. Meta's docs say HTTPS with a valid certificate; I found no port
  statement. The test is free: Meta's verification GET fails at once if it is refused.

## 3. Fallback: ngrok free static domain
- Free plan gives **one** fixed `*.ngrok-free.app` (or .dev) domain per account, on port 443. Custom domains are paid.
- Free endpoints show a **browser warning page** to a visitor's first browser GET (about once per 7 days per domain); judges'
  phones would see "You are about to visit ... ngrok" and tap Visit Site first. Webhook POSTs from Meta are unaffected.
- Limits are inconsistent in sources (1 GB/month bandwidth; 20k requests/month in an older post). Check the dashboard.
- Needs: ngrok account, authtoken, and installing the `ngrok` agent (not installed; not system-wide without asking coord).
- Use only if Meta refuses :8443, or for the webhook only (Funnel for the judges' QR).

## 4. Steps for the user (via coord)
Funnel (about 5 minutes, no signup):
1. Open the Tailscale admin console (login.tailscale.com/admin) as the tailnet owner; Access controls. Enable Funnel for
   this machine: the session will run `tailscale funnel --bg --https=8443 8780` once, which prints a link; open it and approve.
   (Or add `"nodeAttrs": [{"target": ["autogroup:member"], "attr": ["funnel"]}]` in the policy file.) HTTPS certificates are already on.
2. Tell the session "approved"; it starts Funnel and prints the URL; you paste `<URL>/wa/webhook` in Meta once, and the QR uses the URL.
ngrok (only if needed, 10 minutes): sign up at ngrok.com, copy the authtoken from the dashboard, Domains: copy the free dev
domain; put `NGROK_AUTHTOKEN` and the domain in the session's hands via `.env` (names only), and approve installing the agent.
