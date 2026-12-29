#!/usr/bin/env bash
# Test lokal core: unit test cargo + probe Range nyata ke server uji.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.cargo/bin:$PATH"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-/tmp/kiwi-dl-core-target}"
cargo test --offline
cargo build --offline --example range_probe
PORT=18794
python3 tests/serve_range.py "$PORT" &
SRV=$!
trap 'kill $SRV' EXIT
for i in $(seq 1 30); do curl -s -o /dev/null "http://127.0.0.1:$PORT/file.bin" && break; sleep 0.5; done
BIN="$CARGO_TARGET_DIR/debug/examples/range_probe"
TOTAL=$((3 * 1024 * 1024))
# Part tengah + resume dari offset tercommit (start bukan 0).
"$BIN" 127.0.0.1 "$PORT" /file.bin 1048576 2097152 "$TOTAL"
"$BIN" 127.0.0.1 "$PORT" /file.bin 1500000 2097152 "$TOTAL"
# Server abaikan Range -> verdict FallbackSingleStream, probe exit 1.
if "$BIN" 127.0.0.1 "$PORT" /ignore 1048576 2097152 "$TOTAL"; then
  echo "FAIL: /ignore seharusnya ditolak probe" >&2
  exit 1
fi
echo "LOCAL_TEST_OK"
