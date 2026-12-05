#!/bin/zsh
set -eu
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "SpaceDrop requires macOS (Apple Vision OCR + native AppKit GUI)."
  exit 1
fi

REPO_RAW="https://raw.githubusercontent.com/elmar03003/SpaceDrop/main"
BASE="$HOME/Library/Application Support/SpaceDrop"
APP_CODE="$BASE/app"
VENV="$BASE/venv"
mkdir -p "$APP_CODE"

pkill -f spacedrop_gui.py >/dev/null 2>&1 || true

echo "Downloading SpaceDrop ..."
for f in spacedrop_core.py spacedrop_gui.py selftest_spacedrop.py requirements.txt; do
  curl -fsSL "$REPO_RAW/$f" -o "$APP_CODE/$f"
done

PY="$(command -v python3 || true)"
if [[ -z "$PY" || ! -x "$PY" ]]; then
  echo "Python 3 not found. Install via https://www.python.org/downloads/ or 'brew install python'."
  exit 1
fi

if [[ ! -x "$VENV/bin/python" ]]; then
  echo "Creating isolated Python environment ..."
  "$PY" -m venv "$VENV"
fi

echo "Installing dependencies ..."
"$VENV/bin/python" -m pip install -q --upgrade pip
"$VENV/bin/python" -m pip install -q -r "$APP_CODE/requirements.txt"

echo "Running self-test ..."
"$VENV/bin/python" "$APP_CODE/selftest_spacedrop.py"

"$VENV/bin/python" - <<'PY_BUNDLE'
import os, shlex, shutil, plistlib, subprocess
from pathlib import Path

home = Path.home()
base = home / "Library" / "Application Support" / "SpaceDrop"
python = base / "venv" / "bin" / "python"
gui = base / "app" / "spacedrop_gui.py"

apps = home / "Applications"
apps.mkdir(exist_ok=True)
app = apps / "SpaceDrop.app"
if app.exists():
    shutil.rmtree(app)
macos = app / "Contents" / "MacOS"
macos.mkdir(parents=True)
(app / "Contents" / "Resources").mkdir()

(macos / "SpaceDrop").write_text(f"#!/bin/zsh\nexec {shlex.quote(str(python))} {shlex.quote(str(gui))} \"$@\"\n", encoding="utf-8")
os.chmod(macos / "SpaceDrop", 0o755)

plist = {
    "CFBundleName": "SpaceDrop",
    "CFBundleDisplayName": "SpaceDrop",
    "CFBundleIdentifier": "local.spacedrop.app",
    "CFBundleVersion": "1.0.0",
    "CFBundleShortVersionString": "1.0",
    "CFBundleExecutable": "SpaceDrop",
    "CFBundlePackageType": "APPL",
    "NSHighResolutionCapable": True,
    "CFBundleDocumentTypes": [{
        "CFBundleTypeName": "Folders and Files",
        "CFBundleTypeRole": "Viewer",
        "LSItemContentTypes": ["public.folder", "public.data"],
        "LSHandlerRank": "Alternate",
    }],
}
with open(app / "Contents" / "Info.plist", "wb") as f:
    plistlib.dump(plist, f)

print("Installed:", app)
subprocess.run(["open", str(app)], check=True)
PY_BUNDLE
