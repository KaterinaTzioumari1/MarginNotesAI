# Security

How Margin Notes AI is secured, layer by layer, and what the security scans found.
Scan details and remediation: `reports/security-findings.md`. Raw outputs: `reports/`.

## Security layers

| Layer | Controls | Where |
|---|---|---|
| **1. Supply chain** | Every Python package pinned with SHA-256 hashes and installed with `--require-hashes`; base images pinned by digest (Python 3.12 slim, nginx-unprivileged, llama.cpp); model weights pinned to a Hugging Face commit and verified by SHA-256 before use; dependency and image scanning (pip-audit, Trivy). | `requirements.txt`, Dockerfiles, compose files, `models.lock`, `scripts/download_model.py` |
| **2. Containers** | Non-root users in all containers (llama.cpp's image would run as root by default); read-only file systems with `/tmp` in memory; all Linux capabilities dropped; `no-new-privileges`; CPU/memory limits; health checks; restart policies; runtime image without pip, compilers or tests; log rotation. | `Dockerfile.prod`, `docker-compose.prod.yml` |
| **3. Network** | Only nginx publishes a port (bound to localhost by default); app and model run on internal networks **without internet access**; the model server additionally requires an **API key** from the app (only its health endpoint is public); rate limiting (6 questions/min per IP, 10 other requests/s); 16 KB request limit; timeouts. | `docker-compose.prod.yml`, `nginx/nginx-default.conf`, `app/rag/llm_client.py` |
| **4. Web application** | Security headers: Content-Security-Policy `default-src 'self'` (no CDNs, no inline code), `nosniff`, frame denial, `no-referrer`, Permissions-Policy, COOP; server versions hidden; model output HTML-escaped before display (XSS); **no admin web page or login at all** — feedback is reviewed with a script on the server (`scripts/review_feedback.py`), so there is no password to guess or admin API to attack; friendly errors with a reference id — stack traces only in server logs. | `nginx-default.conf`, `app/server.py`, `app/web/static/app.js` |
| **5. AI / LLM** | Input validation (length, control and zero-width characters); scope guard refuses investment advice, live prices and prompt-injection phrases **before** the model runs; retrieved text wrapped in `<source>` tags, declared as data, and tag-neutralised; fixed pipeline — the model has **no tools, no actions, no internet**; relevance threshold; citation post-check flags unverifiable numbers. | `app/rag/guardrails.py`, `prompts.py`, `pipeline.py`, `citations.py` |
| **6. Secrets and privacy** | Secrets only in `.env` (excluded by `.gitignore` and `.dockerignore`, never in images or ZIPs; `.env.example` has placeholders); telemetry of ChromaDB and Hugging Face disabled; questions never written to logs; feedback stored only on user action and deleted after 180 days. | `app/config.py`, `app/db/feedback.py`, `EULA.md` |

## Mapping to the OWASP Top 10 for LLM Applications (2025)

| Risk | How Margin Notes AI addresses it |
|---|---|
| LLM01 Prompt Injection | Injection phrases refused before the model; filing text delimited and declared as data; tag neutralisation; model cannot act. |
| LLM02 Sensitive Information Disclosure | Knowledge base is public SEC data only; no user data in logs; no external AI provider. |
| LLM03 Supply Chain | Hashed dependencies, digest-pinned images, SHA-256-verified models, pip-audit + Trivy. |
| LLM04 Data and Model Poisoning | Data only from the official SEC source, recorded with SHA-256 in `manifest.json`; models from pinned commits. |
| LLM05 Improper Output Handling | Output escaped before rendering (tested against `<script>` / `onerror` payloads); CSP blocks inline scripts. |
| LLM06 Excessive Agency | No tools, plugins or actions: question → retrieve → answer only. |
| LLM07 System Prompt Leakage | Requests for the system prompt are refused; the prompt contains no secrets anyway. |
| LLM08 Vector and Embedding Weaknesses | Vector store embedded in the app (no network endpoint); only our own indexed filings are stored. |
| LLM09 Misinformation | Citations, period labels, "Not found" abstention, warnings for unverifiable numbers, human review of flagged answers. |
| LLM10 Unbounded Consumption | Rate limits, request size limit, max answer length, one request at a time on the model, container resource limits. |

## Security checks performed

| Check | Tool | Result |
|---|---|---|
| Known vulnerabilities in Python dependencies | pip-audit 2.10.1 | 4 CVEs in chromadb 1.5.9 (no fix released); torch `+cpu` checked in OSV: none |
| Dependencies, Dockerfile misconfigurations, secrets in the repository | Trivy 0.76.2 (filesystem) | Same 4 chromadb CVEs; 1 low finding (missing HEALTHCHECK) fixed; 0 secrets |
| Production Dockerfile | Trivy config | 0 misconfigurations |
| Our own Python code (static analysis, SAST) | Bandit 1.9.4 | 4 findings (3 medium, 1 low) → all fixed in code, none suppressed; re-scan: **0 issues** (`reports/bandit.txt`) |
| API key between app and model server | live test | no key / wrong key → HTTP 401; correct key → answer; `/health` stays public |
| Container images (OS + Python packages) | Trivy image (target laptop) | Production image: OS 2 critical / 78 high, none with a fixed Debian package yet (the two criticals are in minizip and in SQLite with crafted SQL — neither reachable); Python: only the 4 accepted ChromaDB CVEs, plus pip in the venv (removed after the scan; not re-scanned). Details: `reports/security-findings.md` §5 |
| Build gates | pip-audit in both builds (target laptop) | "No known vulnerabilities found, 5 ignored" (the reviewed ChromaDB IDs) |
| Network exposure | curl from the host | only 127.0.0.1:8080 (nginx) published; app port 8000 and the model not reachable through published ports; all security headers present |
| Automated guards | pytest | Chroma used only embedded, no `trust_remote_code`, telemetry off, no questions in logs, XSS-safe rendering |

**Main finding and remediation:** the ChromaDB CVEs (2 critical, 2 high) all require ChromaDB's
HTTP server. Margin Notes AI uses ChromaDB only as an embedded library, so there is no endpoint to
attack; guard tests keep it that way and the package will be upgraded when a fix is released.

## Residual risks (what is NOT covered)

No system is fully secure. These risks remain and are accepted for a local, single-user
course deployment; the mitigation column says what would be needed beyond it.

| Risk | Severity here | Mitigation / what would be needed |
|---|---|---|
| OS packages in the images have known CVEs with no Debian fix yet (78 high in production) | Low–medium (not reachable with untrusted input; containers are read-only, non-root, offline) | Rebuild regularly to pick up fixes; consider the newer Debian base image |
| On Linux, the host itself can reach containers on the "internal" networks by IP (normal Docker bridge behaviour; other machines cannot) | Low (the model also requires the API key) | Treat the Docker host as trusted; firewall rules if it is shared |
| No HTTPS: traffic is plain HTTP; with `BIND_ADDRESS=0.0.0.0` questions and answers would cross the network unencrypted | Medium (only outside localhost) | Keep localhost, or put a TLS terminator / certificate in front of nginx and enable HSTS |
| No user accounts: anyone who can reach the page can use it (and its rate limit is per IP address) | Low (local, single-user deployment) | Single sign-on in front of nginx for a shared deployment |
| Reviewing feedback requires shell access to the server (`docker compose exec`) | Low | Restrict who can access the Docker host |
| Guardrails are regular expressions; rephrased requests can slip through | Low (the model has no tools; worst case is an off-policy answer) | Add a classifier, keep human review of flagged answers |
| ChromaDB CVEs without a fix (server-only) | Low (embedded use) | Upgrade when fixed; guard tests prevent server use |
| Feedback DB and logs (with IP addresses) are not encrypted at rest | Low | Encrypted disk / host hardening; shorter retention |
| A container is not a security sandbox; scans and audits reflect one moment in time | General | Patch the host and Docker; repeat scans before every release |
| Supply chain: hashes prove files did not change after pinning, not that the pinned version is benign | General | Prefer well-known publishers; keep the pip-audit build gate |

## Good practices followed

Least privilege everywhere (users, capabilities, networks, read-only mounts); defence in depth
(validation before the model, prompt rules, output checks, network isolation); secure defaults
(no admin web surface, localhost-only binding); reproducibility (pinned versions,
hashes, fixed sampling seed); privacy by design (local inference, minimal storage, retention).
