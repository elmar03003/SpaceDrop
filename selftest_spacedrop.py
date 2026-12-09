#!/usr/bin/env python3
import gzip, io, os, sys, shutil, zipfile, tempfile
from pathlib import Path
import spacedrop_core as sd

def main():
    tmp = Path(tempfile.mkdtemp(prefix="spacedrop_test_"))
    try:
        src = tmp / "Course_Test"
        src.mkdir()
        (src / "index.html").write_text("<!doctype html><html><body><h1>Hello</h1></body></html>", encoding="utf-8")
        (src / "empty.css").write_text("", encoding="utf-8")
        (src / ".DS_Store").write_bytes(b"\x00\x01")
        (src / "font.woff2").write_bytes(b"\x00\x01\x02\x03")
        (src / "broken.zip").write_bytes(b"not a zip")
        (src / "Locked.php").write_text("<!DOCTYPE html><html><head><title>Code Challenge 06 - Fertiger Code | eCampus</title></head><body><h1>Dieser Inhalt ist noch nicht verf\u00fcgbar</h1></body></html>", encoding="utf-8")
        (src / "real.php").write_text("<?php echo 'hi'; ?>", encoding="utf-8")
        (src / "page.html").write_text("<!doctype html><html><head><title>My Page</title></head><body><p>Login</p></body></html>", encoding="utf-8")
        (src / "__init__.py").write_text("", encoding="utf-8")
        with gzip.open(src / "Test.prproj", "wb") as f:
            f.write(b"<PremiereData><Clip/></PremiereData>")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("style.css", "body{color:teal}")
            z.writestr("__MACOSX/._style.css", "junk")
            z.writestr("../evil.txt", "blocked")
        (src / "Code.zip").write_bytes(buf.getvalue())
        (src / "Code(1).zip").write_bytes(buf.getvalue())

        res = sd.convert_target(src, progress_cb=lambda e: None)
        out = res["output_dir"]
        assert out.parent.resolve() == tmp.resolve() and out.name == "Course_Test_Space"
        assert (out / "00_UEBERSICHT.md").exists() and (out / "Code.md").exists()
        assert (out / "Originale" / "font.woff2").read_bytes() == b"\x00\x01\x02\x03"
        assert (out / "Originale" / "broken.zip").read_bytes() == b"not a zip"
        assert (out / "Test.md").exists()
        premiere = (out / "Test.md").read_text(encoding="utf-8")
        assert "<PremiereData>" in premiere and "INHALT FEHLT" not in premiere
        assert (out / "Originale" / "Test.prproj").exists()
        assert not (out / "Originale" / "index.html").exists()
        assert not any(".DS_Store" in str(p) or "._" in p.name for p in out.rglob("*"))
        locked = (out / "Locked.md").read_text(encoding="utf-8")
        assert "INHALT FEHLT" in locked and "wahrscheinlich gesperrt" in locked
        assert (out / "Originale" / "Locked.php").exists()
        assert "INHALT FEHLT" in (out / "empty.md").read_text(encoding="utf-8")
        for ok_md in ("real.md", "page.md", "init.md", "index.md", "Code.md"):
            assert "INHALT FEHLT" not in (out / ok_md).read_text(encoding="utf-8"), ok_md
        assert len(res["missing"]) == 2, res["missing"]
        assert "Fehlende / wahrscheinlich gesperrte Inhalte" in (out / "00_UEBERSICHT.md").read_text(encoding="utf-8")
        print("SpaceDrop selftest OK:", res["counts"], "missing:", len(res["missing"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    main()
