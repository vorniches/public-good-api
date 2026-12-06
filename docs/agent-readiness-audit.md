# Agent-readiness audit

Practice: `grm/harness/practices/agent-readiness` (requirement IDs `AR-*`). Target: https://api.grm.sh.

## Scans

| Scan | Revision | Time (UTC) | Ora contract | Score | Evidence |
|---|---|---|---|---|---|
| Baseline | `b0cfefe` | 2026-12-06 09:40 | 1.42.0, scoring v3 rev 25 | 32, D | [baseline](evidence/ora-2026-12-06-baseline.json) |
| Final | `e4421be` | 2026-12-06 09:50 | 1.42.0, scoring v3 rev 25 | 68, C | [final](evidence/ora-2026-12-06-final.json) |

No minimum score is set; the score is evidence, not the gate.

## Product facts

Free, anonymous, read-only service: REST `/v1` (OpenAPI 3.1), MCP over streamable HTTP at `/mcp` (stateless, eight read-only tools), versioned dump in GitHub Releases. Operator: GitHub user `vorniches`; contact through repository issues. Cloudflare terminates TLS; nginx and the application keep standard access logs (application logs capped at 3 x 10 MB by Docker). No accounts, cookies, analytics or rate limits.

## Implemented in this change

All served from `src/public_good/site.py`, tested in `tests/test_site.py`.

| ID | Status | Implementation |
|---|---|---|
| AR-TRUTH, AR-READ (shared) | required, done | HTML home, `/about`, `/contact`, `/privacy`, `/pricing`; text in the initial response, one H1 each; `/` keeps JSON on `Accept: application/json` |
| AR-FIND (shared) | required, done | `/robots.txt` (allow all, sitemap), `/sitemap.xml` |
| AR-DESC (shared) | required, done | canonical, `lang`, Open Graph with `/og.png`, JSON-LD `WebAPI` + `Dataset` with free `Offer` |
| AR-READ-06 | required, done | `<page>.md` mirrors with front matter, `Accept: text/markdown` negotiation, `Vary: Accept`, `rel=alternate` |
| AR-READ-07 | required, done | `/llms.txt` with when-to-use and when-not-to-use sections |
| AR-CAPA-01, 02 | existing | OpenAPI document, typed errors; unknown `/v1` paths answer JSON 404 |
| AR-CAPA-03 | required, done | `/.well-known/api-catalog` (RFC 9727), GET and HEAD, `Link: rel="api-catalog"` |
| AR-CAPA-04, 05 | required, done | `/.well-known/ard.json` (ARD v0.91, Proposal, 2026-08-26) with MCP and OpenAPI entries; MCP server card at `/mcp/server-card` (SEP-2127, schema `v1/server-card.schema.json`) |
| AR-ACT-04 | existing | Ora connected over streamable HTTP, protocol 2025-11-25 |
| AR-SHIP-03 | done | two scans reconciled below |
| - | done | Link headers on pages; Markdown 404 with links outside `/v1` and `/mcp` |

## Not applicable

| Ora checks | Reason |
|---|---|
| `oauth-*`, `scoped-permissions`, `agent-auth-*`, `auth-md-*`, `web-bot-auth-directory` | anonymous public API (AR-AUTH-01); Ora's OAuth hint comes from the Swagger UI OAuth redirect helper, not from a real flow |
| payments (`mpp`, `x402`, `ucp`, `acp`) | free product (AR-PAY-01, 02) |
| `webmcp` | no browser actions; read-only data service |
| `a2a-agent-card`, `nlweb-*` | no compatible endpoint (AR-ACT-08, AR-CAPA-06) |
| `ard-trust-manifest` | no verifiable issuer |
| `agent-ua-markdown` | same Markdown is available by URL and negotiation; UA-based switching is not needed |

## Deferred

| Ora check | Note |
|---|---|
| `mcp-output-schema`, `mcp-error-handling`, `mcp-resource-listing`, `mcp-tool-disambiguation`, `mcp-tool-descriptions` | MCP server quality: output schemas, structured error codes, an empty advertised resources capability, tool descriptions share the caveat text |
| `registry-branding` | server card has no icon |
| `mcp-registry-listed`, `chatgpt-app-listed`, `skills-sh-listed`, `npm-sdk-package`, `cli-tool` | external listings and packages; operator decision |
| `brand-search-accuracy`, `agentic-search-specific` | search indexing; recheck after crawlers pick up the sitemap |
| `pricing-md`, `onboarding-friction` | warning: Ora looks for English pricing words; the page states in Russian that access is free (0 RUB) |
| `api-versioning-policy`, `rate-limit-headers` | no deprecation policy yet; there are no rate limits to report |
