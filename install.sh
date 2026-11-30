#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${TENE_PREFIX:-$HOME/.local}"
SHARE_DIR="$PREFIX/share/tene"
BIN_DIR="$PREFIX/bin"
COMPAT_PHONE_DROP=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --prefix)
      PREFIX="$2"
      SHARE_DIR="$PREFIX/share/tene"
      BIN_DIR="$PREFIX/bin"
      shift 2
      ;;
    --compat-phone-drop)
      COMPAT_PHONE_DROP=1
      shift
      ;;
    *)
      printf 'unknown option: %s\n' "$1" >&2
      exit 2
      ;;
  esac
done

mkdir -p "$SHARE_DIR" "$BIN_DIR"
rm -rf "${SHARE_DIR:?}/tene" "${SHARE_DIR:?}/bin"
cp -R "$SCRIPT_DIR/tene" "$SHARE_DIR/tene"
cp -R "$SCRIPT_DIR/bin" "$SHARE_DIR/bin"
chmod +x "$SHARE_DIR/bin/tene"

ln -sfn "$SHARE_DIR/bin/tene" "$BIN_DIR/tene"
if [ "$COMPAT_PHONE_DROP" -eq 1 ]; then
  ln -sfn "$SHARE_DIR/bin/tene" "$BIN_DIR/phone-drop"
fi

printf 'installed %s\n' "$BIN_DIR/tene"
