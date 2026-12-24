# Security policy

## Supported versions

thetarelay is in alpha (0.x). Until 1.0, security fixes go only to `main` and to the next release on PyPI. Upgrade with `uv tool upgrade thetarelay`.

## Running the proxy

ThetaRelay listens on `127.0.0.1` by default and has no client authentication. The
[dashboard](docs/how-to/use-the-dashboard.md) at `/dashboard` and `/dashboard/data` also has
no login, so anyone who can reach the proxy port can view your routing totals. If you need
remote access, use an authenticated gateway. Do not expose an unauthenticated endpoint that
can use your provider keys or read your usage data.

The [turn log](docs/reference/http-api.md#turn-log) is on by default. It writes request
metadata, token counts, costs, routing decisions and conversation hashes to a `0600` file
under `~/.local/state/thetarelay/` (or `$XDG_STATE_HOME/thetarelay/`). It never stores
headers, full prompts or replies. Triage hints and shadow targets are left out unless you set
`THETARELAY_TURN_LOG_TEXT=true`. Keep the log private. Set `THETARELAY_TURN_LOG=off` (or
empty) to turn it off.

## Reporting a vulnerability

Please do not open a public issue. Report privately through GitHub: on the repository page open **Security > Report a vulnerability** ([direct link](https://github.com/thetaplex/thetarelay/security/advisories/new)).

Include the affected version or commit, steps to reproduce, and the impact you expect. We aim to acknowledge reports within 3 working days and to agree a disclosure date with you once a fix is ready.

Issues of particular interest: leaked secrets (API keys, provider credentials) in output, logs or files.
