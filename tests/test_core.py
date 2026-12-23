import os, pathlib, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from recordcore.core import *

class T(unittest.TestCase):
    def test_scenes_switch_transition(self):
        p = Project(); self.assertEqual(p.current.name, "主场景")
        info = p.switch("讲解场景", "fade", 500)
        self.assertEqual((p.current.name, info["transition_ms"]), ("讲解场景", 500))
        with self.assertRaises(ValueError): p.switch("主场景", "spin")
        with self.assertRaises(KeyError): p.switch("不存在")
    def test_sources(self):
        p = Project(); s = p.current.add_source("text", "标题", "hi")
        self.assertEqual(p.current.sources[-1].value, "hi")
        p.current.remove_source(s.id)
        with self.assertRaises(ValueError): p.current.add_source("camera")
    def test_project_roundtrip(self):
        p = Project(); p.switch("讲解场景")
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "p.json"); p.save(f)
            self.assertEqual(Project.load(f).current.name, "讲解场景")
    def test_settings_validation(self):
        Settings(1920, 1080, 30, 6000, "mp4")
        for bad in [lambda: Settings(1919,1080), lambda: Settings(1920,1080,0),
                    lambda: Settings(1920,1080,30,10), lambda: Settings(1920,1080,30,6000,"avi")]:
            with self.assertRaises(ValueError): bad()
    def test_record_command_platforms(self):
        st = Settings(1280, 720, 30, 4000, "mp4", ":99")
        linux = build_record_command(st, "o.mp4", 5, "linux")
        self.assertIn("x11grab", linux); self.assertIn(":99", linux); self.assertIn("4000k", linux)
        self.assertIn("gdigrab", build_record_command(st, "o.mp4", 5, "windows"))
        self.assertIn("avfoundation", build_record_command(st, "o.mp4", 5, "darwin"))
        self.assertIn("-frames:v", build_screenshot_command(st, "o.png", "linux"))
    def test_rtmp_masked_and_validated(self):
        st = Settings()
        cmd = build_rtmp_command(st, "rtmp://live.example.com/app", "SECRETKEY123", "linux")
        shown = mask_secret(" ".join(cmd), "SECRETKEY123")
        self.assertNotIn("SECRETKEY123", shown); self.assertIn("***", shown); self.assertIn("flv", cmd)
        with self.assertRaises(ValueError): build_rtmp_command(st, "http://x", "k", "linux")
        with self.assertRaises(ValueError): build_rtmp_command(st, "rtmp://x", "", "linux")
    def test_list_and_delete_guard(self):
        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, "a.mp4"), "wb").write(b"1234")
            open(os.path.join(td, "b.txt"), "w").write("x")
            self.assertEqual([r["name"] for r in list_recordings(td)], ["a.mp4"])
            with self.assertRaises(PermissionError): delete_recording(td, "a.mp4")
            with self.assertRaises(ValueError): delete_recording(td, "../a.mp4", confirm=True)
            delete_recording(td, "a.mp4", confirm=True)
            self.assertEqual(list_recordings(td), [])
    def test_detect_ffmpeg_shape(self):
        d = detect_ffmpeg(); self.assertIn("found", d); self.assertIn("hint", d)
if __name__ == "__main__": unittest.main()

class T11(unittest.TestCase):
    def test_region_validation_and_platforms(self):
        r = Region.parse("100,50,1280,720"); self.assertEqual((r.x, r.w), (100, 1280))
        for bad in ("0,0,1279,720", "-1,0,640,480", "0,0,640", "0,0,32,32"):
            with self.assertRaises(ValueError): Region.parse(bad)
        st = Settings(region=r, display=":99")
        self.assertEqual((st.width, st.height), (1280, 720))
        linux = build_record_command(st, "o.mp4", 5, "linux")
        self.assertIn(":99+100,50", linux); self.assertIn("1280x720", linux)
        win = build_record_command(st, "o.mp4", 5, "windows")
        self.assertIn("-offset_x", win); self.assertEqual(win[win.index("-offset_y") + 1], "50")
        mac = build_record_plan(st, "o.mp4", 5, "darwin")
        self.assertIn("crop=1280:720:100:50", mac["filter_complex"])
        self.assertTrue(any("crop" in w for w in mac["warnings"]))
        self.assertIn("crop=1280:720:100:50",
                      " ".join(build_screenshot_command(st, "o.png", "darwin")))
    def test_filter_complex_pip_watermark_text(self):
        st = Settings(1280, 720)
        plan = build_composite_plan(st, "o.mp4", 3,
            pip=PipOverlay("cam.mp4", 320, 180, "bottom-right", border=4),
            watermark=Watermark("logo.png", 160, "top-right", opacity=0.5),
            texts=[TextOverlay("你好:小狗's 100%")])
        fc = plan["filter_complex"]
        self.assertIn("scale=320:180,pad=328:188:4:4:color=white", fc)
        self.assertIn("overlay=W-w-20:H-h-20", fc)
        self.assertIn("colorchannelmixer=aa=0.5", fc); self.assertIn("overlay=W-w-20:20", fc)
        self.assertIn("drawtext=", fc); self.assertIn(r"你好\:小狗\'s 100\%", fc)
        self.assertIn("-stream_loop", plan["cmd"]); self.assertIn("-loop", plan["cmd"])
        with self.assertRaises(ValueError): PipOverlay("x.mp4", 321, 180)
        with self.assertRaises(ValueError): Watermark("x.png", opacity=2)
        with self.assertRaises(ValueError): TextOverlay("  ")
    def test_text_font_missing_degrades_with_warning(self):
        plan = build_composite_plan(Settings(640, 480), "o.mp4", 2,
            texts=[TextOverlay("hi", fontfile="/no/such/font.ttf")])
        self.assertNotIn("drawtext", plan["filter_complex"] or "")
        self.assertTrue(any("降级跳过" in w for w in plan["warnings"]))
    def test_presets_builtin_custom_and_alias(self):
        names = [p["name"] for p in list_presets()]
        for n in ("hd", "smooth", "small", "vertical", "tutorial"): self.assertIn(n, names)
        v = settings_from_preset("竖屏"); self.assertEqual((v.width, v.height), (1080, 1920))
        small = settings_from_preset("small", fps=30)  # 覆盖单项
        self.assertEqual((small.fps, small.bitrate_kbps), (30, 1500))
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "presets.json")
            save_custom_preset(f, "我的课", {"width": 1600, "height": 900, "fps": 25,
                "bitrate_kbps": 3000, "fmt": "mp4", "stream_key": "SECRETKEY123"})
            raw = pathlib.Path(f).read_text(encoding="utf-8")
            self.assertNotIn("SECRETKEY123", raw)  # 白名单：密钥进不了预设文件
            self.assertEqual(settings_from_preset("我的课", f).fps, 25)
            with self.assertRaises(ValueError): save_custom_preset(f, "hd", {"width": 640, "height": 480})
        with self.assertRaises(KeyError): get_preset("不存在")
    def test_audio_commands_and_warnings(self):
        st = Settings(1280, 720)
        none = build_record_plan(st, "o.mp4", 5, "linux", audio=AudioOptions("none"))
        self.assertIn("-an", none["cmd"]); self.assertEqual(none["warnings"], [])
        mic = build_record_plan(st, "o.mp4", 5, "linux", audio=AudioOptions("mic"))
        self.assertIn("pulse", mic["cmd"]); self.assertIn("aac", mic["cmd"])
        self.assertTrue(any("未真机验证" in w for w in mic["warnings"]))
        mix = build_record_plan(st, "o.mp4", 5, "linux",
                                audio=AudioOptions("mix", mic_gain=0.5))
        self.assertIn("amix=inputs=2", mix["filter_complex"])
        self.assertIn("volume=0.5", mix["filter_complex"])
        win = build_record_command(st, "o.mp4", 5, "windows", audio=AudioOptions("system"))
        self.assertIn("audio=Stereo Mix", win)
        mac = build_record_command(st, "o.mp4", 5, "darwin", audio=AudioOptions("mic"))
        self.assertIn(":0", mac)
        with self.assertRaises(ValueError): AudioOptions("loud")
        with self.assertRaises(ValueError): AudioOptions("mic", mic_gain=3)
    def test_segment_and_duration_cap(self):
        st = Settings(1280, 720)
        plan = build_record_plan(st, "rec.mp4", 3600, "linux", segment_seconds=600)
        cmd = plan["cmd"]
        self.assertEqual(plan["output"], "rec_%03d.mp4")
        self.assertIn("segment", cmd); self.assertEqual(cmd[cmd.index("-segment_time") + 1], "600.0")
        self.assertEqual(cmd[cmd.index("-t") + 1], "3600.0")
        keep = build_record_plan(st, "rec_%02d.mkv", None, "linux", segment_seconds=60)
        self.assertEqual(keep["output"], "rec_%02d.mkv")
        with self.assertRaises(ValueError):
            build_record_plan(st, "o.mp4", 0, "linux")
        with self.assertRaises(ValueError):
            build_rtmp_plan(st, "rtmp://x/app", "k", "linux", segment_seconds=60)
    def test_stats_estimate(self):
        self.assertEqual(estimate_size_bytes(8000, 10), 10_000_000)
        self.assertEqual(format_duration(3661), "01:01:01")
        ticks = iter([100.0, 100.0])
        s = RecordingSession(8000, 0, max_seconds=60, clock=lambda: next(ticks))
        st = s.stats(now=130.0)
        self.assertEqual(st["elapsed"], "00:00:30"); self.assertTrue(st["size_is_estimate"])
        self.assertEqual(st["remaining_seconds"], 30.0)
    def test_scene_to_overlays(self):
        p = Project(); sc = p.current
        sc.add_source("image", "logo", "logo.png"); sc.add_source("text", "t", "标题")
        wm, tx = scene_to_overlays(sc)
        self.assertEqual([w.path for w in wm], ["logo.png"])
        self.assertEqual([t.text for t in tx], ["标题"])
    def test_rtmp_key_never_in_saved_files(self):
        p = Project()
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "p.json"); p.save(f)
            self.assertNotIn("SECRETKEY123", pathlib.Path(f).read_text(encoding="utf-8"))
            plan = build_rtmp_plan(Settings(), "rtmp://live.example.com/app",
                                   "SECRETKEY123", "linux",
                                   texts=[TextOverlay("直播中")])
            self.assertIn("drawtext=", plan["filter_complex"])
            shown = mask_secret(" ".join(plan["cmd"]), "SECRETKEY123")
            self.assertNotIn("SECRETKEY123", shown)
    def test_encoder_choices(self):
        cmd = build_record_command(Settings(1280, 720, encoder="libx265",
                                            x264_preset="slow"), "o.mkv", 5, "linux")
        self.assertIn("libx265", cmd); self.assertIn("slow", cmd)
        with self.assertRaises(ValueError): Settings(encoder="nvenc_fake")

class T12(unittest.TestCase):
    def test_timecode(self):
        self.assertEqual(parse_timecode("90"), 90.0)
        self.assertEqual(parse_timecode("01:30"), 90.0)
        self.assertEqual(parse_timecode("1:02:03.5"), 3723.5)
        with self.assertRaises(ValueError): parse_timecode("abc")
    def test_gif_trim_audio_thumb_commands(self):
        g = build_gif_command("in.mp4", "o.gif", start=2, duration=3, fps=10, width=480)
        self.assertIn("palettegen", " ".join(g)); self.assertIn("paletteuse", " ".join(g))
        with self.assertRaises(ValueError): build_gif_command("in.mp4", "o.mp4")
        tr = build_trim_command("in.mp4", "o.mp4", start="00:10", end="00:25")
        self.assertIn("copy", tr); self.assertIn("15.0", tr)
        tr2 = build_trim_command("in.mp4", "o.mp4", duration=5, reencode=True)
        self.assertIn("libx264", tr2)
        with self.assertRaises(ValueError): build_trim_command("in.mp4", "o.mp4", start=10, end=5)
        self.assertIn("libmp3lame", build_extract_audio_command("in.mp4", "o.mp3"))
        with self.assertRaises(ValueError): build_extract_audio_command("in.mp4", "o.flac")
        th = build_thumbnail_command("in.mp4", "t.png", at="00:03")
        self.assertIn("scale=640:-2", th)
    def test_parse_probe(self):
        info = parse_probe({"format": {"duration": "12.5", "size": "999", "format_name": "mov,mp4"},
            "streams": [{"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720},
                        {"codec_type": "audio", "codec_name": "aac", "sample_rate": "44100"}]})
        self.assertEqual(info["duration_seconds"], 12.5)
        self.assertEqual(info["video"]["width"], 1280); self.assertEqual(info["audio"]["codec"], "aac")
    def test_postprocess_real_gif_thumb_probe(self):
        import shutil, subprocess
        if not shutil.which("ffmpeg"): self.skipTest("无 ffmpeg，录后处理未真跑")
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src.mp4")
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i",
                            "testsrc2=size=320x240:rate=10", "-f", "lavfi", "-i",
                            "sine=frequency=440", "-t", "2", "-c:v", "libx264",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", src],
                           capture_output=True, check=True)
            gif = run_postprocess(build_gif_command(src, os.path.join(td, "o.gif"), duration=1, width=240),
                                  os.path.join(td, "o.gif"), "gif")
            self.assertEqual(open(gif, "rb").read(6)[:4], b"GIF8")
            th = run_postprocess(build_thumbnail_command(src, os.path.join(td, "t.png"), at=0.5, width=160),
                                 os.path.join(td, "t.png"), "thumb")
            self.assertTrue(open(th, "rb").read(8).startswith(b"\x89PNG"))
            au = run_postprocess(build_extract_audio_command(src, os.path.join(td, "o.mp3")),
                                 os.path.join(td, "o.mp3"), "audio")
            self.assertGreater(os.path.getsize(au), 500)
            info = probe_media(src)
            self.assertEqual(info["video"]["width"], 320); self.assertGreater(info["duration_seconds"], 1)
