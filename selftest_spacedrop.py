#!/usr/bin/env python3
import gzip, io, os, sys, shutil, zipfile, tempfile, time, re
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

        audit_xml = """<PremiereData Version="3">
  <Project>
    <Sequence ObjectID="seq-a" ObjectUID="12345678-seq-a">
      <Name>Doppelt</Name><FrameRect>0,0,1920,1080</FrameRect>
      <MediaFrameRate>10160640000</MediaFrameRate>
      <TrackGroups><VideoTrackGroup ObjectRef="vg"/><AudioTrackGroup ObjectRef="ag"/></TrackGroups>
      <Markers><Marker><Name>Sequenzmarke</Name><Comment>Wichtiger Punkt</Comment><Start>254016000000</Start></Marker></Markers>
    </Sequence>
    <Sequence ObjectID="seq-b" ObjectUID="87654321-seq-b">
      <Name>Doppelt</Name><MediaFrameRate>10160640000</MediaFrameRate>
    </Sequence>
    <Sequence ObjectID="seq-c" ObjectUID="abcdef12-seq-c"/>
    <VideoTrackGroup ObjectID="vg"><Tracks><Track ObjectRef="v0"/><Track ObjectRef="v1"/></Tracks></VideoTrackGroup>
    <AudioTrackGroup ObjectID="ag"><Tracks><Track ObjectRef="a0"/><Track ObjectRef="a1"/></Tracks></AudioTrackGroup>
    <Track ObjectID="v0" Index="0"><TrackItems>
      <Item ObjectRef="v0-item"/><Item ObjectRef="clip-a"/><Item ObjectRef="transition"/><Item ObjectRef="clip-b"/>
    </TrackItems></Track>
    <Track ObjectID="v1" Index="1"><TrackItems><Item ObjectRef="v1-item"/></TrackItems></Track>
    <Track ObjectID="a0" Index="0"><TrackItems><Item ObjectRef="audio-left"/><Item ObjectRef="audio-transition"/><Item ObjectRef="a0-item"/></TrackItems></Track>
    <Track ObjectID="a1" Index="1"><TrackItems><Item ObjectRef="a1-item"/><Item ObjectRef="duration-transition"/></TrackItems></Track>
    <VideoClipTrackItem ObjectID="v0-item"><Start>381024000000</Start><End>762048000000</End><IsTimeVarying>true</IsTimeVarying><Speed>1.5</Speed><Reverse>true</Reverse><Clip ObjectRef="sub-v0"/><ComponentChain ObjectRef="video-chain"/><Sequence ObjectRef="seq-a"/></VideoClipTrackItem>
    <VideoClipTrackItem ObjectID="v1-item"><End>254016000000</End><Clip ObjectRef="sub-v1"/><Sequence ObjectRef="seq-a"/></VideoClipTrackItem>
    <VideoClipTrackItem ObjectID="clip-a"><Start>0</Start><End>508032000000</End><Clip ObjectRef="sub-a"/><Sequence ObjectRef="seq-a"/></VideoClipTrackItem>
    <VideoTransitionTrackItem ObjectID="transition"><Start>508032000000</Start><End>635040000000</End><ComponentChain ObjectRef="transition-chain"/><Sequence ObjectRef="seq-a"/></VideoTransitionTrackItem>
    <VideoClipTrackItem ObjectID="clip-b"><Start>635040000000</Start><End>1016064000000</End><Clip ObjectRef="sub-b"/><Sequence ObjectRef="seq-a"/></VideoClipTrackItem>
    <AudioClipTrackItem ObjectID="a0-item"><Start>506000000000</Start><End>762048000000</End><Clip ObjectRef="sub-audio0"/><ComponentChain ObjectRef="audio-chain"/><Sequence ObjectRef="seq-a"/></AudioClipTrackItem>
    <AudioClipTrackItem ObjectID="audio-left"><Start>0</Start><End>254016000000</End><Clip ObjectRef="sub-audio-left"/></AudioClipTrackItem>
    <AudioTransitionTrackItem ObjectID="audio-transition"><Start>254016000000</Start><End>304819200000</End><ComponentChain ObjectRef="audio-transition-chain"/></AudioTransitionTrackItem>
    <AudioTransitionTrackItem ObjectID="duration-transition"><Duration>50803200000</Duration><ComponentChain ObjectRef="audio-transition-chain"/></AudioTransitionTrackItem>
    <AudioClipTrackItem ObjectID="a1-item"><Start>0</Start><End>254016000000</End><Clip ObjectRef="sub-audio1"/><Sequence ObjectRef="seq-a"/></AudioClipTrackItem>
    <VideoClipTrackItem ObjectID="orphan"><Clip ObjectRef="missing-clip"/></VideoClipTrackItem>
    <Clip ObjectID="sub-v0"><SubClip ObjectRef="v0-sub"/></Clip>
    <Clip ObjectID="sub-v1"><SubClip ObjectRef="v1-sub"/></Clip>
    <Clip ObjectID="sub-a"><SubClip ObjectRef="a-sub"/></Clip>
    <Clip ObjectID="sub-b"><SubClip ObjectRef="b-sub"/></Clip>
    <Clip ObjectID="sub-audio0"><SubClip ObjectRef="audio0-sub"/></Clip>
    <Clip ObjectID="sub-audio1"><SubClip ObjectRef="audio1-sub"/></Clip>
    <Clip ObjectID="sub-audio-left"><SubClip ObjectRef="audio-left-sub"/></Clip>
    <SubClip ObjectID="v0-sub"><Name>Video Eins</Name><MasterClip ObjectURef="shared-master"/></SubClip>
    <SubClip ObjectID="v1-sub"><Name>Video Zwei</Name><MasterClip ObjectURef="shared-master"/></SubClip>
    <SubClip ObjectID="a-sub"><Name>Clip Links</Name><MasterClip ObjectURef="shared-master"/></SubClip>
    <SubClip ObjectID="b-sub"><Name>Clip Rechts</Name><MasterClip ObjectURef="shared-master"/></SubClip>
    <SubClip ObjectID="audio0-sub"><Name>Audio Eins</Name><MasterClip ObjectURef="shared-master"/></SubClip>
    <SubClip ObjectID="audio1-sub"><Name>Audio Zwei</Name><MasterClip ObjectURef="shared-master"/></SubClip>
    <SubClip ObjectID="audio-left-sub"><Name>Audio Links</Name><MasterClip ObjectURef="shared-master"/></SubClip>
    <MasterClip ObjectID="master" ObjectUID="shared-master"><Name>Gemeinsamer Master</Name></MasterClip>
    <ComponentChain ObjectID="transition-chain"><Component ObjectRef="dissolve"/></ComponentChain>
    <ComponentChain ObjectID="audio-chain"><Component ObjectRef="speech"/></ComponentChain>
    <ComponentChain ObjectID="audio-transition-chain"><Component ObjectRef="power"/></ComponentChain>
    <ComponentChain ObjectID="video-chain"><Component ObjectRef="ultra"/><Component ObjectRef="lumetri"/><Component ObjectRef="other"/></ComponentChain>
    <Component ObjectID="dissolve"><MatchName>AE.AE_Impact_Dissolve</MatchName><DisplayName>Weiche Blende</DisplayName><OpaqueData>Ynl0ZXM=</OpaqueData></Component>
    <Component ObjectID="ultra"><MatchName>AE.ADBE Ultra Key</MatchName><DisplayName>Ultra-Key</DisplayName></Component>
    <Component ObjectID="lumetri"><MatchName>AE.ADBE Lumetri</MatchName><DisplayName>Lumetri Color</DisplayName><Parameter ObjectRef="opacity"/></Component>
    <Component ObjectID="other"><MatchName>AE.ADBE Color And Contrast</MatchName><DisplayName>Farbe</DisplayName><Parameter ObjectRef="exposure"/></Component>
    <Component ObjectID="speech"><MatchName>Enhance Speech</MatchName><DisplayName>Sprache verbessern</DisplayName><Parameter ObjectRef="gain"/><Parameter ObjectRef="volume"/></Component>
    <Component ObjectID="power"><MatchName>AE.ADBE Constant Power</MatchName><DisplayName>Konstante Leistung</DisplayName></Component>
    <VideoComponentParam ObjectID="exposure"><Name>Belichtung</Name><CurrentValue>1</CurrentValue><DefaultValue>0</DefaultValue></VideoComponentParam>
    <VideoComponentParam ObjectID="opacity"><Name>Opacity</Name><Keyframe ObjectID="opacity-kf"/><Keyframe/><Keyframe/><Keyframe/></VideoComponentParam>
    <AudioComponentParam ObjectID="gain"><Name>Gain</Name><CurrentValue>2</CurrentValue><DefaultValue>1</DefaultValue><Keyframe><Time>0</Time></Keyframe><Keyframe><Time>1</Time></Keyframe></AudioComponentParam>
    <AudioComponentParam ObjectID="volume"><Name>Volume</Name><Keyframe/><Keyframe/><Keyframe/></AudioComponentParam>
    <AudioMediaSource ObjectID="audio-source"><MediaFrameRate>48000</MediaFrameRate><FilePath>/05_Sprachaufnahme_Rauschen/Enhance Speech V2 Sample.wav</FilePath></AudioMediaSource>
  </Project>
</PremiereData>"""
        audit_path = src / "Audit.prproj"
        with gzip.open(audit_path, "wb") as f:
            f.write(audit_xml.encode("utf-8"))
        audit_content, audit_status, _ = sd.process_prproj(audit_path)
        assert audit_status == "OK (Premiere-Projekt, Zusammenfassung + XML)"
        audit_timeline = audit_content.split("## Timeline (aufgeloest)", 1)[1].split(
            "## Effekte und Komponenten", 1
        )[0]
        seq_a_timeline = audit_timeline.split("ObjectUID 12345678", 1)[1].split(
            "ObjectUID 87654321", 1
        )[0]
        for item_line in ("VideoClipTrackItem: Video Eins", "VideoClipTrackItem: Video Zwei",
                          "AudioClipTrackItem: Audio Eins", "AudioClipTrackItem: Audio Zwei"):
            assert seq_a_timeline.count(item_line) == 1, (item_line, seq_a_timeline)
        video0 = seq_a_timeline.split("Video-Track 1 (Index 0)", 1)[1].split(
            "Video-Track 2", 1
        )[0]
        video1 = seq_a_timeline.split("Video-Track 2 (Index 1)", 1)[1].split(
            "Audio-Track", 1
        )[0]
        audio0 = seq_a_timeline.split("Audio-Track 1 (Index 0)", 1)[1].split(
            "Audio-Track 2", 1
        )[0]
        audio1 = seq_a_timeline.split("Audio-Track 2 (Index 1)", 1)[1]
        assert "Video Eins" in video0 and "Video Zwei" not in video0
        assert "Video Zwei" in video1 and "Video Eins" not in video1
        assert "Audio Eins" in audio0 and "Audio Zwei" not in audio0
        assert "Audio Zwei" in audio1 and "Audio Eins" not in audio1
        assert "zwischen Video Eins und Clip Rechts" in audit_timeline
        assert "AudioTransitionTrackItem: Constant Power [AE.ADBE Constant Power]" in audit_timeline
        assert "zwischen Audio Links und Audio Eins" in audit_timeline
        assert "Dauer: 0.20 s" in audit_timeline
        assert "Start: 0.00 s (Standard)" in audit_timeline
        assert "Gain: 2 Keyframes" in audit_timeline
        assert "Lautstaerke-Keyframes: 3" in audit_timeline
        assert "Deckkraft-Keyframes: 4" in audit_timeline
        assert "Zeitumkehrung/Time-Remapping aktiv" in audit_timeline
        assert "Geschwindigkeit: 1.5" in audit_timeline and "Rueckwaerts" in audit_timeline
        timecodes = re.findall(r"\(\d{2}:\d{2}\.(\d+)\)", audit_timeline)
        assert timecodes and all(int(frame) < 25 for frame in timecodes), timecodes
        assert "48000 fps" not in audit_content and "Audio-Samplerate: 48000 Hz" in audit_content
        assert "Lumetri | Gefunden | 1 |" in audit_content
        assert "Cross Dissolve | Gefunden | 1 | 1 |" in audit_content
        assert "Ultra Key | Gefunden | 1 |" in audit_content
        assert "Parameter 'Belichtung': 1x, Besitzer-Komponenten: Farbe und Kontrast" in audit_content
        assert "DeNoise | Nicht gefunden | 0 |" in audit_content
        assert "Hinweis: Dateien aus Sprache verbessern gefunden:" in audit_content
        assert "Farbe und Kontrast [AE.ADBE Color And Contrast]" in audit_content
        assert "ObjectUID: 12345678" in audit_content and "ObjectUID: 87654321" in audit_content
        assert "(ohne Namen, ObjectUID abcdef12)" in audit_content
        assert "### Nicht zugeordnete Items" in audit_content and "ObjectID orphan" in audit_content
        assert "Sequences: im XML: 3 | gelistet: 3" in audit_content, audit_content.split("## Vollstaendigkeits-Check", 1)[1]
        assert "VideoClipTrackItem: im XML: 5 | in Timeline gelistet: 4 | nicht zugeordnet: 1" in audit_content
        assert "AudioTransitionTrackItem: im XML: 2 | in Timeline gelistet: 2 | nicht zugeordnet: 0" in audit_content
        assert "leer" in audit_content
        assert "| OpaqueData | 1 |" in audit_content and "OpaqueData-Eltern-Tag Component: 1" in audit_content
        assert "## Marker" in audit_content and "Sequenzmarke" in audit_content
        assert "- XML-Anhang endet mit </PremiereData>: ja" in audit_content
        assert "- Durch MAX_PRPROJ_XML_BYTES gekuerzt: nein" in audit_content
        assert "Dekomprimiertes XML:" in audit_content and "Gefiltertes XML:" in audit_content
        assert "raw ObjectRef=missing-clip" not in audit_timeline
        assert "ClassID=" not in audit_content and "Version=" not in audit_content
        assert sd._prproj_fps("0") is None and sd._prproj_fps("48000") is None
        assert sd._prproj_fps("-10160640000") is None
        assert sd._prproj_number("NaN") is None and sd._prproj_seconds("1e100") is None
        assert sd._prproj_seconds("9.1e16") is None
        assert sd._prproj_mapped_name("AE.ADBE Motion") == "Motion/Bewegung"
        assert sd._prproj_mapped_name("AE.ADBE Unsharp Mask2") == "Unsharp Mask/Unscharf maskieren"
        assert sd._prproj_mapped_name("AE.ADBE Opacity") == "Opacity/Deckkraft"
        original_xml_limit = sd.MAX_PRPROJ_XML_BYTES
        try:
            sd.MAX_PRPROJ_XML_BYTES = 512
            truncated_content, truncated_status, _ = sd.process_prproj(audit_path)
        finally:
            sd.MAX_PRPROJ_XML_BYTES = original_xml_limit
        assert "gekuerzt" in truncated_status
        assert "- Durch MAX_PRPROJ_XML_BYTES gekuerzt: ja" in truncated_content
        assert "- XML-Anhang endet mit </PremiereData>: nein" in truncated_content
        appendix_xml = truncated_content.split("```xml\n", 1)[1].split("\n```", 1)[0]
        assert len(appendix_xml.encode("utf-8")) <= 512
        original_parse_limit = sd.MAX_PRPROJ_PARSE_BYTES
        try:
            sd.MAX_PRPROJ_PARSE_BYTES = 2048
            parse_limited_content, parse_limited_status, _ = sd.process_prproj(audit_path)
        finally:
            sd.MAX_PRPROJ_PARSE_BYTES = original_parse_limit
        assert "Zusammenfassung + XML" in parse_limited_status
        assert "## Vollstaendigkeits-Check" in parse_limited_content
        assert "- Dekomprimierung an MAX_PRPROJ_PARSE_BYTES abgeschnitten: ja" in parse_limited_content
        assert "Dekomprimiertes XML: mindestens 2048 Bytes" in parse_limited_content

        nongzip_path = src / "NotGzip.prproj"
        nongzip_path.write_bytes(b"<PremiereData/>")
        _, nongzip_status, nongzip_category = sd.process_prproj(nongzip_path)
        assert nongzip_status == "Kein gzip-XML (.prproj) - Original beigelegt"
        assert nongzip_category == "hint"
        malformed_path = src / "Malformed.prproj"
        with gzip.open(malformed_path, "wb") as f:
            f.write(b"<PremiereData><Project></PremiereData>")
        _, malformed_status, malformed_category = sd.process_prproj(malformed_path)
        assert malformed_status == "OK (Premiere-Projekt, XML, Fallback)"
        assert malformed_category == "hint"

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
        assert all(p.stat().st_size <= sd.MAX_MD_BYTES for p in out.rglob("*.md"))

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
        assert "".join(large_parts) == large_content
        assert sum(part.count("<Name>Filler</Name>") for part in large_parts) == 2000
        chunk_text = "Umlaut ÄÖÜ ß\n\n" + "x" * 100 + " end"
        chunk_parts = sd.split_chunks(chunk_text, 17)
        assert all(len(part.encode("utf-8")) <= 17 for part in chunk_parts)
        assert "".join(chunk_parts) == chunk_text
        print("SpaceDrop selftest OK:", res["counts"], "missing:", len(res["missing"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    main()
