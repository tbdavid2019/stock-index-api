#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WRANGLER_DIR="$ROOT_DIR/data"
DATA_DIR="${DATA_DIR:-$ROOT_DIR/data}"
MANIFEST_PATH="$ROOT_DIR/indices.json"
CUSTOM_PYTHON_BIN="${PYTHON_BIN:-}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
KV_NAMESPACE_ID="${CLOUDFLARE_KV_NAMESPACE_ID:-}"
KV_API_TOKEN="${CLOUDFLARE_API_TOKEN:-}"
KV_ACCOUNT_ID="${CLOUDFLARE_ACCOUNT_ID:-}"

if [[ -z "$KV_NAMESPACE_ID" || -z "$KV_API_TOKEN" || -z "$KV_ACCOUNT_ID" ]]; then
  echo "CLOUDFLARE_KV_NAMESPACE_ID, CLOUDFLARE_API_TOKEN, and CLOUDFLARE_ACCOUNT_ID are required." >&2
  exit 1
fi

if [[ -z "$CUSTOM_PYTHON_BIN" && -z "${GITHUB_ACTIONS:-}" && -z "${VIRTUAL_ENV:-}" && -f "$ROOT_DIR/.venv/bin/activate" ]]; then
  # Use the local virtual environment automatically when PYTHON_BIN is not explicitly provided.
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.venv/bin/activate"
fi

cd "$ROOT_DIR"

export DATA_DIR
if ! "$PYTHON_BIN" crawler-mops-individual.py; then
  echo "::warning::crawler-mops-individual.py failed; continuing with cached MOPS fund files so global markets still update." >&2
fi
"$PYTHON_BIN" crawler-i18n.py

if [[ ! -d "$WRANGLER_DIR/node_modules" ]]; then
  echo "Node.js dependencies are missing in $WRANGLER_DIR. Run 'npm ci' in the data directory first." >&2
  exit 1
fi

# 依 indices.json 驗證所有標準 JSON 檔並產生單一 Wrangler bulk payload
BULK_FILE="$(mktemp "${TMPDIR:-/tmp}/kv-bulk.XXXXXX.json")"
trap 'rm -f "$BULK_FILE"' EXIT

"$PYTHON_BIN" - "$MANIFEST_PATH" "$DATA_DIR" "$BULK_FILE" <<'PY'
import json
import sys
from pathlib import Path

manifest_path = Path(sys.argv[1])
data_dir = Path(sys.argv[2])
bulk_path = Path(sys.argv[3])

with open(manifest_path, "r", encoding="utf-8") as f:
    manifest = json.load(f)

bulk_entries = []
seen_keys = set()
errors = []

for market, entries in manifest.get("markets", {}).items():
    for entry in entries:
        canonical = entry["canonical"]
        filename = entry["filename"]
        file_path = data_dir / filename
        if not file_path.is_file():
            errors.append(f"Missing file for {market}:{canonical}: {file_path}")
            continue
        try:
            with open(file_path, "r", encoding="utf-8") as df:
                parsed = json.load(df)
        except Exception as exc:
            errors.append(f"Invalid JSON in {file_path}: {exc}")
            continue
        if not isinstance(parsed, dict) or not parsed:
            errors.append(f"Expected non-empty JSON object in {file_path}")
            continue

        value_str = json.dumps(parsed, ensure_ascii=False)
        keys = [canonical, *entry.get("aliases", []), *entry.get("kv_aliases", [])]
        for key in keys:
            if key in seen_keys:
                continue
            seen_keys.add(key)
            bulk_entries.append({"key": key, "value": value_str})

if errors:
    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    sys.exit(1)

with open(bulk_path, "w", encoding="utf-8") as out:
    json.dump(bulk_entries, out, ensure_ascii=False)

print(f"Validated manifest and prepared {len(bulk_entries)} KV entries for bulk upload.")
PY

cd "$WRANGLER_DIR"
npx wrangler kv bulk put "$BULK_FILE" \
  --namespace-id="$KV_NAMESPACE_ID" \
  --remote
