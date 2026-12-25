# FilmShelf · 富士胶片库

在电脑上按机型查找富士胶片配方，用自己的 RAF 文件比较配方效果，批量导出 JPEG。支持 Windows x64 和 Apple 芯片 Mac。界面默认中文，可切换英文，配方名中英并列。

[下载发行版](https://github.com/sky163zy/FilmShelf/releases) · [Windows 指南](Windows/README.md) · [USB 机型与限制](camera/README.md) · [配方来源与署名](docs/SOURCES.md) · [免责声明](docs/DISCLAIMER.md)

## 使用

- **胶片库**　选择相机后仅显示适配配方。可按名称搜索、收藏，并在详情中核对适用机型和机内菜单值。
- **RAW 冲洗**　打开一张或多张照片，切换原图、拖动对比或查看配方效果。按长边或限定宽高缩放，设置 JPEG 质量后批量导出。原图视图使用本地解码结果。模拟效果可能与机内 JPEG 有差别。
- **我的相机**　自动识别 USB 连接的机型。27 款机型设有实验性通信配置，机型筛选范围更广。部分机型只支持手动输入配方。应用在本机保存偏好与备份。

**先备份，再写入。** X-T2、X-T20、X-T3 等机型的 C1–C7 通过整份机身设置传输，恢复可能覆盖其他改动。X-T20 可能忽略自定义设置。其余部分机型采用[逐档通信](camera/DIRECT.md)。具体固件、驱动与机身仍需实测。请先用官方工具另存备份。读数与机内不符时停止操作。

## 公开版内容和出处

公开版自带 **8 套 FilmShelf 原创示例**、双语说明和程序生成的配色示意图，可完全离线使用。感谢 Ritchie Roesch 及 [Fuji X Weekly](https://fujixweekly.com/recipes/) 的配方作者、摄影师。

[来源索引](docs/SOURCES.md)收录 **459 条署名记录，对应 374 篇原文**，可按配方名找到作者、版本和原文。公开版不随附第三方配方库、照片、文章或译文。请遵守作者的[配方署名要求](https://fujixweekly.com/2021/01/11/dont-steal-my-stuff/)和[图文使用说明](https://fujixweekly.com/2019/12/19/tis-the-season-for-stealing/)。

FilmShelf 为独立项目，与 FUJIFILM、Fuji X Weekly 和各配方作者无隶属或代言关系。使用前请阅读[中英免责声明](docs/DISCLAIMER.md)及[相机组件许可与致谢](camera/LICENSES/NOTICE.md)。

## 构建公开版

Windows 10 / 11 x64 需要 Python 3.9 及以上、.NET Framework 4.8 和 WebView2 运行时。将 ZIP 完整解压后启动 `FilmShelf.exe`。详见 [Windows 构建与测试说明](Windows/README.md)。

```powershell
python Windows/build.py --smoke
```

Apple 芯片 Mac 需要 Xcode 命令行工具和 python.org 的 Python 3.14 universal2 框架。构建脚本将应用、PKG 和 ZIP 放入 `.build/public`。应用采用本地临时签名，安装包未经 Developer ID 签名和 Apple 公证。

```bash
./build.sh --public
./tools/installer.sh --public
```

## English

FilmShelf is an independent offline desktop app for Windows x64 and Apple silicon Macs. Browse eight original bilingual examples, filter by camera, compare simulated looks against your RAW files and export JPEGs in batches. The [bibliography](docs/SOURCES.md) links to the original articles and credits their creators. Third-party photos, articles, translations and recipe databases are excluded from the public distribution.

Experimental USB support depends on the model, firmware and driver. Some cameras receive a complete settings backup. Save an independent backup first, compare displayed values with the camera and read the [disclaimer](docs/DISCLAIMER.md) before writing. FilmShelf has no affiliation with FUJIFILM or Fuji X Weekly.
