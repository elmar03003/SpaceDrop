#!/usr/bin/env python3
"""SpaceDrop GUI - Native macOS AppKit Drag & Drop window."""
import sys, traceback, threading, subprocess
from pathlib import Path
import objc, AppKit
from PyObjCTools import AppHelper
from Foundation import NSObject, NSMakeRect, NSURL, NSAttributedString, NSFileManager
from AppKit import (
    NSApplication, NSWindow, NSView, NSTextField, NSButton, NSProgressIndicator, NSScrollView, NSTextView,
    NSColor, NSFont, NSOpenPanel, NSImage, NSImageView, NSAlert, NSMenu, NSMenuItem, NSVisualEffectView,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import spacedrop_core as core

LOG_FILE = Path.home() / "Library" / "Logs" / "SpaceDrop.log"
ICON_PATH = Path.home() / "Library" / "Application Support" / "SpaceDrop" / "icon.png"
W, H = 680, 800
INTERNAL_NAMES = {"spacedrop_core.py", "spacedrop_gui.py", "selftest_spacedrop.py"}


def is_internal(path):
    try: rp = Path(str(path)).expanduser().resolve()
    except Exception: return False
    if rp.name in INTERNAL_NAMES or rp.name.startswith("spacedrop"):
        return True
    return "SpaceDrop" in rp.parts or rp.suffix == ".app" or rp == Path(__file__).resolve()


def const(name, default):
    return getattr(AppKit, name, default)


def label(text, x, top, w, h, size=13.0, bold=False, color=None, center=False, wrap=False):
    tf = NSTextField.wrappingLabelWithString_(text) if wrap else NSTextField.labelWithString_(text)
    tf.setFrame_(NSMakeRect(x, H - top - h, w, h))
    tf.setFont_(NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size))
    tf.setTextColor_(color or NSColor.labelColor())
    if center: tf.setAlignment_(1)
    return tf


def symbol(name, size):
    try:
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
        if img is None: return None
        cfg = AppKit.NSImageSymbolConfiguration.configurationWithPointSize_weight_(size, 0.0)
        return img.imageWithSymbolConfiguration_(cfg) or img
    except Exception:
        return None


def load_app_icon():
    if ICON_PATH.exists():
        img = NSImage.alloc().initWithContentsOfFile_(str(ICON_PATH))
        if img is not None:
            return img
    return None


class DropZoneView(NSView):
    @objc.python_method
    def configure(self, callback):
        self.callback, self.highlight = callback, False
        self.registerForDraggedTypes_([const("NSPasteboardTypeFileURL", "public.file-url"), "NSFilenamesPboardType"])
        self.setWantsLayer_(True)
        self.restyle()

    @objc.python_method
    def restyle(self):
        layer = self.layer()
        if layer is None: return
        layer.setCornerRadius_(18.0)
        layer.setBorderWidth_(2.0)
        if self.highlight:
            layer.setBorderColor_(NSColor.systemTealColor().CGColor())
            layer.setBackgroundColor_(NSColor.systemTealColor().colorWithAlphaComponent_(0.18).CGColor())
        else:
            layer.setBorderColor_(NSColor.tertiaryLabelColor().CGColor())
            layer.setBackgroundColor_(NSColor.controlBackgroundColor().colorWithAlphaComponent_(0.55).CGColor())

    def draggingEntered_(self, sender):
        self.highlight = True; self.restyle(); return 1

    def draggingExited_(self, sender):
        self.highlight = False; self.restyle()

    def prepareForDragOperation_(self, sender):
        return True

    def performDragOperation_(self, sender):
        self.highlight = False; self.restyle()
        pb = sender.draggingPasteboard()
        paths = []
        try:
            urls = pb.readObjectsForClasses_options_([NSURL], {const("NSPasteboardURLReadingFileURLsOnlyKey", "NSPasteboardURLReadingFileURLsOnlyKey"): True})
            paths = [str(u.path()) for u in (urls or [])]
        except Exception:
            pass
        if not paths:
            try: paths = [str(p) for p in (pb.propertyListForType_("NSFilenamesPboardType") or [])]
            except Exception: paths = []
        if paths:
            self.callback(paths); return True
        return False


class AppController(NSObject):
    @objc.python_method
    def setup(self):
        self.busy, self.last_output, self.last_report, self.card_values = False, None, None, {}
        self.build_ui()
        return self

    @objc.python_method
    def card(self, parent, x, key, title, color):
        w, h, top = 148, 74, 396
        box = NSView.alloc().initWithFrame_(NSMakeRect(x, H - top - h, w, h))
        box.setWantsLayer_(True); box.layer().setCornerRadius_(14.0)
        box.layer().setBackgroundColor_(NSColor.controlBackgroundColor().colorWithAlphaComponent_(0.6).CGColor())
        num = NSTextField.labelWithString_("0")
        num.setFrame_(NSMakeRect(0, 28, w, 36)); num.setFont_(NSFont.boldSystemFontOfSize_(28)); num.setTextColor_(color); num.setAlignment_(1)
        cap = NSTextField.labelWithString_(title)
        cap.setFrame_(NSMakeRect(0, 8, w, 18)); cap.setFont_(NSFont.systemFontOfSize_(11.5)); cap.setTextColor_(NSColor.secondaryLabelColor()); cap.setAlignment_(1)
        box.addSubview_(num); box.addSubview_(cap); parent.addSubview_(box)
        self.card_values[key] = num

    @objc.python_method
    def button(self, parent, title, x, top, w, action, primary=False, enabled=True):
        b = NSButton.alloc().initWithFrame_(NSMakeRect(x, H - top - 34, w, 34))
        b.setTitle_(title); b.setBezelStyle_(const("NSBezelStyleRounded", 1)); b.setTarget_(self); b.setAction_(action); b.setEnabled_(enabled)
        if primary: b.setKeyEquivalent_("\r")
        parent.addSubview_(b); return b

    @objc.python_method
    def build_ui(self):
        style = const("NSWindowStyleMaskTitled", 1) | const("NSWindowStyleMaskClosable", 2) | const("NSWindowStyleMaskMiniaturizable", 4)
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(NSMakeRect(0, 0, W, H), style, 2, False)
        self.window.setTitle_("SpaceDrop"); self.window.center()
        root = NSVisualEffectView.alloc().initWithFrame_(NSMakeRect(0, 0, W, H))
        root.setMaterial_(21); root.setBlendingMode_(0); root.setState_(1)
        self.window.setContentView_(root)

        icon = NSImageView.alloc().initWithFrame_(NSMakeRect(26, H - 74, 48, 48))
        app_img = load_app_icon()
        if app_img is not None:
            icon.setImage_(app_img)
        else:
            img = symbol("doc.text.magnifyingglass", 34)
            if img is not None:
                icon.setImage_(img)
                try: icon.setContentTintColor_(NSColor.systemTealColor())
                except Exception: pass
        root.addSubview_(icon)
        root.addSubview_(label("SpaceDrop", 84, 26, 540, 30, 23, True))
        root.addSubview_(label("Ordner oder Dateien reinziehen – sauberer Export für Perplexity Spaces.", 84, 58, 560, 18, 12, False, NSColor.secondaryLabelColor()))

        self.drop = DropZoneView.alloc().initWithFrame_(NSMakeRect(28, H - 262, W - 56, 170))
        self.drop.configure(self.start_paths); root.addSubview_(self.drop)
        dz_icon = NSImageView.alloc().initWithFrame_(NSMakeRect((W - 56) / 2 - 24, 96, 48, 48))
        dimg = symbol("tray.and.arrow.down", 38)
        if dimg is not None:
            dz_icon.setImage_(dimg)
            try: dz_icon.setContentTintColor_(NSColor.systemTealColor())
            except Exception: pass
        self.drop.addSubview_(dz_icon)
        t = NSTextField.labelWithString_("Hier ablegen")
        t.setFrame_(NSMakeRect(0, 58, W - 56, 28)); t.setFont_(NSFont.boldSystemFontOfSize_(18)); t.setAlignment_(1)
        self.drop.addSubview_(t)
        s = NSTextField.labelWithString_("PDF · Word · PowerPoint · Excel · ZIP/TAR · Figma · HTML/CSS/JS · Bilder (OCR)")
        s.setFrame_(NSMakeRect(0, 34, W - 56, 18)); s.setFont_(NSFont.systemFontOfSize_(12)); s.setTextColor_(NSColor.secondaryLabelColor()); s.setAlignment_(1)
        self.drop.addSubview_(s)

        self.pick_btn = self.button(root, "Auswählen …", 28, 282, 130, "chooseFolder:", primary=True)
        self.open_btn = self.button(root, "Zielordner", 166, 282, 120, "openOutput:", enabled=False)
        self.report_btn = self.button(root, "Prüfbericht", 294, 282, 120, "openReport:", enabled=False)
        self.delete_btn = self.button(root, "Hochgeladen → Löschen", 422, 282, 230, "trashOutput:", enabled=False)

        self.auto = NSButton.alloc().initWithFrame_(NSMakeRect(28, H - 350, W - 56, 22))
        self.auto.setButtonType_(const("NSButtonTypeSwitch", 3))
        self.auto.setTitle_("Zielordner nach dem Konvertieren automatisch im Finder zeigen")
        self.auto.setState_(1); root.addSubview_(self.auto)

        root.addSubview_(label("Ergebnis", 28, 370, 200, 18, 11.5, True, NSColor.secondaryLabelColor()))
        self.card(root, 28, "ok", "konvertiert", NSColor.systemGreenColor())
        self.card(root, 188, "hint", "mit Hinweis", NSColor.systemOrangeColor())
        self.card(root, 348, "skip", "übersprungen", NSColor.secondaryLabelColor())
        self.card(root, 508, "error", "Fehler", NSColor.systemRedColor())

        self.progress = NSProgressIndicator.alloc().initWithFrame_(NSMakeRect(28, H - 502, W - 56, 12))
        self.progress.setStyle_(0); self.progress.setIndeterminate_(False); self.progress.setMinValue_(0); self.progress.setMaxValue_(100)
        root.addSubview_(self.progress)
        self.status = label("Bereit.", 28, 512, W - 56, 20, 13, True); root.addSubview_(self.status)
        self.current = label("", 28, 534, W - 56, 18, 11.5, False, NSColor.secondaryLabelColor()); root.addSubview_(self.current)
        self.next_hint = label("", 28, 558, W - 56, 52, 12, False, NSColor.systemTealColor(), wrap=True); root.addSubview_(self.next_hint)

        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(28, 24, W - 56, H - 620 - 24))
        scroll.setHasVerticalScroller_(True); scroll.setBorderType_(0); scroll.setDrawsBackground_(False)
        self.log_view = NSTextView.alloc().initWithFrame_(NSMakeRect(0, 0, W - 76, 120))
        self.log_view.setEditable_(False); self.log_view.setDrawsBackground_(False); self.log_view.setTextColor_(NSColor.labelColor())
        self.log_view.setVerticallyResizable_(True); self.log_view.setAutoresizingMask_(2)
        scroll.setDocumentView_(self.log_view); root.addSubview_(scroll)
        self.log("Bereit. Lege einen Ordner oder mehrere Dateien oben ab.", dim=True)
        self.window.makeKeyAndOrderFront_(None)

    @objc.python_method
    def log(self, text, dim=False, color=None):
        try: font = NSFont.monospacedSystemFontOfSize_weight_(11.5, 0.0)
        except Exception: font = NSFont.userFixedPitchFontOfSize_(11.5)
        c = color or (NSColor.secondaryLabelColor() if dim else NSColor.labelColor())
        attrs = {const("NSForegroundColorAttributeName", "NSColor"): c, const("NSFontAttributeName", "NSFont"): font}
        self.log_view.textStorage().appendAttributedString_(NSAttributedString.alloc().initWithString_attributes_(text + "\n", attrs))
        self.log_view.scrollToEndOfDocument_(None)

    @objc.python_method
    def set_cards(self, counts):
        for k in ("ok", "hint", "skip", "error"): self.card_values[k].setStringValue_(str(counts.get(k, 0)))

    @objc.python_method
    def start_paths(self, paths):
        paths = [p for p in paths if p and Path(p).exists() and not is_internal(p)]
        if not paths or self.busy: return
        self.busy = True
        for b in (self.pick_btn, self.open_btn, self.report_btn, self.delete_btn): b.setEnabled_(False)
        self.log_view.setString_(""); self.next_hint.setStringValue_(""); self.set_cards({}); self.progress.setDoubleValue_(0)
        self.status.setStringValue_(f"Starte … ({len(paths)} Auswahl)")
        def cb(ev): AppHelper.callAfter(self.on_progress, ev)
        def worker():
            results = []
            for p in paths:
                try: results.append(core.convert_target(Path(p), progress_cb=cb))
                except Exception as e:
                    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
                    with open(LOG_FILE, "a", encoding="utf-8") as f: f.write(traceback.format_exc() + "\n")
                    results.append(e)
            AppHelper.callAfter(self.finish, results)
        threading.Thread(target=worker, daemon=True).start()

    @objc.python_method
    def on_progress(self, ev):
        if ev.get("msg"): self.log(ev["msg"], dim=ev["msg"].startswith(("Quelle", "Ziel")))
        if ev.get("tot"):
            self.progress.setDoubleValue_(100.0 * ev["cur"] / ev["tot"])
            self.status.setStringValue_(f"Konvertiere … {ev['cur']}/{ev['tot']}")
        if ev.get("current"): self.current.setStringValue_(ev["current"])
        self.set_cards(ev.get("counts", {}))

    @objc.python_method
    def finish(self, results):
        self.busy = False; self.pick_btn.setEnabled_(True)
        good = [r for r in results if isinstance(r, dict)]
        errors = [r for r in results if not isinstance(r, dict)]
        for e in errors: self.log("FEHLER: " + str(e), color=NSColor.systemRedColor())
        if errors and not good:
            self.status.setStringValue_("Nicht konvertiert"); self.current.setStringValue_("")
            alert = NSAlert.alloc().init(); alert.setMessageText_("Das konnte nicht konvertiert werden")
            alert.setInformativeText_("\n".join(str(e) for e in errors)[:900]); alert.runModal(); return
        total = {k: sum(r["counts"].get(k, 0) for r in good) for k in ("ok", "hint", "skip", "error")}
        self.set_cards(total); self.progress.setDoubleValue_(100); self.current.setStringValue_("")
        self.last_output, self.last_report = good[-1]["output_dir"], good[-1]["report_path"]
        for b in (self.open_btn, self.report_btn, self.delete_btn): b.setEnabled_(True)
        self.status.setStringValue_(f"Fertig · {sum(len(r['written_files']) for r in good)} Markdown-Dateien")
        self.next_hint.setStringValue_("Nächster Schritt: den kompletten _Space-Ordner in deinen Perplexity Space ziehen. Danach auf „Hochgeladen → Löschen“ klicken.")
        if self.auto.state() == 1: subprocess.run(["open", str(self.last_output)], check=False)

    def chooseFolder_(self, sender):
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(True); panel.setCanChooseDirectories_(True); panel.setAllowsMultipleSelection_(True)
        panel.setPrompt_("Konvertieren")
        if panel.runModal() == 1: self.start_paths([str(u.path()) for u in panel.URLs()])

    def openOutput_(self, sender):
        if self.last_output: subprocess.run(["open", str(self.last_output)], check=False)

    def openReport_(self, sender):
        if self.last_report: subprocess.run(["open", str(self.last_report)], check=False)

    def trashOutput_(self, sender):
        out = Path(self.last_output) if self.last_output else None
        if not out or not out.exists(): return
        marker = out / "00_UEBERSICHT.md"
        if not (out.name.endswith("_Space") and marker.exists() and "generator: SpaceDrop" in marker.read_text(encoding="utf-8", errors="ignore")[:300]):
            self.log("Sicherheitsstopp: Ordner ist kein SpaceDrop-Export.", color=NSColor.systemRedColor()); return
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Export-Ordner in den Papierkorb legen?")
        alert.setInformativeText_(f"Bereits im Perplexity Space hochgeladen?\n\n{out.name} wird in den Papierkorb verschoben. Deine Originaldateien bleiben unberührt.")
        alert.addButtonWithTitle_("In den Papierkorb"); alert.addButtonWithTitle_("Abbrechen")
        if alert.runModal() != 1000: return
        ok, _, err = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(NSURL.fileURLWithPath_(str(out)), None, None)
        if ok:
            self.log(f"In den Papierkorb verschoben: {out.name}", color=NSColor.systemGreenColor())
            self.status.setStringValue_("Export-Ordner gelöscht (im Papierkorb).")
            self.last_output = self.last_report = None
            for b in (self.open_btn, self.report_btn, self.delete_btn): b.setEnabled_(False)
        else:
            self.log(f"Konnte nicht gelöscht werden: {err}", color=NSColor.systemRedColor())

    def application_openFiles_(self, app, filenames):
        try: app.replyToOpenOrPrint_(0)
        except Exception: pass
        self.start_paths([str(f) for f in filenames if not is_internal(str(f))])

    def applicationShouldTerminateAfterLastWindowClosed_(self, app):
        return True


def main():
    app = NSApplication.sharedApplication(); app.setActivationPolicy_(0)
    app_img = load_app_icon()
    if app_img is not None:
        app.setApplicationIconImage_(app_img)
    menubar = NSMenu.alloc().init(); app_item = NSMenuItem.alloc().init(); menubar.addItem_(app_item)
    app_menu = NSMenu.alloc().init(); app_menu.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("SpaceDrop beenden", "terminate:", "q"))
    app_item.setSubmenu_(app_menu); app.setMainMenu_(menubar)
    controller = AppController.alloc().init().setup()
    app.setDelegate_(controller); app.activateIgnoringOtherApps_(True)
    args = [a for a in sys.argv[1:] if not a.startswith("-") and not a.startswith("-psn_") and Path(a).exists() and not is_internal(a)]
    if args: AppHelper.callLater(0.6, controller.start_paths, args)
    app.run()


if __name__ == "__main__":
    main()
