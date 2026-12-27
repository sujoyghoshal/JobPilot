#!/usr/bin/env bash
# Start JobPilot (native mode) automatically at login and keep it running.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
PLIST="$HOME/Library/LaunchAgents/com.jobpilot.agent.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$ROOT/data/logs"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jobpilot.agent</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$ROOT/scripts/run_local.sh</string></array>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$HOME/.local/node/bin</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$ROOT/data/logs/jobpilot.out.log</string>
  <key>StandardErrorPath</key><string>$ROOT/data/logs/jobpilot.err.log</string>
</dict>
</plist>
PL
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "✔ Installed $PLIST. JobPilot now starts at login."
echo "Tip: wake the Mac before the 8 AM run:  sudo pmset repeat wakeorpoweron MTWRFSU 07:55:00"
