# 编译与验证

从本分支根目录执行。需要 Arduino CLI 1.4.1 和 Python 3。Windows 上建议使用较短的项目与 Arduino 数据目录，避免编译器头文件路径过长。

## 固件

```sh
arduino-cli config add board_manager.additional_urls https://arduino.esp8266.com/stable/package_esp8266com_index.json
arduino-cli core update-index
arduino-cli core install esp8266:esp8266@3.1.2
arduino-cli lib install --no-deps "Adafruit BusIO@1.17.4" "Adafruit GFX Library@1.12.4" "Adafruit SSD1306@2.5.16" "ArduinoJson@7.4.2" "WiFiManager@2.0.17" "ESPAsyncTCP@1.2.4" "AsyncHTTPRequest_Generic@1.13.0"
arduino-cli compile --fqbn "esp8266:esp8266:generic:eesz=1M64,FlashMode=dio,xtal=80" --warnings all --build-path build firmware/weather_clock
```

使用生成的 `build/weather_clock.ino.bin`。上传前用上游 [容量检查工具](../../tests/check_build_size.py) 检查。将下面的工具路径换成 Arduino 安装目录下实际的 `xtensa-lx106-elf-size` 路径，Windows 上文件名带 `.exe`。

```sh
python tests/check_build_size.py build --size-tool /path/to/xtensa-lx106-elf-size
```

本分支在上述配置下编译的二进制为 478,112 字节，静态内存为 38,448 字节，指令区含缓存为 62,007 / 65,536 字节。上游为 1 MB Flash 预留了双镜像和擦除空间，建议保持单个镜像不超过 479,232 字节。该预算不能替代实际升级测试。

## 桌面端

按[首页步骤](../../README.md)安装依赖。以下测试无需时钟，会验证画笔轨迹、局部填充、撤销重做、停笔刷新、位序、像素处理、示例文件、数据包、超时与旧版本兼容性。[导出测试](../../player/test_export.py) 使用临时生成的画面和静音音轨，检查像素、分辨率、帧率、默认静音、AAC 保留、其他音频转码、取消和防止覆盖源文件。需要 PyAV 支持 libx264 和 AAC 编码。

```sh
python -m unittest discover -s player -p "test_*.py" -v
```

## OLED 布局验证

安装支持 C++17 的编译器。将下面两处库路径替换为本机已安装的路径。

```sh
python tests/render_display.py --arduinojson /path/to/ArduinoJson/src --gfx /path/to/Adafruit_GFX_Library --output build/display-preview
```

测试用 Adafruit GFX 的字体和绘图代码渲染四个方向，检查换行、裁切和年月日顺序。打开 `build/display-preview/index.html` 可检查模拟画面。

## 硬件回归

- 连接 OLED，确认时钟联网、时间同步、天气刷新和网页配置正常。
- 投送图片和视频，测试暂停、跳转、循环、停止以及断开发送后的自动恢复。
- 对比开启和关闭拍摄模式时的手机录像，保持构图、快门、帧率与亮度不变。结束投送后检查面板恢复情况。
- 发布新固件前单独验证网页升级、断线恢复和长时间运行。上游的测试记录只适用于其对应版本。
