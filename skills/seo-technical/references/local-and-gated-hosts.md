# Auditing local, proxied and gated hosts

## Local or private host

`url_safety` refuses loopback and private addresses by default, so `http://localhost:3000` and a staging host on Tailscale fail with "Blocked hostname" or "Blocked IP literal". That default is deliberate: these scripts follow URLs found on the pages they crawl.

To audit a pre-deployment host, the operator names it in `CLAUDE_SEO_LOCAL_TARGETS`, a comma-separated list of `host` or `host:port` entries:

```bash
CLAUDE_SEO_LOCAL_TARGETS="localhost:3000,127.0.0.1:8080,100.101.102.103" \
  "${CLAUDE_PLUGIN_ROOT}/scripts/claude-seo" run fetch_page.py http://localhost:3000/
```

What it does and does not cover:

| Behaviour | Allowlisted host |
|-----------|------------------|
| First, top-level URL over raw HTTP | Allowed |
| Redirect target reached from that URL | Refused |
| Subresource fetched by a rendered page | Refused |
| Playwright renders (`--render`, screenshots) | Refused; use the raw-HTTP path |
| A host not named in the variable | Refused |
| Cloud metadata endpoints, even when listed | Refused |

`host:port` matches that port only; a bare `host` matches any port. With the variable unset the policy is unchanged. Never suggest setting it for a host the user does not control. See SECURITY.md.

## Behind a Sandbox Proxy

Some sandboxes reach the internet only through their own proxy, for example Anthropic-hosted Claude Code cloud sessions, which set `HTTPS_PROXY` to a proxy on `127.0.0.1`; cntlm and px work the same way. `url_safety` refuses a proxy on loopback or a private address, so every live fetch and every browser command (`--render`, screenshots, Unlighthouse) fails there with "Refusing configured HTTP proxy". The operator names that proxy in `CLAUDE_SEO_TRUSTED_PROXIES` (`host` or `host:port`, comma-separated, no scheme), for example `127.0.0.1:3128`.

It trusts the proxy only. Audit targets, redirect hops and everything a rendered page requests must still be public, the proxy's own address included, and link-local and cloud metadata addresses stay refused even when listed. The browser accepts `http://` proxies only. Prefer `host:port`, never suggest it for a proxy the user does not control, and see SECURITY.md for what the proxy is then trusted with.

## Behind an Access Header

A staging or beta site that answers only to a request header (an access token, basic auth) can be fetched with `--header 'Name: Value'` (`-H`, repeatable) on `fetch_page.py`, or on `render_page.py --mode never`. Use only a header the user gave you for this site. It is sent to the URL's own origin (scheme, host and port) and dropped on a redirect to any other origin. It works on the raw HTTP path only: `--render auto|always` and `render_page.py --mode auto|always` refuse it, so JavaScript rendering, screenshots and the link crawl cannot see a gated site. Say so in the report. Never write the header's value into a report or a file; the command line shows it in shell history and the process list, so suggest a short-lived token. `Host`, framing, connection and proxy headers are refused. Prefer an access header to `Cookie`: the HTTP library drops a `Cookie` header on every redirect hop, the same origin included. A `-H 'User-Agent: ...'` wins over `--user-agent` and `--googlebot` on the URL's origin; a hop to another origin gets the default User-Agent.
