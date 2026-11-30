"""The deliverable ZIP builder must catch secrets and never package secret files."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("make_deliverables", ROOT / "scripts" / "make_deliverables.py")
make_deliverables = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_deliverables)


def test_secret_patterns_are_detected_without_printing_them(tmp_path):
    bad = tmp_path / "config.txt"
    bad.write_text("\n".join([
        "ADMIN_PASSWORD=Sup3rSecret!",                 # real password
        "token = hf_" + "a" * 34,                      # Hugging Face token
        "contact: someone.real" + "@" + "gmail.com",   # real-looking e-mail (built at run time so
                                                       # this file itself passes the ZIP secret scan)
    ]), encoding="utf-8")
    findings = make_deliverables.scan([bad])
    kinds = {f.rsplit("(", 1)[1].rstrip(")") for f in findings}
    assert {"password value", "Hugging Face token", "e-mail address"} <= kinds      # all three caught
    assert all("Sup3rSecret" not in f and "someone.real" not in f for f in findings)   # never echoed


def test_placeholders_are_allowed(tmp_path):
    ok = tmp_path / "example.env"
    ok.write_text('ADMIN_PASSWORD=change-me\nSEC_USER_AGENT="MarginNotesAI your.name@example.com"\n'
                  'ADMIN_PASSWORD: "${ADMIN_PASSWORD:?Set it}"\n'
                  'LLM_API_KEY = os.getenv("LLM_API_KEY", "")\n', encoding="utf-8")   # reads, not stores
    assert make_deliverables.scan([ok]) == []


def test_hardcoded_key_in_code_is_caught(tmp_path):
    bad = tmp_path / "settings.py"
    bad.write_text('LLM_API_KEY = "9f2c1e7a4b"\n', encoding="utf-8")
    assert make_deliverables.scan([bad]) != []


def test_secret_and_large_files_are_never_collected():
    files = {p.relative_to(ROOT).as_posix() for p in make_deliverables.collect(make_deliverables.DEVELOPMENT)}
    assert ".env" not in files
    assert not any(f.startswith(("models/", "data/", ".venv/", "tools/")) for f in files)
    assert not any(f.endswith((".gguf", ".pyc", ".sqlite3")) for f in files)
