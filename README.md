# Margin Notes

*Plain-English explanations of SEC filings, with sources.*

Margin Notes is a local AI assistant that answers questions about the official SEC filings
(10-K annual reports, 10-Q quarterly reports and the IPO prospectus) of five companies in the
AI value chain: **NVIDIA, Microsoft, Amazon, Apple and Anthropic**. Every answer cites the exact
filing and section it comes from, shown as notes in the margin.

- **Runs fully on your computer.** The language model runs locally (llama.cpp, CPU only);
  no question or answer is sent to any external AI provider.
- **Explains, does not advise.** Investment advice and live stock prices are refused.
- **Knowledge-base snapshot:** 30 November 2026 (SEC EDGAR).

> Not investment advice. Answers can be wrong: always check the cited source. See [EULA.md](EULA.md).

---

## Requirements

| | Minimum |
|---|---|
| OS | Linux x86_64 (or Windows/macOS with Docker Desktop) |
| Software | Docker Engine with **Docker Compose v2.24+**, git |
| Memory | 16 GB RAM (the stack uses about 8 GB) |
| Disk | ~12 GB free (images ~3 GB, models ~3.2 GB, filings + index ~0.2 GB) |
| GPU | Not needed |
| Internet | Only for the one-time setup (downloads); the running app works offline |

## Run it (step by step)

All commands are run from the project folder.

**1. Get the code**

```bash
git clone https://github.com/KaterinaTzioumari1/MarginNotesAI.git margin-notes
cd margin-notes
```

**2. Create your settings file**

```bash
cp .env.example .env
```

Open `.env` and set:

- `SEC_USER_AGENT` — an app name and **your contact e-mail** (required by the SEC for downloads),
  e.g. `"MarginNotes jane.doe@example.org"`
- `ADMIN_PASSWORD` — a strong password for the review page (`/admin`)

Optional: `HOST_PORT` (default 8080), `BIND_ADDRESS` (default `127.0.0.1`; use `0.0.0.0` to allow
other computers on your network), `APP_UID`/`APP_GID` if your Linux user id is not 1000 (`id -u`).

**3. Build the application image** (a few minutes)

```bash
docker compose -f docker-compose.prod.yml build
```

**4. One-time setup: download the models and the SEC filings, then build the search index**

```bash
mkdir -p data models
docker compose -f docker-compose.prod.yml --profile setup run --rm setup python scripts/download_model.py
docker compose -f docker-compose.prod.yml --profile setup run --rm setup python -m ingestion.ingest
docker compose -f docker-compose.prod.yml --profile setup run --rm setup python -m ingestion.index
```

The first command downloads ~3.2 GB and checks every file against the SHA-256 in `models.lock`.
Indexing takes about 10 minutes on a laptop CPU.

**5. Start Margin Notes**

```bash
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml ps        # wait until all services are "healthy"
```

Open **http://localhost:8080** and ask a question, or click one of the suggested questions.
The first words of an answer appear after roughly 30–60 seconds on a CPU; the rest streams in.

**6. Review flagged answers (optional)**

Open **http://localhost:8080/admin**, user `admin`, password = `ADMIN_PASSWORD`.

**7. Stop**

```bash
docker compose -f docker-compose.prod.yml down
```

Your data (`data/`) and models (`models/`) stay on disk; step 5 starts the app again.

## Useful commands

```bash
docker compose -f docker-compose.prod.yml logs -f app      # application log (errors appear here)
sh scripts/profile.sh                                       # latency + memory/CPU profiling -> reports/
```

**Try the larger comparison model (Qwen3.5-9B):**

```bash
docker compose -f docker-compose.prod.yml --profile setup run --rm setup python scripts/download_model.py --llm comparison
# in .env:  LLM_MODEL_FILE=Qwen3.5-9B-Q4_K_M.gguf  LLM_MODEL_KEY=comparison  LLM_MEMORY=9G
docker compose -f docker-compose.prod.yml up -d
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `Set ADMIN_PASSWORD in .env` / `Set SEC_USER_AGENT in .env` | Step 2: fill in `.env`. |
| `permission denied` on `data/` or `models/` | Your user id is not 1000: set `APP_UID=$(id -u)` and `APP_GID=$(id -g)` in `.env`. |
| Page shows "The language model is not available" | The LLM is still loading or out of memory: `docker compose -f docker-compose.prod.yml logs llm`. |
| `port is already allocated` | Change `HOST_PORT` in `.env`. |
| "Too many questions in a short time" | Rate limit (6 questions per minute per user); wait a minute. |

## How it works (short)

```
Browser -> nginx (rate limits, security headers) -> app (FastAPI: checks, search, prompt, citations)
                                                      -> llama.cpp (local Qwen3.5-4B model)
```

Only nginx is reachable from outside; the app and the model run on internal Docker networks
without internet access. Details: `docs/development.md` (development setup),
`reports/` (evaluation, security scans, profiling), `models.lock` (pinned models).

## Data and licenses

- Filings: SEC EDGAR, public information (sec.gov).
- Language model: Qwen3.5-4B (Apache 2.0); embedding model: IBM granite-embedding-small-english-r2 (Apache 2.0);
  inference server: llama.cpp (MIT).
- Terms of use: [EULA.md](EULA.md).
- Project code: MIT License, with notices on scope, security, generative-AI use and third-party terms — [LICENSE.md](LICENSE.md).
