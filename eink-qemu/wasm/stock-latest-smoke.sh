#!/usr/bin/env bash
# Run the latest English XTEINK factory applications against their matching
# emulator profiles. The public CrossPoint endpoint returns plain app bytes,
# including XOTA devices after server-side decryption. Firmware is temporary:
# only versions, hashes, screenshots, OCR and QEMU logs are retained.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
EVIDENCE_DIR=${STOCK_EVIDENCE_DIR:-"$ROOT/build-wasm/evidence/stock-latest"}
TIMEOUT=${STOCK_SMOKE_TIMEOUT:-300}
INTERVAL=${STOCK_SMOKE_INTERVAL:-8}
TURBO_ARGS=()
if [[ ${STOCK_SMOKE_TURBO:-0} == 1 ]]; then
    TURBO_ARGS+=(--turbo)
fi

for command in curl python3 mkfs.vfat node tesseract; do
    command -v "$command" >/dev/null || {
        printf 'required command not found: %s\n' "$command" >&2
        exit 2
    }
done

mkdir -p "$EVIDENCE_DIR"
temporary=$(mktemp -d "${TMPDIR:-/tmp}/eink-qemu-stock.XXXXXXXX")
trap 'rm -rf "$temporary"' EXIT
sd="$temporary/blank-sd.img"
python3 "$ROOT/eink-qemu/mksd.py" "$sd" 64 --cluster-size 512

run_profile() {
    local model=$1 machine=$2 panel=${3:-}
    local firmware="$temporary/$model-en.bin"
    local headers="$temporary/$model.headers"
    local flash="$temporary/$machine.flash.bin"
    local url="https://crosspointreader.com/api/firmware/stock?model=$model&lang=en"

    curl --fail --location --silent --show-error --connect-timeout 20 --max-time 180 \
        --dump-header "$headers" \
        --output "$firmware" "$url"
    local version
    version=$(awk 'tolower($1) == "x-firmware-version:" {gsub("\r", "", $2); v=$2} END {print v}' "$headers")
    if [[ -z "$version" ]]; then
        printf 'stock endpoint omitted X-Firmware-Version for %s\n' "$model" >&2
        exit 1
    fi

    local app_sha size
    app_sha=$(python3 - "$firmware" <<'PY'
import hashlib, sys
from pathlib import Path
print(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest())
PY
)
    size=$(wc -c < "$firmware" | tr -d ' ')
    printf '%s: firmware=%s bytes=%s sha256=%s\n' "$machine" "$version" "$size" "$app_sha"

    local panel_args=()
    if [[ -n "$panel" ]]; then
        panel_args=(--panel "$panel")
    fi
    python3 "$ROOT/eink-qemu/mkflash.py" --machine "$machine" \
        "${panel_args[@]}" "$firmware" "$flash"
    WASM_BUILD_DIR=${WASM_BUILD_DIR:-"$ROOT/build-wasm-32limit"} \
        STOCK_READER_MARKER="stock-latest-smoke" \
        python3 "$ROOT/eink-qemu/wasm/stock-profile-smoke.py" \
        "$machine" "$flash" "$sd" "${panel_args[@]}" \
        --timeout "$TIMEOUT" --interval "$INTERVAL" \
        --evidence-dir "$EVIDENCE_DIR/$machine" "${TURBO_ARGS[@]}"
}

run_profile x3 x3
run_profile x4 x4
run_profile x4c x4classic ssd1677
run_profile x4pro x4pro ssd1677
