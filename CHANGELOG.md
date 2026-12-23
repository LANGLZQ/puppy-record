# 更新日志

## v1.2.0（2026-12-22 晚上轮）
- 录后处理（学 ShareX/ScreenToGif 快速剪辑与 GIF）：gif 高质量调色板 GIF（palettegen/paletteuse
  单命令、起止/帧率/宽度）、trim 剪辑（默认流拷贝快切，--reencode 帧精确）、audio 抽音频
  mp3/wav/m4a/ogg、thumb 任意时刻缩略图、probe 媒体信息（ffprobe 解析时长/编码/分辨率）。
  全部支持 --dry-run 预览命令；无音轨抽音频给人话报错。
- GUI 新增录后处理按钮行（转 GIF/抽音频/截缩略图/看媒体信息）。
- 测试 18→22；自检：composite 真合成后 probe/gif/trim/thumb 真跑校验文件头与尺寸。
## v1.1.0（2026-12-22）
- 多来源合成：画中画（第二视频/图片，位置/大小/边框）+ 图片水印（不透明度）+
  文本叠加（drawtext，自动找字体、缺失降级提示），filter_complex 真渲染；
  新增 composite 子命令（已有录像加叠加 / testsrc 验证），场景图片/文本来源可转叠加层。
- 区域录制 --region x,y,w,h（偶数校验）：Linux x11grab 偏移 / Windows gdigrab offset /
  macOS crop 降级（提示未真机验证），CLI/GUI 入口，截图同样支持。
- 录制预设：内置高清/流畅/小文件/竖屏/教学/4K + 自定义预设保存（白名单字段，
  密钥不落盘），CLI presets/preset-save/--preset，GUI 一键应用。
- 音频选项模型：静音/系统声/麦克风/混音（amix+增益），三平台命令构建+未真机验证提示。
- 计时与分段：时长上限、--segment 自动分段、录制统计（已录时长/大小估算，GUI 实时）、
  estimate 预估；编码器可选 libx264/libx265/libvpx-vp9。
- 测试 8→18；自检：testsrc+画中画+水印+中文文本真合成、5 秒分 3 段、Xvfb 区域真录均校验通过。

## v1.0.0（2026-12-22）
- 首版：场景/来源录屏：系统 ffmpeg 真录制/截图/RTMP 推流（无广告）
- 纯标准库+tkinter，中文界面，无广告无会员无弹窗。
- CLI+GUI+单测+PyInstaller 打包工作流齐备。短板见 README。
