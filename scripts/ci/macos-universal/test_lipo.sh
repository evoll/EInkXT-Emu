#!/usr/bin/env bash
# Run with Apple's native toolchain before expensive compilation.
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
printf 'int main(void) { return 0; }\n' > "$work/probe.c"
for cpu in arm64 x86_64; do
    xcrun clang -arch "$cpu" "$work/probe.c" -o "$work/$cpu"
done
PYTHONPATH="$script_dir" python3 - "$work" <<'PY'
from pathlib import Path
import sys
from stage import merge
work = Path(sys.argv[1])
merge([work / "arm64", work / "x86_64"], work / "universal")
PY
python3 "$script_dir/stage.py" --verify-universal "$work/universal"
if python3 "$script_dir/stage.py" --verify-universal "$work/arm64"; then
    echo "Unexpected acceptance of thin Mach-O" >&2
    exit 1
fi
echo "Native Universal 2 architecture verification passed"
