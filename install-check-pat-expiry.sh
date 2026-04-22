#!/usr/bin/env bash
# Install check-pat-expiry to ~/.local/bin.
#
# Auto-run is handled via mise's native [hooks] feature.
# create-repo-pat.py adds this to mise.toml automatically:
#   [hooks]
#   cd = "check-pat-expiry"

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
SCRIPT_NAME="check-pat-expiry"

mkdir -p "$BIN_DIR"

cp "$SCRIPT_DIR/$SCRIPT_NAME.py" "$BIN_DIR/$SCRIPT_NAME"
chmod +x "$BIN_DIR/$SCRIPT_NAME"

echo "Installed $SCRIPT_NAME to $BIN_DIR/"

if ! echo "$PATH" | tr ':' '\n' | grep -qF "$BIN_DIR"; then
    echo "Warning: $BIN_DIR is not on your PATH."
    echo "Add it with: export PATH=\"$BIN_DIR:\$PATH\""
fi

echo ""
echo "Auto-run is configured via mise hooks (added to mise.toml automatically by create-repo-pat.py)."
echo "No shell profile changes needed."
