<div align="center">

# SpaceDrop

**Chaos-Ordner vom eCampus / Moodle reinziehen → sauberen Ordner für deinen Perplexity Space bekommen.**

*Native macOS Drag-&-Drop-App · 100 % lokal · Apple Vision OCR · SHA-256-geprüfte Originale*

[English](README.md) · [Deutsch](README.de.md) · [Live-Seite](https://elmar03003.github.io/SpaceDrop/)

<br/>

<img src="assets/spacedrop-preview.svg" alt="SpaceDrop macOS App Vorschau" width="760"/>

</div>

---

## Warum SpaceDrop?

Wer **Perplexity Spaces** fürs Studium nutzt, kennt das Problem nach einem eCampus- oder Moodle-Massendownload:

- **Verschachtelte ZIP-Archive** mit HTML/CSS/JS-Code, Bildern und macOS-Müll (`__MACOSX`, `.DS_Store`), die ein Space nicht selbst entpackt.
- **Vorlesungsfolien (PDF)**, bei denen Code-Beispiele und Diagramme als Screenshots eingebettet sind — für normale Textextraktion unsichtbar.
- **Figma-Dateien (`.fig`), Schriftarten & Binärdateien**, die beim Upload abgelehnt oder ignoriert werden.
- **Duplikate** wie `Flexbox.zip` und `Flexbox(1).zip`, die deinen Kontext unnötig aufblähen.

**SpaceDrop** löst das mit einem einzigen Drag & Drop: Archive werden sicher entpackt, Dokumente in sauberes Markdown mit Tabellen und lokaler Apple-Vision-OCR verwandelt, Duplikate gefiltert und alle nicht konvertierbaren Dateien unverändert (SHA-256-geprüft) in `Originale/` beigelegt — damit **nichts verloren geht**.

---

## Vorher vs. Nachher

| Roher eCampus- / Moodle-Download | SpaceDrop-Export (`<Ordner>_Space/`) |
|---|---|
| Verschachtelte `.zip`, `.tar.gz`, doppelte `(1).zip` | Rekursiv entpackt, sauber in je eine `.md`-Datei gebündelt |
| `.DS_Store`, `__MACOSX/._*`, doppelte Bilder | Automatisch gefiltert & dedupliziert |
| Folien mit eingebetteten Code-Screenshots | Textlayer + lokale Apple-Vision-OCR + Tabellen |
| Adobe-Premiere-Pro-Dateien (`.prproj`) | Vollständiger lesbarer Projekte-Export (aufgelöste Timeline, Clips, Effekte inkl. deutscher Namen, Export-Preset, verlustfreies gefiltertes XML in Teilen); vollständiges Original in `Originale/` |
| `.fig`, `.woff2`, kaputte/verschlüsselte Dateien | Unverändert & SHA-256-geprüft in `Originale/` |
| Hänger bei großen oder kaputten Dateien | Isolierte Worker-Prozesse mit festem Zeitlimit |
| Manuelles Aufräumen nach dem Upload | 1-Klick-Button **„Hochgeladen → Löschen“** (ab in den Papierkorb) |

---

## Installation auf dem Mac (1 Befehl)

Öffne das **Terminal** und führe aus:

```bash
curl -fsSL https://raw.githubusercontent.com/elmar03003/SpaceDrop/main/install.sh | zsh
```

Der Installer:
1. Legt eine eigene Python-Umgebung unter `~/Library/Application Support/SpaceDrop/venv` an (kein `sudo`, kein Eingriff ins System-Python).
2. Führt einen automatischen Selbsttest auf deinem Mac aus.
3. Erstellt **`~/Applications/SpaceDrop.app`** und startet die App direkt.

> **Voraussetzung:** macOS (Apple Silicon oder Intel) mit Python 3 (`python3`).

---

## Deinstallieren

Ein Befehl im **Terminal**:

```bash
curl -fsSL https://raw.githubusercontent.com/elmar03003/SpaceDrop/main/uninstall.sh | zsh
```

Oder manuell:

```bash
pkill -f spacedrop_gui.py
rm -rf "$HOME/Applications/SpaceDrop.app"
rm -rf "$HOME/Library/Application Support/SpaceDrop"
rm -f "$HOME/Library/Logs/SpaceDrop.log"
```

Ist SpaceDrop im Dock angepinnt, zieh das Icon einfach heraus. Deine erzeugten `*_Space`-Exportordner und deine Original-Kursdateien werden **nicht** angefasst — lösche sie bei Bedarf selbst.

---

## So funktioniert's in 3 Schritten

1. **Reinziehen:** Zieh deinen heruntergeladenen eCampus-Ordner (oder einzelne Dateien) in **SpaceDrop**.
2. **Hochladen:** Lade den entstandenen Ordner `<Ordnername>_Space` komplett in deinen **Perplexity Space** hoch.
3. **Aufräumen:** Klick in **SpaceDrop** auf **„Hochgeladen → Löschen“** — der temporäre Export-Ordner wandert in den Papierkorb, deine Originale bleiben unberührt.

### Aufbau von `<Ordnername>_Space/`

```text
MeinKurs_Space/
├── 00_UEBERSICHT.md   # Prüfbericht (OK, Hinweise, Duplikate, Originale)
├── VO_01.md           # Sauberes Markdown + Tabellen + Screenshot-OCR
├── Challenge_05.md    # Entpackter ZIP-Code sauber in einer Datei
├── Bilder/            # Deduplizierte Bilder zum Mitsenden
└── Originale/         # SHA-256-geprüfte Originale für nicht konvertierbare Dateien
```

---

## Datenschutz, Sicherheit & ehrliche Grenzen

- **100 % lokal:** Keine Cloud, keine Telemetrie, kein automatischer Upload. OCR läuft nativ über Apple Vision auf deinem Mac.
- **Sicherer Archiv-Umgang:** Blockiert Zip-Slip (`../`), Archiv-Symlinks und Entpack-Bomben.
- **Ehrliche Grenzen:** OCR bei winzigen Screenshots und komplexen Zwei-Spalten-Folien ist Best-Effort. SpaceDrop erfindet keine Inhalte dazu — prüfe `00_UEBERSICHT.md` auf Hinweise und kontrolliere `Originale/` vor dem Hochladen privater Dateien.

## Lizenz

MIT — siehe [LICENSE](LICENSE).
