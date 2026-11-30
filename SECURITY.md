# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in OpenCaseLaw, please report it responsibly:

- **Email**: security@opencaselaw.ch (or contact the maintainer directly)
- **Do not** open a public GitHub issue for security vulnerabilities
- We will acknowledge receipt within 48 hours and aim to provide a fix within 7 days for critical issues

## Scope

This policy covers:

- The MCP server at `mcp.opencaselaw.ch`
- The REST API at `mcp.opencaselaw.ch/api`
- The GitHub repository and its code
- The VPS infrastructure

## What to Report

- Authentication or authorization bypasses
- SQL injection or command injection
- Server-side request forgery (SSRF)
- Path traversal or file disclosure
- Exposure of secrets or credentials
- Denial of service vulnerabilities
- Privacy issues (re-identification, data leakage)

## Out of Scope

- Court decisions are public records — their content is not a vulnerability
- Rate limiting thresholds (these are intentionally set)
- The absence of authentication on the MCP server (this is by design for public access)

## Security Measures

- MCP workers run as non-root user (`mcp`) with systemd hardening (ProtectSystem, PrivateTmp, NoNewPrivileges)
- SQLite databases opened in `immutable=1` mode (read-only)
- All user input in FTS5 queries is parameterized
- TLS 1.3 with automatic certificate renewal
- UFW firewall with explicit port allowlist
- fail2ban for SSH brute-force protection
- Rate limiting on all API and SSE endpoints

## Data Collection & Privacy

The authoritative, versioned privacy notice is
[opencaselaw.ch/datenschutz](https://opencaselaw.ch/datenschutz/). The summary
below mirrors it; where the two differ, the notice governs. (Rewritten
2026-11-30: the 2026-08-19 version of this section said query text was not
collected, which stopped being true when full capture was switched on.)

### What is collected

| Data | Purpose | Retention |
|------|---------|-----------|
| **Full capture** on `/mcp` and the REST API: tool, parameters **including query text**, timestamp, client class, and a session identifier that changes with every connection. No IP address. Document bodies (`attest_response` drafts, Word add-in text, claims) and any argument longer than 600 characters are replaced by their length; credentials are redacted. | Search improvement, research, training our own models | At the developer's discretion within those purposes; aggregates and trained models are kept permanently |
| Tool call counts, per-tool latency, error rates, outcome labels, client class | Operations | In-memory + daily aggregate flush |
| Search-quality traces: candidate decision IDs, timings; for Haiku-rerank entries also the first 200 characters of the query. No IP, no session id. | Ranking-quality measurement | 30 days, then deleted |
| Per-IP daily counters for LLM-backed endpoints; a per-call cost ledger with a daily-rotating IP pseudonym | Quotas, cost control, abuse defence | Counters: no automatic deletion yet; ledger: 90 days |

Queries are never linked to an account (there is none), and requests are
linked to each other only within one connection. Text sent to the Anthropic
API (query parsing, expansion, rerank, claim checks) carries no IP or session
identifier. The collection code is `_capture_event` / `_capture_args` in
`mcp_server.py`.

**If your queries are confidential** (for example, sent on behalf of clients),
run the corpus locally (README, Option B), where nothing leaves your machine.

### No-retention endpoint (`/mcp-edu`)

Requests to `/mcp-edu` (used by the Microsoft 365 Copilot agent; `/mcp-copilot`
is its older alias) skip full capture, search-quality traces and the per-IP
cost ledger. What remains is the Tier 1 nginx log and what is derived from it,
the daily quotas, Tiers 2 and 3, and cost accounting without IP or query text.
Anthropic, LexFind and Fedlex calls run as on `/mcp`.

### Nginx access logs

Three tiers, as published in the notice: Tier 1 (IP + User-Agent) is kept
**72 hours** for abuse defence, then shredded; Tier 2 (class labels only) 14
days; Tier 3 is daily aggregates with differential privacy (ε = 1.0, k = 10)
and may be published. A daily integrator report derived from Tier 1 (IPs with
unusually heavy or programmatic traffic) is kept without a fixed deletion date.
The tier configuration is in `ops/nginx/ocl-logging.conf` and the rollup in
`scripts/rollup_analytics.py`, both auditable in this repo.

### Access

Aggregated metrics are available at `/metrics` (public, JSON). A developer dashboard is available at `/dev` (token-protected, read-only).

### Principles

1. **Collect only what improves the product or ensures transparency** — every data point must be actionable
2. **No accounts, no persistent identifiers** — we identify platforms and connections, not people
3. **Court decisions are public records** — but who profits from routing access through a nonprofit is our business
