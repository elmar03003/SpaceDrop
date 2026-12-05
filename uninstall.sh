#!/bin/zsh
set -u
echo "Uninstalling SpaceDrop ..."
pkill -f spacedrop_gui.py >/dev/null 2>&1 || true
rm -rf "$HOME/Applications/SpaceDrop.app"
rm -rf "$HOME/Library/Application Support/SpaceDrop"
rm -f "$HOME/Library/Logs/SpaceDrop.log"
echo "Done. SpaceDrop was removed."
echo "Your *_Space export folders and original course files were NOT touched."
echo "If SpaceDrop is still pinned in the Dock, drag its icon out of the Dock."
