#!/bin/bash
# Installs the Mac Sleep Control helper for the current user. No sudo needed.
set -euo pipefail
LABEL="io.github.mac-sleep-control"
DIR="$HOME/Library/Application Support/MacSleepControl"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
HERE="$(cd "$(dirname "$0")" && pwd)"

[ "$(uname)" = "Darwin" ] || { echo "Run this on the Mac you want to control."; exit 1; }
[ "$(id -u)" != 0 ] || { echo "Run this without sudo."; exit 1; }
if ! xcode-select -p >/dev/null 2>&1; then
  echo "This needs Apple's Command Line Tools. A window from Apple opens now."
  echo "Click Install, wait until it has finished, then run this again."
  xcode-select --install || true
  exit 1
fi

mkdir -p "$DIR" "$HOME/Library/LaunchAgents"
chmod 700 "$DIR"
cp "$HERE/helper/helper.py" "$HERE/helper/sleepctl.py" "$HERE/helper/protocol.py" "$DIR/"
/usr/bin/python3 "$DIR/helper.py" pair
/usr/bin/python3 "$DIR/helper.py" check || {
  echo "Nothing was started. Check the address in Home Assistant, then run this again."; exit 1; }

cat > "$PLIST" <<PLIST_END
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>/usr/bin/python3</string><string>$DIR/helper.py</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ThrottleInterval</key><integer>60</integer>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>$DIR/helper.log</string>
  <key>StandardErrorPath</key><string>$DIR/helper.log</string>
</dict>
</plist>
PLIST_END
plutil -lint -s "$PLIST"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
for _ in 1 2 3 4 5; do
  launchctl bootstrap "gui/$(id -u)" "$PLIST" 2>/dev/null && break
  sleep 1
done
launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1 || { echo "The helper could not be started."; exit 1; }
echo "Done. The helper is running and starts by itself when you log in."
