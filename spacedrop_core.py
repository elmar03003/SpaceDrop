#!/usr/bin/env python3
"""SpaceDrop 1.0 - Drag & Drop macOS converter for Perplexity Spaces."""
import os, sys, re, io, csv, json, stat, time, zlib, gzip, bz2, lzma, shutil, signal
import hashlib, tarfile, zipfile, tempfile, subprocess, unicodedata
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
    ".py": "python", ".java": "java", ".c": "c", ".cpp": "cpp", ".h": "c", ".cs": "csharp",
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
PRPROJ_ITEM_TAGS = {"BinProjectItem", "ClipProjectItem", "MasterClip", "Sequence"}
PRPROJ_OMIT_TAGS = {
    "ProjectViewState", "ProjectViewStates", "ProjectViewState.List", "ColumnList",
    "OpaqueData", "ParamArbData", "ExportSettings.ExportedPreset.SaveAsFile",
}
PRPROJ_EFFECT_SEARCHES = (
    ("Ultra Key", ("Ultra Key", "Ultra-Key")),
    ("Warp Stabilizer", ("Warp Stabilizer", "Warp-Stabilisierung", "Warp Stabilisierung")),
    ("Lumetri", ("Lumetri", "Belichtung")),
    ("Cross Dissolve", ("Cross Dissolve", "Weiche Blende", "AE_Impact_Dissolve")),
    ("Dip to Black/White", ("Dip to", "Abblenden", "Aufblenden")),
    ("Remix", ("Remix", "Neu mischen")),
    ("Essential Sound", ("Essential Sound", "Sprache verbessern", "Enhance Speech")),
    ("Gaussian Blur", ("Gaussian", "Gaußscher", "Gausscher")),
    ("DeNoise", ("DeNoise", "Rauschen")),
    ("Scale/Motion", ("AE.ADBE Motion", "Bewegung")),
    ("Fade", ("Custom Fade", "Benutzerdefiniertes Ausblenden", "Constant Power", "Konstante Leistung")),
)
PRPROJ_EXPORT_PARAMS = (
    "ADBEVideoWidth", "ADBEVideoHeight", "ADBEVideoFPS", "ADBEVideoCodec",
    "ADBEVideoQuality", "ADBEAudioRatePerSecond", "ADBEAudioBitrate",
)
PRPROJ_NAME_MAP = (
    ("weiche blende", "Cross Dissolve"),
    ("ae_impact_dissolve", "Cross Dissolve"),
    ("ae.adbe motion", "Motion"),
    ("bewegung", "Motion"),
    ("konstante leistung", "Constant Power"),
    ("ultra-key", "Ultra Key"),
    ("ultra key", "Ultra Key"),
    ("unscharf maskieren", "Unsharp Mask"),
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
        return number if abs(number) <= 9e16 else None
    except (TypeError, ValueError):
        return None


def _prproj_fmt_number(value, decimals=3):
    return f"{value:.{decimals}f}".rstrip("0").rstrip(".")


def _prproj_fps(value):
    ticks = _prproj_number(value)
    if ticks is None or ticks == 0:
        return None
    return f"{_prproj_fmt_number(PRPROJ_TICKS_PER_SECOND / ticks)} fps"


def _prproj_seconds(value):
    ticks = _prproj_number(value)
    if ticks is None:
        return None
    return f"{ticks / PRPROJ_TICKS_PER_SECOND:.2f} s"


def _prproj_frame_size(value):
    values = re.findall(r"[-+]?\d+(?:\.\d+)?", str(value or ""))
    try:
        numbers = [float(v) for v in values]
        if len(numbers) == 4:
            width, height = numbers[2] - numbers[0], numbers[3] - numbers[1]
        elif len(numbers) == 2:
            width, height = numbers
        else:
            return None
        return f"{_prproj_fmt_number(width)} x {_prproj_fmt_number(height)}"
    except (ValueError, OverflowError):
        return None


def _prproj_name_looks_like_file(value):
    return "/" in value or "\\" in value or bool(re.search(r"\.[A-Za-z0-9]{1,8}$", value))


def _prproj_build_index(source):
    source.seek(0)
    by_id, by_uid = {}, {}
    tag_counts = Counter()
    track_tags = Counter()
    all_names = set()
    stored_text = 0
    object_count = 0
    element_stack = []
    active = []
    for event, elem in ET.iterparse(source, events=("start", "end")):
        tag = _prproj_local_name(elem.tag)
        if event == "start":
            element_stack.append(tag)
            attrs = elem.attrib
            if tag.endswith("TrackItem") or tag.endswith("TransitionItem"):
                track_tags[tag] += 1
            if "ObjectID" in attrs or "ObjectUID" in attrs:
                active.append({
                    "tag": tag, "object_id": attrs.get("ObjectID"),
                    "object_uid": attrs.get("ObjectUID"), "index": attrs.get("Index", ""),
                    "values": [], "children": [], "refs": [],
                    "name": "", "clip_name": "", "_depth": len(element_stack),
                    "keyframe_count": 0,
                })
            for record in active:
                if tag == "Keyframe":
                    record["keyframe_count"] += 1
                for attr in ("ObjectRef", "ObjectURef"):
                    if attrs.get(attr):
                        record["refs"].append((tag, attr, attrs[attr]))
            continue

        value = (elem.text or "").strip()
        depth = len(element_stack)
        for record in active:
            if depth == record["_depth"] + 1 and not value:
                record["children"].append((tag, ""))
            if value and stored_text < 50_000_000:
                short = value[:2048]
                amount = len(short.encode("utf-8"))
                if stored_text + amount <= 50_000_000:
                    record["values"].append((tag, short))
                    stored_text += amount
                    if depth == record["_depth"] + 1:
                        record["children"].append((tag, short))
                    if tag == "Name" and not record["name"]:
                        record["name"] = short
                    elif tag == "ClipName" and not record["clip_name"]:
                        record["clip_name"] = short
        if active and active[-1].get("tag") == tag and active[-1].get("_depth") == depth:
            record = active.pop()
            object_count += 1
            record.pop("_depth", None)
            record["name"] = record["name"] or record["clip_name"]
            for value_tag, text in record["values"]:
                if value_tag in {"Name", "ClipName", "MatchName", "DisplayName"} and text:
                    all_names.add(text)
            tag_counts[tag] += 1
            if record["object_id"]:
                by_id[record["object_id"]] = record
            if record["object_uid"]:
                by_uid[record["object_uid"]] = record
        elem.clear()
        element_stack.pop()
    return {
        "by_id": by_id, "by_uid": by_uid, "tag_counts": tag_counts,
        "track_tags": track_tags, "all_names": all_names,
        "object_count": object_count, "stored_text": stored_text,
    }


def _prproj_lookup(index, ref_type, value):
    return (index["by_id"] if ref_type == "ObjectRef" else index["by_uid"]).get(value)


def _prproj_record_refs(record):
    return record.get("refs", ())


def _prproj_linked(root, index, max_depth=12):
    records, visited, unresolved = [], set(), 0

    def visit(record, depth):
        nonlocal unresolved
        if record is None or depth > max_depth:
            return
        identity = record.get("object_id") or record.get("object_uid") or id(record)
        if identity in visited:
            return
        visited.add(identity)
        records.append(record)
        for _, ref_type, value in _prproj_record_refs(record):
            target = _prproj_lookup(index, ref_type, value)
            if target is None:
                unresolved += 1
            else:
                visit(target, depth + 1)

    visit(root, 0)
    return records, unresolved


def _prproj_record_values(record, tag):
    return [value for value_tag, value in record.get("values", ()) if value_tag == tag and value]


def _prproj_record_first(record, tag):
    values = _prproj_record_values(record, tag)
    return values[0] if values else ""


def _prproj_mapped_name(value):
    folded = value.casefold()
    for alias, english in PRPROJ_NAME_MAP:
        if alias in folded:
            return english
    if "belichtung" in folded:
        return "Lumetri Color (Belichtung)"
    return value


def _prproj_timeline(index):
    sequences = [record for record in index["by_id"].values() if record["tag"] == "Sequence"]
    sequences.extend(record for uid, record in index["by_uid"].items()
                     if record["tag"] == "Sequence" and record not in sequences)
    lines = []
    for seq_no, sequence in enumerate(sequences, 1):
        title = sequence.get("name") or f"Sequenz {seq_no}"
        linked, _ = _prproj_linked(sequence, index)
        seq_values = list(sequence.get("values", ()))
        for record in linked:
            if record is not sequence:
                seq_values.extend(record.get("values", ()))
        rates = [value for tag, value in seq_values if tag in {"MediaFrameRate", "FrameRate"}]
        fps = None
        for rate in rates:
            try:
                ticks = float(rate)
                if ticks and abs(ticks) <= 9e16:
                    fps = PRPROJ_TICKS_PER_SECOND / ticks
                    break
            except (TypeError, ValueError, OverflowError):
                continue
        frames = []
        width = height = None
        for tag, value in seq_values:
            if tag in {"FrameRect", "VideoFrameRect", "FrameSize"}:
                size = _prproj_frame_size(value)
                if size:
                    frames.append(size)
            elif tag in {"FrameWidth", "Width"} and width is None:
                width = _prproj_number(value)
            elif tag in {"FrameHeight", "Height"} and height is None:
                height = _prproj_number(value)
        for record in linked:
            values = record.get("values", ())
            name = next((value for tag, value in values if tag == "Name"), "")
            current = next((value for tag, value in values if tag == "CurrentValue"), "")
            if name == "_ Sequence Width" and width is None:
                width = _prproj_number(current)
            elif name == "_ Sequence Height" and height is None:
                height = _prproj_number(current)
        if width is not None and height is not None:
            frames.insert(0, f"{_prproj_fmt_number(width)} x {_prproj_fmt_number(height)}")

        track_records = [record for record in linked
                         if record["tag"].endswith("Track") or "TrackGroup" in record["tag"]]
        item_records = [record for record in linked
                        if record["tag"].endswith("TrackItem") or record["tag"].endswith("TransitionItem")]
        tracks = []
        for track in track_records:
            contents, _ = _prproj_linked(track, index)
            track_items = [record for record in contents if record["tag"].endswith("TrackItem")
                           or record["tag"].endswith("TransitionItem")]
            if track_items:
                tracks.append((track, track_items))
        if not tracks and item_records:
            tracks = [(None, item_records)]

        lines.append(f"- **{title}**")
        lines.append(f"  - Bildgroesse: {next(iter(dict.fromkeys(frames)), 'Bildgroesse nicht gefunden')}")
        if fps:
            lines.append(f"  - Bildrate: {_prproj_fmt_number(fps)} fps")
        max_end = None
        for track_number, (track, items) in enumerate(tracks, 1):
            track_tag = track["tag"] if track else "Track"
            lower_tag = track_tag.casefold()
            item_tags = [item["tag"].casefold() for item in items]
            kind = ("Video" if "video" in lower_tag or any("video" in tag for tag in item_tags)
                    else "Audio" if "audio" in lower_tag or any("audio" in tag for tag in item_tags)
                    else "Track")
            track_index = track.get("index") if track else ""
            if not track_index and track:
                track_index = next((value for tag, value in track.get("values", ()) if tag == "Index"), "")
            suffix = f" {track_index}" if track_index else f" {track_number}"
            lines.append(f"  - {kind}-Track{suffix}")
            for item in items:
                item_linked, _ = _prproj_linked(item, index)
                name = ""
                media = ""
                for candidate in item_linked:
                    if candidate["tag"] == "ClipLoggingInfo" and candidate.get("clip_name"):
                        name = candidate["clip_name"]
                    if candidate["tag"] in {"SubClip", "MasterClip", "ClipProjectItem"} and not name:
                        name = candidate.get("name", "")
                    for value_tag, value in candidate.get("values", ()):
                        if value_tag in {"FilePath", "ActualMediaFilePath", "RelativePath"} and value:
                            media = value
                name = name or media
                raw_ref = next(((ref_type, value) for _, ref_type, value in item.get("refs", ())), None)
                raw_description = (f"raw {raw_ref[0]}={raw_ref[1]}" if raw_ref else "unaufgeloest")
                item_line = f"    - {item['tag']}: {name or raw_description}"
                for time_tag in ("Start", "End", "InPoint", "OutPoint"):
                    raw = _prproj_record_first(item, time_tag)
                    seconds = _prproj_seconds(raw)
                    if not seconds:
                        continue
                    item_line += f" | {time_tag}: {seconds}"
                    number = _prproj_number(raw)
                    if fps and number is not None:
                        seconds_value = number / PRPROJ_TICKS_PER_SECOND
                        minute, rem = divmod(seconds_value, 60)
                        whole = int(rem)
                        frame = int((rem - whole) * fps)
                        item_line += f" ({int(minute):02d}:{whole:02d}.{frame:02d})"
                    if time_tag == "End" and number is not None:
                        end_seconds = number / PRPROJ_TICKS_PER_SECOND
                        max_end = end_seconds if max_end is None else max(max_end, end_seconds)
                components = []
                for candidate in item_linked:
                    if candidate["tag"].endswith("Component") and not candidate["tag"].endswith("ComponentParam"):
                        label = (_prproj_record_first(candidate, "MatchName")
                                 or _prproj_record_first(candidate, "DisplayName")
                                 or _prproj_record_first(candidate, "Name"))
                        if not label:
                            continue
                        component_name = _prproj_mapped_name(label)
                        component_text = component_name
                        component_links, _ = _prproj_linked(candidate, index)
                        params = [part for part in component_links
                                  if part["tag"] in {"VideoComponentParam", "AudioComponentParam"}
                                  or part["tag"].endswith("ComponentParam")]
                        parameter_text = []
                        for param in params:
                            param_name = _prproj_record_first(param, "Name")
                            current = _prproj_record_first(param, "CurrentValue")
                            keyframe_count = param.get("keyframe_count", 0)
                            defaults = (_prproj_record_first(param, "DefaultValue")
                                        or _prproj_record_first(param, "StartValue")
                                        or _prproj_record_first(param, "Default"))
                            if keyframe_count:
                                times = [_prproj_seconds(value) for tag, value in param.get("values", ())
                                         if tag == "Time" and _prproj_seconds(value)]
                                detail = f"{keyframe_count} Keyframes"
                                if times:
                                    detail += f" ({times[0]} bis {times[-1]})"
                            elif current and (not defaults or current != defaults):
                                detail = current
                            else:
                                continue
                            parameter_text.append(f"{param_name or param['tag']}: {detail}")
                        if parameter_text:
                            component_text += " (" + ", ".join(parameter_text) + ")"
                        components.append(component_text)
                if components:
                    item_line += " | Komponenten: " + " -> ".join(components)
                lines.append(item_line)
        if max_end is not None:
            lines.append(f"  - Dauer: {max_end:.2f} s")
    return "\n".join(lines)


def _prproj_diagnostic(index, tag_counts):
    lines = ["## Struktur-Diagnose", "", "### TrackItem-Schema"]
    all_records, seen = [], set()
    for record in list(index["by_id"].values()) + list(index["by_uid"].values()):
        if id(record) not in seen:
            seen.add(id(record))
            all_records.append(record)
    samples = [record for record in all_records if record["tag"] == "Sequence"][:3]
    samples.extend([record for record in all_records
                    if record["tag"].endswith("TrackItem")][:3])
    for record in samples:
        lines.append(f"- {record['tag']}: " + ", ".join(
            f"{tag}={value[:60]}" for tag, value in record.get("children", ())
        ))
    lines.extend(("", "### TrackItem-Tags"))
    lines.extend(f"- {tag}: {count}" for tag, count in sorted(index["track_tags"].items()))
    unresolved = 0
    for record in all_records:
        for _, ref_type, value in record.get("refs", ()):
            if _prproj_lookup(index, ref_type, value) is None:
                unresolved += 1
    lines.extend(("", f"- Objekte indiziert: {index['object_count']}",
                  f"- Ungeloeste Referenzen: {unresolved}", "", "### Tag-Statistik (Top 60)"))
    lines.extend(f"- {tag}: {count}" for tag, count in tag_counts.most_common(60))
    return "\n".join(lines)


def _prproj_summary(source):
    item_names = []
    media_values = []
    media_rates = []
    sequences = []
    component_names = Counter()
    match_display_names = Counter()
    all_names = set()
    all_name_occurrences = Counter()
    tag_counts = Counter()
    preset_text = []
    stack = []
    sequence_stack = []

    source.seek(0)
    for event, elem in ET.iterparse(source, events=("start", "end")):
        tag = _prproj_local_name(elem.tag)
        if event == "start":
            if not any(_prproj_is_omitted_tag(parent) for parent in stack) and not _prproj_is_omitted_tag(tag):
                tag_counts[tag] += 1
            stack.append(tag)
            if tag == "Sequence":
                sequence_stack.append({"name": "", "frames": [], "rates": [], "times": []})
            continue

        value = (elem.text or "").strip()
        parent = stack[-2] if len(stack) > 1 else ""
        current_sequence = sequence_stack[-1] if sequence_stack else None
        if tag == "Name" and value:
            all_names.add(value)
            all_name_occurrences[value] += 1
            if parent in PRPROJ_ITEM_TAGS:
                item_names.append((parent, value))
            if parent == "Sequence" and current_sequence is not None:
                current_sequence["name"] = value
            if parent == "SubClip":
                media_values.append(value)
            if parent in {"VideoComponentParam", "AudioComponentParam"}:
                component_names[value] += 1
        elif tag in {"ActualMediaFilePath", "FilePath", "RelativePath", "Title"} and value:
            if _prproj_name_looks_like_file(value):
                media_values.append(value)
        elif tag == "ClipName" and value and "ClipLoggingInfo" in stack[:-1]:
            media_values.append(value)
            all_names.add(value)
            all_name_occurrences[value] += 1
        elif tag in {"MatchName", "DisplayName"} and value:
            match_display_names[value] += 1
            all_names.add(value)
            all_name_occurrences[value] += 1
        elif tag in {"MediaFrameRate", "FrameRate"} and value:
            fps = _prproj_fps(value)
            if fps:
                media_rates.append(fps)
                if current_sequence is not None:
                    current_sequence["rates"].append(fps)
        elif tag in {"FrameRect", "VideoFrameRect"} and current_sequence is not None:
            size = _prproj_frame_size(value)
            if size:
                current_sequence["frames"].append((tag, size))
        elif tag in {"OriginalDuration", "InPoint", "OutPoint"} and current_sequence is not None:
            seconds = _prproj_seconds(value)
            if seconds:
                current_sequence["times"].append((tag, seconds))
        elif tag in {"Start", "End"} and current_sequence is not None and any(
            item.endswith("TrackItem") for item in stack[:-1]
        ):
            seconds = _prproj_seconds(value)
            if seconds:
                current_sequence["times"].append((tag, seconds))
        elif tag == "ExportSettings.ExportedPreset.SaveAsFile" and value:
            preset_text.append(value)

        if tag == "Sequence" and sequence_stack:
            sequences.append(sequence_stack.pop())
        elem.clear()
        stack.pop()

    sections = []
    index = None
    index_error = None
    try:
        index = _prproj_build_index(source)
        all_names.update(index["all_names"])
    except Exception as error:
        index_error = error

    if item_names:
        try:
            media_by_name = {}
            if index is not None:
                for record in list(index["by_id"].values()) + list(index["by_uid"].values()):
                    if record["tag"] != "MasterClip":
                        continue
                    linked, _ = _prproj_linked(record, index)
                    for candidate in linked:
                        for value_tag, value in candidate.get("values", ()):
                            if value_tag in {"ActualMediaFilePath", "FilePath", "RelativePath"} and value:
                                media_by_name[record.get("name", "")] = value
                                break
                        if record.get("name", "") in media_by_name:
                            break
            item_names = [
                (tag, f"{name} — {media_by_name[name]}" if tag == "MasterClip" and name in media_by_name else name)
                for tag, name in item_names
            ]
            item_names = list(dict.fromkeys(item_names))
            sections.append("## Projekt-Struktur\n\n" + "\n".join(
                f"- {tag}: {name}" for tag, name in item_names
            ))
        except Exception as error:
            sections.append(f"## Projekt-Struktur\n\nAbschnitt Projekt-Struktur nicht auswertbar: {error}")
    media_unique = list(dict.fromkeys(media_values))
    if media_unique or media_rates:
        lines = [f"- {value}" for value in media_unique]
        lines.extend(f"- MediaFrameRate: {rate}" for rate in dict.fromkeys(media_rates))
        sections.append("## Medien\n\n" + "\n".join(lines))
    if sequences:
        lines = []
        for sequence_index, sequence in enumerate(sequences, 1):
            title = sequence["name"] or f"Sequenz {sequence_index}"
            lines.append(f"- **{title}**")
            lines.extend(f"  - {tag}: {size}" for tag, size in dict.fromkeys(sequence["frames"]))
            lines.extend(f"  - Bildrate: {rate}" for rate in dict.fromkeys(sequence["rates"]))
            lines.extend(f"  - {tag}: {seconds}" for tag, seconds in sequence["times"])
        sections.append("## Sequenzen\n\n" + "\n".join(lines))

    if sequences:
        try:
            if index is None:
                raise RuntimeError(index_error or "keine Sequenzobjekte indiziert")
            timeline = _prproj_timeline(index)
            if not timeline:
                raise RuntimeError("keine Sequenzobjekte indiziert")
            sections.append("## Timeline (aufgeloest)\n\n" + timeline)
        except Exception as error:
            sections.append(f"## Timeline (aufgeloest)\n\nAbschnitt Timeline nicht auswertbar: {error}")

    try:
        lines = []
        if component_names:
            lines.append("Komponenten:")
            lines.extend(f"- {name} x{count}" for name, count in sorted(component_names.items()))
        if match_display_names:
            lines.append("MatchName / DisplayName:")
            lines.extend(f"- {name} x{count}" for name, count in sorted(match_display_names.items()))
        lines.extend(("", "| Effekt | Ergebnis | Fundstellen |", "|---|---|---|"))
        for effect, aliases in PRPROJ_EFFECT_SEARCHES:
            def matches(name):
                folded = name.casefold()
                if effect == "Dip to Black/White":
                    return ("dip to" in folded or
                            (("abblenden" in folded or "aufblenden" in folded)
                             and ("schwarz" in folded or "weiss" in folded or "weiß" in folded)))
                return any(alias.casefold() in folded for alias in aliases)
            found_count = sum(count for name, count in all_name_occurrences.items() if matches(name))
            lines.append(f"| {effect} | {'Gefunden' if found_count else 'Nicht gefunden'} | {found_count} |")
        sections.append("## Effekte und Komponenten\n\n" + "\n".join(lines).strip())
    except Exception as error:
        sections.append(f"## Effekte und Komponenten\n\nAbschnitt Effekte und Komponenten nicht auswertbar: {error}")

    if preset_text:
        try:
            preset_lines = _prproj_export_summary(preset_text[0])
            if preset_lines:
                sections.append("## Export-Preset (eingebettet)\n\n" + "\n".join(
                    f"- {line}" for line in preset_lines
                ))
        except Exception as error:
            sections.append(f"## Export-Preset (eingebettet)\n\nAbschnitt Export-Preset nicht auswertbar: {error}")
    if tag_counts:
        sections.append("## Tag-Statistik (Top 60)\n\n" + "\n".join(
            f"- {tag}: {count}" for tag, count in tag_counts.most_common(60)
        ))
    if index is not None:
        try:
            sections.append(_prproj_diagnostic(index, tag_counts))
        except Exception as error:
            sections.append(f"## Struktur-Diagnose\n\nAbschnitt Struktur-Diagnose nicht auswertbar: {error}")
    elif index_error is not None:
        sections.append(f"## Struktur-Diagnose\n\nAbschnitt Struktur-Diagnose nicht auswertbar: {index_error}")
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
    return text


def _prproj_xml_block(text, truncated, filtered=True):
    text = re.sub(r">\s*<", ">\n\n<", text)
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
        try:
            with gzip.open(path, "rb") as source:
                while total < MAX_PRPROJ_PARSE_BYTES:
                    chunk = source.read(min(1024 * 1024, MAX_PRPROJ_PARSE_BYTES - total))
                    if not chunk:
                        break
                    expanded.write(chunk)
                    total += len(chunk)
        except (EOFError, OSError, zlib.error):
            gzip_error = True

        try:
            if gzip_error:
                raise OSError("Unvollstaendiger gzip-Datenstrom")
            summary = _prproj_summary(expanded)
            expanded.seek(0)
            raw_text = expanded.read().decode("utf-8", errors="replace")
            filtered = _prproj_filter_xml(raw_text)
            filtered_bytes = filtered.encode("utf-8")
            truncated = len(filtered_bytes) > MAX_PRPROJ_XML_BYTES
            appendix = filtered_bytes[:MAX_PRPROJ_XML_BYTES].decode("utf-8", errors="replace")
            xml_block = _prproj_xml_block(appendix, truncated)
            content = (summary + "\n\n" if summary else "") + xml_block
            status = "OK (Premiere-Projekt, Zusammenfassung + XML"
            if truncated:
                status += ", gekuerzt"
            return content, status + ")", "ok"
        except (ET.ParseError, EOFError, OSError, zlib.error):
            expanded.seek(0)
            raw = expanded.read(MAX_PRPROJ_XML_BYTES + 1)
            truncated = len(raw) > MAX_PRPROJ_XML_BYTES
            text = raw[:MAX_PRPROJ_XML_BYTES].decode("utf-8", errors="replace")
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
    if len(text.encode("utf-8")) <= limit: return [text]
    parts, cur, size = [], [], 0
    paragraphs = []
    for para in text.split("\n\n"):
        if len(para.encode("utf-8")) <= limit:
            paragraphs.append(para)
            continue
        piece, piece_size = [], 0
        for char in para:
            char_size = len(char.encode("utf-8"))
            if piece_size + char_size > limit and piece:
                paragraphs.append("".join(piece))
                piece, piece_size = [], 0
            piece.append(char)
            piece_size += char_size
        if piece:
            paragraphs.append("".join(piece))
    for para in paragraphs:
        b = len(para.encode("utf-8")) + (2 if cur else 0)
        if size + b > limit and cur:
            parts.append("\n\n".join(cur)); cur, size = [], 0
            b = len(para.encode("utf-8"))
        cur.append(para); size += b
    if cur: parts.append("\n\n".join(cur))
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
            parts = split_chunks("\n---\n\n".join(e[3] for e in entries))
            base_md = clean_name(gname)
            missing_in_group = [e[0] for e in entries if e[4]]
            fm_missing = f"fehlende_inhalte: {len(missing_in_group)}\n" if missing_in_group else ""
            for pi, part in enumerate(parts, 1):
                suf = f"_Teil{pi}" if len(parts) > 1 else ""
                fname, n = f"{base_md}{suf}.md", 2
                while fname.lower() in used_md or fname == "00_UEBERSICHT.md": fname, n = f"{base_md}{suf}_{n}.md", n + 1
                used_md.add(fname.lower())
                banner = ""
                if missing_in_group and pi == 1:
                    banner = "> ⚠️ **Achtung: In dieser Datei fehlen Inhalte (leer oder wahrscheinlich gesperrt):** " + ", ".join(f"`{m}`" for m in missing_in_group) + "\n\n"
                (output_dir / fname).write_text(f"---\ngenerator: {APP_NAME} v{VERSION}\nquelle: {gname}\nerstellt: {created}\n{fm_missing}---\n\n" + banner + part, encoding="utf-8")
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
