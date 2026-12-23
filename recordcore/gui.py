"""tkinter GUI：场景/来源列表、转场、录制参数、录制/截图、文件管理。"""
import os, threading, tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from .core import (Project, Settings, Region, AudioOptions, PipOverlay, Watermark,
                   TextOverlay, RecordingSession, BUILTIN_PRESETS, get_preset,
                   detect_ffmpeg, run_record, run_screenshot,
                   list_recordings, delete_recording, TRANSITIONS, SOURCE_KINDS,
                   build_gif_command, build_extract_audio_command,
                   build_thumbnail_command, run_postprocess, probe_media)

class App:
    def __init__(self, root):
        self.root = root; root.title("小狗录屏 puppy-record"); root.geometry("1080x720")
        root.configure(bg="#f3f4f6"); self.proj = Project(); self.outdir = os.getcwd()
        left = tk.Frame(root, bg="#ffffff", width=300); left.pack(side="left", fill="y", padx=8, pady=8)
        tk.Label(left, text="场景", bg="#ffffff", font=("", 13, "bold")).pack(anchor="w")
        self.scene_box = tk.Listbox(left, height=8); self.scene_box.pack(fill="x")
        self.scene_box.bind("<<ListboxSelect>>", self.on_scene)
        row = tk.Frame(left, bg="#ffffff"); row.pack(fill="x", pady=4)
        tk.Button(row, text="加场景", command=self.add_scene).pack(side="left", padx=2)
        tk.Button(row, text="删场景", command=self.del_scene).pack(side="left", padx=2)
        tk.Label(left, text="当前场景来源", bg="#ffffff", font=("", 13, "bold")).pack(anchor="w", pady=(10,0))
        self.src_box = tk.Listbox(left, height=8); self.src_box.pack(fill="x")
        row2 = tk.Frame(left, bg="#ffffff"); row2.pack(fill="x", pady=4)
        for kind, label in [("screen","屏幕"),("window","窗口"),("image","图片"),("text","文本")]:
            tk.Button(row2, text="+"+label, command=lambda k=kind: self.add_source(k)).pack(side="left", padx=1)
        tk.Button(left, text="删除选中来源", command=self.del_source).pack(anchor="w", pady=2)
        right = tk.Frame(root, bg="#ffffff"); right.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        tk.Label(right, text="转场与录制参数", bg="#ffffff", font=("", 13, "bold")).pack(anchor="w")
        self.transition = tk.StringVar(value=self.proj.transition)
        tk.OptionMenu(right, self.transition, *TRANSITIONS).pack(anchor="w")
        prow = tk.Frame(right, bg="#ffffff"); prow.pack(fill="x", pady=2)
        tk.Label(prow, text="录制预设", width=12, anchor="w", bg="#ffffff").pack(side="left")
        self.preset = tk.StringVar(value="hd")
        tk.OptionMenu(prow, self.preset, *BUILTIN_PRESETS).pack(side="left")
        tk.Button(prow, text="应用预设", command=self.apply_preset).pack(side="left", padx=4)
        tk.Label(prow, text="音频", bg="#ffffff").pack(side="left", padx=(10,2))
        self.audio = tk.StringVar(value="none")
        tk.OptionMenu(prow, self.audio, "none", "system", "mic", "mix").pack(side="left")
        tk.Label(prow, text="静音/系统声/麦克风/混音", bg="#f3f4f6", fg="#6b7280").pack(side="left", padx=4)
        self.vars = {}
        for key, label, val in [("size","分辨率","1280x720"),("fps","帧率","30"),
                                ("bitrate","码率 kbps","6000"),("seconds","时长上限秒","10"),
                                ("region","区域 x,y,w,h",""),("segment","分段秒(空=不分)",""),
                                ("pip","画中画文件",""),("watermark","水印图片",""),
                                ("text","文本叠加","")]:
            r = tk.Frame(right, bg="#ffffff"); r.pack(fill="x", pady=2)
            tk.Label(r, text=label, width=12, anchor="w", bg="#ffffff").pack(side="left")
            v = tk.StringVar(value=val); self.vars[key] = v
            tk.Entry(r, textvariable=v, width=16).pack(side="left")
        self.fmt = tk.StringVar(value="mp4"); tk.OptionMenu(right, self.fmt, "mp4","mkv","webm","mov").pack(anchor="w")
        self.timer = tk.Label(right, text="未录制", bg="#fef2f2", fg="#991b1b",
                              font=("", 12, "bold"), anchor="w")
        self.timer.pack(fill="x", pady=4)
        self._session = None; self._rec_out = None
        btns = tk.Frame(right, bg="#ffffff"); btns.pack(fill="x", pady=8)
        tk.Button(btns, text="开始录制", bg="#dc2626", fg="white", command=self.record).pack(side="left", padx=4)
        tk.Button(btns, text="截图", command=self.screenshot).pack(side="left", padx=4)
        tk.Button(btns, text="选输出目录", command=self.pick_dir).pack(side="left", padx=4)
        tk.Label(right, text="录制文件", bg="#ffffff", font=("", 13, "bold")).pack(anchor="w")
        self.file_box = tk.Listbox(right, height=8); self.file_box.pack(fill="both", expand=True)
        tk.Button(right, text="删除选中文件（需确认）", command=self.del_file).pack(anchor="w", pady=4)
        tk.Label(right, text="录后处理（选一个录像文件）", bg="#ffffff", font=("", 12, "bold")).pack(anchor="w")
        prow2 = tk.Frame(right, bg="#ffffff"); prow2.pack(fill="x", pady=2)
        for label, kind in [("转 GIF", "gif"), ("抽音频 MP3", "audio"), ("截缩略图", "thumb"), ("看媒体信息", "probe")]:
            tk.Button(prow2, text=label, command=lambda k=kind: self.postprocess(k)).pack(side="left", padx=2)
        d = detect_ffmpeg()
        self.status = tk.Label(root, anchor="w", bg="#e5e7eb",
            text=("ffmpeg 就绪：" + d["path"]) if d["found"] else d["hint"])
        self.status.pack(fill="x", side="bottom")
        self.refresh()
    def postprocess(self, kind):
        src = filedialog.askopenfilename(filetypes=[("视频", "*.mp4 *.mkv *.webm *.mov"), ("全部", "*.*")])
        if not src: return
        if kind == "probe":
            try: messagebox.showinfo("媒体信息", str(probe_media(src)))
            except Exception as e: messagebox.showerror("失败", str(e))
            return
        ext = {"gif": ".gif", "audio": ".mp3", "thumb": ".png"}[kind]
        out = filedialog.asksaveasfilename(defaultextension=ext, initialfile="out" + ext)
        if not out: return
        cmd = {"gif": build_gif_command, "audio": build_extract_audio_command,
               "thumb": build_thumbnail_command}[kind](src, out)
        self._run(lambda: run_postprocess(cmd, out, kind),
                  lambda p: self.status.configure(text=f"后处理完成 {p}"))
    def refresh(self):
        self.scene_box.delete(0, "end")
        for s in self.proj.scenes:
            self.scene_box.insert("end", ("▶ " if s.id == self.proj.current_id else "  ") + s.name)
        self.src_box.delete(0, "end")
        for s in self.proj.current.sources: self.src_box.insert("end", f"[{s.kind}] {s.name} {s.value}")
        self.file_box.delete(0, "end")
        for r in list_recordings(self.outdir): self.file_box.insert("end", f"{r['name']}  ({r['size']} B)")
    def on_scene(self, _):
        sel = self.scene_box.curselection()
        if sel:
            name = self.proj.scenes[sel[0]].name
            info = self.proj.switch(name, self.transition.get())
            self.status.configure(text=f"已切换到 {info['scene']}（转场 {info['transition']} {info['transition_ms']}ms）")
            self.refresh()
    def add_scene(self):
        name = simpledialog.askstring("加场景", "场景名：", parent=self.root)
        if name:
            try: self.proj.add_scene(name); self.refresh()
            except ValueError as e: messagebox.showerror("失败", str(e))
    def del_scene(self):
        sel = self.scene_box.curselection()
        if sel and messagebox.askyesno("删场景", "确定删除该场景？"):
            try: self.proj.remove_scene(self.proj.scenes[sel[0]].name); self.refresh()
            except ValueError as e: messagebox.showerror("失败", str(e))
    def add_source(self, kind):
        value = ""
        if kind in ("image", "text", "window"):
            value = simpledialog.askstring("来源", f"{kind} 的路径/内容/窗口名：", parent=self.root) or ""
        self.proj.current.add_source(kind, value=value); self.refresh()
    def del_source(self):
        sel = self.src_box.curselection()
        if sel: self.proj.current.remove_source(self.proj.current.sources[sel[0]].id); self.refresh()
    def apply_preset(self):
        pr = get_preset(self.preset.get())
        self.vars["size"].set(f"{pr['width']}x{pr['height']}")
        self.vars["fps"].set(str(pr["fps"])); self.vars["bitrate"].set(str(pr["bitrate_kbps"]))
        self.fmt.set(pr["fmt"])
        self.status.configure(text=f"已应用预设 {self.preset.get()}（{pr['label']}）")
    def _settings(self):
        w, h = (int(x) for x in self.vars["size"].get().lower().split("x"))
        region = self.vars["region"].get().strip()
        return Settings(w, h, int(self.vars["fps"].get()), int(self.vars["bitrate"].get()),
                        self.fmt.get(), os.environ.get("DISPLAY", ":0"),
                        region=Region.parse(region) if region else None)
    def _plan_kw(self):
        seg = self.vars["segment"].get().strip()
        return {"pip": PipOverlay(self.vars["pip"].get()) if self.vars["pip"].get().strip() else None,
                "watermark": Watermark(self.vars["watermark"].get()) if self.vars["watermark"].get().strip() else None,
                "texts": [TextOverlay(self.vars["text"].get())] if self.vars["text"].get().strip() else [],
                "audio": AudioOptions(self.audio.get()),
                "segment_seconds": float(seg) if seg else None}
    def _tick(self):
        if self._session is None: return
        st = self._session.stats(self._rec_out)
        self.timer.configure(text=f"● 录制中 {st['elapsed']}  约 {st['size_bytes']/1048576:.1f} MiB"
                                  + ("（估算）" if st["size_is_estimate"] else ""))
        self.root.after(1000, self._tick)
    def _run(self, fn, done):
        def job():
            try: result, err = fn(), None
            except Exception as e: result, err = None, e
            def finish():
                self._session = None
                if hasattr(self, "timer"): self.timer.configure(text="未录制")
                msg = f"失败：{err}" if err else done(result)
                self.status.configure(text=msg); self.refresh()
            self.root.after(0, finish)
        threading.Thread(target=job, daemon=True).start()
    def record(self):
        try: st = self._settings(); secs = float(self.vars["seconds"].get()); kw = self._plan_kw()
        except Exception as e: messagebox.showerror("参数错误", str(e)); return
        out = os.path.join(self.outdir, f"record.{st.fmt}")
        self.status.configure(text=f"录制中 {secs} 秒 → {out}")
        self._session = RecordingSession(st.bitrate_kbps,
            128 if self.audio.get() != "none" else 0, secs); self._rec_out = out
        self._tick()
        def done(p):
            self._session = None; self.timer.configure(text="未录制")
            return f"录制完成：{p}"
        self._run(lambda: run_record(st, out, secs, **kw), done)
    def screenshot(self):
        try: st = self._settings()
        except Exception as e: messagebox.showerror("参数错误", str(e)); return
        out = os.path.join(self.outdir, "shot.png")
        self._run(lambda: run_screenshot(st, out), lambda p: f"截图完成：{p}")
    def pick_dir(self):
        d = filedialog.askdirectory()
        if d: self.outdir = d; self.refresh()
    def del_file(self):
        sel = self.file_box.curselection()
        if not sel: return
        name = list_recordings(self.outdir)[sel[0]]["name"]
        if messagebox.askyesno("删除文件", f"确定删除 {name}？不可恢复。"):
            delete_recording(self.outdir, name, confirm=True); self.refresh()

def run_gui(proj=None):
    root = tk.Tk(); App(root); root.mainloop(); return 0
