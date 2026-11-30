# Security

How Margin Notes AI is secured, layer by layer, and what the security scans found.
Scan details and remediation: `reports/security-findings.md`. Raw outputs: `reports/`.

## Security layers

| Layer | Controls | Where |
|---|---|---|
| **1. Supply chain** | Every Python package pinned with SHA-256 hashes and installed with `--require-hashes`; base images pinned by digest (Python 3.12 slim, nginx-unprivileged, llama.cpp); model weights pinned to a Hugging Face commit and verified by SHA-256 before use; dependency and image scanning (pip-audit, Trivy). | `requirements.txt`, Dockerfiles, compose files, `models.lock`, `scripts/download_model.py` |
| **2. Containers** | Non-root users in all containers (llama.cpp's image would run as root by default); read-only file systems with `/tmp` in memory; all Linux capabilities dropped; `no-new-privileges`; CPU/memory limits; health checks; restart policies; runtime image without pip, compilers or tests; log rotation. | `Dockerfile.prod`, `docker-compose.prod.yml` |
| **3. Network** | Only nginx publishes a port (bound to localhost by default); app and model run on internal networks **without internet access**; rate limiting (6 questions/min per IP, separate limits for admin and other requests); 16 KB request limit; timeouts. | `docker-compose.prod.yml`, `nginx/nginx-default.conf` |
| **4. Web application** | Security headers: Content-Security-Policy `default-src 'self'` (no CDNs, no inline code), `nosniff`, frame denial, `no-referrer`, Permissions-Policy, COOP; server versions hidden; model output HTML-escaped before display (XSS); admin page with HTTP Basic auth, constant-time password check, **disabled unless a real password is set**; friendly errors with a reference id — stack traces only in server logs. | `nginx-default.conf`, `app/server.py`, `app/web/static/app.js` |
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
| Container images (OS + Python packages) | Trivy image | Run on the Docker host: `reports/trivy-image-*.txt` |
| Automated guards | pytest | Chroma used only embedded, no `trust_remote_code`, telemetry off, no questions in logs, XSS-safe rendering |

**Main finding and remediation:** the ChromaDB CVEs (2 critical, 2 high) all require ChromaDB's
HTTP server. Margin Notes AI uses ChromaDB only as an embedded library, so there is no endpoint to
attack; guard tests keep it that way and the package will be upgraded when a fix is released.

## Good practices followed

Least privilege everywhere (users, capabilities, networks, read-only mounts); defence in depth
(validation before the model, prompt rules, output checks, network isolation); secure defaults
(admin disabled without a password, localhost-only binding); reproducibility (pinned versions,
hashes, fixed sampling seed); privacy by design (local inference, minimal storage, retention).
