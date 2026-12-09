#!/usr/bin/env python3
import gzip, io, os, sys, shutil, zipfile, tempfile, time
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
        premiere_xml = """<PremiereData Version="3">
  <ProjectViewState><ColumnList><NameColumn>UI noise</NameColumn></ColumnList></ProjectViewState>
  <Project>
    <BinProjectItem ObjectID="bin" ClassID="bin-class" Version="1"><Name>01_Rohmaterial</Name></BinProjectItem>
    <ClipProjectItem ObjectID="clip-item" ClassID="clip-class" Version="1"><Name>Greenscreen</Name></ClipProjectItem>
    <ClipLoggingInfo ObjectID="logging"><ClipName>Grafik</ClipName><MediaFrameRate>10160640000</MediaFrameRate></ClipLoggingInfo>
    <Sequence ObjectID="seq" ClassID="sequence-class" Version="1">
      <Name>Hauptsequenz</Name><FrameRect>0,0,1920,1080</FrameRect><MediaFrameRate>10160640000</MediaFrameRate>
      <VideoTracks><Track ObjectRef="video-track"/></VideoTracks>
      <AudioTracks><Track ObjectRef="audio-track"/></AudioTracks>
      <WidthParameter ObjectRef="seq-width"/><HeightParameter ObjectRef="seq-height"/>
    </Sequence>
    <Track ObjectID="video-track" ClassID="track-class" Version="1"><VideoTrackItems><Item ObjectRef="video-item"/><Item ObjectRef="bad-item"/></VideoTrackItems></Track>
    <Track ObjectID="audio-track"><AudioTrackItems><Item ObjectRef="audio-item"/></AudioTrackItems></Track>
    <VideoClipTrackItem ObjectID="video-item" ClassID="item-class" Version="1">
      <Start>0</Start><End>1270080000000</End><InPoint>0</InPoint><OutPoint>1270080000000</OutPoint>
      <Clip ObjectRef="video-clip"/><ComponentChain ObjectRef="video-chain"/>
    </VideoClipTrackItem>
    <VideoClipTrackItem ObjectID="bad-item"><Start>0</Start><End>254016000000</End><Clip ObjectRef="missing-object"/></VideoClipTrackItem>
    <AudioClipTrackItem ObjectID="audio-item"><Start>0</Start><End>1270080000000</End><Clip ObjectURef="audio-master-uid"/><ComponentChain ObjectRef="audio-component"/></AudioClipTrackItem>
    <VideoClip ObjectID="video-clip"><Source ObjectRef="video-subclip"/></VideoClip>
    <SubClip ObjectID="video-subclip"><MasterClip ObjectURef="video-master-uid"/><Name>Regen.mp4</Name></SubClip>
    <MasterClip ObjectID="video-master" ObjectUID="video-master-uid"><Name>Regen.mp4</Name><VideoMediaSource ObjectRef="video-media"/></MasterClip>
    <VideoMediaSource ObjectID="video-media"><Media ObjectURef="media-uid"/><OriginalDuration>1270080000000</OriginalDuration></VideoMediaSource>
    <Media ObjectID="media" ObjectUID="media-uid"><FilePath>/Media/Regen.mp4</FilePath></Media>
    <MasterClip ObjectID="audio-master" ObjectUID="audio-master-uid"><Name>Could Be Fun (Full Version).wav</Name></MasterClip>
    <ComponentChain ObjectID="video-chain"><Component ObjectRef="ultra-key"/><Component ObjectRef="dissolve"/></ComponentChain>
    <Component ObjectID="ultra-key"><MatchName>AE.ADBE Ultra Key</MatchName><DisplayName>Ultra-Key</DisplayName></Component>
    <Component ObjectID="dissolve"><MatchName>AE.AE_Impact_Dissolve</MatchName><DisplayName>Weiche Blende</DisplayName></Component>
    <Component ObjectID="audio-component"><DisplayName>Lumetri-Farbe</DisplayName><Parameter ObjectRef="exposure"/></Component>
    <AudioComponentParam ObjectID="exposure"><Name>Belichtung</Name><CurrentValue>0.5</CurrentValue><DefaultValue>0</DefaultValue></AudioComponentParam>
    <VideoComponentParam ObjectID="seq-width"><Name>_ Sequence Width</Name><CurrentValue>1920</CurrentValue></VideoComponentParam>
    <VideoComponentParam ObjectID="seq-height"><Name>_ Sequence Height</Name><CurrentValue>1080</CurrentValue></VideoComponentParam>
    <VideoComponentParam ObjectID="legacy-effect"><Name>Ultra Key</Name></VideoComponentParam>
    <OpaqueData Encoding="base64">AAAA</OpaqueData>
    <ExportSettings.ExportedPreset.SaveAsFile>&lt;AMEPreset&gt;&lt;ExporterParam&gt;&lt;ParamIdentifier&gt;ADBEVideoWidth&lt;/ParamIdentifier&gt;&lt;ParamValue&gt;1920&lt;/ParamValue&gt;&lt;/ExporterParam&gt;&lt;ExporterParam&gt;&lt;ParamIdentifier&gt;ADBEVideoHeight&lt;/ParamIdentifier&gt;&lt;ParamValue&gt;1080&lt;/ParamValue&gt;&lt;/ExporterParam&gt;&lt;ExporterParam&gt;&lt;ParamIdentifier&gt;ADBEVideoFPS&lt;/ParamIdentifier&gt;&lt;ParamValue&gt;10160640000&lt;/ParamValue&gt;&lt;/ExporterParam&gt;&lt;/AMEPreset&gt;</ExportSettings.ExportedPreset.SaveAsFile>
  </Project>
</PremiereData>"""
        with gzip.open(src / "Test.prproj", "wb") as f:
            f.write(premiere_xml.encode("utf-8"))
        _, premiere_status, premiere_category = sd.process_prproj(src / "Test.prproj")
        assert premiere_status == "OK (Premiere-Projekt, Zusammenfassung + XML)"
        assert premiere_category == "ok"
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
        assert "01_Rohmaterial" in premiere and "Greenscreen" in premiere
        assert "Could Be Fun (Full Version).wav" in premiere and "Grafik" in premiere
        assert "25 fps" in premiere and "1920" in premiere
        assert "## Sequenzen" in premiere and "Hauptsequenz" in premiere
        assert "Ultra Key" in premiere and "Gefunden" in premiere
        assert "NameColumn" not in premiere and "AAAA" not in premiere
        assert "## Timeline (aufgeloest)" in premiere
        assert "Regen.mp4" in premiere and "5.00 s" in premiere
        assert "Cross Dissolve" in premiere and "Belichtung" in premiere
        assert "1920" in premiere and "1080" in premiere and "25 fps" in premiere
        assert "raw ObjectRef=missing-object" in premiere
        assert "ClassID=" not in premiere
        assert "## XML (gefiltert, vollstaendig)" in premiere
        timeline = premiere.split("## Timeline (aufgeloest)", 1)[1].split("## Effekte und Komponenten", 1)[0]
        assert "Ultra Key" in timeline and "Cross Dissolve" in timeline
        assert "Video-Track" in timeline and "Audio-Track" in timeline
        assert "| Cross Dissolve | Gefunden |" in premiere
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

        broken_dir = tmp / "Broken_Test"
        broken_dir.mkdir()
        broken_path = broken_dir / "Broken.prproj"
        broken_path.write_bytes(b"\x1f\x8b\x08\x00")
        broken_output = broken_dir / "Broken.md"
        broken_result = sd.worker_convert({
            "path": str(broken_path),
            "image_dir": str(broken_dir),
            "rel": "Broken.prproj",
            "text_out": str(broken_output),
            "img_hash": {},
        })
        assert broken_result["cat"] == "hint"
        assert broken_result["status"] == "OK (Premiere-Projekt, XML, Fallback)"
        assert broken_output.exists()

        large_path = src / "Large.prproj"
        filler = "x" * 5000
        large_xml = "<PremiereData>" + "".join(
            f'<Component ObjectID="filler-{i}"><Name>Filler</Name><Payload>{filler}</Payload></Component>'
            for i in range(2000)
        ) + "</PremiereData>"
        with gzip.open(large_path, "wb") as f:
            f.write(large_xml.encode("utf-8"))
        started = time.monotonic()
        large_content, _, _ = sd.process_prproj(large_path)
        elapsed = time.monotonic() - started
        assert len(large_xml) >= 10_000_000
        assert large_content and elapsed < 20, elapsed
        large_parts = sd.split_chunks(large_content)
        assert all(len(part.encode("utf-8")) <= sd.MAX_MD_BYTES for part in large_parts)
        assert sum(part.count("<Name>Filler</Name>") for part in large_parts) == 2000
        print("SpaceDrop selftest OK:", res["counts"], "missing:", len(res["missing"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    main()
