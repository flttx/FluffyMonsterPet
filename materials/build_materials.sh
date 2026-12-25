#!/usr/bin/env bash
# Compile materials/pet/*.mat for Android. Usage: MATC=/path/to/matc materials/build_materials.sh
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
matc="${MATC:-$root/tools/filament/filament/bin/matc}"
out="$root/android-app/app/src/main/assets/materials"
mkdir -p "$out"
for mat in "$root"/materials/pet/*.mat; do
  "$matc" -p mobile -a opengl -l 1 -o "$out/$(basename "${mat%.mat}").filamat" "$mat"
done
