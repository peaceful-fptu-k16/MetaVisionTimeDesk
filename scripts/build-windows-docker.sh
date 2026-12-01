#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
image_name="metavision-timedesk-windows-builder:py312"

docker build \
  --security-opt seccomp=unconfined \
  -f "$project_dir/scripts/windows-builder.Dockerfile" \
  -t "$image_name" \
  "$project_dir"

docker run --rm \
  --security-opt seccomp=unconfined \
  -v "$project_dir:/src" \
  "$image_name"

echo "Built: $project_dir/dist/windows/MetaVision-TimeDesk.exe"
