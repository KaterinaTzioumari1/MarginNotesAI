"""Guards that keep known dependency vulnerabilities non-exploitable in this project.

pip-audit reports CVE-2026-45829, -45830, -45831 and -45833 for chromadb 1.5.9 (no fixed
version yet). All of them need ChromaDB's HTTP server (/api/v2 endpoints, RBAC auth) and/or
`trust_remote_code`. Margin Notes AI only uses the embedded PersistentClient inside the app
process, so no ChromaDB network endpoint exists. These tests fail if that ever changes.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIRS = ["app", "ingestion", "evaluation", "scripts"]


def project_python_files():
    for folder in SOURCE_DIRS:
        yield from (ROOT / folder).rglob("*.py")


def test_chromadb_is_only_used_embedded():
    forbidden = re.compile(r"HttpClient|AsyncHttpClient|chroma run|chromadb\.server|FastAPI\(.*chroma")
    offenders = [str(f.relative_to(ROOT)) for f in project_python_files() if forbidden.search(f.read_text("utf-8"))]
    assert offenders == [], f"ChromaDB server/HTTP client used in: {offenders}"


def test_chromadb_is_opened_only_with_telemetry_off():
    # Every client must come from app.config.open_chroma(), which sets anonymized_telemetry=False.
    offenders = [str(f.relative_to(ROOT)) for f in project_python_files()
                 if "PersistentClient(" in f.read_text("utf-8") and f.name != "config.py"]
    assert offenders == [], f"Open ChromaDB via app.config.open_chroma() instead: {offenders}"
    from app.config import open_chroma
    assert "anonymized_telemetry=False" in Path(open_chroma.__code__.co_filename).read_text("utf-8")


def test_user_questions_are_never_written_to_logs():
    # Privacy promise (EULA): questions are stored only when the user gives feedback.
    offenders = []
    for f in project_python_files():
        for n, line in enumerate(f.read_text("utf-8").splitlines(), 1):
            line = re.sub(r"len\([^)]*\)", "", line)        # logging only the LENGTH is fine
            if re.search(r"log\.\w+\(", line) and re.search(r"[(,]\s*(prepared\.|request\.)?question\s*[,)]", line):
                offenders.append(f"{f.relative_to(ROOT)}:{n}")
    assert offenders == [], f"User question text passed to a logger: {offenders}"


def test_no_remote_code_execution_from_model_repos():
    offenders = [str(f.relative_to(ROOT)) for f in project_python_files()
                 if re.search(r"trust_remote_code\s*=\s*True", f.read_text("utf-8"))]
    assert offenders == [], f"trust_remote_code=True found in: {offenders}"
