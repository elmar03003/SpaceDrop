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
import os, shlex, shutil, plistlib, tempfile, subprocess
from pathlib import Path
from PIL import Image, ImageDraw

home = Path.home()
base = home / "Library" / "Application Support" / "SpaceDrop"
python = base / "venv" / "bin" / "python"
gui = base / "app" / "spacedrop_gui.py"
icon_png = base / "icon.png"

# Generate 1024x1024 macOS squircle icon (drawn at 4x, then downsampled for smooth edges)
k, S = 4, 1024
W = S * k
q = lambda v: int(round(v * k))
img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
pad, rad = 100, 185
x0, y0, x1, y1 = pad, pad, S - pad, S - pad
grad = Image.new("RGBA", (W, W), (0, 0, 0, 0))
gd = ImageDraw.Draw(grad)
for y in range(q(y0), q(y1)):
    t = (y - q(y0)) / (q(y1) - q(y0))
    gd.line([(q(x0), y), (q(x1), y)], fill=(int(12 + 8 * t), int(28 + 115 * t), int(46 + 100 * t), 255))
mask = Image.new("L", (W, W), 0)
ImageDraw.Draw(mask).rounded_rectangle([q(x0), q(y0), q(x1), q(y1)], radius=q(rad), fill=255)
img.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(img)
d.rounded_rectangle([q(x0 + 4), q(y0 + 4), q(x1 - 4), q(y1 - 4)], radius=q(rad - 4), outline=(94, 234, 212, 95), width=q(8))
tray = (240, 253, 250, 245)
d.rounded_rectangle([q(268), q(595), q(756), q(735)], radius=q(44), outline=tray, width=q(38))
cut = Image.new("L", (W, W), 0)
ImageDraw.Draw(cut).rectangle([q(310), q(560), q(714), q(650)], fill=255)
img.paste(grad, (0, 0), cut)
d = ImageDraw.Draw(img)
d.ellipse([q(268), q(595), q(306), q(633)], fill=tray)
d.ellipse([q(718), q(595), q(756), q(633)], fill=tray)
cx = S // 2
d.rounded_rectangle([q(cx - 24), q(255), q(cx + 24), q(575)], radius=q(24), fill=tray)
d.polygon([(q(cx), q(630)), (q(cx - 132), q(488)), (q(cx - 88), q(452)), (q(cx), q(544)), (q(cx + 88), q(452)), (q(cx + 132), q(488))], fill=tray)
img = img.resize((S, S), Image.Resampling.LANCZOS)
img.save(icon_png)

apps = home / "Applications"
apps.mkdir(exist_ok=True)
app = apps / "SpaceDrop.app"
if app.exists():
    shutil.rmtree(app)
macos = app / "Contents" / "MacOS"
res = app / "Contents" / "Resources"
macos.mkdir(parents=True)
res.mkdir(parents=True)

# Build native .icns via macOS iconutil
tmp_dir = Path(tempfile.mkdtemp(prefix="spacedrop_icon_"))
try:
    iconset = tmp_dir / "AppIcon.iconset"
    iconset.mkdir()
    for sz in (16, 32, 128, 256, 512):
        img.resize((sz, sz), Image.Resampling.LANCZOS).save(iconset / f"icon_{sz}x{sz}.png")
        img.resize((sz * 2, sz * 2), Image.Resampling.LANCZOS).save(iconset / f"icon_{sz}x{sz}@2x.png")
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(res / "AppIcon.icns")], check=True)
finally:
    shutil.rmtree(tmp_dir, ignore_errors=True)

(macos / "SpaceDrop").write_text(f"#!/bin/zsh\nexec {shlex.quote(str(python))} {shlex.quote(str(gui))} \"$@\"\n", encoding="utf-8")
os.chmod(macos / "SpaceDrop", 0o755)

plist = {
    "CFBundleName": "SpaceDrop",
    "CFBundleDisplayName": "SpaceDrop",
    "CFBundleIdentifier": "local.spacedrop.app",
    "CFBundleVersion": "1.0.1",
    "CFBundleShortVersionString": "1.0.1",
    "CFBundleExecutable": "SpaceDrop",
    "CFBundleIconFile": "AppIcon",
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

# Refresh macOS LaunchServices icon cache
os.utime(app, None)
lsreg = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
if os.path.exists(lsreg):
    subprocess.run([lsreg, "-f", str(app)], check=False)

print("Installed:", app)
subprocess.run(["open", str(app)], check=True)
PY_BUNDLE
