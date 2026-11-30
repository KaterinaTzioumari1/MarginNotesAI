"""Download the pinned models listed in models.lock and verify their SHA-256 hashes.

Model files are several GB, so they are never committed to git or put in a ZIP.
Instead, anyone can recreate the exact same files with this script:

    python scripts/download_model.py                 # primary LLM + embedding model
    python scripts/download_model.py --llm comparison
    python scripts/download_model.py --llm all

Files are saved under models/ (or $MODELS_DIR), e.g. models/llm/Qwen3.5-4B-Q4_K_M.gguf.
If a file already exists and its hash matches, it is not downloaded again.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow "python scripts/download_model.py" from the repo root (makes `app` importable).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import MODELS_DIR, load_models_lock          # noqa: E402
from app.rag.embedder import ensure_embedding_model, sha256_of  # noqa: E402

LLM_DIR = MODELS_DIR / "llm"


def download_llm(name: str, spec: dict) -> Path:
    from huggingface_hub import hf_hub_download

    target = LLM_DIR / spec["file"]
    if target.exists() and sha256_of(target) == spec["sha256"]:
        print(f"[{name}] already present and verified: {target}")
        return target

    print(f"[{name}] downloading {spec['repo']}/{spec['file']} @ {spec['revision'][:10]} "
          f"(~{spec['size_bytes'] / 1e9:.1f} GB)...")
    path = Path(hf_hub_download(repo_id=spec["repo"], filename=spec["file"],
                                revision=spec["revision"], local_dir=str(LLM_DIR)))

    print(f"[{name}] verifying SHA-256...")
    actual = sha256_of(path)
    if actual != spec["sha256"]:
        path.unlink()   # never keep a file that does not match the pinned hash
        sys.exit(f"[{name}] SHA-256 MISMATCH - file deleted.\n  expected {spec['sha256']}\n  got      {actual}")
    print(f"[{name}] OK: {path}")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--llm", default="primary", help="primary | comparison | all | none (default: primary)")
    parser.add_argument("--skip-embedding", action="store_true", help="do not download the embedding model")
    args = parser.parse_args()

    lock = load_models_lock()
    names = list(lock["llm"]) if args.llm == "all" else ([] if args.llm == "none" else [args.llm])
    for name in names:
        if name not in lock["llm"]:
            sys.exit(f"Unknown LLM '{name}'. Choose from: {', '.join(lock['llm'])}, all, none")
        download_llm(name, lock["llm"][name])

    if not args.skip_embedding:
        print(f"[embedding] verified: {ensure_embedding_model()}")


if __name__ == "__main__":
    main()
