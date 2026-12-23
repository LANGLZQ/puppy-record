# 小狗录屏 puppy-record v1.2.0

场景/来源模型（学 OBS）+ 系统 ffmpeg 真录制/多来源合成/截图/RTMP 推流，纯标准库+tkinter，
无广告无会员无强制水印。不内置 ffmpeg 二进制，用系统装的。

## 功能
- 场景：新建/删除/切换，转场 cut/fade/slide + 时长设置；来源：屏幕/窗口/图片/文本
  （图片/文本来源可转成真叠加层 `scene_to_overlays`）
- **多来源合成（v1.1）**：画中画（第二视频/图片，位置/大小/边框）、图片水印
  （位置/宽度/不透明度）、文本叠加（drawtext，自动找 CJK 字体，字体缺失诚实降级跳过并提示），
  生成 ffmpeg `filter_complex` 并可真渲染；`composite` 也能给已有录像加叠加，
  不给 `--main` 时用 testsrc2 测试画面验证
- **区域录制（v1.1）**：`--region x,y,w,h`（w/h 偶数校验）；Linux x11grab 偏移、
  Windows gdigrab offset、macOS 采集后 crop（未真机验证，命令生成时提示）
- **录制预设（v1.1）**：内置 高清 hd / 流畅 smooth / 小文件 small / 竖屏 vertical /
  教学 tutorial / 4k（分辨率/帧率/码率/格式/编码器/x264 preset），可保存自定义预设
  （JSON 白名单字段，推流密钥永远进不了预设文件），CLI 列/用、GUI 一键应用
- **音频选项（v1.1）**：静音 none / 系统声 system / 麦克风 mic / 混音 mix（amix+增益），
  Linux PulseAudio / Windows dshow / macOS avfoundation 命令构建，设备名可配；
  **音频采集未真机验证**，生成命令时明确提示并给查设备的方法
- **计时与分段（v1.1）**：时长上限 `--seconds`、自动分段 `--segment 秒`
  （segment muxer，输出自动变 `名_%03d.mp4`）、录制统计（已录时长/大小估算，GUI 实时显示）、
  `estimate` 预估文件大小
- 录制参数：分辨率（偶数校验）/帧率/码率/格式 mp4/mkv/webm/mov/编码器 libx264/libx265/libvpx-vp9
- 真录制：Linux x11grab / Windows gdigrab / macOS avfoundation
- 截图（单帧 PNG，支持区域）、RTMP 推流（密钥只在内存、展示打码、绝不落盘）
- 录制文件管理：列表/删除（需确认、防路径穿越）；无 ffmpeg/无显示诚实报错并给安装命令
- GUI 场景/来源列表+预设/音频/区域/分段/叠加参数面板+录制计时；CLI 见下

## 用法
```bash
python puppy_record.py                 # 图形界面
python puppy_record.py check           # 查 ffmpeg/显示环境
python puppy_record.py presets                       # 列内置+自定义预设
python puppy_record.py preset-save 我的课 --size 1600x900 --fps 25
python puppy_record.py cmd --preset 竖屏 --region 100,50,720,1280 --audio mix --segment 600 --output rec.mp4
python puppy_record.py record --preset hd --seconds 60 --text "第1课" --pip cam.mp4 --output a.mp4
python puppy_record.py composite --main in.mp4 --pip cam.mp4 --watermark logo.png --text 标题 --seconds 30 --output out.mp4
python puppy_record.py composite --size 1280x720 --seconds 3 --text 测试 --output test.mp4  # testsrc 验证合成链
python puppy_record.py estimate --bitrate 6000 --seconds 3600 --audio-bitrate 128
python puppy_record.py screenshot --region 0,0,640,360 --output shot.png
PUPPY_RTMP_KEY=你的密钥 python puppy_record.py rtmp-cmd --server rtmp://live.example.com/app  # 只显示打码命令
```

## 诚实短板
多来源合成是「录制/合成时一条 filter_complex」，不是 OBS 式实时预览画布：无拖拽排版、
无源吸附/变换手柄、转场仍只记录设置未在合成层渲染、窗口来源仍只建模（用区域代替）、
无摄像头直采（画中画用文件/图片来源）、无硬件编码（NVENC/QSV）选择、无音频电平表/降噪。
音频三平台命令已构建但未真机验证（设备名因机器而异）；Windows/macOS 采集未真机验证
（Linux Xvfb 区域真录 + testsrc 合成真渲染验证过）。composite 默认不保留主文件音轨。

## v1.2 录后处理
```bash
python puppy_record.py probe rec.mp4                              # 时长/编码/分辨率
python puppy_record.py gif rec.mp4 --start 00:05 --duration 3 --width 480 --output demo.gif
python puppy_record.py trim rec.mp4 --start 00:10 --end 00:25 --output clip.mp4   # 流拷贝快切
python puppy_record.py trim rec.mp4 --start 10 --duration 5 --reencode --output clip.mp4
python puppy_record.py audio rec.mp4 --output rec.mp3             # mp3/wav/m4a/ogg
python puppy_record.py thumb rec.mp4 --at 00:03 --output cover.png
# 以上均可加 --dry-run 只看命令不执行；GUI 有对应按钮行
```
GIF 用 palettegen/paletteuse 调色板（比直转清晰且小）；trim 默认流拷贝切点在关键帧附近，
要帧精确加 --reencode。