"""Build the two assessment deliverables: dist/Development.zip and dist/Production.zip.

The repository is organised by function (app/, ingestion/, evaluation/ ...); this script
packs the files the assessment asks for into one ZIP per deliverable.

Safety checks (the build stops if any fails):
  - secret files (.env, keys, .htpasswd) are never included; the real .env is never opened;
  - large/derived data are never included (models/, data/, .venv/, tools/, caches);
  - every included text file is scanned for secret patterns (private keys, API tokens,
    real passwords in KEY=value lines, e-mail addresses outside example/noreply domains).
    Findings are reported as "file:line (type)" only — the matching text is never printed.

Usage (from the repository root):  python scripts/make_deliverables.py
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

# What goes into each ZIP (files or whole folders), following the assessment brief.
DEVELOPMENT = [
    # source code
    "app", "ingestion", "evaluation", "scripts", "tests",
    # dev environment: Dockerfile, yaml, requirements, devcontainer
    "Dockerfile.dev", "docker-compose.dev.yml", ".devcontainer/devcontainer.json",
    "requirements.in", "requirements.txt", "requirements-dev.in", "requirements-dev.txt",
    "models.lock", ".env.example", ".gitignore", ".dockerignore", ".gitattributes",
    # scan outputs (pip-audit, Trivy) and evaluation results
    "reports",
    "docs/development.md", "docs/security.md", "README.md", "LICENSE.md",
]
PRODUCTION = [
    # production environment: Dockerfile, yaml, nginx
    "Dockerfile.prod", "docker-compose.prod.yml", "nginx/nginx-default.conf",
    # what the production image is built from
    "app", "ingestion", "scripts/download_model.py", "scripts/profile_latency.py", "scripts/profile.sh",
    "scripts/review_feedback.py",
    "requirements.txt", "models.lock", ".dockerignore", ".env.example",
    # user documents: run steps, EULA, license
    "README.md", "EULA.md", "LICENSE.md",
    # profiling metrics measured on the target laptop (report Section 6)
    "reports/profiling-latency.md", "reports/profiling-latency-9b.md",
    "reports/profiling-resources.csv", "reports/profiling-resources-9b.csv",
    "reports/profiling-hardware.txt", "reports/profiling-hardware-9b.txt",
    # no binary file: the model weights are downloaded and hash-verified by scripts/download_model.py
]

EXCLUDED_NAMES = {".env", ".htpasswd", "__pycache__", ".pytest_cache", "feedback.sqlite3"}
EXCLUDED_SUFFIXES = {".pem", ".key", ".pyc", ".gguf", ".safetensors", ".sqlite3", ".zip"}
EXCLUDED_TOP_DIRS = {"models", "data", ".venv", "tools", "dist", ".git"}

SECRET_PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "Hugging Face token": re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "API key": re.compile(r"\b(sk|sk-ant|AKIA)[-_A-Za-z0-9]{16,}\b"),
    # KEY=value with a literal value. Allowed: placeholders (change-me), ${VAR} references and
    # code that READS the value from the environment (os.getenv / os.environ).
    "password value": re.compile(r"^\s*(ADMIN_PASSWORD|LLM_API_KEY|API_KEY|PASSWORD|SECRET|TOKEN)\s*=\s*"
                                 r"(?!change-me\b|\"?\$\{|os\.(getenv|environ)|$)\S+", re.I),
}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "anthropic.com", "users.noreply.github.com")


def collect(entries: list[str]) -> list[Path]:
    files = []
    for entry in entries:
        path = ROOT / entry
        if not path.exists():
            print(f"  (skipped, not found: {entry})")
            continue
        candidates = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        for p in candidates:
            rel = p.relative_to(ROOT)
            if (rel.parts[0] in EXCLUDED_TOP_DIRS or EXCLUDED_NAMES & set(rel.parts)
                    or p.suffix in EXCLUDED_SUFFIXES):
                continue
            files.append(p)
    return files


def scan(files: list[Path]) -> list[str]:
    findings = []
    for p in files:
        name = p.relative_to(ROOT) if p.is_relative_to(ROOT) else p
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue                                      # binary file (e.g. images)
        for n, line in enumerate(lines, 1):
            for kind, pattern in SECRET_PATTERNS.items():
                if pattern.search(line):
                    findings.append(f"{name}:{n} ({kind})")
            for match in EMAIL.finditer(line):
                if not match.group(1).lower().endswith(ALLOWED_EMAIL_DOMAINS):
                    findings.append(f"{name}:{n} (e-mail address)")
    return findings


def build(name: str, entries: list[str]) -> None:
    files = collect(entries)
    # A real check, not an assert: asserts are removed when Python runs with -O (Bandit B101).
    if any(f.name == ".env" for f in files):
        sys.exit(".env must never be packaged - nothing was written.")
    findings = scan(files)
    if findings:
        print(f"\n{name}: possible secrets found - nothing was written. Check these lines:")
        for f in findings:
            print("  -", f)
        sys.exit(1)
    DIST.mkdir(exist_ok=True)
    out = DIST / name
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.relative_to(ROOT).as_posix())
    print(f"{name}: {len(files)} files, {out.stat().st_size / 1e6:.1f} MB -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    build("Development.zip", DEVELOPMENT)
    build("Production.zip", PRODUCTION)
    print("No secrets found. Report (PDF), presentation (PDF) and video (MP4) are submitted separately.")
