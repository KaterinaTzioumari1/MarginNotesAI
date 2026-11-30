"""Text -> vector embeddings, shared by indexing (ingestion/index.py) and retrieval (app).

Both sides MUST use the same model and revision, otherwise query vectors and
chunk vectors live in different spaces. The exact revision comes from models.lock.
"""

from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from pathlib import Path

from app.config import MODELS_DIR, load_models_lock

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")   # harmless warning on Windows

# Only the files Sentence Transformers needs (skip the duplicate pytorch_model.bin weights).
IGNORE_PATTERNS = ["pytorch_model.bin", "*.onnx", "onnx/*", "*.h5", "*.msgpack"]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def ensure_embedding_model() -> Path:
    """Return the local folder of the pinned embedding model, downloading it if needed.

    The download is pinned to the exact Hugging Face commit in models.lock and the
    weights file is verified against its SHA-256 before use.
    """
    from huggingface_hub import snapshot_download

    spec = load_models_lock()["embedding"]
    cache_dir = str(MODELS_DIR / "embeddings")
    # The revision is passed explicitly in both calls: always the pinned commit (Bandit B615).
    try:
        path = Path(snapshot_download(repo_id=spec["repo"], revision=spec["revision"], cache_dir=cache_dir,
                                      ignore_patterns=IGNORE_PATTERNS,
                                      local_files_only=True))      # already downloaded: no network
    except Exception:
        path = Path(snapshot_download(repo_id=spec["repo"], revision=spec["revision"], cache_dir=cache_dir,
                                      ignore_patterns=IGNORE_PATTERNS))

    actual = sha256_of(path / spec["file"])
    if actual != spec["sha256"]:
        raise RuntimeError(f"SHA-256 mismatch for embedding model {spec['repo']}: "
                           f"expected {spec['sha256']}, got {actual}")
    return path


@lru_cache(maxsize=1)   # load the model once per process
def get_embedder():
    # Imported here so that modules importing this file stay light (torch is big).
    import torch
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(
        str(ensure_embedding_model()),               # local folder -> no network access
        device="cpu",
        model_kwargs={"dtype": torch.float32},       # bfloat16 is much slower on most CPUs
    )
    model.max_seq_length = 1024   # our chunks are ~500 tokens; caps memory use on CPU
    return model


def embed(texts: list[str], batch_size: int = 32, show_progress: bool = False) -> list[list[float]]:
    """Return one L2-normalised vector per text (normalised -> cosine similarity = dot product)."""
    vectors = get_embedder().encode(
        texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=show_progress
    )
    return vectors.tolist()
