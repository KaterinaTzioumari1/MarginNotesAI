#!/usr/bin/env sh
# Regenerate requirements.txt and requirements-dev.txt (pinned versions + SHA-256 hashes)
# for the Docker images: Linux x86_64, Python 3.12, CPU-only PyTorch.
# Works from any OS (uses uv: pip install uv). Run from the repository root:
#     sh scripts/compile_requirements.sh
# Extra uv options can be appended, e.g. behind a corporate proxy that inspects TLS:
#     sh scripts/compile_requirements.sh --system-certs
set -e

COMMON="--generate-hashes --emit-index-url --python-version 3.12 --python-platform x86_64-manylinux_2_28 \
  --index-url https://pypi.org/simple --extra-index-url https://download.pytorch.org/whl/cpu \
  --index-strategy unsafe-best-match --no-header"

python -m uv pip compile requirements.in -o requirements.txt $COMMON "$@"
python -m uv pip compile requirements-dev.in -o requirements-dev.txt $COMMON "$@"
echo "requirements.txt and requirements-dev.txt updated"
