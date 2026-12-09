<div align="center">

# SpaceDrop

**Drop any messy university / eCampus folder → get a clean, AI-ready folder for Perplexity Spaces.**

*Native macOS drag-and-drop app · 100% local · Apple Vision OCR · SHA-256 verified original fallback*

[English](README.md) · [Deutsch](README.de.md) · [Live Page](https://elmar03003.github.io/SpaceDrop/)

<br/>

<img src="assets/spacedrop-preview.svg" alt="SpaceDrop macOS App Preview" width="760"/>

</div>

---

## Why SpaceDrop?

If you use **Perplexity Spaces** for university courses, research, or project docs, you know the pain of bulk-downloading a course from Moodle / eCampus:

- **Nested ZIP archives** full of HTML/CSS/JS code, images, and macOS `__MACOSX/.DS_Store` junk that Spaces can't unpack on its own.
- **Lecture slide PDFs** where half the code examples and diagrams are embedded screenshots — invisible to plain text extraction.
- **Figma `.fig` files, fonts, and binary assets** that fail or get ignored on upload.
- **Duplicate downloads** like `Flexbox.zip` and `Flexbox(1).zip` cluttering your context window.

**SpaceDrop** solves this in one drag-and-drop: it unpacks archives safely, extracts clean Markdown + tables + local Apple Vision OCR, deduplicates clutter, and copies any non-convertible file unmodified into `Originale/` (SHA-256 verified) so **nothing is ever lost**.

---

## Before vs. After

| Raw eCampus / Moodle Download | SpaceDrop Output (`<Folder>_Space/`) |
|---|---|
| Nested `.zip`, `.tar.gz`, `Flexbox(1).zip` duplicates | Unpacked recursively, grouped into clean `.md` files |
| `.DS_Store`, `__MACOSX/._*`, duplicate assets | Automatically filtered & deduplicated |
| Slides with embedded code screenshots | Text layer + local Apple Vision OCR + structured tables |
| Adobe Premiere Pro `.prproj` files | Complete readable project export (resolved timeline, clips, effects incl. German names, export preset, lossless filtered XML in parts); full original retained in `Originale/` |
| `.fig`, `.woff2`, corrupt/encrypted files | Unmodified, SHA-256-verified copies in `Originale/` |
| Hanging scripts on huge/weird files | Isolated worker subprocesses with hard timeouts |
| Manual cleanup after upload | One-click **„Hochgeladen → Löschen“** button moves export to Trash |

---

## Install on macOS (1 Command)

Open **Terminal** and run:

```bash
curl -fsSL https://raw.githubusercontent.com/elmar03003/SpaceDrop/main/install.sh | zsh
```

The installer:
1. Creates an isolated Python environment under `~/Library/Application Support/SpaceDrop/venv` (no `sudo`, doesn't touch your system Python).
2. Runs an automated self-test on your Mac.
3. Creates **`~/Applications/SpaceDrop.app`** and launches it immediately.

> **Requirements:** macOS (Apple Silicon or Intel) with Python 3 (`python3`).

---

## Uninstall

One command in **Terminal**:

```bash
curl -fsSL https://raw.githubusercontent.com/elmar03003/SpaceDrop/main/uninstall.sh | zsh
```

Or manually:

```bash
pkill -f spacedrop_gui.py
rm -rf "$HOME/Applications/SpaceDrop.app"
rm -rf "$HOME/Library/Application Support/SpaceDrop"
rm -f "$HOME/Library/Logs/SpaceDrop.log"
```

If SpaceDrop is pinned in the Dock, drag its icon out. Your generated `*_Space` export folders and original course files are **not** touched — delete them yourself if you no longer need them.

---

## 3-Step Workflow

1. **Drop** your downloaded eCampus / Moodle folder (or individual files) into **SpaceDrop**.
2. **Upload** the generated `<FolderName>_Space` folder directly into your **Perplexity Space**.
3. **Click „Hochgeladen → Löschen“** to move the temporary `_Space` export folder cleanly into macOS Trash (your original files stay untouched).

### What's inside `<FolderName>_Space/`?

```text
MyCourse_Space/
├── 00_UEBERSICHT.md   # Full status report (OK, Hints, Duplicates, Originals)
├── Lecture_01.md      # Clean Markdown + tables + OCR from slide screenshots
├── Challenge_05.md    # Unpacked ZIP code & assets grouped into one file
├── Bilder/            # Deduplicated images ready to attach
└── Originale/         # SHA-256 verified originals for non-convertible files
```

---

## Privacy, Security & Honest Limits

- **100% local:** No cloud APIs, no telemetry, no automatic upload. OCR runs natively on your Mac via Apple Vision (`ocrmac`).
- **Safe archive handling:** Blocks Zip-Slip (`../`) path traversal, archive symlinks, and decompression bombs.
- **Honest limits:** OCR on tiny screenshots and complex multi-column slide layouts is best-effort. SpaceDrop never silently "invents" missing content — check `00_UEBERSICHT.md` for any warnings, and review `Originale/` before uploading private course files.

## License

MIT — see [LICENSE](LICENSE).
