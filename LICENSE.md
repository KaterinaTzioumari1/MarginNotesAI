# License

## MIT License

Copyright (c) 2026 KaterinaTzioumari1

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

---

## Notices

The notices below give context and point to other licenses. They do **not** restrict or
change the MIT License above.

### Status and scope

Margin Notes AI is a university project (ITC 6226 – AI Applications Development, MSc in Data
Science, The American College of Greece). It is not production-grade software, not a security
audit, and it does not provide investment, financial, legal or security advice. Terms for end
users of a running instance are drafted in `EULA.md`.

### Security

- Several hardening steps are simplified for a course project.
- A container provides limited process isolation; it is not a security sandbox.
- Secure the host environment and verify all versions and advisories against upstream sources
  before any real use, together with other appropriate security measures.
- Vulnerability scans, hash pinning and audits in `reports/` reflect one moment in time
  (November 2026) and do not certify any dependency as secure.

### Generative AI

Generative artificial intelligence tools, including large language models, assisted with
developing, editing and reviewing this material. All content remains subject to the
disclaimers and limitations of liability stated above. Users of generative AI tools and
datasets are solely responsible for ensuring compliance with applicable laws, institutional
policies and licensing terms.

### Third-party dependencies

This repository contains only original code and documentation. It does not include, and is not
the owner of, the third-party components it uses, each of which has its own license and terms
that you must review before use:

| Component | License / terms |
|---|---|
| Python packages (installed from PyPI and download.pytorch.org, see `requirements.txt`) | Each package's own license |
| Base and server images: `python:3.12-slim`, `nginxinc/nginx-unprivileged`, `ghcr.io/ggml-org/llama.cpp` | Their own licenses (incl. the Debian/Alpine packages inside) |
| Qwen3.5-4B / Qwen3.5-9B GGUF models (Hugging Face) | Apache 2.0 — see the model cards |
| IBM granite-embedding-small-english-r2 (Hugging Face) | Apache 2.0 — see the model card |
| SEC EDGAR filings and XBRL data | Public information published by the U.S. SEC; cite the SEC as the source |

Models and data are downloaded by the user at setup time (`scripts/download_model.py`,
`ingestion/ingest.py`) and are not redistributed in this repository.

### Trademarks

NVIDIA, Microsoft, Amazon, AWS, Apple, Anthropic and other names are trademarks of their
respective owners. They are used only to identify the companies whose public filings are
analysed. No endorsement by, or affiliation with, these companies or the SEC is implied.

### Data privacy

Comply with all applicable data-protection rules and the terms of any AI tools you use. Do not
put sensitive, confidential or personally identifiable information into questions or feedback.
How a running instance handles data is described in `EULA.md` (section 7).
