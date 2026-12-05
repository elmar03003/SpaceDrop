#!/usr/bin/env python3
import io, os, sys, shutil, zipfile, tempfile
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
        assert not (out / "Originale" / "index.html").exists()
        assert not any(".DS_Store" in str(p) or "._" in p.name for p in out.rglob("*"))
        print("SpaceDrop selftest OK:", res["counts"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    main()
