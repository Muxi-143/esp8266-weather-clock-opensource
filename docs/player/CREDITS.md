# 署名与素材来源

## 固件

本分支基于 Andrey Petrochenko 的 [esp8266-weather-clock-opensource](https://github.com/petrochen/esp8266-weather-clock-opensource) 版本 [v1.11.1，提交 eede1aa](https://github.com/petrochen/esp8266-weather-clock-opensource/commit/eede1aab1370)。保留上游 Git 历史、[原始 README](../../README.upstream.md) 及 [MIT 许可声明](../../LICENSE)。固件依赖版本和来源见[上游构建文档](../VALIDATION.md)。本分支新增的代码同样使用 MIT 许可证。

本分支沿用上游 [1be589b](https://github.com/petrochen/esp8266-weather-clock-opensource/commit/1be589b) 的构建流程、PlatformIO 配置和固件打包检查。固件本体仍基于 v1.11.1。

## 画面

| 文件 | 来源和使用范围 |
| --- | --- |
| `docs/player/preview*.png` | 取自使用者提供的本地视频中同一帧的单色缩略图与点阵放大图，仅用于说明显示效果。参考[あにら投稿的《【東方】Bad Apple!! ＰＶ【影絵】》](https://www.nicovideo.jp/watch/sm8628149)。相关作品权利归各自权利人，未随代码授予 MIT 许可。仓库没有收录音轨、完整视频或帧集。 |
| `player/samples/horse.gif` | Eadweard Muybridge 的连续摄影，[Wikimedia Commons 文件页](https://commons.wikimedia.org/wiki/File:Muybridge_race_horse_animated.gif) 标明为公有领域。原文件未修改。 |
| `player/samples/earth.gif` | Marvel 制作，基于 NASA Blue Marble 影像。[Wikimedia Commons 文件页](https://commons.wikimedia.org/wiki/File:Rotating_earth_(large).gif) · [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)。原文件未修改。 |
| `player/samples/moon.png`、`player/samples/rooftop-cat.png`、`player/player.ico` | 为播放器制作的测试图和图标，随本分支代码按 MIT 许可提供。 |

桌面端使用 [Pillow](https://python-pillow.org/) 与 [PyAV](https://pyav.org/)。第三方依赖由使用者安装，分别遵循各自的许可。仓库中的其他上游文档、图片和示例沿用原项目标注。
