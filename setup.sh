#!/usr/bin/env bash
set -euo pipefail
# Legacy setup entry point; delegate to the maintained cross-platform shell installer.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec bash "$SCRIPT_DIR/install.sh" "$@"
