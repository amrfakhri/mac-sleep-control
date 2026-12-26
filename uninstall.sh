#!/bin/bash
# Removes the helper and everything it saved on this Mac.
LABEL="io.github.mac-sleep-control"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
rm -rf "$HOME/Library/Application Support/MacSleepControl"
echo "Removed. Also delete the Mac in Home Assistant: Settings > Devices & services > Mac Sleep Control."
