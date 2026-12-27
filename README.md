# 点阵放映室 · ESP8266 OLED Player

在 128×64 网格上画画，或把电脑上的图片、GIF 和视频投到 TJ-56-654 天气时钟。电脑负责解码和黑白转换，ESP-01S 每次只接收一帧。点「恢复时钟」或播放到结尾，屏幕就回到时间和天气。

<p align="center"><img src="docs/player/preview.png" width="768" alt="Bad Apple!! 中手持苹果的人物剪影，经 128×64 单色点阵转换的静态预览"></p>

[查看 128×64 原始点阵](docs/player/preview-128x64.png) · 上图截自本地《Bad Apple!!》视频约 00:08.5，按原比例缩放，阈值 128。绿色用于预览，实物颜色取决于 OLED 面板。[作品出处与授权说明](docs/player/CREDITS.md)

**本项目是社区衍生版本。** 时钟固件来自 [Andrey Petrochenko（petrochen）的原项目](https://github.com/petrochen/esp8266-weather-clock-opensource/tree/v1.11.1)，基于 [v1.11.1](https://github.com/petrochen/esp8266-weather-clock-opensource/releases/tag/v1.11.1)。保留了原有的天气、校时、网页设置和维护 PIN。本分支增加桌面播放器、局域网传输和实验性拍摄模式。可查阅[原项目 README](README.upstream.md) 和 [MIT 许可证](LICENSE)。

## 先在电脑上试一试

在包含本 README 的项目根目录打开 PowerShell。需要 Python 3.11–3.13，安装时保留 Tcl/Tk。已在 Windows 上测试。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r player\requirements.txt
.\.venv\Scripts\python.exe player\desktop.py
```

没有连接时钟也能点击「本机预览」。先选内置的「奔马」看动画，或打开自己的 MP4、WebM、GIF、PNG、JPG。本机预览和时钟投送保持静音，导出 MP4 时可选择保留原声。完整视频和《Bad Apple!!》帧包均未收录。

![桌面播放器的素材栏、单色预览、帧率和画面控制](docs/player/desktop.png)

## 导出处理后的视频

1. 打开视频，按预览效果调整画面比例、阈值、反色、灰阶抖动和帧率。
2. 点击左侧帧率下方的「导出视频 · MP4」。默认导出 **1280×640 黑白静音视频**。也可选 128×64 原尺寸或 1920×960，放大后保留方形像素。喜欢预览配色可勾选「使用预览的薄荷色」。
3. 原视频有音轨时，可勾选「保留原声」使用第一条音轨。点击「选择位置并导出」，完成后可直接打开所在文件夹。

导出在电脑上完成，无需连接时钟。无论当前播放位置或循环开关如何，都会从头导出完整素材一次。GIF 导出一个周期，静态图片生成 5 秒视频。导出中可取消，原素材不会被覆盖。

<img src="docs/player/export.png" width="492" alt="MP4 导出窗口，示例中选择了 1280×640 并勾选保留原声">

## 像素涂鸦

点击顶部「像素涂鸦」即可在 128×64 格画板上作画。每个格子对应 OLED 上一个像素。点击「实时投到时钟」后，落笔和擦除都会同步到小屏幕，停笔时画面保持。网格和光标只在电脑上显示。已有 p1 投送固件即可使用，无需为画板重新刷机。

![像素涂鸦画板，示例为月夜和屋顶上的小猫](docs/player/doodle.png)

- 左键拖动画线，按住右键临时擦除。可用 1、3、5 像素笔宽，直线和矩形支持拖动预览。填充会翻转连通区域的颜色。
- Ctrl+Z 撤销，Ctrl+Y 重做。清空、反色和载入图片也可撤销。保留最近 100 步。
- Ctrl+S 保存无网格的 128×64 单色 PNG。「载入图片」可继续编辑，切换到素材播放后再回来，当前画作仍在。
- 空格开始或停止投送，Esc 恢复时钟。切换到素材播放也会结束画板投送。避免长时间显示同一静态画面。
- 可以使用 `python player/desktop.py --draw` 直接进入画板。[下载小猫示例 PNG](player/samples/rooftop-cat.png) 可载入画板继续画。

## 投到时钟

1. **准备硬件。** 使用 ESP-01S（1 MB Flash）、SSD1306 128×64 I²C 屏幕。TJ-56-654 上 GPIO0 接 SDA，GPIO2 接 SCL。拆装前断电，使用 3.3 V 烧录器并先备份原固件。
2. **编译本分支。** 按[构建说明](docs/player/BUILD.md)生成固件并核对大小。第一次刷机请参考[上游安装指南](docs/INSTALLATION.md)。如果已装支持网页升级的版本，可用设备的本地升级页和屏幕上的 PIN 上传本分支编译的 `.bin`。上游发布的固件不包含投送功能，切回它会移除本分支的扩展。
3. **连接同一局域网。** 时钟使用 2.4 GHz Wi-Fi。播放器会尝试 `tj56654-clock.local`。如未连接，点击右上角「连接」，输入时钟的局域网 IPv4 地址。
4. **开始播放。** 选择素材后点「投到时钟」。空格暂停或继续，拖动进度条跳转，Esc 恢复时钟。暂停时播放器定期补发当前画面。模块约 2.8 秒没收到有效帧就会退出投送。夜间息屏和维护 PIN 优先显示。

| 画面 | 建议起点 |
| --- | --- |
| 黑白剪影 | 完整显示、阈值 128、关闭抖动，选 15 fps |
| 照片或灰度视频 | 开启灰阶抖动，再调整阈值 |
| 手机拍屏有滚动黑条 | 先试 30 fps 录像、1/30 秒快门。实验性拍摄模式会临时提高面板扫描频率，停止后恢复。效果取决于相机和面板 |

## 实测与限制

早期 `1.11.1-p1` 在接入 OLED 的 ESP-01S 上分别测试了 60 帧和 40 帧。10 fps 档约 9.75 fps，15 fps 档约 14.88 fps，100 帧均收到确认。这里统计的是模块执行刷屏后返回的确认，不能代表相机看到的刷新频率。

本分支的 `1.11.1-player.2` 已通过编译和容量检查。**拍摄模式仍待实机验证**。新客户端可向 p1 投送普通画面，拍摄开关需要新版固件。建议仅在可信局域网使用，禁止将 HTTP 和 UDP 端口映射到公网。详见[传输协议和边界](docs/player/PROTOCOL.md)。

## 目录

- [固件](firmware/weather_clock) · [收帧与显示控制](firmware/weather_clock/player.cpp)
- [桌面端](player/desktop.py) · [像素画板](player/doodle.py) · [MP4 导出](player/movie_export.py) · [传输模块](player/transport.py) · [离线测试](player/test_player.py)
- [构建与验证](docs/player/BUILD.md) · [署名和素材来源](docs/player/CREDITS.md)
