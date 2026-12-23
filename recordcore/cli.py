import argparse, getpass, json, os, shlex, sys
from .core import (Project, Settings, Region, AudioOptions, PipOverlay, Watermark,
                   TextOverlay, build_record_plan, build_screenshot_command,
                   build_composite_plan, build_rtmp_plan, mask_secret, detect_ffmpeg,
                   run_record, run_composite, run_screenshot, list_recordings,
                   list_presets, save_custom_preset, settings_from_preset,
                   estimate_size_bytes, format_duration, parse_timecode,
                   build_gif_command, build_trim_command, build_extract_audio_command,
                   build_thumbnail_command, run_postprocess, probe_media, VERSION)

def _common(q):
    q.add_argument("--size", default=None, help="如 1280x720（默认 1920x1080 或预设值）")
    q.add_argument("--fps", type=int, default=None)
    q.add_argument("--bitrate", type=int, default=None)
    q.add_argument("--format", default=None)
    q.add_argument("--encoder", default=None)
    q.add_argument("--x264-preset", default=None)
    q.add_argument("--preset", default=None, help="内置 hd/smooth/small/vertical/tutorial/4k 或中文名/自定义名")
    q.add_argument("--preset-file", default="puppy-presets.json")
    q.add_argument("--region", default=None, help="区域录制 x,y,w,h（w/h 偶数）")
    q.add_argument("--display", default=os.environ.get("DISPLAY", ":0"))
    q.add_argument("--seconds", type=float, default=10, help="时长上限秒数")
    q.add_argument("--segment", type=float, default=None, help="自动分段秒数，如 600")
    q.add_argument("--audio", default="none", choices=["none", "system", "mic", "mix"],
                   help="none 静音/system 系统声/mic 麦克风/mix 混音")
    q.add_argument("--system-device", default="")
    q.add_argument("--mic-device", default="")
    q.add_argument("--pip", default=None, help="画中画第二视频/图片路径")
    q.add_argument("--pip-size", default="320x180")
    q.add_argument("--pip-pos", default="bottom-right")
    q.add_argument("--pip-border", type=int, default=2)
    q.add_argument("--watermark", default=None, help="图片水印路径（自有图片）")
    q.add_argument("--watermark-pos", default="top-right")
    q.add_argument("--text", default=None, help="文本叠加内容")
    q.add_argument("--text-pos", default="bottom-left")
    q.add_argument("--font", default="", help="drawtext 字体文件，缺失则降级跳过文本")
    q.add_argument("--output", default="record.mp4")
    q.add_argument("--server", default="")

def _settings(a):
    region = Region.parse(a.region) if getattr(a, "region", None) else None
    overrides = {"fps": a.fps, "bitrate_kbps": a.bitrate, "fmt": a.format,
                 "encoder": a.encoder, "x264_preset": a.x264_preset}
    if a.size:
        w, h = (int(x) for x in a.size.lower().split("x"))
        overrides.update(width=w, height=h)
    if a.preset:
        return settings_from_preset(a.preset, a.preset_file, display=a.display,
                                    region=region, **overrides)
    base = {"width": 1920, "height": 1080, "fps": 30, "bitrate_kbps": 6000,
            "fmt": "mp4", "encoder": "libx264", "x264_preset": "veryfast"}
    base.update({k: v for k, v in overrides.items() if v is not None})
    return Settings(display=a.display, region=region, **base)

def _plan_kw(a):
    pw, ph = (int(x) for x in a.pip_size.lower().split("x"))
    return {
        "pip": PipOverlay(a.pip, pw, ph, a.pip_pos, border=a.pip_border) if a.pip else None,
        "watermark": Watermark(a.watermark, position=a.watermark_pos) if a.watermark else None,
        "texts": [TextOverlay(a.text, position=a.text_pos, fontfile=a.font)] if a.text else [],
        "audio": AudioOptions(a.audio, a.system_device, a.mic_device),
        "segment_seconds": a.segment,
    }

def _show(plan, secret=""):
    for w in plan["warnings"]:
        print("提示：", w, file=sys.stderr)
    print(mask_secret(shlex.join(plan["cmd"]), secret))

def main(argv=None):
    p = argparse.ArgumentParser(prog="puppy-record", description="小狗录屏：场景/来源 + ffmpeg 真录制/合成/截图/推流")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("gui"); sub.add_parser("version"); sub.add_parser("check")
    d = sub.add_parser("demo"); d.add_argument("--out", default=".")
    pr = sub.add_parser("presets"); pr.add_argument("--preset-file", default="puppy-presets.json")
    ps = sub.add_parser("preset-save"); ps.add_argument("name")
    ps.add_argument("--preset-file", default="puppy-presets.json")
    ps.add_argument("--size", default="1280x720"); ps.add_argument("--fps", type=int, default=30)
    ps.add_argument("--bitrate", type=int, default=4000); ps.add_argument("--format", default="mp4")
    ps.add_argument("--encoder", default="libx264"); ps.add_argument("--x264-preset", default="veryfast")
    es = sub.add_parser("estimate")
    es.add_argument("--bitrate", type=int, default=6000); es.add_argument("--seconds", type=float, default=60)
    es.add_argument("--audio-bitrate", type=int, default=0)
    for name in ("cmd", "screenshot-cmd", "record", "screenshot", "rtmp-cmd",
                 "composite", "composite-cmd"):
        q = sub.add_parser(name); _common(q)
        if name.startswith("composite"):
            q.add_argument("--main", default=None,
                           help="主画面视频/图片；不给则用 testsrc2 测试画面")
    ls = sub.add_parser("list"); ls.add_argument("dir", nargs="?", default=".")
    for name in ("gif", "trim", "audio", "thumb", "probe"):
        q = sub.add_parser(name, help="录后处理（--dry-run 只预览命令）")
        q.add_argument("input"); q.add_argument("--output", default=None)
        q.add_argument("--dry-run", action="store_true")
        if name in ("gif", "trim"):
            q.add_argument("--start", default="0"); q.add_argument("--duration", default=None)
        if name == "gif":
            q.add_argument("--fps", type=int, default=12); q.add_argument("--width", type=int, default=640)
        if name == "trim":
            q.add_argument("--end", default=None); q.add_argument("--reencode", action="store_true")
        if name == "thumb":
            q.add_argument("--at", default="1"); q.add_argument("--width", type=int, default=640)
    a = p.parse_args(argv)
    try:
        if a.cmd in (None, "gui"):
            from .gui import run_gui; return run_gui()
        if a.cmd == "version": print(f"puppy-record {VERSION}")
        elif a.cmd == "check":
            print(json.dumps({**detect_ffmpeg(), "DISPLAY": os.environ.get("DISPLAY")}, ensure_ascii=False, indent=2))
        elif a.cmd == "demo":
            os.makedirs(a.out, exist_ok=True); proj = Project()
            proj.switch("讲解场景", "fade", 300)
            path = os.path.join(a.out, "demo.puppy-record.json"); proj.save(path)
            print("已生成", path); print(json.dumps(proj.to_dict(), ensure_ascii=False, indent=2))
        elif a.cmd == "presets":
            for x in list_presets(a.preset_file):
                print(f"{x['name']}\t{x['label']}\t{x['width']}x{x['height']}@{x['fps']} "
                      f"{x['bitrate_kbps']}kbps {x['fmt']} {x['encoder']}/{x['x264_preset']}"
                      f"{'' if x['builtin'] else '（自定义）'}")
        elif a.cmd == "preset-save":
            w, h = (int(v) for v in a.size.lower().split("x"))
            saved = save_custom_preset(a.preset_file, a.name,
                {"width": w, "height": h, "fps": a.fps, "bitrate_kbps": a.bitrate,
                 "fmt": a.format, "encoder": a.encoder, "x264_preset": a.x264_preset})
            print("已保存自定义预设", a.name, json.dumps(saved, ensure_ascii=False))
        elif a.cmd == "estimate":
            size = estimate_size_bytes(a.bitrate, a.seconds, a.audio_bitrate)
            print(f"{format_duration(a.seconds)} 约 {size} bytes（{size/1048576:.1f} MiB）")
        elif a.cmd == "cmd":
            _show(build_record_plan(_settings(a), a.output, a.seconds, **_plan_kw(a)))
        elif a.cmd == "screenshot-cmd":
            out = a.output if a.output != "record.mp4" else "shot.png"
            print(shlex.join(build_screenshot_command(_settings(a), out)))
        elif a.cmd == "rtmp-cmd":
            key = os.environ.get("PUPPY_RTMP_KEY") or getpass.getpass("推流密钥（不回显、不落盘）: ")
            kw = _plan_kw(a); kw.pop("segment_seconds")
            _show(build_rtmp_plan(_settings(a), a.server, key, **kw), secret=key)
        elif a.cmd == "record":
            kw = _plan_kw(a)
            for w in build_record_plan(_settings(a), a.output, a.seconds, **kw)["warnings"]:
                print("提示：", w, file=sys.stderr)
            print("录制完成:", run_record(_settings(a), a.output, a.seconds, **kw))
        elif a.cmd == "composite-cmd":
            _show(build_composite_plan(_settings(a), a.output, a.seconds,
                                       main_source=a.main, **_plan_kw(a)))
        elif a.cmd == "composite":
            kw = _plan_kw(a)
            for w in build_composite_plan(_settings(a), a.output, a.seconds,
                                          main_source=a.main, **kw)["warnings"]:
                print("提示：", w, file=sys.stderr)
            print("合成完成:", run_composite(_settings(a), a.output, a.seconds,
                                            main_source=a.main, **kw))
        elif a.cmd == "screenshot":
            out = a.output if a.output != "record.mp4" else "shot.png"
            print("截图完成:", run_screenshot(_settings(a), out))
        elif a.cmd in ("gif", "trim", "audio", "thumb", "probe"):
            if a.cmd == "probe":
                print(json.dumps(probe_media(a.input), ensure_ascii=False, indent=2))
            else:
                out = a.output or {"gif": "out.gif", "trim": "trim.mp4",
                                   "audio": "out.mp3", "thumb": "thumb.png"}[a.cmd]
                cmd = {"gif": lambda: build_gif_command(a.input, out, a.start, a.duration, a.fps, a.width),
                       "trim": lambda: build_trim_command(a.input, out, a.start, a.duration, a.end, a.reencode),
                       "audio": lambda: build_extract_audio_command(a.input, out),
                       "thumb": lambda: build_thumbnail_command(a.input, out, a.at, a.width)}[a.cmd]()
                print(shlex.join(cmd))
                if not a.dry_run: print("完成:", run_postprocess(cmd, out, a.cmd))
        elif a.cmd == "list":
            for r in list_recordings(a.dir): print(f"{r['name']}\t{r['size']} bytes")
    except (ValueError, KeyError, OSError, RuntimeError) as ex:
        print("错误：", ex, file=sys.stderr); return 1
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
