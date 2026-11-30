#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${TENE_PREFIX:-$HOME/.local}"
SHARE_DIR="$PREFIX/share/tene"
BIN_DIR="$PREFIX/bin"
COMPAT_PHONE_DROP=0
INSTALL_SERVICE=0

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
    --service)
      INSTALL_SERVICE=1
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
BUILD_COMMIT="${TENE_BUILD_COMMIT:-$(git -C "$SCRIPT_DIR" rev-parse --short HEAD 2>/dev/null || true)}"
if [ -n "$BUILD_COMMIT" ]; then
  printf '%s\n' "$BUILD_COMMIT" > "$SHARE_DIR/tene/BUILD_COMMIT"
fi
chmod +x "$SHARE_DIR/bin/tene"

ln -sfn "$SHARE_DIR/bin/tene" "$BIN_DIR/tene"
if [ "$COMPAT_PHONE_DROP" -eq 1 ]; then
  ln -sfn "$SHARE_DIR/bin/tene" "$BIN_DIR/phone-drop"
fi

if [ "$INSTALL_SERVICE" -eq 1 ]; then
  if [ "$(uname -s)" = "Darwin" ]; then
    PLIST="$HOME/Library/LaunchAgents/dev.tene.server.plist"
    LOG_DIR="$HOME/.local/state/tene"
    PYTHON_BIN="$(command -v python3 || echo /usr/bin/python3)"
    mkdir -p "$(dirname "$PLIST")" "$LOG_DIR"
    cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>dev.tene.server</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PYTHON_BIN</string>
        <string>$BIN_DIR/tene</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>LC_CTYPE</key>
        <string>UTF-8</string>
        <key>LANG</key>
        <string>en_US.UTF-8</string>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>$LOG_DIR/launchd.out.log</string>
    <key>StandardErrorPath</key>
    <string>$LOG_DIR/launchd.err.log</string>
</dict>
</plist>
EOF
    launchctl unload "$PLIST" 2>/dev/null || true
    launchctl load "$PLIST"
  else
    UNIT="$HOME/.config/systemd/user/tene.service"
    mkdir -p "$(dirname "$UNIT")"
    cat >"$UNIT" <<EOF
[Unit]
Description=Tene Instant Clipboard and Screenshot Receiver
After=graphical-session.target network.target

[Service]
Type=simple
ExecStart=$BIN_DIR/tene
Restart=always
RestartSec=2

[Install]
WantedBy=default.target
EOF
    systemctl --user daemon-reload
    systemctl --user enable --now tene.service
  fi
fi

printf 'installed %s\n' "$BIN_DIR/tene"
