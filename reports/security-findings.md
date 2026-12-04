# Security scan findings and remediation

Scans run on 2026-11-30 (development laptop). Raw outputs: `pip-audit.txt`,
`pip-audit-dev.txt`, `trivy-fs.txt`. Container image scans: `trivy-image-*.txt`
(run on the Docker machine).

## 1. ChromaDB 1.5.9: CVE-2026-45829, CVE-2026-45833 (critical), CVE-2026-45830, CVE-2026-45831 (high)

- **Found by:** pip-audit (PYSEC-2026-311, -3813, -3814, -3815) and Trivy (same CVEs): two independent tools.
- **Fixed version:** none yet; 1.5.9 is the latest release on PyPI.
- **What they need:** all four are in ChromaDB's **HTTP server**: code injection through the
  `/api/v2/.../collections` endpoints with `trust_remote_code=true`, and missing tenant checks
  in its RBAC authorization provider.
- **Exposure in Margin Notes AI: not exploitable.** The app uses ChromaDB only as an **embedded
  library** (`chromadb.PersistentClient`) inside the app process. No ChromaDB server is started,
  no ChromaDB port exists, and the only network entry point in production is nginx → the app.
  `trust_remote_code` is never used; embeddings are computed by our own pinned model.
- **Remediation / compensating controls:**
  1. Automated guard tests (`tests/test_security_guards.py`) fail if the code ever uses
     ChromaDB's HTTP client/server or `trust_remote_code=True`.
  2. Network isolation in production: only nginx is published; the app and LLM containers are
     on an internal network.
  3. Version pinned with hashes; re-run pip-audit / Trivy and upgrade as soon as a fixed
     release is published.
- **Decision:** risk accepted with the controls above (documented, monitored).
- **Build gate:** `Dockerfile.prod` runs pip-audit during the build and fails on any known
  vulnerability; only these four reviewed advisories are excluded by ID (`--ignore-vuln`), so
  any new vulnerability in any package stops the build.

## 2. torch 2.15.0+cpu: not audited by pip-audit

- pip-audit skips it because the CPU build (`+cpu`) is published on download.pytorch.org, not PyPI.
- **Remediation:** checked manually in the OSV database for torch 2.15.0 (same source code):
  **no known vulnerabilities** (2026-11-30). Trivy also scans it inside the container image.

## 3. Dockerfile.dev: DS-0026 (low) – no HEALTHCHECK

- **Found by:** Trivy misconfiguration scan.
- **Fixed:** added a `HEALTHCHECK` that calls `/healthz` with Python (no curl in the image).
  Re-scan: 0 misconfigurations.

## 4. Bandit (static analysis of our own code)

| Finding | Assessment | Fix |
|---|---|---|
| B608 (medium) SQL built with an f-string in `app/db/feedback.py` | Not exploitable (the inserted part came only from fixed strings; user input was a `?` parameter), but a risky pattern | Replaced by fixed, complete SQL statements |
| B615 ×2 (medium) Hugging Face download "without revision" in `app/rag/embedder.py` | False positive: the revision was passed through `**kwargs`, invisible to Bandit | Revision now passed explicitly in both calls |
| B101 (low) `assert` in `scripts/make_deliverables.py` | **Real:** with `python -O` the "never package .env" check would disappear | Replaced by an explicit check that stops the script |

Re-scan: **0 issues**, no `# nosec` suppressions (`reports/bandit.txt`).

## 5. Container image scans (Trivy 0.76.2, target laptop, 2026-12-04)

| Image | OS packages (Debian 12.15) | Python packages |
|---|---|---|
| `marginnotesai-app:prod` | 377: 2 critical, 78 high, 155 medium, 130 low, 12 unknown | 10: 2 critical, 2 high, 5 medium, 1 low |
| `marginnotesai-dev-app` | 475: 2 critical, 98 high (more packages: git and its dependencies) | 13: 2 critical, 3 high |

- **OS packages — nothing more can be applied.** Every high/critical OS finding is
  "affected", "fix_deferred" or "will_not_fix": Debian has no fixed package yet, so the
  `apt-get upgrade` in both Dockerfiles already installs everything available.
  - **CVE-2023-45853 (critical, zlib1g, will_not_fix):** the bug is in
    `zipOpenNewFileInZip4_6`, part of *minizip*, not of the zlib library the image uses.
  - **CVE-2025-7458 (critical, libsqlite3):** an integer overflow triggered by crafted SQL. Users
    cannot send SQL to Margin Notes AI: the feedback database only runs fixed statements with
    `?` parameters (see the Bandit fix above).
  - The other high findings (util-linux, krb5, ncurses, libsystemd, perl-base, gzip …) are
    in system tools and libraries that the app does not call with untrusted input; the
    containers also run read-only, non-root, without capabilities and without internet.
- **Python — critical/high:** only the four accepted ChromaDB server CVEs (section 1).
- **pip inside `/opt/venv` (medium/low, fixable):** removed from the production image in the
  builder stage (it is never used at run time). This change was made **after** the scan above
  and the image was not re-scanned, so `trivy-image-prod.txt` still lists these findings.
  The dev image keeps pip as a dev tool.
- **setuptools 70.3.0, CVE-2025-47273 (high, dev image only):** an old copy that is not on the
  venv path (the venv has setuptools 84.2.1); not present in the production image.
- **Possible further step:** moving the base image to the newer Debian release would likely
  lower the OS counts; it needs a rebuild and re-test on the Docker host.

## 6. Secrets

- Trivy secret scan of the repository: **no secrets found**. `.env` is excluded by `.gitignore`
  and `.dockerignore`; only `.env.example` with placeholders is shared.
