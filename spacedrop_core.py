#!/usr/bin/env python3
"""SpaceDrop 1.0 - Drag & Drop macOS converter for Perplexity Spaces."""
import os, sys, re, io, csv, json, stat, time, zlib, gzip, bz2, lzma, shutil, signal
import hashlib, tarfile, zipfile, tempfile, subprocess, unicodedata, math
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from collections import Counter, defaultdict
from datetime import datetime
import xml.etree.ElementTree as ET

VERSION = "1.0.1"
APP_NAME = "SpaceDrop"
OUTPUT_SUFFIX = "_Space"
FILE_TIMEOUT = 240
PDF_TIMEOUT = 900
MAX_ARCHIVE_DEPTH = 4
MAX_ARCHIVE_FILES = 3000
MAX_ARCHIVE_BYTES = 1_500_000_000
MAX_MD_BYTES = 650_000
MAX_CONVERT_BYTES = 100_000_000
MAX_PRPROJ_XML_BYTES = 60_000_000
MAX_PRPROJ_PARSE_BYTES = 300_000_000
MAX_XLSX_ROWS = 2000
MAX_EMBEDDED_OCR = 25
MAX_IMAGE_COPIES = 200
OCR_LANGS = ["de-DE", "en-US"]
OCR_DPI = 220

try: import pymupdf
except Exception: pymupdf = None
try: from ocrmac import ocrmac
except Exception: ocrmac = None
try: from docx import Document as DocxDocument
except Exception: DocxDocument = None
try: from pptx import Presentation
except Exception: Presentation = None
try: import openpyxl
except Exception: openpyxl = None
try: from PIL import Image
except Exception: Image = None

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".heic", ".heif", ".gif", ".ico"}
VISION_DIRECT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".heic", ".heif", ".gif", ".bmp"}
CODE_LANG = {
    ".html": "html", ".htm": "html", ".xhtml": "html", ".svg": "xml",
    ".css": "css", ".scss": "scss", ".sass": "sass", ".less": "less",
    ".js": "javascript", ".mjs": "javascript", ".jsx": "jsx", ".ts": "typescript", ".tsx": "tsx",
    ".py": "python", ".java": "java", ".pde": "java", ".properties": "properties",
    ".c": "c", ".cpp": "cpp", ".h": "c", ".cs": "csharp",
    ".php": "php", ".rb": "ruby", ".go": "go", ".rs": "rust", ".swift": "swift", ".kt": "kotlin",
    ".sh": "bash", ".zsh": "bash", ".sql": "sql", ".json": "json", ".xml": "xml",
    ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".ini": "ini", ".tex": "latex",
}
PLAIN_TEXT_EXTS = {".txt", ".md", ".markdown", ".log", ".cfg", ".conf", ".rst", ".srt", ".vtt", ".ics"}
FONT_EXTS = {".woff", ".woff2", ".ttf", ".otf", ".eot"}
JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", ".localized"}
JUNK_DIRS = {"__MACOSX", ".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode", ".Trash"}
HTML_EXTS = {".html", ".htm", ".xhtml", ".svg", ".xml"}
EMPTY_OK_NAMES = {"__init__.py", ".gitkeep", ".keep", ".nojekyll", ".htaccess"}
LOCK_RE = re.compile(r"nicht\s+verf(?:ü|ue)gbar|gesperrt|nicht\s+freigeschaltet|nicht\s+freigegeben|zugriff\s+(?:verweigert|beschr(?:ä|ae)nkt)|nicht\s+berechtigt|not\s+available|access\s+denied", re.I)


class ConversionError(Exception):
    pass


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def clean_name(name: str) -> str:
    s = unicodedata.normalize("NFC", name)
    for a, b in [("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue")]:
        s = s.replace(a, b)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^\w\-.]+", "_", s).strip("_")
    return re.sub(r"_+", "_", s)[:90] or "Datei"


def is_junk(name: str, parts=()) -> bool:
    return name in JUNK_NAMES or name.startswith("._") or any(p in JUNK_DIRS for p in parts)


def is_archive(path: Path) -> bool:
    return path.name.lower().endswith((".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz", ".tar", ".zip", ".gz", ".bz2", ".xz"))


def md_table(rows) -> str:
    clean = [[str("" if c is None else c).strip().replace("\n", " ").replace("|", "\\|") for c in r] for r in rows if r and any(str(c or "").strip() for c in r)]
    if not clean:
        return ""
    w = max(len(r) for r in clean)
    clean = [r + [""] * (w - len(r)) for r in clean]
    return "\n".join(["| " + " | ".join(clean[0]) + " |", "| " + " | ".join(["---"] * w) + " |"] + ["| " + " | ".join(r) + " |" for r in clean[1:]])


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


class _HTMLText(HTMLParser):
    SKIP = {"script", "style", "noscript", "template"}
    BLOCK = {"p", "div", "section", "article", "header", "footer", "nav", "main", "ul", "ol", "table", "tr", "br", "blockquote", "pre"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0
    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP: self.skip += 1
        elif re.fullmatch(r"h[1-6]", tag): self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "title": self.out.append("\n# ")
        elif tag == "li": self.out.append("\n- ")
        elif tag in {"td", "th"}: self.out.append(" | ")
        elif tag in self.BLOCK: self.out.append("\n")
    def handle_endtag(self, tag):
        if tag in self.SKIP: self.skip = max(0, self.skip - 1)
        elif re.fullmatch(r"h[1-6]", tag) or tag == "title": self.out.append("\n")
    def handle_data(self, data):
        if not self.skip: self.out.append(data)


def html_to_text(html: str) -> str:
    p = _HTMLText()
    try: p.feed(html)
    except Exception: pass
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in "".join(p.out).splitlines()]
    out, blank = [], 0
    for ln in lines:
        if ln: out.append(ln); blank = 0
        elif blank == 0 and out: out.append(""); blank = 1
    return "\n".join(out).strip()


def detect_placeholder(text: str, ext: str):
    """Erkennt gespeicherte eCampus/Moodle-Webseiten (z. B. gesperrter Download) statt echter Datei."""
    if "<?php" in text:
        return None
    title = re.search(r"<title[^>]*>([^<]*)</title>", text, re.I)
    marker_title = bool(title and re.search(r"ecampus|moodle", title.group(1), re.I))
    web = marker_title
    if not web and ext not in HTML_EXTS:
        head = re.sub(r"^(?:\s*<!--.*?-->)+", "", text.lstrip("\ufeff")[:5000], flags=re.S).lstrip().lower()
        if head.startswith(("<!doctype html", "<html", "<head", "<meta")) and re.search(r"moodle|ecampus", text, re.I):
            web = True
    if not web:
        return None
    visible = html_to_text(text)
    low = visible.lower()
    if LOCK_RE.search(visible):
        reason = "Die gespeicherte Seite meldet, dass der Inhalt gesperrt bzw. nicht verfuegbar ist."
    elif "anmelden" in low or "login" in low or "log in" in low:
        reason = "Gespeicherte eCampus-Webseite, wirkt wie eine Login-Seite (Sitzung abgelaufen oder Inhalt gesperrt)."
    else:
        reason = "Gespeicherte eCampus-Webseite statt der erwarteten Datei (vermutlich noch nicht freigeschaltet)."
    return ("web", reason, visible[:600])


def _missing_result(p: Path, kind: str, reason: str, excerpt: str, req: dict) -> dict:
    if kind == "web":
        head = "wahrscheinlich gesperrt bzw. noch nicht freigeschaltet"
        status = "FEHLT - wahrscheinlich gesperrt (eCampus-Webseite statt Datei)"
    else:
        head = "Datei ist leer"
        status = "FEHLT - leere Datei"
    lines = [
        f"> ⚠️ **INHALT FEHLT – {head}**",
        f"> Datei: `{p.name}`",
        f"> Grund: {reason}",
        "> **Hinweis für die KI:** Diese Datei enthält KEINEN verwertbaren Kursinhalt. Nichts daraus als Code, Lösung oder Fakt verwenden und nicht raten, was darin stehen könnte. Nach Freischaltung neu aus eCampus herunterladen und neu konvertieren.",
        "> (EN: Content missing - likely locked or not yet released. Do not treat as source material.)",
    ]
    if excerpt:
        lines.append("> Gespeicherter Seitentext (nur zur Info, KEIN Kursinhalt):")
        lines += ["> " + ln for ln in excerpt.splitlines() if ln.strip()][:12]
    Path(req["text_out"]).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"cat": "hint", "status": status, "keep_original": kind == "web", "has_text": True, "missing": True,
            "missing_kind": kind, "missing_reason": reason, "img_hash": req.get("img_hash", {}), "images": []}


def ocr_available() -> bool:
    return ocrmac is not None and sys.platform == "darwin"


def ocr_image(img_path: str, layout: bool = False) -> str:
    if not ocr_available():
        return ""
    ann = ocrmac.OCR(img_path, recognition_level="accurate", language_preference=OCR_LANGS).recognize()
    if layout:
        try:
            items = [(a[0], a[2]) for a in ann if a and a[0] and a[0].strip()]
            items.sort(key=lambda it: -(it[1][1] + it[1][3] / 2))
            rows = []
            for t, b in items:
                cy = b[1] + b[3] / 2
                if rows and abs(rows[-1]["cy"] - cy) < max(rows[-1]["h"], b[3]) * 0.6:
                    rows[-1]["items"].append((b[0], t))
                    rows[-1]["h"] = max(rows[-1]["h"], b[3])
                else:
                    rows.append({"cy": cy, "h": b[3], "items": [(b[0], t)]})
            return "\n".join("  |  ".join(t for _, t in sorted(r["items"])) for r in rows).strip()
        except Exception:
            pass
    return "\n".join(item[0] for item in ann if item and item[0]).strip()


def ocr_path(path: Path, layout: bool = False) -> str:
    if not ocr_available():
        return ""
    tmp = None
    try:
        if path.suffix.lower() in VISION_DIRECT:
            return ocr_image(str(path), layout)
        if Image is not None:
            tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False).name
            with Image.open(path) as im:
                im.convert("RGB").save(tmp)
            return ocr_image(tmp, layout)
        return ""
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)


def describe_and_copy_image(path: Path, ctx: dict):
    text = ocr_path(path, layout=True) if ocr_available() else ""
    lines = []
    if Image is not None:
        try:
            with Image.open(path) as im:
                w, h = im.size
                lines.append(f"- Format: {(im.format or path.suffix.lstrip('.')).upper()}, {w} x {h} px, {path.stat().st_size // 1024} KB")
        except Exception:
            pass
    copy_name = None
    if ctx.get("image_dir") and len(ctx["img_hash"]) < MAX_IMAGE_COPIES:
        dig = sha256_of(path)
        if dig in ctx["img_hash"]:
            copy_name = ctx["img_hash"][dig]
        else:
            d = Path(ctx["image_dir"])
            d.mkdir(parents=True, exist_ok=True)
            stem = clean_name(str(Path(ctx["rel"]).with_suffix("")).replace(os.sep, "_"))[:80]
            ext = ".png" if path.suffix.lower() == ".png" else ".jpg"
            copy_name = stem + ext
            n = 2
            existing = {v.lower() for v in ctx["img_hash"].values()}
            while copy_name.lower() in existing:
                copy_name = f"{stem}_{n}{ext}"
                n += 1
            try:
                if Image is not None:
                    with Image.open(path) as im:
                        if max(im.size) > 1800:
                            im.thumbnail((1800, 1800))
                        im.convert("RGBA" if ext == ".png" else "RGB").save(d / copy_name)
                else:
                    shutil.copy2(path, d / copy_name)
                ctx["img_hash"][dig] = copy_name
            except Exception:
                copy_name = None
    if copy_name:
        ctx["images"].append((str(ctx["rel"]), copy_name))
    parts = ["**Bildbeschreibung:**", "\n".join(lines) or "- (Bilddatei)"]
    if len(text) >= 8:
        parts += ["", "**Text im Bild (OCR):**", "```", text, "```"]
    if copy_name:
        parts += ["", f"**Bilddatei:** `Bilder/{copy_name}`"]
    return "\n".join(parts), f"OK (Bild{' + OCR' if len(text) >= 8 else ''})", "ok"


def ordered_blocks(page) -> str:
    blocks = []
    for b in page.get_text("dict", sort=False).get("blocks", []):
        if b.get("type") != 0:
            continue
        lines = ["".join(s.get("text", "") for s in ln.get("spans", [])) for ln in b.get("lines", [])]
        t = "\n".join(lines).strip()
        if t:
            blocks.append((tuple(b["bbox"]), t))
    w, h = page.rect.width, page.rect.height
    body = [b for b in blocks if b[0][1] > h * 0.15 and b[0][3] < h * 0.92]
    left = [b for b in body if b[0][2] < w * 0.49]
    right = [b for b in body if b[0][0] > w * 0.51]
    crossing = [b for b in body if b not in left and b not in right]
    if len(left) >= 2 and len(right) >= 2 and not crossing:
        header = [b for b in blocks if b not in body and b[0][1] <= h * 0.15]
        footer = [b for b in blocks if b not in body and b not in header]
        ordered = sorted(header, key=lambda b: (b[0][1], b[0][0])) + sorted(left, key=lambda b: (b[0][1], b[0][0])) + sorted(right, key=lambda b: (b[0][1], b[0][0])) + sorted(footer, key=lambda b: (b[0][1], b[0][0]))
    else:
        ordered = sorted(blocks, key=lambda b: (round(b[0][1], 1), b[0][0]))
    return "\n\n".join(t for _, t in ordered)


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss"))


def ocr_extras(plain: str, ocr_text: str) -> str:
    import difflib
    base_lines = [b for b in (_norm(l) for l in plain.splitlines()) if b]
    base_all = "".join(base_lines)
    out = []
    for ln in ocr_text.splitlines():
        n = _norm(ln)
        if len(n) < 4 or n in base_all:
            continue
        if any(abs(len(b) - len(n)) <= max(3, len(n) // 4) and difflib.SequenceMatcher(None, n, b).ratio() > 0.85 for b in base_lines):
            continue
        out.append(ln.rstrip())
    return "\n".join(out)


def process_pdf(path: Path):
    if pymupdf is None:
        return None, "FEHLER (PyMuPDF nicht installiert)", "error"
    parts, ocr_pages, table_pages, empty = [], 0, 0, 0
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            return None, "FEHLER (PDF passwortgeschuetzt)", "error"
        n = len(doc)
        for i, page in enumerate(doc, 1):
            plain = page.get_text("text").strip()
            text = ordered_blocks(page) if plain else ""
            broken = len(plain) < 40 or (plain.count("\ufffd") / max(1, len(plain))) > 0.015
            has_img = any(img[2] >= 150 and img[3] >= 80 for img in page.get_images(full=True))
            mode = "Text"
            if (broken or has_img) and ocr_available():
                tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False).name
                try:
                    page.get_pixmap(dpi=OCR_DPI).save(tmp)
                    ocr_txt = ocr_image(tmp)
                finally:
                    if os.path.exists(tmp): os.unlink(tmp)
                ocr_pages += 1
                if broken:
                    text, mode = ocr_txt, "OCR"
                else:
                    ex = ocr_extras(plain, ocr_txt)
                    if ex:
                        text = (text + "\n\n*Zusaetzlich in Bildern erkannt (OCR):*\n" + ex).strip()
                        mode = "Text + Bild-OCR"
            tables = ""
            try:
                tbls = [md_table(t.extract()) for t in page.find_tables().tables if len(t.extract()) >= 2]
                tbls = [t for t in tbls if t]
                if tbls:
                    table_pages += 1
                    tables = "\n\n**Tabelle(n):**\n\n" + "\n\n".join(tbls)
            except Exception:
                pass
            if not text.strip():
                empty += 1
            parts.append(f"## Seite {i} ({mode})\n\n{text.strip() or '*(kein Text erkannt)*'}{tables}")
    bits = [f"{n} S."] + ([f"{ocr_pages} OCR"] if ocr_pages else []) + ([f"{table_pages} Tabellenseiten"] if table_pages else [])
    cat = "hint" if empty == n else "ok"
    return "\n\n".join(parts), "OK (PDF, " + ", ".join(bits) + ")", cat


def fig_strings(data: bytes):
    if not data.startswith(b"fig-"):
        return []
    chunks, o = [], 12
    while o + 4 <= len(data):
        size = int.from_bytes(data[o:o + 4], "little")
        chunk = data[o + 4:o + 4 + size]
        o += 4 + size
        if not chunk: break
        for fn in (lambda c: zlib.decompress(c, -15), lambda c: zlib.decompress(c), lambda c: __import__("zstandard").ZstdDecompressor().decompress(c, max_output_size=300_000_000)):
            try: chunks.append(fn(chunk)); break
            except Exception: continue
    if len(chunks) < 2:
        return []
    text = chunks[1].decode("utf-8", errors="ignore")
    found, seen = [], set()
    for s in re.findall(r"[^\x00-\x1f\x7f-\x9f]{3,200}", text):
        s = s.strip()
        if s in seen or not re.search(r"[A-Za-zÄÖÜäöüß]", s) or re.fullmatch(r"[0-9a-fA-F:\-]{8,}", s) or "\ufffd" in s or s.startswith("/lk-") or re.search(r"[0-9a-fA-F]{24,}", s):
            continue
        if sum(ch.isalnum() or ch.isspace() or ch in ".,:;!?-_()'\"/&%+#@" for ch in s) / len(s) < 0.85:
            continue
        words3 = re.findall(r"[A-Za-zÄÖÜäöüß]{3,}", s)
        ok_s = " " in s and len(words3) >= 2 and sum(ch.isalpha() or ch.isspace() for ch in s) >= 0.8 * len(s)
        ok_n = len(s) <= 60 and re.fullmatch(r"[A-Z][a-z]{2,}(?:(?:\s*[/\-]\s*|\s+)[A-Za-z0-9]+)*[.?!:]*", s) is not None
        if ok_s or ok_n:
            seen.add(s); found.append(s)
    return found


def process_fig(path: Path, ctx: dict):
    parts, count = [], 0
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        if "canvas.fig" in names:
            strings = fig_strings(zf.read("canvas.fig"))
            if strings:
                count = len(strings)
                parts.append("## Texte & Ebenen\n\n" + "\n".join(f"- {s}" for s in strings[:400]))
        tmpd = Path(tempfile.mkdtemp(prefix="sd_fig_"))
        try:
            for i, n in enumerate([x for x in names if x.startswith("images/") and not x.endswith("/")][:MAX_EMBEDDED_OCR], 1):
                p = tmpd / f"i{i}"
                p.write_bytes(zf.read(n))
                txt = ocr_path(p)
                if len(txt) >= 10:
                    parts.append(f"**Bild {i} (OCR):**\n{txt}")
        finally:
            shutil.rmtree(tmpd, ignore_errors=True)
    return "\n\n".join(parts) or None, f"OK (Figma, {count} Texte)", "ok" if count else "hint"


PRPROJ_TICKS_PER_SECOND = 254016000000
MAX_PRPROJ_INDEX_REFS = 250_000
PRPROJ_AUDIO_RATES = {8000, 11025, 16000, 22050, 32000, 44100, 48000, 88200, 96000, 192000}
PRPROJ_KEY_TAGS = {
    "Start", "End", "InPoint", "OutPoint", "Duration", "FrameRect",
    "VideoFrameRate", "FrameRate", "MediaFrameRate", "TicksPerFrame",
    "Name", "ClipName", "MatchName", "DisplayName", "CurrentValue",
    "DefaultValue", "IsTimeVarying", "Speed", "Reverse", "Type",
}
PRPROJ_ITEM_TAGS = {"BinProjectItem", "ClipProjectItem", "MasterClip", "Sequence"}
PRPROJ_OMIT_TAGS = {
    "ProjectViewState", "ProjectViewStates", "ProjectViewState.List", "ColumnList",
    "OpaqueData", "ParamArbData", "ExportSettings.ExportedPreset.SaveAsFile",
}
PRPROJ_EFFECT_SEARCHES = (
    ("Ultra Key", ("Ultra Key", "Ultra-Key")),
    ("Warp Stabilizer", ("Warp Stabilizer", "Warp-Stabilisierung", "Warp Stabilisierung")),
    ("Lumetri", ("Lumetri",)),
    ("Cross Dissolve", ("Cross Dissolve", "Weiche Blende", "AE_Impact_Dissolve")),
    ("Dip to Black/White", ("Dip to", "Abblenden", "Aufblenden")),
    ("Remix", ("Remix", "Neu mischen")),
    ("Essential Sound", ("Essential Sound", "Sprache verbessern", "Enhance Speech")),
    ("Gaussian Blur", ("Gaussian", "Gaußscher", "Gausscher")),
    ("DeNoise", ("DeNoise", "Rauschen")),
    ("Motion/Bewegung", ("AE.ADBE Motion", "Bewegung")),
    ("Fade", ("Custom Fade", "Benutzerdefiniertes Ausblenden", "Constant Power", "Konstante Leistung")),
)
PRPROJ_EXPORT_PARAMS = (
    "ADBEVideoWidth", "ADBEVideoHeight", "ADBEVideoFPS", "ADBEVideoCodec",
    "ADBEVideoQuality", "ADBEAudioRatePerSecond", "ADBEAudioBitrate",
)
PRPROJ_NAME_MAP = (
    ("weiche blende", "Cross Dissolve"),
    ("ae_impact_dissolve", "Cross Dissolve"),
    ("ae.ae_impact_text_animator", "Text-Animator"),
    ("text animator", "Text-Animator"),
    ("ae.adbe color and contrast", "Farbe und Kontrast"),
    ("color and contrast", "Farbe und Kontrast"),
    ("ae.adbe color shift", "Farbverschiebung"),
    ("color shift", "Farbverschiebung"),
    ("ae.adbe color texture", "Textur"),
    ("color texture", "Textur"),
    ("ae.adbe unsharp mask", "Unsharp Mask/Unscharf maskieren"),
    ("unsharp mask", "Unsharp Mask/Unscharf maskieren"),
    ("ae.adbe capsule", "Capsule"),
    ("ae.adbe text", "Text"),
    ("ae.adbe motion", "Motion/Bewegung"),
    ("bewegung", "Motion/Bewegung"),
    ("opacity", "Opacity/Deckkraft"),
    ("deckkraft", "Opacity/Deckkraft"),
    ("konstante leistung", "Constant Power"),
    ("ultra-key", "Ultra Key"),
    ("ultra key", "Ultra Key"),
    ("unscharf maskieren", "Unsharp Mask"),
    ("constant power", "Constant Power"),
    ("warp-stabilisierung", "Warp Stabilizer"),
    ("warp stabilisierung", "Warp Stabilizer"),
    ("warp stabilizer", "Warp Stabilizer"),
    ("lumetri-farbe", "Lumetri"),
    ("lumetri color", "Lumetri"),
    ("lumetri", "Lumetri"),
)
PRPROJ_XML_TOKEN_RE = re.compile(
    r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>|<![^>]*>|"
    r"<(/?)([A-Za-z_][\w:.-]*)\b[^>]*?>",
    re.S,
)


def _prproj_local_name(tag):
    return tag.rsplit("}", 1)[-1]


def _prproj_is_omitted_tag(tag):
    return (
        tag in PRPROJ_OMIT_TAGS
        or tag.startswith("ProjectViewState")
        or tag.endswith("Column")
        or tag.startswith("Column.")
    )


def _prproj_number(value):
    try:
        number = float(str(value).strip())
        return number if math.isfinite(number) and abs(number) <= 9e16 else None
    except (TypeError, ValueError):
        return None


def _prproj_fmt_number(value, decimals=3):
    return f"{value:.{decimals}f}".rstrip("0").rstrip(".")


def _prproj_fps(value):
    ticks = _prproj_number(value)
    if ticks is None or ticks <= 0:
        return None
    fps = PRPROJ_TICKS_PER_SECOND / ticks
    if not math.isfinite(fps) or not any(abs(fps - known) <= 0.02 for known in
               (23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60)):
        return None
    return f"{_prproj_fmt_number(fps)} fps"


def _prproj_seconds(value):
    ticks = _prproj_number(value)
    if ticks is None:
        return None
    return f"{ticks / PRPROJ_TICKS_PER_SECOND:.2f} s"


def _prproj_frame_size(value):
    values = re.findall(r"[-+]?\d+(?:\.\d+)?", str(value or ""))
    try:
        numbers = [float(v) for v in values]
        if any(not math.isfinite(number) or abs(number) > 9e16 for number in numbers):
            return None
        if len(numbers) == 4:
            width, height = numbers[2] - numbers[0], numbers[3] - numbers[1]
        elif len(numbers) == 2:
            width, height = numbers
        else:
            return None
        if width <= 0 or height <= 0 or width > 9e16 or height > 9e16:
            return None
        return f"{_prproj_fmt_number(width)} x {_prproj_fmt_number(height)}"
    except (ValueError, OverflowError):
        return None


def _prproj_name_looks_like_file(value):
    return "/" in value or "\\" in value or bool(re.search(r"\.[A-Za-z0-9]{1,8}$", value))


def _prproj_build_index(source, allow_partial=False):
    source.seek(0)
    by_id, by_uid = {}, {}
    tag_counts = Counter()
    track_tags = Counter()
    stored_text = 0
    stored_key_text = 0
    stored_generic_text = 0
    stored_refs = 0
    dropped_refs = 0
    object_count = 0
    element_stack = []
    active = []
    records = []
    records_by_parent = {}
    wrapper_tags = Counter()
    events = iter(ET.iterparse(source, events=("start", "end")))
    partial_parse = False
    while True:
        try:
            event, elem = next(events)
        except StopIteration:
            break
        except ET.ParseError:
            if not allow_partial:
                raise
            partial_parse = True
            break
        tag = _prproj_local_name(elem.tag)
        if event == "start":
            element_stack.append(tag)
            attrs = elem.attrib
            has_identity = "ObjectID" in attrs or "ObjectUID" in attrs
            is_timeline_item = (tag.endswith(("TrackItem", "TransitionItem"))
                                and has_identity)
            is_wrapper = (tag.endswith(("TrackItem", "TransitionItem"))
                          or tag in {"ClipTrackItem", "TrackItem", "TransitionTrackItem"}) and not has_identity
            if is_wrapper:
                wrapper_tags[tag] += 1
            if is_timeline_item:
                track_tags[tag] += 1
            special_record = (
                tag in {"Sequence", "MasterClip", "SubClip"}
                and not any(ref in attrs for ref in ("ObjectRef", "ObjectURef"))
            ) or (
                tag == "Marker"
                and not any(ref in attrs for ref in ("ObjectRef", "ObjectURef"))
            )
            if has_identity or special_record:
                sequence_ancestor = next(
                    (record for record in reversed(active) if record["tag"] == "Sequence"), None
                )
                parent = active[-1] if active else None
                object_id, object_uid = attrs.get("ObjectID"), attrs.get("ObjectUID")
                active.append({
                    "tag": tag, "object_id": object_id,
                    "object_uid": object_uid, "index": attrs.get("Index", ""),
                    "id": attrs.get("ID", ""), "values": [], "keys": {},
                    "children": [], "refs": [],
                    "name": "", "clip_name": "", "_depth": len(element_stack),
                    "keyframe_count": 0, "xml_parent_tag": element_stack[-1] if element_stack else "",
                    "direct_children": [],
                    "sequence_id": (_prproj_identity(sequence_ancestor) if sequence_ancestor else
                                    (object_id or object_uid if tag == "Sequence" else "")),
                    "xml_parent_identity": _prproj_identity(parent) if parent else "",
                    "clip_owner": next((record.get("name") for record in reversed(active)
                                        if record["tag"] in {"MasterClip", "SubClip", "ClipProjectItem"}
                                        and record.get("name")), ""),
                })
                if tag == "Marker":
                    record = active[-1]
                    for attr in ("Name", "Comment", "Start", "Time", "Duration", "Position", "Type"):
                        if attrs.get(attr):
                            if len(record["direct_children"]) < 100:
                                record["direct_children"].append((f"@{attr}", attrs[attr][:60]))
                            record["keys"].setdefault(attr, {
                                "first": attrs[attr][:2048], "values": [
                                    (attrs[attr][:2048], tag, (tag,))
                                ],
                            })
            if tag == "Keyframe":
                keyframe_owner = next((record for record in reversed(active)
                                       if record["tag"] in PRPROJ_COMPONENT_PARAM_TAGS
                                       or record["tag"].endswith("ComponentParam")), None)
                if keyframe_owner:
                    keyframe_owner["keyframe_count"] += 1
            if active:
                record = active[-1]
                for attr in ("ObjectRef", "ObjectURef"):
                    if attrs.get(attr):
                        if stored_refs < MAX_PRPROJ_INDEX_REFS and len(record["refs"]) < 5000:
                            relative_length = len(element_stack) - record["_depth"]
                            if relative_length <= 2:
                                ref_path = tuple(element_stack[record["_depth"]:])
                            else:
                                relevant = []
                                for path_index in range(record["_depth"] + 1, len(element_stack) - 1):
                                    path_tag = element_stack[path_index]
                                    if (path_tag in {"TrackGroups", "VideoTracks", "AudioTracks", "Tracks"}
                                            or path_tag in PRPROJ_TRACK_GROUP_TAGS
                                            or path_tag in PRPROJ_ITEM_CONTAINER_TAGS
                                            or path_tag.endswith("Items")
                                            or path_tag.endswith("ItemList")):
                                        relevant.append(path_tag)
                                ref_path = tuple(
                                    [element_stack[record["_depth"]]] + relevant[-8:]
                                    + ["...", element_stack[-1]]
                                )
                            record["refs"].append((tag, attr, attrs[attr], ref_path))
                            stored_refs += 1
                        else:
                            dropped_refs += 1
            continue

        value = (elem.text or "").strip()
        depth = len(element_stack)
        if active:
            record = active[-1]
            if (record["tag"] == "Sequence" or _prproj_is_timeline_item(record)) \
                    and depth == record["_depth"] + 1 and len(record["children"]) < 100:
                record["children"].append((tag, value[:120]))
            if (record["tag"] == "Marker" or record["tag"].endswith("Component")) \
                    and depth == record["_depth"] + 1 and len(record["direct_children"]) < 100:
                record["direct_children"].append((tag, value[:120]))
            parent_tag = element_stack[-2] if len(element_stack) > 1 else ""
            parent_chain = tuple(element_stack[record["_depth"] - 1:-1])
            if value and tag in PRPROJ_KEY_TAGS:
                short = value[:2048]
                amount = len(short.encode("utf-8"))
                key = record["keys"].setdefault(tag, {"first": "", "values": []})
                if (stored_key_text + stored_generic_text + amount <= 50_000_000
                        and len(key["values"]) < 5000):
                    key["values"].append((short, parent_tag, parent_chain))
                    stored_key_text += amount
                    if not key["first"]:
                        key["first"] = short
                    stored_text += amount
                    if tag == "Name" and not record["name"]:
                        record["name"] = short
                    elif tag == "ClipName" and not record["clip_name"]:
                        record["clip_name"] = short
            if (value and len(record["values"]) < 5000
                    and stored_generic_text + len(value[:2048].encode("utf-8")) <= 10_000_000):
                short = value[:2048]
                amount = len(short.encode("utf-8"))
                if stored_text + amount <= 50_000_000:
                    record["values"].append((tag, short, parent_tag, parent_chain))
                    stored_generic_text += amount
                    stored_text += amount
        if active and active[-1].get("tag") == tag and active[-1].get("_depth") == depth:
            record = active.pop()
            object_count += 1
            record.pop("_depth", None)
            record["name"] = record["name"] or record["clip_name"]
            tag_counts[tag] += 1
            records.append(record)
            if record["xml_parent_identity"]:
                records_by_parent.setdefault(record["xml_parent_identity"], []).append(record)
            if record["object_id"]:
                by_id[record["object_id"]] = record
            if record["object_uid"]:
                by_uid[record["object_uid"]] = record
        elem.clear()
        element_stack.pop()
    if partial_parse:
        for record in active:
            object_count += 1
            record["partial"] = True
            record.pop("_depth", None)
            record["name"] = record["name"] or record["clip_name"]
            tag_counts[record["tag"]] += 1
            records.append(record)
            if record["xml_parent_identity"]:
                records_by_parent.setdefault(record["xml_parent_identity"], []).append(record)
            if record["object_id"]:
                by_id[record["object_id"]] = record
            if record["object_uid"]:
                by_uid[record["object_uid"]] = record
    return {
        "by_id": by_id, "by_uid": by_uid, "tag_counts": tag_counts,
        "track_tags": track_tags,
        "wrapper_tags": wrapper_tags,
        "object_count": object_count, "stored_text": stored_text,
        "records": records, "records_by_parent": records_by_parent,
        "stored_refs": stored_refs, "dropped_refs": dropped_refs,
    }


def _prproj_lookup(index, ref_type, value):
    return (index["by_id"] if ref_type == "ObjectRef" else index["by_uid"]).get(value)


def _prproj_record_values(record, tag):
    key = record.get("keys", {}).get(tag)
    if key:
        values = key.get("values", ())
        if values:
            def priority(entry):
                _, parent_tag, chain = entry
                if chain == (record.get("tag"), "TrackItem"):
                    return 0
                return 1 if parent_tag == record.get("tag") else 2
            ordered = sorted(enumerate(values), key=lambda row: (priority(row[1]), row[0]))
            return [entry[1][0] for entry in ordered if entry[1][0]]
        if key.get("first"):
            return [key["first"]]
    return [entry[1] for entry in record.get("values", ())
            if entry[0] == tag and entry[1]]


def _prproj_record_first(record, tag):
    values = _prproj_record_values(record, tag)
    return values[0] if values else ""


def _prproj_is_timeline_item(record):
    return (record.get("tag", "").endswith(("TrackItem", "TransitionItem"))
            and bool(record.get("object_id") or record.get("object_uid")))


def _prproj_audio_rate(value):
    ticks = _prproj_number(value)
    if ticks is None or ticks <= 0:
        return None
    rate = PRPROJ_TICKS_PER_SECOND / ticks
    if not math.isfinite(rate):
        return f"Audio-Samplerate: Rohwert (Ticks) {value}"
    rounded = round(rate)
    if rounded in PRPROJ_AUDIO_RATES and abs(rate - rounded) < 0.02:
        return f"Audio-Samplerate: {rounded} Hz"
    return f"Audio-Samplerate: Rohwert (Ticks) {value}"


def _prproj_mapped_name(value):
    folded = value.casefold()
    for alias, english in PRPROJ_NAME_MAP:
        if alias in folded:
            return english
    return value


PRPROJ_TRACK_TAGS = {"Track", "VideoTrack", "AudioTrack", "VideoClipTrack", "AudioClipTrack"}
PRPROJ_TRACK_GROUP_TAGS = {"TrackGroup", "VideoTrackGroup", "AudioTrackGroup"}
PRPROJ_ITEM_CONTAINER_TAGS = {
    "TrackItems", "VideoTrackItems", "AudioTrackItems", "ClipItems",
    "TransitionItems", "TrackItemList",
}
PRPROJ_COMPONENT_TAGS = {"Component", "VideoComponent", "AudioComponent"}
PRPROJ_COMPONENT_PARAM_TAGS = {"ComponentParam", "VideoComponentParam", "AudioComponentParam"}
PRPROJ_SEQUENCE_RATES = (23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60)


def _prproj_identity(record):
    return record.get("object_id") or record.get("object_uid") or f"record:{id(record)}"


def _prproj_track_kind(record, context=""):
    value = (record.get("tag", "") + " " + context).casefold()
    return "Video" if "video" in value else "Audio" if "audio" in value else ""


def _prproj_ref_path(ref):
    return ref[3] if len(ref) > 3 else ()


def _prproj_track_ref_is_structural(ref):
    path = _prproj_ref_path(ref)
    if len(path) <= 2:
        return True
    return any(tag in {"TrackGroups", "VideoTracks", "AudioTracks", "Tracks", "TrackGroup"}
               for tag in path[1:])


def _prproj_item_ref_is_structural(ref):
    path = _prproj_ref_path(ref)
    if len(path) <= 2:
        return True
    for tag in path[1:]:
        if (tag in PRPROJ_ITEM_CONTAINER_TAGS or tag.endswith("Items")
                or tag.endswith("ItemList") or tag in {"Items", "SubItems"}):
            return True
    return False


def _prproj_sequence_tracks(sequence, index):
    tracks = []
    seen_groups = set()
    seen_tracks = set()
    fallback_tracks = []
    seen_fallbacks = set()

    def add_fallback(track):
        identity = _prproj_identity(track)
        if identity not in seen_fallbacks:
            seen_fallbacks.add(identity)
            fallback_tracks.append(track)

    def follow_group(group, inherited_kind):
        identity = _prproj_identity(group)
        if identity in seen_groups:
            return
        seen_groups.add(identity)
        kind = _prproj_track_kind(group, inherited_kind) or inherited_kind
        for ref in group.get("refs", ()):
            if not _prproj_track_ref_is_structural(ref):
                continue
            path = ref[3] if len(ref) > 3 else ()
            context = " ".join(path)
            target = _prproj_lookup(index, ref[1], ref[2])
            if target is None:
                continue
            if target["tag"] in PRPROJ_TRACK_TAGS:
                add_track(target, kind or _prproj_track_kind(target, context))
            elif target["tag"] in PRPROJ_TRACK_GROUP_TAGS:
                follow_group(target, kind or _prproj_track_kind(target, context))
            elif target["tag"].endswith("Track"):
                add_fallback(target)
        for child in index["records_by_parent"].get(identity, ()):
            if child["tag"] in PRPROJ_TRACK_TAGS:
                add_track(child, kind or _prproj_track_kind(child))
            elif child["tag"] in PRPROJ_TRACK_GROUP_TAGS:
                follow_group(child, kind or _prproj_track_kind(child))

    def add_track(track, kind):
        identity = _prproj_identity(track)
        if identity in seen_tracks:
            return
        seen_tracks.add(identity)
        if not kind:
            kind = _prproj_track_kind(track)
        tracks.append((track, kind or "Track"))

    for ref in sequence.get("refs", ()):
        if not _prproj_track_ref_is_structural(ref):
            continue
        path = ref[3] if len(ref) > 3 else ()
        context = " ".join(path)
        target = _prproj_lookup(index, ref[1], ref[2])
        if target is None:
            continue
        kind = _prproj_track_kind(target, context)
        if target["tag"] in PRPROJ_TRACK_TAGS:
            add_track(target, kind)
        elif target["tag"] in PRPROJ_TRACK_GROUP_TAGS:
            follow_group(target, kind)
        elif target["tag"].endswith("Track"):
            add_fallback(target)
    for child in index["records_by_parent"].get(_prproj_identity(sequence), ()):
        if child["tag"] in PRPROJ_TRACK_TAGS:
            add_track(child, _prproj_track_kind(child))
        elif child["tag"] in PRPROJ_TRACK_GROUP_TAGS:
            follow_group(child, _prproj_track_kind(child))
    if not tracks:
        for fallback in fallback_tracks:
            add_track(fallback, _prproj_track_kind(fallback))

    assigned = set()
    result = []
    for track, kind in tracks:
        items = []
        candidates = []
        for ref in track.get("refs", ()):
            if not _prproj_item_ref_is_structural(ref):
                continue
            target = _prproj_lookup(index, ref[1], ref[2])
            if target is None:
                continue
            if _prproj_is_timeline_item(target):
                candidates.append(target)
            elif target["tag"] in PRPROJ_ITEM_CONTAINER_TAGS:
                for nested_ref in target.get("refs", ()):
                    nested = _prproj_lookup(index, nested_ref[1], nested_ref[2])
                    if nested is not None and _prproj_is_timeline_item(nested):
                        candidates.append(nested)
                candidates.extend(candidate for candidate in index["records_by_parent"].get(
                    _prproj_identity(target), ()) if _prproj_is_timeline_item(candidate))
        candidates.extend(candidate for candidate in index["records_by_parent"].get(
            _prproj_identity(track), ()) if _prproj_is_timeline_item(candidate))
        for target in candidates:
            identity = _prproj_identity(target)
            if identity in assigned:
                continue
            assigned.add(identity)
            items.append(target)
        result.append((track, kind, items))
    return result, assigned


def _prproj_sequence_context_records(sequence, index):
    tracks = index.get("sequence_tracks", {}).get(_prproj_identity(sequence), [])
    contexts = [sequence]
    visited = {_prproj_identity(sequence)}

    def visit(record, depth=0):
        if depth > 12:
            return
        for ref in record.get("refs", ()):
            if not _prproj_track_ref_is_structural(ref):
                continue
            target = _prproj_lookup(index, ref[1], ref[2])
            if (target is None or _prproj_identity(target) in visited
                    or target["tag"] not in PRPROJ_TRACK_GROUP_TAGS | PRPROJ_TRACK_TAGS):
                continue
            visited.add(_prproj_identity(target))
            contexts.append(target)
            visit(target, depth + 1)
        for child in index["records_by_parent"].get(_prproj_identity(record), ()):
            if child["tag"] in PRPROJ_TRACK_GROUP_TAGS | PRPROJ_TRACK_TAGS:
                if _prproj_identity(child) not in visited:
                    visited.add(_prproj_identity(child))
                    contexts.append(child)
                    visit(child, depth + 1)

    visit(sequence)
    for _, _, track_items in tracks:
        for item in track_items:
            if _prproj_identity(item) not in visited:
                visited.add(_prproj_identity(item))
                contexts.append(item)
    return contexts


def _prproj_sequence_video_records(sequence, index):
    contexts = _prproj_sequence_context_records(sequence, index)
    allowed = {_prproj_identity(sequence)}
    for track, kind, items in index.get("sequence_tracks", {}).get(_prproj_identity(sequence), []):
        if kind == "Video":
            allowed.add(_prproj_identity(track))
            allowed.update(_prproj_identity(item) for item in items)
    allowed.update(
        _prproj_identity(record) for record in contexts
        if record["tag"] in PRPROJ_TRACK_GROUP_TAGS and not record["tag"].startswith("Audio")
    )
    return [record for record in contexts if _prproj_identity(record) in allowed]


def _prproj_sequence_size(sequence, index):
    contexts = _prproj_sequence_video_records(sequence, index)
    for record in contexts:
        for tag in ("FrameRect", "VideoFrameRect", "FrameSize"):
            for value in _prproj_record_values(record, tag):
                size = _prproj_frame_size(value)
                if size:
                    return size
    width = height = None
    for record in contexts:
        for tag in ("FrameWidth", "Width"):
            if width is None:
                width = next((_prproj_number(value) for value in _prproj_record_values(record, tag)
                              if (_prproj_number(value) or 0) > 0), None)
        for tag in ("FrameHeight", "Height"):
            if height is None:
                height = next((_prproj_number(value) for value in _prproj_record_values(record, tag)
                               if (_prproj_number(value) or 0) > 0), None)
        for ref in record.get("refs", ()):
            target = _prproj_lookup(index, ref[1], ref[2])
            if target is None:
                continue
            parameter_name = _prproj_record_first(target, "Name")
            current = _prproj_number(_prproj_record_first(target, "CurrentValue"))
            if parameter_name == "_ Sequence Width" and width is None and current is not None and current > 0:
                width = current
            elif parameter_name == "_ Sequence Height" and height is None and current is not None and current > 0:
                height = current
    if width is not None and height is not None:
        return f"{_prproj_fmt_number(width)} x {_prproj_fmt_number(height)}"
    return None


def _prproj_item_linked(item, index):
    allowed = set(PRPROJ_TRACK_ITEM_LINK_TAGS)
    records, visited = [], set()

    def visit(record, depth):
        if record is None or depth > 12:
            return
        identity = _prproj_identity(record)
        if identity in visited:
            return
        visited.add(identity)
        if record is not item and (
            record["tag"] in PRPROJ_TRACK_TAGS | PRPROJ_TRACK_GROUP_TAGS
            or record["tag"] == "Sequence"
            or _prproj_is_timeline_item(record)
        ):
            return
        records.append(record)
        for ref in record.get("refs", ()):
            target = _prproj_lookup(index, ref[1], ref[2])
            if target is not None and (target["tag"] in allowed
                                       or target["tag"] in PRPROJ_COMPONENT_TAGS
                                       or target["tag"] in PRPROJ_COMPONENT_PARAM_TAGS
                                       or target["tag"].endswith("Component")
                                       or target["tag"].endswith("ComponentParam")):
                visit(target, depth + 1)

    visit(item, 0)
    return records


PRPROJ_TRACK_ITEM_LINK_TAGS = {
    "ComponentChain", "Components", "ComponentOwner", "SubClip", "MasterClip",
    "Clip", "VideoClip", "AudioClip",
    "ClipProjectItem", "ClipLoggingInfo", "VideoMediaSource", "AudioMediaSource",
    "MediaSource", "Media",
}


def _prproj_component_records(item, index):
    return [record for record in _prproj_item_linked(item, index)
            if record["tag"] in PRPROJ_COMPONENT_TAGS
            or (record["tag"].endswith("Component") and not record["tag"].endswith("ComponentParam"))]


def _prproj_component_label(component, index=None):
    match_name = _prproj_record_first(component, "MatchName")
    display_name = _prproj_record_first(component, "DisplayName")
    fallback = (_prproj_record_first(component, "Name")
                or display_name or match_name or component.get("id", ""))
    if index is not None:
        param_names = {
            _prproj_record_first(param, "Name").casefold()
            for param in _prproj_component_parameters(component, index)
        }
        essential_names = (
            "dialogverstaerkung", "dialogverstärkung", "dialogverbesserung",
            "musikverstärkung", "musikverstaerkung", "sfx-verstärkung",
            "sfx-verstaerkung",
        )
        if any(needle in parameter for parameter in param_names for needle in essential_names):
            return "Essential Sound (Parameter-basiert erkannt)"
    mapped_match = _prproj_mapped_name(match_name) if match_name else ""
    mapped_display = _prproj_mapped_name(display_name) if display_name else ""
    if match_name and mapped_match != match_name:
        return f"{mapped_match} [{match_name}]"
    if display_name and mapped_display != display_name:
        return f"{mapped_display} [{match_name}]" if match_name else mapped_display
    if fallback:
        return fallback
    for tag, value in component.get("direct_children", ()):
        if value and any(token in tag.casefold() for token in ("name", "title", "label")):
            return value
    return f"{component['tag']} (unbenannt)"


def _prproj_component_parameters(component, index):
    params, seen = [], set()
    component_id = _prproj_identity(component)
    for candidate in index["records_by_parent"].get(component_id, ()):
        if (candidate["tag"] in PRPROJ_COMPONENT_PARAM_TAGS
                or candidate["tag"].endswith("ComponentParam")):
            if candidate.get("xml_parent_identity") == component_id:
                identity = _prproj_identity(candidate)
                seen.add(identity)
                params.append(candidate)
    for ref in component.get("refs", ()):
        target = _prproj_lookup(index, ref[1], ref[2])
        if target and (target["tag"] in PRPROJ_COMPONENT_PARAM_TAGS
                       or target["tag"].endswith("ComponentParam")):
            identity = _prproj_identity(target)
            if identity not in seen:
                seen.add(identity)
                params.append(target)
    return params


def _prproj_component_details(component, index, unknown_defaults=None):
    details = []
    for param in _prproj_component_parameters(component, index):
        name = _prproj_record_first(param, "Name") or param["tag"]
        current = _prproj_record_first(param, "CurrentValue")
        default = (_prproj_record_first(param, "DefaultValue")
                   or _prproj_record_first(param, "StartValue")
                   or _prproj_record_first(param, "Default"))
        keyframes = param.get("keyframe_count", 0)
        if keyframes:
            details.append(f"{name}: {keyframes} Keyframes")
        elif current:
            current_number, default_number = _prproj_number(current), _prproj_number(default)
            if default and ((current_number is not None and default_number is not None
                             and current_number == default_number) or current == default):
                continue
            details.append(f"{name}: {current}")
            if not default and unknown_defaults is not None:
                unknown_defaults.add(name)
    return details


def _prproj_essential_sound(component, index):
    parameter_names = (
        _prproj_record_first(param, "Name").casefold()
        for param in _prproj_component_parameters(component, index)
    )
    markers = (
        "dialogverstaerkung", "dialogverstärkung", "dialogverbesserung",
        "musikverstärkung", "musikverstaerkung", "sfx-verstärkung",
        "sfx-verstaerkung",
    )
    return any(marker in name for name in parameter_names for marker in markers)


def _prproj_effect_match(effect, component, index):
    fields = (_prproj_record_first(component, "MatchName"),
              _prproj_record_first(component, "DisplayName"),
              _prproj_record_first(component, "Name"))
    folded = " ".join(fields).casefold()
    if effect == "Essential Sound" and _prproj_essential_sound(component, index):
        return True
    aliases = next((items for name, items in PRPROJ_EFFECT_SEARCHES if name == effect), ())
    if effect == "Dip to Black/White":
        return ("dip to" in folded or
                (("abblenden" in folded or "aufblenden" in folded)
                 and ("schwarz" in folded or "weiss" in folded or "weiß" in folded)))
    if effect == "Fade":
        accepted = {
            "custom fade", "benutzerdefiniertes ausblenden", "constant power",
            "konstante leistung", "ae.adbe constant power", "ae.adbe custom fade",
        }
        return any(field.strip().casefold() in accepted for field in fields)
    return any(alias.casefold() in folded for alias in aliases)


def _prproj_timeline(index):
    sequences = [record for record in index["records"] if record["tag"] == "Sequence"]
    lines = []
    index["timeline_assignments"] = {}
    index["sequence_tracks"] = {}
    index["sequence_fps"] = {}
    index["timeline_item_names"] = set()
    for sequence in sequences:
        sequence_id = _prproj_identity(sequence)
        name = sequence.get("name") or ""
        uid = sequence.get("object_uid") or ""
        title = name or f"(ohne Namen, ObjectUID {uid[:8] or 'nicht vorhanden'})"
        tracks, assigned = _prproj_sequence_tracks(sequence, index)
        index["timeline_assignments"][sequence_id] = assigned
        index["sequence_tracks"][sequence_id] = tracks

        contexts = _prproj_sequence_video_records(sequence, index)
        rate_candidates = []
        for record in contexts:
            for tag in ("VideoFrameRate", "FrameRate", "MediaFrameRate", "TicksPerFrame"):
                for value in _prproj_record_values(record, tag):
                    ticks = _prproj_number(value)
                    if ticks is None or ticks <= 0:
                        continue
                    candidate = PRPROJ_TICKS_PER_SECOND / ticks
                    known = next((rate for rate in PRPROJ_SEQUENCE_RATES
                                  if abs(candidate - rate) <= 0.02), None)
                    if known is not None:
                        rate_candidates.append(known)
        fps = (Counter(rate_candidates).most_common(1)[0][0] if rate_candidates else None)
        index["sequence_fps"][sequence_id] = fps

        frame_size = _prproj_sequence_size(sequence, index)
        lines.append(f"- **{title}**" + (f" (ObjectUID {uid[:8]})" if name and uid else ""))
        lines.append(f"  - Bildgroesse: {frame_size or 'Bildgroesse nicht gefunden'}")
        if fps is not None:
            lines.append(f"  - Bildrate: {_prproj_fmt_number(fps)} fps")

        normalized_tracks = []
        for order, (track, kind, items) in enumerate(tracks):
            raw_index = track.get("index") or _prproj_record_first(track, "Index")
            parsed_index = _prproj_number(raw_index) if raw_index != "" else None
            if parsed_index is not None and (parsed_index < 0 or not parsed_index.is_integer()):
                parsed_index = None
            normalized_tracks.append((kind, int(parsed_index) if parsed_index is not None else order,
                                      track, items, parsed_index is not None))
        type_order = {"Video": 0, "Audio": 1, "Track": 2}
        normalized_tracks.sort(key=lambda row: (type_order.get(row[0], 3), row[1]))
        max_end = None
        for kind, fallback_index, track, items, has_index in normalized_tracks:
            shown_index = fallback_index
            label = (f"{kind}-Track {shown_index + 1} (Index {shown_index})"
                     if has_index else f"{kind}-Track {shown_index + 1}")
            lines.append(f"  - {label}")
            def start_value(item):
                raw_start = _prproj_record_first(item, "Start")
                if not raw_start:
                    return 0
                number = _prproj_number(raw_start)
                return number if number is not None else float("inf")
            items.sort(key=start_value)
            clip_items = [item for item in items if "Transition" not in item["tag"]]

            def resolved_item_name(candidate):
                linked_records = _prproj_item_linked(candidate, index)
                sequence_target = next((target for ref in candidate.get("refs", ())
                                        if ref[1] == "ObjectURef"
                                        and (target := _prproj_lookup(index, ref[1], ref[2]))
                                        is not None and target["tag"] == "Sequence"), None)
                if sequence_target:
                    return (sequence_target.get("name") or "(ohne Namen)") + " (Sequenz)"
                return (next((part["clip_name"] for part in linked_records
                              if part["tag"] == "ClipLoggingInfo" and part.get("clip_name")), "")
                        or next((part.get("name", "") for part in linked_records
                                 if part["tag"] in {"SubClip", "MasterClip", "ClipProjectItem"}
                                 and part.get("name")), ""))

            for item in items:
                linked = _prproj_item_linked(item, index)
                name = resolved_item_name(item)
                media = next((value for candidate in linked for value_tag, value, *_ in candidate.get("values", ())
                              if value_tag in {"FilePath", "ActualMediaFilePath", "RelativePath"} and value), "")
                name = name or media
                ref = next((ref for ref in item.get("refs", ())
                            if _prproj_lookup(index, ref[1], ref[2]) is None), None)
                if ref is None:
                    ref = next((ref for ref in item.get("refs", ())), None)
                raw_description = f"unaufgeloest (raw {ref[1]}={ref[2]})" if ref else "unaufgeloest"
                components = _prproj_component_records(item, index)
                component_labels = []
                unknown_defaults = set()
                for component in components:
                    label = _prproj_component_label(component, index)
                    details = _prproj_component_details(component, index, unknown_defaults)
                    if details:
                        label += " (" + ", ".join(details) + ")"
                    if label:
                        component_labels.append(label)
                if "Transition" in item["tag"]:
                    transition_name = next((label for label in component_labels if label), "")
                    transition_start = start_value(item)
                    previous = [clip for clip in clip_items
                                if start_value(clip) < transition_start
                                and _prproj_number(_prproj_record_first(clip, "End")) is not None
                                and _prproj_number(_prproj_record_first(clip, "End")) >= transition_start]
                    following = [clip for clip in clip_items
                                 if start_value(clip) >= transition_start
                                 and clip is not (previous[-1] if previous else None)]
                    if previous and following:
                        left = resolved_item_name(previous[-1]) or "unbekannt"
                        right = resolved_item_name(following[0]) or "unbekannt"
                        name = (transition_name or name or "Uebergang") + f", zwischen {left} und {right}"
                    else:
                        name = transition_name or name
                item_line = f"    - {item['tag']}: {name or raw_description}"
                if name:
                    index.setdefault("timeline_item_names", set()).add(_prproj_identity(item))
                for time_tag in ("Start", "End", "InPoint", "OutPoint"):
                    raw = _prproj_record_first(item, time_tag)
                    if time_tag == "Start" and not raw:
                        item_line += " | Start: 0.00 s (Standard)"
                        continue
                    seconds = _prproj_seconds(raw)
                    if seconds is None:
                        if time_tag == "End":
                            item_line += (f" | End: nicht auswertbar ({raw})" if raw
                                          else " | End: nicht verfuegbar")
                        elif raw:
                            item_line += f" | {time_tag}: nicht auswertbar ({raw})"
                        continue
                    item_line += f" | {time_tag}: {seconds}"
                    number = _prproj_number(raw)
                    if fps is not None and number is not None and time_tag in {"Start", "End"}:
                        total_seconds = max(0.0, number / PRPROJ_TICKS_PER_SECOND)
                        minute, rem = divmod(total_seconds, 60)
                        whole = int(rem)
                        frame = min(int((rem - whole) * fps), max(0, int(round(fps)) - 1))
                        item_line += f" ({int(minute):02d}:{whole:02d}.{frame:02d})"
                    if time_tag == "End" and number is not None:
                        end_seconds = number / PRPROJ_TICKS_PER_SECOND
                        max_end = end_seconds if max_end is None else max(max_end, end_seconds)
                if "Transition" in item["tag"] and not _prproj_record_first(item, "End"):
                    duration = _prproj_record_first(item, "Duration")
                    if duration:
                        duration_seconds = _prproj_seconds(duration)
                        item_line += (f" | Dauer: {duration_seconds}" if duration_seconds
                                      else f" | Dauer nicht auswertbar: {duration}")
                if component_labels:
                    item_line += " | Komponenten: " + " -> ".join(component_labels)
                if unknown_defaults:
                    index.setdefault("unknown_default_parameters", set()).update(unknown_defaults)
                if "Transition" not in item["tag"]:
                    facts = []
                    volume_keyframes = opacity_keyframes = 0
                    for candidate in linked:
                        if _prproj_record_first(candidate, "IsTimeVarying").casefold() in {"true", "1"}:
                            facts.append("Zeitumkehrung/Time-Remapping aktiv")
                        speed = _prproj_record_first(candidate, "Speed")
                        reverse = _prproj_record_first(candidate, "Reverse")
                        if speed:
                            facts.append(f"Geschwindigkeit: {speed}")
                        if reverse.casefold() in {"true", "1"}:
                            facts.append("Rueckwaerts")
                    for component in components:
                        for param in _prproj_component_parameters(component, index):
                            pname = _prproj_record_first(param, "Name").casefold()
                            if any(value in pname for value in ("volume", "lautstaerke", "lautstärke")):
                                volume_keyframes += param.get("keyframe_count", 0)
                            if any(value in pname for value in ("opacity", "deckkraft")):
                                opacity_keyframes += param.get("keyframe_count", 0)
                    if volume_keyframes:
                        facts.append(f"Lautstaerke-Keyframes: {volume_keyframes}")
                    if opacity_keyframes:
                        facts.append(f"Deckkraft-Keyframes: {opacity_keyframes}")
                    if facts:
                        item_line += " | " + ", ".join(dict.fromkeys(facts))
                lines.append(item_line)
        if max_end is not None:
            lines.append(f"  - Dauer: {max_end:.2f} s")
        else:
            lines.append("  - leer" if not assigned else "  - Dauer: nicht verfuegbar")
    return "\n".join(lines)


def _prproj_diagnostic(index, tag_counts):
    lines = ["## Struktur-Diagnose", "", "### TrackItem-Schema"]
    all_records = index["records"]
    samples = [record for record in all_records if record["tag"] == "Sequence"][:3]
    samples.extend([record for record in all_records
                    if _prproj_is_timeline_item(record)][:3])
    for record in samples:
        lines.append(f"- {record['tag']}: " + ", ".join(
            f"{tag}={value[:60]}" for tag, value in record.get("children", ())
        ))
    lines.extend(("", "### TrackItem-Tags"))
    lines.extend(f"- {tag}: {count}" for tag, count in sorted(index["track_tags"].items()))
    wrapper_summary = ", ".join(
        f"{tag} {count}" for tag, count in sorted(index.get("wrapper_tags", {}).items())
    ) or "keine"
    lines.append(f"- Huellen-Elemente (keine Items, gehoeren zu den Items): {wrapper_summary}")
    unnamed_components = {}
    for record in all_records:
        if (record["tag"].endswith("Component")
                and not _prproj_record_first(record, "Name")
                and not _prproj_record_first(record, "DisplayName")
                and not _prproj_record_first(record, "MatchName")
                and not record.get("id")):
            unnamed_components.setdefault(record["tag"], []).append(record)
    if unnamed_components:
        lines.extend(("", "### Unbenannte Komponenten"))
        for tag, records in sorted(unnamed_components.items()):
            for record in records[:5]:
                details = ", ".join(
                    f"{child_tag}={value[:60]}" for child_tag, value in record.get("direct_children", ())
                ) or "(keine direkten Textwerte)"
                lines.append(f"- {tag}: {details}")
    marker_records = [record for record in all_records if record["tag"] == "Marker"]
    if marker_records:
        lines.extend(("", "### Marker-Schema"))
        for record in marker_records[:3]:
            details = ", ".join(
                f"{child_tag}={value[:60]}" for child_tag, value in record.get("direct_children", ())
            ) or "(keine direkten Textwerte)"
            lines.append(f"- Marker: {details}")
    unresolved = 0
    for record in all_records:
        for ref in record.get("refs", ()):
            if _prproj_lookup(index, ref[1], ref[2]) is None:
                unresolved += 1
    lines.extend(("", f"- Objekte indiziert: {index['object_count']}",
                  f"- Ungeloeste Referenzen: {unresolved}", "", "### Tag-Statistik (Top 60)"))
    lines.extend(f"- {tag}: {count}" for tag, count in tag_counts.most_common(60))
    return "\n".join(lines)


def _prproj_noise_stats(text):
    categories = {}
    opaque_parents = Counter()
    stack = []
    byte_offset = 0
    cursor = 0
    for match in PRPROJ_XML_TOKEN_RE.finditer(text):
        token = match.group()
        byte_offset += len(text[cursor:match.start()].encode("utf-8"))
        start_byte = byte_offset
        token_bytes = len(token.encode("utf-8"))
        byte_offset += token_bytes
        cursor = match.end()
        if match.group(2) is None:
            continue
        closing, lexical_tag = match.group(1), match.group(2)
        local_tag = lexical_tag.rsplit(":", 1)[-1]
        if not closing:
            parent = stack[-1][1] if stack else ""
            self_closing = token.rstrip().endswith("/>")
            if _prproj_is_omitted_tag(local_tag):
                if local_tag == "OpaqueData":
                    opaque_parents[parent or "(root)"] += 1
                category = ("*Column" if local_tag.endswith("Column") else
                            "ProjectViewState*" if local_tag.startswith("ProjectViewState") else local_tag)
                if self_closing:
                    entry = categories.setdefault(category, [0, 0])
                    entry[0] += 1
                    entry[1] += token_bytes
            if not self_closing:
                stack.append((lexical_tag, local_tag,
                              category if _prproj_is_omitted_tag(local_tag) else "", start_byte, parent))
        elif stack:
            if stack[-1][0] == lexical_tag:
                open_tag, open_local, category, start, parent = stack.pop()
                if _prproj_is_omitted_tag(open_local):
                    entry = categories.setdefault(category, [0, 0])
                    entry[0] += 1
                    entry[1] += byte_offset - start
    byte_offset += len(text[cursor:].encode("utf-8"))
    for _, local_tag, category, start, _ in stack:
        if category and _prproj_is_omitted_tag(local_tag):
            entry = categories.setdefault(category, [0, 0])
            entry[0] += 1
            entry[1] += byte_offset - start
    return categories, opaque_parents


def _prproj_effect_table(index):
    components = [record for record in index["records"]
                  if record["tag"] in PRPROJ_COMPONENT_TAGS
                  or (record["tag"].endswith("Component")
                      and not record["tag"].endswith("ComponentParam"))]
    timeline_clips = {effect: set() for effect, _ in PRPROJ_EFFECT_SEARCHES}
    components_by_id = {_prproj_identity(component): component for component in components}
    records_by_identity = {_prproj_identity(record): record for record in index["records"]}
    transition_components = set()
    assignments = index.get("timeline_assignments", {})
    for assigned in assignments.values():
        for item_id, item in records_by_identity.items():
            if item_id not in assigned or not _prproj_is_timeline_item(item):
                continue
            for component in _prproj_component_records(item, index):
                component_id = _prproj_identity(component)
                if "Transition" in item["tag"]:
                    transition_components.add(component_id)
                for effect, _ in PRPROJ_EFFECT_SEARCHES:
                    if effect == "Fade" and "Transition" not in item["tag"]:
                        continue
                    if _prproj_effect_match(effect, component, index):
                        timeline_clips[effect].add(item_id)
    lines = []
    inventory = Counter(_prproj_component_label(component, index)
                        for component in components)
    if inventory:
        lines.extend(["Komponenten:", *(
            f"- {name} x{count}" for name, count in sorted(inventory.items())
        ), ""])
    lines.extend(["| Effekt | Ergebnis | Komponenten im Projekt | Clips in Timeline |",
                  "|---|---|---:|---:|"])
    for effect, aliases in PRPROJ_EFFECT_SEARCHES:
        count = 0
        for component in components:
            if effect == "Fade" and _prproj_identity(component) not in transition_components:
                continue
            if _prproj_effect_match(effect, component, index):
                count += 1
        clip_count = len(timeline_clips[effect])
        lines.append(f"| {effect} | {'Gefunden' if count else 'Nicht gefunden'} | {count} | {clip_count} |")

    exposure_count = 0
    owners = Counter()
    for param in index["records"]:
        if param["tag"] not in PRPROJ_COMPONENT_PARAM_TAGS and not param["tag"].endswith("ComponentParam"):
            continue
        if _prproj_record_first(param, "Name").casefold() != "belichtung":
            continue
        exposure_count += 1
        parent = components_by_id.get(param.get("xml_parent_identity", ""))
        if parent is None:
            parent = next((component for component in components
                           if _prproj_identity(param) in {
                               _prproj_identity(target) for ref in component.get("refs", ())
                               if (target := _prproj_lookup(index, ref[1], ref[2])) is not None
                           }), None)
        owner_name = _prproj_component_label(parent) if parent else ""
        owners[owner_name or "Besitzer nicht aufloesbar"] += 1
    if exposure_count:
        owner_text = ", ".join(f"{name} x{count}" for name, count in sorted(owners.items()))
        lines.append(f"\nParameter 'Belichtung': {exposure_count}x, Besitzer-Komponenten: {owner_text}")
    sample_files = sorted({value for record in index["records"]
                           for tag, value, *_ in record.get("values", ())
                           if (tag in {"FilePath", "ActualMediaFilePath", "RelativePath"}
                               or (tag == "Name" and _prproj_name_looks_like_file(value)))
                           and value and any(alias.casefold() in value.casefold()
                                             for alias in ("Enhance Speech", "Sprache verbessern"))})
    if sample_files:
        lines.append("Hinweis: Dateien aus Sprache verbessern gefunden: " + ", ".join(sample_files))
    essential_evidence = sorted({
        _prproj_record_first(param, "Name")
        for component in components
        if _prproj_essential_sound(component, index)
        for param in _prproj_component_parameters(component, index)
        if _prproj_record_first(param, "Name")
    })
    if essential_evidence:
        lines.append("Essential Sound: Gefunden (Parameter-basiert erkannt: "
                     + ", ".join(essential_evidence) + ")")
    unknown_defaults = sorted(index.get("unknown_default_parameters", ()))
    if unknown_defaults:
        lines.append("Hinweis: Standardwert fuer Parameter nicht bekannt: "
                     + ", ".join(unknown_defaults))
    return lines


def _prproj_markers(index):
    markers = [record for record in index["records"] if record["tag"] == "Marker"]
    if not markers:
        return ""
    groups = {}
    records_by_identity = {_prproj_identity(record): record for record in index["records"]}
    item_sequences = {}
    for sequence_id, assigned in index.get("timeline_assignments", {}).items():
        for item_id in assigned:
            item_sequences[item_id] = sequence_id
    for marker in markers:
        owner = records_by_identity.get(marker.get("xml_parent_identity", ""))
        marker_owner_ref = next((ref for ref in marker.get("refs", ())
                                 if ref[0] == "MarkerOwner"), None)
        if marker_owner_ref:
            owner = _prproj_lookup(index, marker_owner_ref[1], marker_owner_ref[2]) or owner
        sequence_id = ""
        if owner:
            if owner["tag"] == "Sequence":
                sequence_id = _prproj_identity(owner)
            else:
                sequence_id = item_sequences.get(_prproj_identity(owner), "")
        sequence_id = sequence_id or marker.get("sequence_id", "")
        sequence = next((record for record in index["records"]
                         if record["tag"] == "Sequence" and _prproj_identity(record) == sequence_id), None)
        owner_name = (owner.get("name") if owner else "") or marker.get("clip_owner")
        if owner and not owner_name and _prproj_is_timeline_item(owner):
            owner_name = next((candidate.get("name", "") for candidate in _prproj_item_linked(owner, index)
                               if candidate["tag"] in {"SubClip", "MasterClip", "ClipProjectItem"}
                               and candidate.get("name")), "")
        group_name = sequence.get("name") if sequence else (owner_name or "Clip/Sequenz nicht aufgeloest")
        groups.setdefault(group_name or "(ohne Namen)", []).append(marker)
    lines = []
    for group_name in sorted(groups):
        lines.append(f"### {group_name}")
        for marker in groups[group_name]:
            name = _prproj_record_first(marker, "Name") or "(ohne Namen)"
            comment = _prproj_record_first(marker, "Comment")
            start = next((_prproj_record_first(marker, tag)
                          for tag in ("Start", "Time", "Position")
                          if _prproj_record_first(marker, tag)), "")
            seconds = (_prproj_seconds(start) if start else "nicht verfuegbar")
            if start and seconds is None:
                seconds = f"nicht auswertbar ({start})"
            duration = _prproj_record_first(marker, "Duration")
            marker_type = _prproj_record_first(marker, "Type")
            duration_seconds = _prproj_seconds(duration) if duration else None
            lines.append(f"- {name}" + (f" — {comment}" if comment else "")
                         + f" | Start: {seconds}"
                         + (f" | Dauer: {duration_seconds}" if duration and duration_seconds
                            else f" | Dauer nicht auswertbar: {duration}" if duration else "")
                         + (f" | Typ: {marker_type}" if marker_type else ""))
    return "## Marker\n\n" + "\n".join(lines)


def _prproj_sequence_section(index):
    lines = []
    sequences = [record for record in index["records"] if record["tag"] == "Sequence"]
    for sequence in sequences:
        uid = sequence.get("object_uid") or ""
        title = sequence.get("name") or f"(ohne Namen, ObjectUID {uid[:8] or 'nicht vorhanden'})"
        tracks = index.get("sequence_tracks", {}).get(_prproj_identity(sequence), [])
        video_tracks = sum(kind == "Video" for _, kind, _ in tracks)
        audio_tracks = sum(kind == "Audio" for _, kind, _ in tracks)
        items = [item for _, _, track_items in tracks for item in track_items]
        rate = index.get("sequence_fps", {}).get(_prproj_identity(sequence))
        fps = f"{_prproj_fmt_number(rate)} fps" if rate is not None else "Bildrate nicht gefunden"
        size = _prproj_sequence_size(sequence, index) or "Bildgroesse nicht gefunden"
        ends = [_prproj_number(_prproj_record_first(item, "End")) for item in items]
        ends = [value / PRPROJ_TICKS_PER_SECOND for value in ends if value is not None]
        duration = f"{max(ends):.2f} s" if ends else ("0.00 s" if not items else "nicht verfuegbar")
        lines.append(f"- **{title}** | ObjectUID: {uid[:8] or 'nicht vorhanden'} | "
                     f"Bildgroesse: {size} | Bildrate: {fps} | Dauer: {duration} | "
                     f"Video-Tracks: {video_tracks} | Audio-Tracks: {audio_tracks} | "
                     f"Items: {len(items) if items else 'leer'}")
    return "## Sequenzen\n\n" + "\n".join(lines) if lines else ""


def _prproj_completeness(index, tag_counts, raw_text, filtered_text, truncated,
                         decompressed_bytes=None, parse_truncated=False,
                         appendix_ends_with=None):
    lines = ["## Vollstaendigkeits-Check", "", "### TrackItem-Abgleich"]
    timeline_counts = Counter()
    assigned_ids = set()
    for assigned in index.get("timeline_assignments", {}).values():
        assigned_ids.update(assigned)
    for record in index["records"]:
        if _prproj_is_timeline_item(record) and _prproj_identity(record) in assigned_ids:
            timeline_counts[record["tag"]] += 1
    item_records = [record for record in index["records"] if _prproj_is_timeline_item(record)]
    unassigned_records = []
    for tag in sorted(index["track_tags"]):
        total = index["track_tags"][tag]
        listed = timeline_counts[tag]
        lines.append(f"- {tag}: im XML: {total} | in Timeline gelistet: {listed} | nicht zugeordnet: {total - listed}")
        missing = [record for record in item_records
                   if record["tag"] == tag and _prproj_identity(record) not in assigned_ids]
        unassigned_records.extend(missing)
    if unassigned_records:
        lines.extend(("", "### Nicht zugeordnete Items"))
        for record in unassigned_records:
            raw_ref = next((f"{ref[1]}={ref[2]}" for ref in record.get("refs", ())), "")
            name = record.get("name") or raw_ref or "Name nicht aufgeloest"
            lines.append(f"- {record['tag']}, ObjectID {record.get('object_id') or '(ohne ID)'}: {name}")
    wrapper_summary = ", ".join(
        f"{tag} {count}" for tag, count in sorted(index.get("wrapper_tags", {}).items())
    ) or "keine"
    lines.append(f"- Huellen-Elemente (keine Items, gehoeren zu den Items): {wrapper_summary}")
    for tag, label in (("ClipProjectItem", "Clips"), ("MasterClip", "MasterClips"),
                       ("SubClip", "SubClips"), ("Sequence", "Sequences")):
        total = tag_counts.get(tag, index["tag_counts"].get(tag, 0))
        listed = sum(record["tag"] == tag for record in index["records"])
        lines.append(f"- {label}: im XML: {total} | gelistet: {listed}")
    timeline_items = [record for record in item_records if _prproj_identity(record) in assigned_ids]
    named_items = index.get("timeline_item_names", set())
    ended_items = sum(_prproj_number(_prproj_record_first(record, "End")) is not None
                      for record in timeline_items)
    lines.append(f"- Aufgeloeste Items mit Namen: "
                 f"{sum(_prproj_identity(record) in named_items for record in timeline_items)} "
                 f"von {len(timeline_items)}")
    lines.append(f"- Items mit End-Zeit: {ended_items} von {len(timeline_items)}")
    categories, opaque_parents = _prproj_noise_stats(raw_text)
    lines.extend(("", "### Ausgelassene Rausch-Teilbaeume",
                  "| Tag | Anzahl | Bytes (gesamt) |", "|---|---:|---:|"))
    for tag, (count, byte_count) in sorted(categories.items()):
        lines.append(f"| {tag} | {count} | {byte_count} |")
    for parent, count in sorted(opaque_parents.items()):
        lines.append(f"- OpaqueData-Eltern-Tag {parent}: {count}")
    if index.get("dropped_refs"):
        lines.append(f"- Wegen Indexgrenze nicht gespeicherte Referenzen: {index['dropped_refs']}")
    raw_size = decompressed_bytes if decompressed_bytes is not None else len(raw_text.encode("utf-8"))
    raw_size_text = f"mindestens {raw_size}" if parse_truncated else str(raw_size)
    appendix_closed = (filtered_text.rstrip().endswith("</PremiereData>")
                       if appendix_ends_with is None else appendix_ends_with)
    lines.extend(("", f"- Dekomprimiertes XML: {raw_size_text} Bytes",
                  f"- Gefiltertes XML: {len(filtered_text.encode('utf-8'))} Bytes",
                  f"- XML-Anhang endet mit </PremiereData>: {'ja' if appendix_closed else 'nein'}",
                  f"- Durch MAX_PRPROJ_XML_BYTES gekuerzt: {'ja' if truncated else 'nein'}",
                  f"- Dekomprimierung an MAX_PRPROJ_PARSE_BYTES abgeschnitten: {'ja' if parse_truncated else 'nein'}"))
    return "\n".join(lines)


def _prproj_summary(source, raw_text="", filtered_text="", truncated=False,
                    decompressed_bytes=None, parse_truncated=False,
                    appendix_ends_with=None):
    item_names, media_values, media_rates, preset_text = [], [], [], []
    tag_counts = Counter()
    stack = []
    omitted_depth = 0
    source.seek(0)
    events = iter(ET.iterparse(source, events=("start", "end")))
    while True:
        try:
            event, elem = next(events)
        except StopIteration:
            break
        except ET.ParseError:
            if not parse_truncated:
                raise
            break
        tag = _prproj_local_name(elem.tag)
        if event == "start":
            is_ref_element = (any(ref in elem.attrib for ref in ("ObjectRef", "ObjectURef"))
                              and not any(identity in elem.attrib for identity in ("ObjectID", "ObjectUID")))
            omitted = _prproj_is_omitted_tag(tag)
            if not omitted_depth and not omitted and not is_ref_element:
                tag_counts[tag] += 1
            stack.append(tag)
            if omitted:
                omitted_depth += 1
            continue
        value = (elem.text or "").strip()
        parent = stack[-2] if len(stack) > 1 else ""
        if tag == "Name" and value and parent in PRPROJ_ITEM_TAGS:
            item_names.append((parent, value))
            if parent == "SubClip":
                media_values.append(value)
        elif tag in {"ActualMediaFilePath", "FilePath", "RelativePath", "Title"} and value:
            if _prproj_name_looks_like_file(value):
                media_values.append(value)
        elif tag == "ClipName" and value and "ClipLoggingInfo" in stack[:-1]:
            media_values.append(value)
        elif tag in {"MediaFrameRate", "FrameRate", "VideoFrameRate", "TicksPerFrame"} and value:
            number = _prproj_number(value)
            parent_context = " ".join(stack[:-1]).casefold()
            ticks_fps = _prproj_fps(value)
            if "audio" in parent_context:
                audio_rate = _prproj_audio_rate(value)
                if audio_rate:
                    media_rates.append(audio_rate)
            elif ticks_fps:
                media_rates.append(f"Video-Bildrate: {ticks_fps}")
        elif tag == "ExportSettings.ExportedPreset.SaveAsFile" and value:
            preset_text.append(value)
        elem.clear()
        stack.pop()
        if _prproj_is_omitted_tag(tag):
            omitted_depth -= 1

    sections = []
    index = None
    index_error = None
    try:
        index = _prproj_build_index(source, allow_partial=parse_truncated)
    except Exception as error:
        index_error = error

    def add_section(title, builder):
        try:
            value = builder()
            if value:
                sections.append(value)
        except Exception as error:
            sections.append(f"## {title}\n\nAbschnitt {title} nicht auswertbar: {error}")

    if item_names:
        add_section("Projekt-Struktur", lambda: "## Projekt-Struktur\n\n" + "\n".join(
            f"- {tag}: {name}" for tag, name in dict.fromkeys(item_names)))
    if media_values or media_rates:
        add_section("Medien", lambda: "## Medien\n\n" + "\n".join(
            f"- {value}" for value in dict.fromkeys(media_values + media_rates)))
    if index is not None:
        try:
            timeline = _prproj_timeline(index)
        except Exception as error:
            timeline = ""
            sections.append(f"## Timeline (aufgeloest)\n\nAbschnitt Timeline nicht auswertbar: {error}")
        add_section("Sequenzen", lambda: _prproj_sequence_section(index))
        if timeline:
            sections.append("## Timeline (aufgeloest)\n\n" + timeline)
        add_section("Effekte und Komponenten", lambda:
                    "## Effekte und Komponenten\n\n" + "\n".join(_prproj_effect_table(index)))
        add_section("Marker", lambda: _prproj_markers(index))
        if raw_text and filtered_text:
            add_section("Struktur-Diagnose", lambda: _prproj_diagnostic(index, tag_counts))
            add_section("Vollstaendigkeits-Check", lambda:
                        _prproj_completeness(index, tag_counts, raw_text, filtered_text, truncated,
                                             decompressed_bytes, parse_truncated, appendix_ends_with))
    elif index_error is not None:
        sections.append(f"## Timeline (aufgeloest)\n\nAbschnitt Timeline nicht auswertbar: {index_error}")
        sections.append(f"## Struktur-Diagnose\n\nAbschnitt Struktur-Diagnose nicht auswertbar: {index_error}")

    if preset_text:
        add_section("Export-Preset (eingebettet)", lambda: (
            "## Export-Preset (eingebettet)\n\n" + "\n".join(
                f"- {line}" for line in _prproj_export_summary(preset_text[0])
            )))
    if tag_counts:
        add_section("Tag-Statistik (Top 60)", lambda: "## Tag-Statistik (Top 60)\n\n" + "\n".join(
            f"- {tag}: {count}" for tag, count in tag_counts.most_common(60)))
    return "\n\n".join(sections)


def _prproj_export_summary(preset_text):
    try:
        preset = ET.fromstring(preset_text)
    except ET.ParseError:
        return []
    params = {}
    for elem in preset.iter():
        if _prproj_local_name(elem.tag) != "ExporterParam":
            continue
        children = {_prproj_local_name(child.tag): (child.text or "").strip() for child in elem}
        identifier = elem.attrib.get("ParamIdentifier") or children.get("ParamIdentifier")
        if identifier:
            params[identifier] = {
                "value": elem.attrib.get("ParamValue") or children.get("ParamValue") or (elem.text or "").strip(),
                "aux": elem.attrib.get("ParamAuxValue") or children.get("ParamAuxValue", ""),
            }
    labels = {
        "ADBEVideoWidth": "ADBEVideoWidth",
        "ADBEVideoHeight": "ADBEVideoHeight",
        "ADBEVideoFPS": "ADBEVideoFPS",
        "ADBEVideoCodec": "ADBEVideoCodec",
        "ADBEVideoQuality": "ADBEVideoQuality",
        "ADBEAudioRatePerSecond": "ADBEAudioRatePerSecond",
        "ADBEAudioBitrate": "ADBEAudioBitrate",
    }
    lines = []
    for identifier in PRPROJ_EXPORT_PARAMS:
        param = params.get(identifier)
        if not param:
            continue
        value = param["value"]
        if identifier == "ADBEVideoFPS":
            value = _prproj_fps(value) or value
        if value:
            lines.append(f"{labels[identifier]}: {value}")
    audio_codec = params.get("ADBEAudioCodec", {}).get("aux")
    if audio_codec:
        lines.append(f"ADBEAudioCodec ParamAuxValue: {audio_codec}")
    for filters in preset.iter():
        if _prproj_local_name(filters.tag) != "StandardFilters":
            continue
        for elem in filters.iter():
            if _prproj_local_name(elem.tag) == "UseMaximumRenderQuality":
                value = (elem.text or "").strip()
                if value:
                    lines.append(f"UseMaximumRenderQuality: {value}")
    return lines


def _prproj_filter_xml(text):
    pieces = []
    position = 0
    skip_start = None
    skip_depth = 0
    skip_tag = ""
    for match in PRPROJ_XML_TOKEN_RE.finditer(text):
        if skip_start is None:
            if match.group(2) is None or match.group(1):
                continue
            tag = match.group(2)
            local_tag = tag.rsplit(":", 1)[-1]
            if not _prproj_is_omitted_tag(local_tag):
                continue
            skip_start, skip_tag = match.start(), tag
            skip_depth = 0 if match.group().rstrip().endswith("/>") else 1
            if not skip_depth:
                removed_bytes = len(text[skip_start:match.end()].encode("utf-8"))
                pieces.append(text[position:skip_start])
                pieces.append(f"<!-- omitted: {skip_tag}, {removed_bytes} bytes -->")
                position = match.end()
                skip_start = None
        elif match.group(2) is not None:
            if match.group(1):
                skip_depth -= 1
                if skip_depth == 0:
                    removed_bytes = len(text[skip_start:match.end()].encode("utf-8"))
                    pieces.append(text[position:skip_start])
                    pieces.append(f"<!-- omitted: {skip_tag}, {removed_bytes} bytes -->")
                    position = match.end()
                    skip_start = None
            elif not match.group().rstrip().endswith("/>"):
                skip_depth += 1
    if skip_start is None:
        pieces.append(text[position:])
    else:
        pieces.append(text[position:skip_start])
        pieces.append(f"<!-- omitted: {skip_tag}, incomplete subtree -->")
    filtered = "".join(pieces)

    def drop_attributes(match):
        token = match.group()
        if match.group(2) is None:
            return token
        return re.sub(
            r"\s+(?:ClassID|Version)\s*=\s*(?:\"[^\"]*\"|'[^']*')",
            "", token,
        )
    filtered = PRPROJ_XML_TOKEN_RE.sub(drop_attributes, filtered)
    return re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", filtered)


def _prproj_xml_block(text, truncated, filtered=True):
    fence = "`" * max(3, max([len(m.group()) + 1 for m in re.finditer(r"`+", text)] or [3]))
    note = "\n\n*(XML gekuerzt; das vollstaendige Original liegt in `Originale/`.)*" if truncated else ""
    heading = ("## XML (gefiltert, gekuerzt)\n\n" if truncated else
               "## XML (gefiltert, vollstaendig)\n\n") if filtered else ""
    return f"{heading}{fence}xml\n{text}\n{fence}{note}"


def process_prproj(path: Path):
    with open(path, "rb") as f:
        if f.read(2) != b"\x1f\x8b":
            return None, "Kein gzip-XML (.prproj) - Original beigelegt", "hint"
    with tempfile.TemporaryFile() as expanded:
        total = 0
        gzip_error = False
        parse_truncated = False
        try:
            with gzip.open(path, "rb") as source:
                while total < MAX_PRPROJ_PARSE_BYTES:
                    chunk = source.read(min(1024 * 1024, MAX_PRPROJ_PARSE_BYTES - total))
                    if not chunk:
                        break
                    expanded.write(chunk)
                    total += len(chunk)
                if total >= MAX_PRPROJ_PARSE_BYTES and source.read(1):
                    parse_truncated = True
        except (EOFError, OSError, zlib.error):
            gzip_error = True

        try:
            if gzip_error:
                raise OSError("Unvollstaendiger gzip-Datenstrom")
            expanded.seek(0)
            raw_text = expanded.read().decode("utf-8", errors="replace")
            filtered = _prproj_filter_xml(raw_text)
            rendered = re.sub(r">\s*<", ">\n\n<", filtered)
            rendered_bytes = rendered.encode("utf-8")
            truncated = len(rendered_bytes) > MAX_PRPROJ_XML_BYTES
            appendix = rendered_bytes[:MAX_PRPROJ_XML_BYTES].decode("utf-8", errors="ignore")
            summary = _prproj_summary(
                expanded, raw_text, filtered,
                truncated,
                decompressed_bytes=total,
                parse_truncated=parse_truncated,
                appendix_ends_with=appendix.rstrip().endswith("</PremiereData>"),
            )
            xml_block = _prproj_xml_block(appendix, truncated or parse_truncated)
            content = (summary + "\n\n" if summary else "") + xml_block
            status = "OK (Premiere-Projekt, Zusammenfassung + XML"
            if truncated or parse_truncated:
                status += ", gekuerzt"
            return content, status + ")", "ok"
        except Exception:
            expanded.seek(0)
            raw = expanded.read(MAX_PRPROJ_XML_BYTES + 1)
            truncated = len(raw) > MAX_PRPROJ_XML_BYTES
            text = raw[:MAX_PRPROJ_XML_BYTES].decode("utf-8", errors="ignore")
            return _prproj_xml_block(text, truncated, filtered=False), "OK (Premiere-Projekt, XML, Fallback)", "hint"


def process_docx(path: Path):
    if DocxDocument is None: return None, "FEHLER (python-docx fehlt)", "error"
    doc = DocxDocument(str(path))
    out = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for i, t in enumerate(doc.tables, 1):
        tbl = md_table([[c.text for c in r.cells] for r in t.rows])
        if tbl: out.append(f"**Tabelle {i}:**\n\n{tbl}")
    return "\n\n".join(out), "OK (Word)", "ok"


def process_pptx(path: Path):
    if Presentation is None: return None, "FEHLER (python-pptx fehlt)", "error"
    prs = Presentation(str(path))
    slides = []
    for i, s in enumerate(prs.slides, 1):
        items = [sh.text_frame.text.strip() for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        slides.append(f"## Folie {i}\n\n" + ("\n\n".join(items) or "*(kein Text)*"))
    return "\n\n".join(slides), f"OK (PowerPoint, {len(slides)} Folien)", "ok"


def process_xlsx(path: Path):
    if openpyxl is None: return None, "FEHLER (openpyxl fehlt)", "error"
    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    out = []
    for name in wb.sheetnames:
        rows = [list(r) for _, r in zip(range(MAX_XLSX_ROWS), wb[name].iter_rows(values_only=True)) if any(str(v or "").strip() for v in r)]
        if rows: out.append(f"## {name}\n\n{md_table(rows)}")
    wb.close()
    return "\n\n".join(out), f"OK (Excel, {len(out)} Blaetter)", "ok"


def process_csv(path: Path):
    raw = read_text(path)
    try: dialect = csv.Sniffer().sniff(raw[:4000], delimiters=",;\t|")
    except Exception: dialect = csv.excel
    rows = list(csv.reader(io.StringIO(raw), dialect))[:MAX_XLSX_ROWS]
    return md_table(rows), f"OK (CSV, {len(rows)} Zeilen)", "ok"


def process_ipynb(path: Path):
    nb = json.loads(read_text(path))
    lang = nb.get("metadata", {}).get("kernelspec", {}).get("language") or "python"
    out = []
    for c in nb.get("cells", []):
        src = "".join(c.get("source", [])).strip()
        if not src: continue
        out.append(src if c.get("cell_type") == "markdown" else f"```{lang}\n{src}\n```")
    return "\n\n".join(out), f"OK (Notebook, {len(out)} Zellen)", "ok"


def extract_archive_safe(path: Path, dest: Path, budget: int):
    dest.mkdir(parents=True, exist_ok=True)
    members, total = [], 0
    def copy_member(name: str, stream):
        nonlocal total
        rel = PurePosixPath(name.replace("\\", "/"))
        if not rel.parts or is_junk(rel.name, rel.parts): return
        if rel.is_absolute() or ".." in rel.parts or ":" in rel.parts[0]: return
        if len(members) >= MAX_ARCHIVE_FILES: raise ValueError("Archiv-Dateilimit")
        out = dest / f"{len(members) + 1:05d}_{clean_name(rel.name)}"
        with open(out, "xb") as f:
            while True:
                b = stream.read(1024 * 1024)
                if not b: break
                total += len(b)
                if total > budget: raise ValueError("Archiv-Groessenlimit")
                f.write(b)
        members.append({"name": name, "file": str(out)})
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                for m in z.infolist():
                    if m.is_dir() or stat.S_ISLNK(m.external_attr >> 16): continue
                    with z.open(m) as f: copy_member(m.filename, f)
        elif path.name.lower().endswith((".gz", ".bz2", ".xz")) and not path.name.lower().endswith((".tar.gz", ".tar.bz2", ".tar.xz")):
            op = gzip.open if path.suffix.lower() == ".gz" else bz2.open if path.suffix.lower() == ".bz2" else lzma.open
            with op(path, "rb") as f: copy_member(path.stem, f)
        else:
            with tarfile.open(path, "r:*") as z:
                for m in z:
                    if not m.isfile(): continue
                    with z.extractfile(m) as f: copy_member(m.name, f)
        return {"ok": True, "members": members, "expanded_bytes": total}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "members": members, "expanded_bytes": total}


def worker_convert(req: dict) -> dict:
    p = Path(req["path"])
    ext = p.suffix.lower()
    size = p.stat().st_size
    if size == 0 and p.name not in EMPTY_OK_NAMES:
        return _missing_result(p, "empty", "Datei ist 0 Bytes gross (leer).", "", req)
    if size > MAX_CONVERT_BYTES:
        return {"cat": "hint", "status": "Zu gross (>100 MB) - Original beigelegt", "keep_original": True, "has_text": False}
    ctx = {"images": [], "image_dir": req["image_dir"], "rel": req["rel"], "img_hash": req.get("img_hash", {})}
    content, status, cat, keep = None, "", "ok", False
    if ext == ".pdf": content, status, cat = process_pdf(p)
    elif ext in {".docx", ".dotx", ".docm"}: content, status, cat = process_docx(p)
    elif ext in {".pptx", ".potx", ".ppsx"}: content, status, cat = process_pptx(p)
    elif ext in {".xlsx", ".xlsm"}: content, status, cat = process_xlsx(p)
    elif ext in {".csv", ".tsv"}: content, status, cat = process_csv(p)
    elif ext == ".ipynb": content, status, cat = process_ipynb(p)
    elif ext == ".fig" and zipfile.is_zipfile(p): content, status, cat = process_fig(p, ctx); keep = True
    elif ext == ".prproj": content, status, cat = process_prproj(p); keep = True
    elif ext in IMG_EXTS: content, status, cat = describe_and_copy_image(p, ctx)
    elif ext in CODE_LANG or ext in PLAIN_TEXT_EXTS:
        text = read_text(p)
        ph = detect_placeholder(text, ext)
        if ph:
            return _missing_result(p, ph[0], ph[1], ph[2], req)
        elif not text.strip():
            if p.name in EMPTY_OK_NAMES:
                content, status, cat = "*(Leere Datei)*", "Leere Datei (ueblich, z. B. __init__.py)", "ok"
            else:
                return _missing_result(p, "empty", "Datei enthaelt keinen Text (leer).", "", req)
        else:
            fence = "`" * max(3, max([len(m.group()) + 1 for m in re.finditer(r"`+", text)] or [3]))
            lang = CODE_LANG.get(ext, "")
            content, status, cat = (f"{fence}{lang}\n{text}\n{fence}" if lang else text), f"OK ({'Code: ' + lang if lang else 'Text'})", "ok"
    elif ext in FONT_EXTS:
        status, cat, keep = f"Schriftart (`{ext}`) - Original beigelegt", "skip", True
    else:
        status, cat, keep = f"Nicht konvertierbar (`{ext or 'Binaer'}`) - Original beigelegt", "skip", True
    if content is None or cat == "error":
        keep = True
    if content:
        Path(req["text_out"]).write_text(content, encoding="utf-8")
    return {"cat": cat, "status": status, "keep_original": keep, "has_text": bool(content), "img_hash": ctx["img_hash"], "images": ctx["images"]}


def run_worker(req: dict, tmp_dir: Path, timeout: int) -> dict:
    inp, out = tmp_dir / "req.json", tmp_dir / "res.json"
    inp.write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
    proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker", str(inp), str(out)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    try:
        _, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try: os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        proc.wait()
        return {"cat": "hint", "status": f"Zeitlimit ({timeout} s) - Original beigelegt", "keep_original": True, "has_text": False}
    if proc.returncode != 0 or not out.exists():
        msg = (err.decode("utf-8", errors="replace").strip().splitlines() or ["Worker-Fehler"])[-1][:140]
        return {"cat": "error", "status": f"Fehler ({msg}) - Original beigelegt", "keep_original": True, "has_text": False}
    return json.loads(out.read_text(encoding="utf-8"))


def copy_original_verified(src: Path, rel: Path, orig_dir: Path, used: set):
    orig_dir.mkdir(parents=True, exist_ok=True)
    stem, ext = clean_name(rel.stem), rel.suffix
    name, n = f"{stem}{ext}", 2
    while name.lower() in used:
        name, n = f"{stem}_{n}{ext}", n + 1
    used.add(name.lower())
    dst = orig_dir / name
    try:
        expected = sha256_of(src)
        shutil.copy2(src, dst)
        if sha256_of(dst) != expected:
            dst.unlink(missing_ok=True)
            return name, False
        return name, True
    except OSError:
        dst.unlink(missing_ok=True)
        return name, False


def pick_output_dir(target: Path):
    base = target.stem if target.is_file() else target.name
    clean = clean_name(base) + OUTPUT_SUFFIX
    cand = target.parent / clean
    try:
        if cand.exists():
            marker = cand / "00_UEBERSICHT.md"
            if marker.exists() and "generator: SpaceDrop" in marker.read_text(encoding="utf-8", errors="ignore")[:300]:
                shutil.rmtree(cand)
            else:
                n = 2
                while (target.parent / f"{clean}_{n}").exists(): n += 1
                cand = target.parent / f"{clean}_{n}"
        cand.mkdir(parents=True, exist_ok=True)
        return cand, False
    except OSError:
        fb = Path.home() / "Documents" / "SpaceDrop_Exporte" / clean
        shutil.rmtree(fb, ignore_errors=True)
        fb.mkdir(parents=True, exist_ok=True)
        return fb, True


def split_chunks(text: str, limit: int = MAX_MD_BYTES):
    if limit <= 0:
        raise ValueError("limit muss positiv sein")
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return [text]
    parts, start = [], 0
    while len(encoded) - start > limit:
        end = start + limit
        while end > start and encoded[end] & 0xC0 == 0x80:
            end -= 1
        if end == start:
            raise ValueError("limit ist kleiner als ein UTF-8-Zeichen")
        paragraph_end = encoded.rfind(b"\n\n", start, end)
        if paragraph_end > start:
            end = paragraph_end + 2
        parts.append(encoded[start:end].decode("utf-8"))
        start = end
    if start < len(encoded):
        parts.append(encoded[start:].decode("utf-8"))
    return parts


def validate_target(target: Path) -> Path:
    if not target.exists(): raise ConversionError(f"Nicht gefunden: {target}")
    resolved = target.resolve()
    if resolved in {Path("/"), Path("/Users"), Path.home().resolve(), Path("/System"), Path("/Library"), Path("/Applications")}:
        raise ConversionError("Bitte einen konkreten Kursordner waehlen.")
    if resolved.suffix.lower() == ".app": raise ConversionError("Programme (.app) koennen nicht konvertiert werden.")
    if resolved.name.endswith(OUTPUT_SUFFIX) and (resolved / "00_UEBERSICHT.md").exists():
        raise ConversionError("Das ist bereits ein SpaceDrop-Ergebnisordner.")
    return resolved


def collect_files(target: Path):
    if target.is_file(): return target.parent, [target]
    files = []
    for root, dirs, names in os.walk(target):
        dirs[:] = sorted(d for d in dirs if not is_junk(d))
        for n in sorted(names, key=lambda x: (re.sub(r"\s*\(\d+\)(?=\.[^.]+$|$)", "", x).lower(), len(x), x.lower())):
            if not is_junk(n):
                p = Path(root) / n
                if p.is_file() and not p.is_symlink(): files.append(p)
    return target, files


def convert_target(target_path, progress_cb=None) -> dict:
    target = validate_target(Path(target_path).expanduser())
    counts = {"ok": 0, "hint": 0, "skip": 0, "error": 0, "total": 0}
    def emit(msg="", cur=0, tot=0, current=""):
        ev = {"msg": msg, "cur": cur, "tot": tot, "counts": dict(counts), "current": current}
        if progress_cb: progress_cb(ev)
        elif msg: print(msg, flush=True)

    input_dir, raw_files = collect_files(target)
    if not raw_files: raise ConversionError("Keine Dateien im Ordner gefunden.")
    output_dir, fallback_used = pick_output_dir(target)
    image_dir, orig_dir = output_dir / "Bilder", output_dir / "Originale"
    emit(f"Quelle: {target}", 0, len(raw_files))
    emit(f"Ziel:   {output_dir}", 0, len(raw_files))

    workdir = Path(tempfile.mkdtemp(prefix="spacedrop_work_"))
    try:
        items, seen_arch, dups, bad_arch, expanded, aidx = [], {}, [], [], [0], [0]
        def handle(fp: Path, rel: Path, group, depth: int):
            if is_archive(fp) and depth < MAX_ARCHIVE_DEPTH:
                if group is None:
                    try: dig = sha256_of(fp)
                    except OSError as e: bad_arch.append((fp, rel, f"Lesefehler: {e}")); return
                    if dig in seen_arch: dups.append((str(rel), f"Duplikat von `{seen_arch[dig]}`")); counts["skip"] += 1; return
                    seen_arch[dig] = str(rel)
                aidx[0] += 1
                res = extract_archive_safe(fp, workdir / f"a{aidx[0]}", MAX_ARCHIVE_BYTES - expanded[0])
                expanded[0] += res.get("expanded_bytes", 0)
                if res["ok"]:
                    emit(f"Entpackt: {rel} ({len(res['members'])} Dateien)")
                    cg = group or (rel.parts[0] if len(rel.parts) > 1 else rel.stem)
                    for m in res["members"]: handle(Path(m["file"]), rel / m["name"], cg, depth + 1)
                    return
                bad_arch.append((fp, rel, res.get("error", "Archiv nicht entpackbar"))); return
            items.append((fp, rel, group))
        for fp in raw_files: handle(fp, fp.relative_to(input_dir), None, 0)

        used_orig, originals, rows = set(), [], {"ok": [], "hint": [], "skip": [], "error": []}
        for r, why in dups: rows["skip"].append(f"| `{r}` | - | {why} |")
        for fp, rel, err in bad_arch:
            oname, okc = copy_original_verified(fp, rel, orig_dir, used_orig)
            if okc: originals.append((str(rel), oname)); counts["hint"] += 1; rows["hint"].append(f"| `{rel}` | `Originale/{oname}` | {err} - Original beigelegt |")
            else: counts["error"] += 1; rows["error"].append(f"| `{rel}` | - | {err} (Originalkopie fehlgeschlagen) |")

        tot = len(items)
        counts["total"] = tot + len(bad_arch) + len(dups)
        groups, img_hash, images_kept, seen_grp, missing_items = defaultdict(list), {}, [], {}, []
        for idx, (fp, rel, group) in enumerate(items, 1):
            emit("", idx - 1, tot, str(rel))
            gname = group or (rel.parts[0] if len(rel.parts) > 1 else rel.stem)
            try: dig = sha256_of(fp)
            except OSError as e: counts["error"] += 1; rows["error"].append(f"| `{rel}` | - | Lesefehler: {e} |"); continue
            if (gname, dig) in seen_grp:
                counts["skip"] += 1; rows["skip"].append(f"| `{rel}` | - | Identisch mit `{seen_grp[(gname, dig)]}` |"); continue
            seen_grp[(gname, dig)] = str(rel)
            wdir = workdir / f"w{idx}"; wdir.mkdir()
            txt_out = wdir / "out.md"
            res = run_worker({"path": str(fp), "rel": str(rel), "image_dir": str(image_dir), "text_out": str(txt_out), "img_hash": img_hash}, wdir, PDF_TIMEOUT if fp.suffix.lower() == ".pdf" else FILE_TIMEOUT)
            img_hash.update(res.get("img_hash", {})); images_kept.extend(res.get("images", []))
            if res.get("missing"):
                missing_items.append((str(rel), res.get("missing_kind", ""), res.get("missing_reason", "")))
            orig_note, orig_target = "", "-"
            if res.get("keep_original"):
                oname, okc = copy_original_verified(fp, rel, orig_dir, used_orig)
                if okc: originals.append((str(rel), oname)); orig_target = f"`Originale/{oname}`"; orig_note = f" (Original: `Originale/{oname}`)"
                else: res["cat"] = "error"; orig_note = " (FEHLER: Originalkopie fehlgeschlagen)"
            cat, st = res.get("cat", "ok"), res.get("status", "OK")
            counts[cat if cat in counts else "ok"] += 1
            if res.get("has_text") and txt_out.exists():
                groups[gname].append((str(rel), st + orig_note, cat, f"# {rel}\n*Status: {st}{orig_note}*\n\n{txt_out.read_text(encoding='utf-8')}\n", bool(res.get("missing"))))
            else:
                rows[cat if cat in rows else "skip"].append(f"| `{rel}` | {orig_target} | {st} |")
            emit(f"[{idx}/{tot}] {rel} -> {st}", idx, tot, str(rel))

        written, used_md, created = [], set(), datetime.now().strftime("%Y-%m-%d %H:%M")
        for gname, entries in sorted(groups.items(), key=lambda x: x[0].lower()):
            base_md = clean_name(gname)
            missing_in_group = [e[0] for e in entries if e[4]]
            fm_missing = f"fehlende_inhalte: {len(missing_in_group)}\n" if missing_in_group else ""
            prefix = f"---\ngenerator: {APP_NAME} v{VERSION}\nquelle: {gname}\nerstellt: {created}\n{fm_missing}---\n\n"
            banner = ""
            if missing_in_group:
                banner = "> ⚠️ **Achtung: In dieser Datei fehlen Inhalte (leer oder wahrscheinlich gesperrt):** " + ", ".join(f"`{m}`" for m in missing_in_group) + "\n\n"
            chunk_limit = MAX_MD_BYTES - max(len(prefix.encode("utf-8")),
                                             len((prefix + banner).encode("utf-8")))
            parts = split_chunks("\n---\n\n".join(e[3] for e in entries), chunk_limit)
            for pi, part in enumerate(parts, 1):
                suf = f"_Teil{pi}" if len(parts) > 1 else ""
                fname, n = f"{base_md}{suf}.md", 2
                while fname.lower() in used_md or fname == "00_UEBERSICHT.md": fname, n = f"{base_md}{suf}_{n}.md", n + 1
                used_md.add(fname.lower())
                file_prefix = prefix + (banner if pi == 1 else "")
                content = file_prefix + part
                (output_dir / fname).write_text(content, encoding="utf-8")
                written.append(fname)
                if pi == 1:
                    for rel_s, st, cat, _, _m in entries: rows["hint" if cat == "hint" else "ok"].append(f"| `{rel_s}` | `{fname}` | {st} |")

        def sec(title, key): return [f"## {title}", "| Datei | Ziel | Status |", "|---|---|---|", *rows[key], ""] if rows[key] else []
        report = [f"---\ngenerator: {APP_NAME} v{VERSION}\nquelle: {target}\nerstellt: {created}\n---", f"# {APP_NAME} – Uebersicht: {target.name}", ""]
        if missing_items:
            report += [f"> ⚠️ **{len(missing_items)} Datei(en) ohne verwertbaren Inhalt (leer oder wahrscheinlich in eCampus noch gesperrt).** Nichts daraus als Kursinhalt verwenden – siehe Abschnitt unten.", ""]
        report += [f"- **Konvertiert (OK):** {counts['ok']}", f"- **Hinweise:** {counts['hint']}", f"- **Duplikate / Uebersprungen:** {counts['skip']}",
                   f"- **Fehler:** {counts['error']}", f"- **Fehlend / wahrscheinlich gesperrt:** {len(missing_items)}", f"- **Markdown-Dateien:** {len(written)}",
                   f"- **Bilder (`Bilder/`):** {len(set(x[1] for x in images_kept))}", f"- **Originale (`Originale/`):** {len(originals)}", ""]
        if missing_items:
            report += ["## ⚠️ Fehlende / wahrscheinlich gesperrte Inhalte", "| Datei | Art | Grund |", "|---|---|---|",
                       *[f"| `{r}` | {'wahrscheinlich gesperrt' if k == 'web' else 'leer'} | {why} |" for r, k, why in missing_items], ""]
        report += sec("Fehler", "error") + sec("Hinweise", "hint") + sec("Uebersprungen / Duplikate", "skip") + sec("Erfolgreich konvertiert", "ok")
        report_path = output_dir / "00_UEBERSICHT.md"
        report_path.write_text("\n".join(report), encoding="utf-8")
        if missing_items:
            emit(f"⚠️ {len(missing_items)} Datei(en) ohne Inhalt bzw. wahrscheinlich gesperrt - im Pruefbericht markiert.", tot, tot)
        emit(f"Fertig! {len(written)} Markdown-Dateien in: {output_dir}", tot, tot)
        return {"output_dir": output_dir, "report_path": report_path, "written_files": written, "counts": counts, "fallback": fallback_used, "originals": originals, "missing": missing_items}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        try: res = worker_convert(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
        except Exception as e: res = {"cat": "error", "status": f"{type(e).__name__}: {e}", "keep_original": True, "has_text": False}
        Path(sys.argv[3]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    elif len(sys.argv) > 1:
        convert_target(Path(sys.argv[1]))
    else:
        print("Usage: python spacedrop_core.py <FOLDER_OR_FILE>")
