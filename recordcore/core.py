"""小狗录屏核心：场景/来源模型 + 系统 ffmpeg 真录制/截图/RTMP 命令。纯标准库。
v1.1：多来源合成（画中画/文本/图片水印 filter_complex）、区域录制、录制预设、
音频选项模型（系统声/麦克风/混音/静音）、时长上限/自动分段、录制统计。
推流密钥只在内存拼命令，绝不落盘、日志里打码；预设文件只存白名单字段。"""
import json, os, platform, re, shutil, subprocess, time, uuid
VERSION = "1.2.0"
SOURCE_KINDS = ("screen", "window", "image", "text")
TRANSITIONS = ("cut", "fade", "slide")
FORMATS = ("mp4", "mkv", "webm", "mov")
ENCODERS = ("libx264", "libx265", "libvpx-vp9")
X264_PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast",
                "medium", "slow", "slower", "veryslow")
AUDIO_MODES = ("none", "system", "mic", "mix")
POSITIONS = ("top-left", "top-right", "bottom-left", "bottom-right", "center", "custom")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")
_COLOR_RE = re.compile(r"^[A-Za-z0-9#@._-]+$")

# ---------------------------------------------------------------- 场景/来源
class Source:
    def __init__(self, kind, name="", value=""):
        if kind not in SOURCE_KINDS: raise ValueError(f"未知来源 {kind}，可选 {SOURCE_KINDS}")
        self.id = uuid.uuid4().hex[:8]; self.kind = kind
        self.name = name or {"screen":"屏幕","window":"窗口","image":"图片","text":"文本"}[kind]
        self.value = value; self.visible = True
    def to_dict(self): return vars(self).copy()
    @classmethod
    def from_dict(cls, d):
        s = cls(d["kind"], d.get("name",""), d.get("value","")); s.id = d.get("id", s.id)
        s.visible = d.get("visible", True); return s

class Scene:
    def __init__(self, name):
        self.id = uuid.uuid4().hex[:8]; self.name = name; self.sources = []
    def add_source(self, kind, name="", value=""):
        s = Source(kind, name, value); self.sources.append(s); return s
    def remove_source(self, sid):
        before = len(self.sources); self.sources = [s for s in self.sources if s.id != sid]
        if len(self.sources) == before: raise KeyError(f"来源不存在 {sid}")
    def to_dict(self): return {"id": self.id, "name": self.name, "sources": [s.to_dict() for s in self.sources]}
    @classmethod
    def from_dict(cls, d):
        sc = cls(d["name"]); sc.id = d.get("id", sc.id)
        sc.sources = [Source.from_dict(s) for s in d.get("sources", [])]; return sc

class Project:
    def __init__(self):
        self.scenes = []; self.current_id = None
        self.transition = "fade"; self.transition_ms = 300
        main = self.add_scene("主场景"); main.add_source("screen")
        sub = self.add_scene("讲解场景"); sub.add_source("screen"); sub.add_source("text", "标题", "小狗录屏")
        self.current_id = main.id
    def add_scene(self, name):
        if any(s.name == name for s in self.scenes): raise ValueError(f"场景已存在: {name}")
        sc = Scene(name); self.scenes.append(sc); return sc
    def remove_scene(self, name):
        if len(self.scenes) <= 1: raise ValueError("至少保留一个场景")
        sc = self.get_scene(name); self.scenes.remove(sc)
        if self.current_id == sc.id: self.current_id = self.scenes[0].id
    def get_scene(self, name):
        for s in self.scenes:
            if s.name == name or s.id == name: return s
        raise KeyError(f"场景不存在: {name}")
    @property
    def current(self):
        return next(s for s in self.scenes if s.id == self.current_id)
    def switch(self, name, transition=None, transition_ms=None):
        sc = self.get_scene(name)
        if transition is not None:
            if transition not in TRANSITIONS: raise ValueError(f"未知转场 {transition}")
            self.transition = transition
        if transition_ms is not None:
            if not (0 <= int(transition_ms) <= 5000): raise ValueError("转场时长 0-5000ms")
            self.transition_ms = int(transition_ms)
        self.current_id = sc.id
        return {"scene": sc.name, "transition": self.transition, "transition_ms": self.transition_ms}
    def to_dict(self):
        return {"format": "puppy-record", "version": VERSION, "current": self.current.name,
                "transition": self.transition, "transition_ms": self.transition_ms,
                "scenes": [s.to_dict() for s in self.scenes]}
    @classmethod
    def from_dict(cls, d):
        if d.get("format") != "puppy-record": raise ValueError("不是小狗录屏项目文件")
        p = cls.__new__(cls); p.scenes = [Scene.from_dict(s) for s in d["scenes"]]
        p.transition = d.get("transition", "fade"); p.transition_ms = d.get("transition_ms", 300)
        p.current_id = p.get_scene(d["current"]).id if d.get("current") else p.scenes[0].id
        return p
    def save(self, path):
        with open(path, "w", encoding="utf-8") as f: json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)
        return path
    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f: return cls.from_dict(json.load(f))

# ---------------------------------------------------------------- 区域/设置
class Region:
    """录制区域 x/y/w/h；w/h 须偶数（H.264 yuv420p 要求），x/y 非负。"""
    def __init__(self, x, y, w, h):
        x, y, w, h = int(x), int(y), int(w), int(h)
        if x < 0 or y < 0: raise ValueError("区域 x/y 不能为负")
        if w % 2 or h % 2: raise ValueError("区域宽高须为偶数（H.264 要求）")
        if not (64 <= w <= 7680 and 64 <= h <= 4320): raise ValueError("区域宽高超出范围 64~7680x4320")
        self.x, self.y, self.w, self.h = x, y, w, h
    def __repr__(self): return f"Region({self.x},{self.y},{self.w},{self.h})"
    def __eq__(self, o): return isinstance(o, Region) and vars(self) == vars(o)
    def to_dict(self): return vars(self).copy()
    @classmethod
    def parse(cls, text):
        if isinstance(text, Region): return text
        parts = re.split(r"[,xX ]+", str(text).strip())
        if len(parts) != 4: raise ValueError("区域格式应为 x,y,w,h，如 100,50,1280,720")
        return cls(*(int(p) for p in parts))

class Settings:
    def __init__(self, width=1920, height=1080, fps=30, bitrate_kbps=6000, fmt="mp4",
                 display=":0", encoder="libx264", x264_preset="veryfast", region=None):
        if region is not None:
            region = Region.parse(region); width, height = region.w, region.h
        if not (320 <= width <= 7680 and 240 <= height <= 4320) and region is None:
            raise ValueError("分辨率超出范围 320x240~7680x4320")
        if region is not None and not (64 <= width <= 7680 and 64 <= height <= 4320):
            raise ValueError("区域分辨率超出范围")
        if width % 2 or height % 2: raise ValueError("分辨率宽高须为偶数（H.264 要求）")
        if not (1 <= fps <= 120): raise ValueError("帧率 1-120")
        if not (200 <= bitrate_kbps <= 100000): raise ValueError("码率 200-100000 kbps")
        if fmt not in FORMATS: raise ValueError(f"格式可选 {FORMATS}")
        if encoder not in ENCODERS: raise ValueError(f"编码器可选 {ENCODERS}")
        if x264_preset not in X264_PRESETS: raise ValueError(f"x264 preset 可选 {X264_PRESETS}")
        self.width, self.height, self.fps = int(width), int(height), int(fps)
        self.bitrate_kbps, self.fmt, self.display = int(bitrate_kbps), fmt, display
        self.encoder, self.x264_preset, self.region = encoder, x264_preset, region
    def to_dict(self):
        return {"width": self.width, "height": self.height, "fps": self.fps,
                "bitrate_kbps": self.bitrate_kbps, "fmt": self.fmt,
                "encoder": self.encoder, "x264_preset": self.x264_preset}

# ---------------------------------------------------------------- 预设
BUILTIN_PRESETS = {
    "hd":       {"label": "高清",   "width": 1920, "height": 1080, "fps": 30, "bitrate_kbps": 8000,  "fmt": "mp4", "encoder": "libx264", "x264_preset": "veryfast"},
    "smooth":   {"label": "流畅",   "width": 1280, "height": 720,  "fps": 60, "bitrate_kbps": 6000,  "fmt": "mp4", "encoder": "libx264", "x264_preset": "superfast"},
    "small":    {"label": "小文件", "width": 1280, "height": 720,  "fps": 24, "bitrate_kbps": 1500,  "fmt": "mp4", "encoder": "libx264", "x264_preset": "slow"},
    "vertical": {"label": "竖屏",   "width": 1080, "height": 1920, "fps": 30, "bitrate_kbps": 6000,  "fmt": "mp4", "encoder": "libx264", "x264_preset": "veryfast"},
    "tutorial": {"label": "教学",   "width": 1600, "height": 900,  "fps": 30, "bitrate_kbps": 4000,  "fmt": "mkv", "encoder": "libx264", "x264_preset": "fast"},
    "4k":       {"label": "4K",     "width": 3840, "height": 2160, "fps": 30, "bitrate_kbps": 25000, "fmt": "mkv", "encoder": "libx265", "x264_preset": "medium"},
}
_PRESET_ALIASES = {v["label"]: k for k, v in BUILTIN_PRESETS.items()}
_PRESET_FIELDS = ("label", "width", "height", "fps", "bitrate_kbps", "fmt", "encoder", "x264_preset")

def _clean_preset(d):
    """只保留白名单字段并校验（顺带保证推流密钥等永远进不了预设文件）。"""
    out = {k: d[k] for k in _PRESET_FIELDS if k in d}
    st = Settings(out.get("width", 1920), out.get("height", 1080), out.get("fps", 30),
                  out.get("bitrate_kbps", 6000), out.get("fmt", "mp4"),
                  encoder=out.get("encoder", "libx264"), x264_preset=out.get("x264_preset", "veryfast"))
    cleaned = st.to_dict(); cleaned["label"] = str(out.get("label", ""))[:40]
    return cleaned

def load_custom_presets(path):
    if not path or not os.path.exists(path): return {}
    with open(path, encoding="utf-8") as f: raw = json.load(f)
    if not isinstance(raw, dict): raise ValueError("预设文件格式错误（应为 JSON 对象）")
    return {str(k): _clean_preset(v) for k, v in raw.items() if isinstance(v, dict)}

def save_custom_preset(path, name, preset):
    name = str(name).strip()
    if not name or name in BUILTIN_PRESETS or name in _PRESET_ALIASES:
        raise ValueError("自定义预设名不能为空且不能与内置预设重名")
    presets = load_custom_presets(path)
    presets[name] = _clean_preset(preset)
    if not presets[name]["label"]: presets[name]["label"] = name
    with open(path, "w", encoding="utf-8") as f:
        json.dump(presets, f, ensure_ascii=False, indent=2)
    return presets[name]

def list_presets(custom_path=None):
    out = [{"name": k, "builtin": True, **v} for k, v in BUILTIN_PRESETS.items()]
    out += [{"name": k, "builtin": False, **v}
            for k, v in load_custom_presets(custom_path).items()]
    return out

def get_preset(name, custom_path=None):
    key = _PRESET_ALIASES.get(name, name)
    if key in BUILTIN_PRESETS: return dict(BUILTIN_PRESETS[key])
    custom = load_custom_presets(custom_path)
    if name in custom: return dict(custom[name])
    raise KeyError(f"预设不存在: {name}（内置 {list(BUILTIN_PRESETS)}）")

def settings_from_preset(name, custom_path=None, display=":0", region=None, **overrides):
    p = get_preset(name, custom_path); p.pop("label", None)
    p.update({k: v for k, v in overrides.items() if v is not None})
    return Settings(display=display, region=region, **p)

# ---------------------------------------------------------------- 音频模型
class AudioOptions:
    """mode: none 静音 / system 系统声 / mic 麦克风 / mix 混音。
    设备名各平台不同且未真机验证的会进 warnings，绝不假装已验证。"""
    def __init__(self, mode="none", system_device="", mic_device="",
                 system_gain=1.0, mic_gain=1.0, bitrate_kbps=128):
        if mode not in AUDIO_MODES: raise ValueError(f"音频模式可选 {AUDIO_MODES}")
        for g in (system_gain, mic_gain):
            if not (0 <= float(g) <= 2): raise ValueError("音量增益 0-2")
        if not (32 <= int(bitrate_kbps) <= 320): raise ValueError("音频码率 32-320 kbps")
        self.mode, self.system_device, self.mic_device = mode, system_device, mic_device
        self.system_gain, self.mic_gain = float(system_gain), float(mic_gain)
        self.bitrate_kbps = int(bitrate_kbps)
    @property
    def wants(self):
        return {"none": (), "system": ("system",), "mic": ("mic",),
                "mix": ("system", "mic")}[self.mode]

def _audio_input_args(audio, system):
    """返回 (每个音频来源一份 input 参数列表, warnings)。"""
    inputs, warnings = [], []
    for kind in audio.wants:
        dev = audio.system_device if kind == "system" else audio.mic_device
        if system == "windows":
            name = dev or ("Stereo Mix" if kind == "system" else "Microphone")
            inputs.append(["-f", "dshow", "-i", f"audio={name}"])
            warnings.append(f"Windows {kind} 音频走 dshow 设备「{name}」，设备名须与系统里一致"
                            "（可用 ffmpeg -list_devices true -f dshow -i dummy 查），未真机验证。")
        elif system == "darwin":
            idx = dev or ("1" if kind == "system" else "0")
            inputs.append(["-f", "avfoundation", "-i", f":{idx}"])
            warnings.append(f"macOS {kind} 音频走 avfoundation 音频设备 :{idx}；系统声通常需 "
                            "BlackHole 等虚拟声卡，未真机验证。")
        else:
            name = dev or ("@DEFAULT_MONITOR@" if kind == "system" else "default")
            inputs.append(["-f", "pulse", "-i", name])
            warnings.append(f"Linux {kind} 音频走 PulseAudio 源「{name}」"
                            "（pactl list short sources 可查/改），未真机验证。")
    return inputs, warnings

# ---------------------------------------------------------------- 叠加层
def _check_color(c):
    if not _COLOR_RE.match(str(c)): raise ValueError(f"颜色不合法: {c}")
    return str(c)

class PipOverlay:
    """画中画：第二视频/图片来源叠加，位置/大小/边框可调。"""
    def __init__(self, path, width=320, height=180, position="bottom-right",
                 x=20, y=20, margin=20, border=2, border_color="white"):
        if not path: raise ValueError("画中画来源路径不能为空")
        if position not in POSITIONS: raise ValueError(f"位置可选 {POSITIONS}")
        if int(width) % 2 or int(height) % 2 or not (32 <= int(width) <= 3840 and 32 <= int(height) <= 2160):
            raise ValueError("画中画宽高须为偶数且在 32~3840x2160")
        if not (0 <= int(border) <= 20): raise ValueError("边框 0-20px")
        self.path, self.width, self.height = path, int(width), int(height)
        self.position, self.x, self.y, self.margin = position, int(x), int(y), int(margin)
        self.border, self.border_color = int(border), _check_color(border_color)

class Watermark:
    """图片水印叠加（自有图片；本软件不强制加任何水印）。"""
    def __init__(self, path, width=160, position="top-right", x=20, y=20,
                 margin=20, opacity=0.85):
        if not path: raise ValueError("水印图片路径不能为空")
        if position not in POSITIONS: raise ValueError(f"位置可选 {POSITIONS}")
        if int(width) % 2 or not (16 <= int(width) <= 3840): raise ValueError("水印宽须为偶数 16-3840")
        if not (0 < float(opacity) <= 1): raise ValueError("水印不透明度 0-1")
        self.path, self.width, self.position = path, int(width), position
        self.x, self.y, self.margin, self.opacity = int(x), int(y), int(margin), float(opacity)

class TextOverlay:
    def __init__(self, text, position="bottom-left", x=20, y=20, margin=20,
                 fontsize=32, color="white", box=True, fontfile=""):
        if not str(text).strip(): raise ValueError("文本叠加内容不能为空")
        if position not in POSITIONS: raise ValueError(f"位置可选 {POSITIONS}")
        if not (10 <= int(fontsize) <= 200): raise ValueError("字号 10-200")
        self.text, self.position = str(text), position
        self.x, self.y, self.margin = int(x), int(y), int(margin)
        self.fontsize, self.color, self.box = int(fontsize), _check_color(color), bool(box)
        self.fontfile = fontfile

_FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/PingFang.ttc", "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]
def find_font(text="", explicit=""):
    """找 drawtext 字体；找不到返回 None（调用方诚实降级跳过文本并提示）。"""
    if explicit:
        return explicit if os.path.exists(explicit) else None
    env = os.environ.get("PUPPY_FONT", "")
    if env and os.path.exists(env): return env
    cands = list(_FONT_CANDIDATES)
    if text and all(ord(c) < 128 for c in text):  # 纯英文优先 DejaVu（ttc 也能用）
        cands.sort(key=lambda p: "dejavu" not in p.lower())
    for p in cands:
        if os.path.exists(p): return p
    return None

def _escape_drawtext(text):
    return (text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
                .replace("%", "\\%").replace(",", "\\,").replace(";", "\\;")
                .replace("[", "\\[").replace("]", "\\]"))

def _overlay_xy(position, x, y, margin):
    m = margin
    return {"top-left": (f"{m}", f"{m}"), "top-right": (f"W-w-{m}", f"{m}"),
            "bottom-left": (f"{m}", f"H-h-{m}"), "bottom-right": (f"W-w-{m}", f"H-h-{m}"),
            "center": ("(W-w)/2", "(H-h)/2"), "custom": (str(x), str(y))}[position]

def _text_xy(position, x, y, margin):
    m = margin
    return {"top-left": (f"{m}", f"{m}"), "top-right": (f"w-text_w-{m}", f"{m}"),
            "bottom-left": (f"{m}", f"h-text_h-{m}"),
            "bottom-right": (f"w-text_w-{m}", f"h-text_h-{m}"),
            "center": ("(w-text_w)/2", "(h-text_h)/2"), "custom": (str(x), str(y))}[position]

def scene_to_overlays(scene):
    """场景里的图片/文本来源 → 真叠加层；屏幕/窗口来源只作底图不叠加。"""
    watermarks, texts = [], []
    for s in scene.sources:
        if not s.visible: continue
        if s.kind == "image" and s.value: watermarks.append(Watermark(s.value))
        elif s.kind == "text" and s.value: texts.append(TextOverlay(s.value))
    return watermarks, texts

# ---------------------------------------------------------------- 命令构建
def _capture_input(st, system=None):
    system = (system or platform.system()).lower()
    size = f"{st.width}x{st.height}"; r = st.region
    if system == "windows":
        args = ["-f", "gdigrab", "-framerate", str(st.fps), "-video_size", size]
        if r: args += ["-offset_x", str(r.x), "-offset_y", str(r.y)]
        return args + ["-i", "desktop"]
    if system == "darwin":
        # avfoundation 无区域偏移：采全屏后在 filter 里 crop（plan 里给 warnings）
        return ["-f", "avfoundation", "-framerate", str(st.fps),
                "-video_size", size if not r else "1920x1080", "-i", "1:none"]
    disp = st.display
    if r: disp = f"{disp}+{r.x},{r.y}"  # x11grab 区域偏移 :0+100,50
    return ["-f", "x11grab", "-framerate", str(st.fps), "-video_size", size, "-i", disp]

def _media_input_args(path, fps):
    if os.path.splitext(str(path))[1].lower() in IMAGE_EXTS:
        return ["-loop", "1", "-framerate", str(fps), "-i", str(path)]
    return ["-stream_loop", "-1", "-i", str(path)]  # 视频画中画循环播

def _encoder_args(st):
    if st.encoder == "libvpx-vp9":
        return ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "5",
                "-b:v", f"{st.bitrate_kbps}k", "-pix_fmt", "yuv420p"]
    return ["-c:v", st.encoder, "-preset", st.x264_preset,
            "-b:v", f"{st.bitrate_kbps}k", "-pix_fmt", "yuv420p"]

def _segment_output(output):
    if "%" in os.path.basename(output): return output
    root, ext = os.path.splitext(output)
    return f"{root}_%03d{ext or '.mp4'}"

def _build_plan(st, main_inputs, output, seconds=None, system="linux", ffmpeg="ffmpeg",
                pip=None, watermark=None, texts=(), audio=None, segment_seconds=None,
                rtmp=False, keep_main_audio=False):
    """统一拼命令：输入0=主画面，其后音频，再后叠加媒体。返回 cmd/warnings/filter。"""
    system = (system or platform.system()).lower()
    audio = audio or AudioOptions()
    warnings, inputs = [], [list(main_inputs)]
    audio_args, aw = _audio_input_args(audio, system); warnings += aw
    audio_idx = []
    for a in audio_args:
        audio_idx.append(len(inputs)); inputs.append(a)
    overlay_specs = ([("pip", pip)] if pip else []) + \
                    ([("watermark", watermark)] if watermark else [])
    overlay_idx = {}
    for kind, spec in overlay_specs:
        overlay_idx[kind] = len(inputs); inputs.append(_media_input_args(spec.path, st.fps))

    chains, prev = [], "[0:v]"
    if st.region and system == "darwin":
        r = st.region
        chains.append(f"{prev}crop={r.w}:{r.h}:{r.x}:{r.y}[vcrop]"); prev = "[vcrop]"
        warnings.append("macOS avfoundation 无区域偏移，区域靠采集后 crop 实现，未真机验证。")
    step = 0
    if pip:
        b = pip.border
        pad = f",pad={pip.width + 2*b}:{pip.height + 2*b}:{b}:{b}:color={pip.border_color}" if b else ""
        chains.append(f"[{overlay_idx['pip']}:v]scale={pip.width}:{pip.height}{pad}[pip]")
        ox, oy = _overlay_xy(pip.position, pip.x, pip.y, pip.margin)
        chains.append(f"{prev}[pip]overlay={ox}:{oy}[v{step}]"); prev = f"[v{step}]"; step += 1
    if watermark:
        chains.append(f"[{overlay_idx['watermark']}:v]scale={watermark.width}:-2,"
                      f"format=rgba,colorchannelmixer=aa={watermark.opacity}[wm]")
        ox, oy = _overlay_xy(watermark.position, watermark.x, watermark.y, watermark.margin)
        chains.append(f"{prev}[wm]overlay={ox}:{oy}[v{step}]"); prev = f"[v{step}]"; step += 1
    for t in texts or ():
        font = find_font(t.text, t.fontfile)
        if not font:
            warnings.append(f"未找到可用字体，文本叠加「{t.text[:20]}」已降级跳过；"
                            "装字体或用 --font 指定字体文件后重试。")
            continue
        tx, ty = _text_xy(t.position, t.x, t.y, t.margin)
        font_esc = font.replace("\\", "/").replace(":", "\\:")
        box = ":box=1:boxcolor=black@0.45:boxborderw=8" if t.box else ""
        chains.append(f"{prev}drawtext=fontfile='{font_esc}':text='{_escape_drawtext(t.text)}'"
                      f":fontsize={t.fontsize}:fontcolor={t.color}:x={tx}:y={ty}{box}[v{step}]")
        prev = f"[v{step}]"; step += 1

    audio_filter = None
    gains = {"system": audio.system_gain, "mic": audio.mic_gain}
    if len(audio_idx) == 2:  # 混音 amix
        parts = []
        for idx, kind in zip(audio_idx, audio.wants):
            parts.append(f"[{idx}:a]volume={gains[kind]}[a{idx}]")
        chains += parts
        chains.append(f"[a{audio_idx[0]}][a{audio_idx[1]}]"
                      "amix=inputs=2:duration=longest:dropout_transition=0[aout]")
        audio_filter = "[aout]"
    elif len(audio_idx) == 1 and gains[audio.wants[0]] != 1.0:
        chains.append(f"[{audio_idx[0]}:a]volume={gains[audio.wants[0]]}[aout]")
        audio_filter = "[aout]"

    cmd = [ffmpeg, "-y"]
    for inp in inputs: cmd += inp
    filter_complex = ";".join(chains) if chains else None
    if filter_complex:
        cmd += ["-filter_complex", filter_complex, "-map", prev]
    else:
        cmd += ["-map", "0:v"]
    if audio_filter:
        cmd += ["-map", audio_filter]
    elif audio_idx:
        cmd += ["-map", f"{audio_idx[0]}:a"]
    elif keep_main_audio:
        cmd += ["-map", "0:a"]
    if seconds is not None:
        if float(seconds) <= 0: raise ValueError("时长上限须为正数秒")
        cmd += ["-t", str(float(seconds))]
    cmd += _encoder_args(st)
    if audio_idx or keep_main_audio:
        acodec = "libopus" if st.fmt == "webm" else "aac"
        cmd += ["-c:a", acodec, "-b:a", f"{audio.bitrate_kbps}k"]
    else:
        cmd += ["-an"]
    if rtmp:
        if segment_seconds: raise ValueError("RTMP 推流不支持自动分段")
        cmd += ["-g", str(st.fps * 2), "-f", "flv", output]
    elif segment_seconds:
        if float(segment_seconds) <= 0: raise ValueError("分段时长须为正数秒")
        output = _segment_output(output)
        cmd += ["-force_key_frames", f"expr:gte(t,n_forced*{float(segment_seconds)})",
                "-f", "segment", "-segment_time", str(float(segment_seconds)),
                "-segment_format", st.fmt, "-reset_timestamps", "1", output]
    else:
        cmd += [output]
    return {"cmd": cmd, "warnings": warnings, "filter_complex": filter_complex,
            "output": output}

def build_record_plan(st, output, seconds=None, system=None, ffmpeg="ffmpeg", **kw):
    system = (system or platform.system()).lower()
    return _build_plan(st, _capture_input(st, system), output, seconds, system, ffmpeg, **kw)

def build_record_command(st, output, seconds=None, system=None, ffmpeg="ffmpeg", **kw):
    return build_record_plan(st, output, seconds, system, ffmpeg, **kw)["cmd"]

def build_screenshot_command(st, output, system=None, ffmpeg="ffmpeg"):
    system = (system or platform.system()).lower()
    cmd = [ffmpeg, "-y"] + _capture_input(st, system)
    if st.region and system == "darwin":
        r = st.region; cmd += ["-vf", f"crop={r.w}:{r.h}:{r.x}:{r.y}"]
    return cmd + ["-frames:v", "1", output]

def build_composite_plan(st, output, seconds=5, main_source=None, ffmpeg="ffmpeg", **kw):
    """文件/testsrc 主画面 + 叠加层真合成（不依赖真实屏幕，也可给已有录像加画中画）。"""
    if main_source:
        main = ["-stream_loop", "-1", "-i", str(main_source)] \
            if os.path.splitext(str(main_source))[1].lower() not in IMAGE_EXTS \
            else ["-loop", "1", "-framerate", str(st.fps), "-i", str(main_source)]
    else:
        main = ["-f", "lavfi", "-i",
                f"testsrc2=size={st.width}x{st.height}:rate={st.fps}"]
    return _build_plan(st, main, output, seconds, "linux", ffmpeg, **kw)

def mask_secret(text, secret):
    return text.replace(secret, "***") if secret else text

def build_rtmp_plan(st, server, stream_key, system=None, ffmpeg="ffmpeg", **kw):
    if not re.match(r"^rtmps?://[^\s/]+", server or ""): raise ValueError("推流服务器须为 rtmp:// 或 rtmps:// 地址")
    if not stream_key: raise ValueError("推流密钥不能为空")
    url = server.rstrip("/") + "/" + stream_key
    system = (system or platform.system()).lower()
    return _build_plan(st, _capture_input(st, system), url, None, system, ffmpeg,
                       rtmp=True, **kw)  # 注意：含密钥，只可直接执行，展示必须 mask_secret

def build_rtmp_command(st, server, stream_key, system=None, ffmpeg="ffmpeg", **kw):
    return build_rtmp_plan(st, server, stream_key, system, ffmpeg, **kw)["cmd"]

# ---------------------------------------------------------------- 统计
def estimate_size_bytes(bitrate_kbps, seconds, audio_kbps=0):
    if seconds < 0: raise ValueError("时长不能为负")
    return int((bitrate_kbps + audio_kbps) * 1000 / 8 * seconds)

def format_duration(seconds):
    s = int(seconds); return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"

class RecordingSession:
    """录制计时/统计：已录时长、文件大小（有真文件用真大小，否则按码率估算）、剩余。"""
    def __init__(self, bitrate_kbps=6000, audio_kbps=0, max_seconds=None, clock=time.monotonic):
        self.bitrate_kbps, self.audio_kbps = bitrate_kbps, audio_kbps
        self.max_seconds, self._clock = max_seconds, clock
        self.started_at = clock()
    def elapsed(self, now=None):
        return max(0.0, (self._clock() if now is None else now) - self.started_at)
    def stats(self, output=None, now=None):
        el = self.elapsed(now)
        actual = os.path.getsize(output) if output and os.path.exists(output) else None
        return {"elapsed_seconds": round(el, 1), "elapsed": format_duration(el),
                "size_bytes": actual if actual is not None else
                              estimate_size_bytes(self.bitrate_kbps, el, self.audio_kbps),
                "size_is_estimate": actual is None,
                "remaining_seconds": (round(max(0.0, self.max_seconds - el), 1)
                                      if self.max_seconds else None)}

# ---------------------------------------------------------------- 执行
def detect_ffmpeg():
    path = shutil.which("ffmpeg")
    return {"found": bool(path), "path": path,
            "hint": "" if path else "未找到 ffmpeg：请安装系统 ffmpeg（Windows: winget install ffmpeg；macOS: brew install ffmpeg；Linux: sudo apt install ffmpeg），本软件不内置二进制。"}

def _preflight(system=None):
    d = detect_ffmpeg()
    if not d["found"]: raise RuntimeError(d["hint"])
    system = (system or platform.system()).lower()
    if system not in ("windows", "darwin") and not os.environ.get("DISPLAY"):
        raise RuntimeError("无显示环境（DISPLAY 未设置），无法录屏/截图。可先用 cmd 子命令查看将要执行的 ffmpeg 命令，在有桌面的机器上运行；或用 composite 合成已有素材。")
    return d["path"]

def _run_plan(plan, seconds, what):
    r = subprocess.run(plan["cmd"], capture_output=True, text=True,
                       timeout=(seconds or 10) + 120)
    out = plan["output"]
    exists = os.path.exists(out) or "%" in out and any(
        os.path.exists(out.replace("%03d", f"{i:03d}")) for i in range(3))
    if r.returncode != 0 or not exists:
        raise RuntimeError(f"ffmpeg {what}失败：" + (r.stderr or "")[-800:])
    return out

def run_record(st, output, seconds=10, system=None, **kw):
    ffmpeg = _preflight(system)
    return _run_plan(build_record_plan(st, output, seconds, system, ffmpeg, **kw),
                     seconds, "录制")

def run_composite(st, output, seconds=5, main_source=None, **kw):
    d = detect_ffmpeg()
    if not d["found"]: raise RuntimeError(d["hint"])
    return _run_plan(build_composite_plan(st, output, seconds, main_source,
                                          d["path"], **kw), seconds, "合成")

def run_screenshot(st, output, system=None):
    ffmpeg = _preflight(system)
    cmd = build_screenshot_command(st, output, system, ffmpeg)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not os.path.exists(output):
        raise RuntimeError("ffmpeg 截图失败：" + (r.stderr or "")[-800:])
    return output

def list_recordings(directory):
    if not os.path.isdir(directory): return []
    out = []
    for name in sorted(os.listdir(directory)):
        p = os.path.join(directory, name)
        if os.path.isfile(p) and name.rsplit(".", 1)[-1].lower() in FORMATS + ("png", "jpg"):
            out.append({"name": name, "path": p, "size": os.path.getsize(p)})
    return out

def delete_recording(directory, name, confirm=False):
    if not confirm: raise PermissionError("删除需要确认（confirm=True），默认不删")
    base = os.path.abspath(directory); target = os.path.abspath(os.path.join(base, name))
    if os.path.commonpath([base, target]) != base: raise ValueError("路径穿越被拦截")
    os.remove(target); return target

__all__ = ["VERSION","SOURCE_KINDS","TRANSITIONS","FORMATS","ENCODERS","X264_PRESETS",
 "AUDIO_MODES","POSITIONS","Source","Scene","Project","Region","Settings",
 "BUILTIN_PRESETS","load_custom_presets","save_custom_preset","list_presets",
 "get_preset","settings_from_preset","AudioOptions","PipOverlay","Watermark",
 "TextOverlay","find_font","scene_to_overlays","build_record_plan",
 "build_record_command","build_screenshot_command","build_composite_plan",
 "mask_secret","build_rtmp_plan","build_rtmp_command","estimate_size_bytes",
 "format_duration","RecordingSession","detect_ffmpeg","run_record",
 "run_composite","run_screenshot","list_recordings","delete_recording",
 "parse_timecode","build_gif_command","build_trim_command","build_extract_audio_command",
 "build_thumbnail_command","build_probe_command","parse_probe","run_postprocess","probe_media"]

# ---- v1.2：录后处理（学 ShareX/ScreenToGif 的 GIF 与快速剪辑、OBS 录后工作流）----
def _check_input(path):
    if not path or not os.path.isfile(path): raise ValueError(f"输入文件不存在: {path}")
def parse_timecode(text):
    """秒数或 HH:MM:SS(.ms) -> 秒(float)。"""
    if isinstance(text, (int, float)): return float(text)
    parts = str(text).strip().split(":")
    try:
        if len(parts) == 1: return float(parts[0])
        if len(parts) == 2: return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3: return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError: pass
    raise ValueError(f"时间格式应为秒数或 HH:MM:SS，收到 {text!r}")
def build_gif_command(src, output, start=0, duration=None, fps=12, width=640, ffmpeg="ffmpeg"):
    """单命令 palettegen/paletteuse 高质量 GIF（公开 ffmpeg 滤镜语法自写）。"""
    if not (1 <= fps <= 30): raise ValueError("GIF 帧率 1-30（太高文件巨大）")
    if not (120 <= width <= 1920): raise ValueError("GIF 宽度 120-1920")
    if not str(output).lower().endswith(".gif"): raise ValueError("GIF 输出须以 .gif 结尾")
    cmd = [ffmpeg, "-y"]
    if parse_timecode(start): cmd += ["-ss", str(parse_timecode(start))]
    if duration: cmd += ["-t", str(parse_timecode(duration))]
    vf = (f"fps={fps},scale={width}:-1:flags=lanczos,split[s0][s1];"
          "[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=sierra2_4a")
    return cmd + ["-i", src, "-filter_complex", vf, output]
def build_trim_command(src, output, start=0, duration=None, end=None, reencode=False, ffmpeg="ffmpeg"):
    """剪辑：默认流拷贝（快、切点在关键帧附近）；reencode=True 帧精确重编码。"""
    s = parse_timecode(start)
    if duration and end: raise ValueError("--duration 与 --end 只能给一个")
    cmd = [ffmpeg, "-y", "-ss", str(s), "-i", src]
    if duration: cmd += ["-t", str(parse_timecode(duration))]
    if end:
        e = parse_timecode(end)
        if e <= s: raise ValueError("结束时间须大于开始时间")
        cmd += ["-t", str(e - s)]
    cmd += (["-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-c:a", "aac"]
            if reencode else ["-c", "copy"])
    return cmd + [output]
def build_extract_audio_command(src, output, ffmpeg="ffmpeg"):
    ext = str(output).rsplit(".", 1)[-1].lower()
    codec = {"mp3": ["libmp3lame", "-q:a", "2"], "wav": ["pcm_s16le"],
             "m4a": ["aac", "-b:a", "192k"], "ogg": ["libvorbis", "-q:a", "5"]}.get(ext)
    if not codec: raise ValueError("抽音频输出只支持 mp3/wav/m4a/ogg")
    return [ffmpeg, "-y", "-i", src, "-vn", "-c:a"] + codec + [output]
def build_thumbnail_command(src, output, at=1.0, width=640, ffmpeg="ffmpeg"):
    if not str(output).lower().endswith((".png", ".jpg", ".jpeg")):
        raise ValueError("缩略图输出须为 png/jpg")
    if not (64 <= width <= 3840): raise ValueError("缩略图宽度 64-3840")
    return [ffmpeg, "-y", "-ss", str(parse_timecode(at)), "-i", src,
            "-frames:v", "1", "-vf", f"scale={width}:-2", output]
def build_probe_command(src, ffprobe="ffprobe"):
    return [ffprobe, "-v", "quiet", "-print_format", "json",
            "-show_format", "-show_streams", src]
def parse_probe(data):
    fmt = data.get("format", {}); streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), {})
    return {"duration_seconds": float(fmt.get("duration", 0) or 0),
            "size_bytes": int(fmt.get("size", 0) or 0),
            "format": fmt.get("format_name", ""),
            "video": {"codec": v.get("codec_name", ""), "width": v.get("width"),
                      "height": v.get("height")} if v else None,
            "audio": {"codec": a.get("codec_name", ""),
                      "sample_rate": a.get("sample_rate")} if a else None}
def run_postprocess(cmd, output, what="后处理"):
    _check_input(cmd[cmd.index("-i") + 1])
    d = detect_ffmpeg()
    if not d["found"]: raise RuntimeError(d["hint"])
    cmd = [d["path"]] + cmd[1:]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if r.returncode != 0 or not os.path.exists(output):
        err = r.stderr or ""
        if "does not contain any stream" in err:
            raise RuntimeError(f"{what}失败：输入文件没有可用的音轨/视频轨（先用 probe 查看）")
        raise RuntimeError(f"ffmpeg {what}失败：" + err[-800:])
    return output
def probe_media(src):
    _check_input(src)
    probe = shutil.which("ffprobe")
    if not probe: raise RuntimeError("未找到 ffprobe（随 ffmpeg 一起安装），无法查看媒体信息")
    r = subprocess.run(build_probe_command(src, probe), capture_output=True, text=True, timeout=60)
    if r.returncode != 0: raise RuntimeError("ffprobe 失败：" + (r.stderr or "")[-500:])
    import json as _json
    return parse_probe(_json.loads(r.stdout))
