#!/usr/bin/env bash
# Builds the Pillow Lambda layer the design worker uses to line up the
# before/after images (services/app/align.py, ADR-0010).
#
# Downloads Pillow's ready-made wheel for Lambda's ARM64 Python 3.12, so it
# needs no Docker. Run it from the repo root before `cdk deploy`, and again
# only when PILLOW_VERSION changes. The output folder (build/) is not committed.
set -euo pipefail

PILLOW_VERSION="12.2.0"
cd "$(dirname "$0")/.."
OUT="build/layers/pillow"

rm -rf "$OUT"
mkdir -p "$OUT/python"
python3 -m pip install --quiet \
  --platform manylinux2014_aarch64 --implementation cp --python-version 3.12 \
  --only-binary=:all: --no-deps --target "$OUT/python" "pillow==${PILLOW_VERSION}"

echo "Pillow ${PILLOW_VERSION} layer ready in ${OUT} ($(du -sh "$OUT" | cut -f1))"
