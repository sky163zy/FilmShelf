# FilmShelf · 富士胶片库

按机型查找富士胶片配方，管理相机自定义档位。支持 Android ARM64、Windows x64 和 Apple 芯片 Mac。桌面版可用自己的 RAF 文件比较配方效果，批量导出 JPEG。界面默认中文，可切换英文，配方名中英并列。

[下载发行版](https://github.com/sky163zy/FilmShelf/releases) · [Android 指南](Android/README.md) · [Windows 指南](Windows/README.md) · [USB 机型与限制](camera/README.md) · [配方来源与署名](docs/SOURCES.md) · [免责声明](docs/DISCLAIMER.md)

> **连接相机前**　请先在相机的「连接设定 → 连接模式」中将 USB 模式设为「USB RAW 转换／备份恢复」，再用数据线直连电脑或支持 OTG 的安卓手机。如果已连接，请在没有读写任务时拔下数据线，设置后重新连接。关闭其他占用相机的软件，再打开「我的相机」。

## Android 公开测试版

[下载 Android 1.6.0](https://github.com/sky163zy/FilmShelf/releases/tag/v1.6.0) · [下载 macOS 和 Windows 1.5.1](https://github.com/sky163zy/FilmShelf/releases/tag/v1.5.1)

安卓端需要 Android 9 及以上和 ARM64 处理器，适配三键与手势导航。在「设置」获取配方、样片及增量更新。USB 直连首批尝试 X-T3、X-T2、X-T20 的 C1–C7 读写与整机备份恢复。仅通过模拟测试，X-T20 可能忽略自定义设置。首次写入前请先使用富士官方工具另存备份，并阅读[固件要求和操作说明](Android/README.md)。蓝牙、RAW 冲洗和 JPEG 导出暂未提供。

## 从 Fuji X Weekly 获取公开配方

1. 在桌面版左栏或安卓版「设置」中打开 **获取公开配方**，点击 **一键获取**。应用读取 [Fuji X Weekly 配方目录](https://fujixweekly.com/recipes/)，在本机提取公开设置、作者、原文链接和代表样片，无需登录。订阅文章中未公开的参数会被跳过。
2. 如需更多图片，勾选 **同时下载文中全部可识别样片**。默认先为每款匹配代表样片，同一篇文章的多个版本可能共用照片。额外图片按文章分组，部分照片可能来自同文其他版本。用详情页的左右箭头查看，点击图片放大。完整图库可能需要数 GB 空间及数小时。下载过程可以暂停，或关掉进度面板继续使用应用。
3. 日后从 **检查更新 → 增量更新** 手动获取新内容。应用比较分区、文章修改时间与本地记录，复用已解析的条目和已保存的图片，重试缺图和失败条目。缺少修改时间的文章每 30 天重新检查。中断后再次点击获取即可继续，勾选相同的图库选项可补齐图片。

启动应用不会自动访问网站。获取时仅向 Fuji X Weekly 和它使用的 WordPress 图片服务请求公开内容。程序不读取登录凭据，不上传你的照片、收藏或相机备份。已保存的库可离线使用。网站改版、限流、失效图片或不支持的格式可能导致部分条目暂缺，实际数量以更新结果为准。

- macOS 本地路径为 `~/Library/Application Support/FilmShelf/Library`。
- Windows 本地路径为 `%LOCALAPPDATA%\FilmShelf\Library`。

应用在本机根据参数生成中文名和双语简介。点击配方详情中的原文链接可核对实际参数和摄影署名。请在有权使用的范围内保存并仅作个人查阅，勿将下载内容、缓存或备份提交至 GitHub。

## 使用

- **胶片库**　选择相机后仅显示适配配方。可按名称搜索、收藏，并在详情中核对适用机型和机内菜单值。
- **RAW 冲洗**　打开一张或多张照片，切换原图、拖动对比或查看配方效果。按长边或限定宽高缩放，设置 JPEG 质量后批量导出。原图视图使用本地解码结果。模拟效果可能与机内 JPEG 有差别。
- **我的相机**　自动识别 USB 连接的机型。桌面版有 27 款机型设有实验性通信配置，机型筛选范围更广。部分机型只支持手动输入配方。应用在本机保存偏好与备份。

**先备份，再写入。** X-T2、X-T20、X-T3 等机型的 C1–C7 通过整份机身设置传输，恢复可能覆盖其他改动。X-T20 可能忽略自定义设置。其余部分机型采用[逐档通信](camera/DIRECT.md)。具体固件、驱动与机身仍需实测。请先用官方工具另存备份。读数与机内不符时停止操作。

### 自定义档位和状态

- 在「我的相机 → 配方」中先点档位再选配方。也可以从配方详情点「分配到相机」，再点目标档位。每个档位独立保留配方选择和共享偏移开关。切换档位不会写入相机。「撤销选择」只取消这一档的草稿。重新识别、断开连接或退出应用会丢弃临时选择。
- 「待写入」表示只在应用中选好了配方。预览和两次确认都针对当前档位。X-T3 同一白平衡模式的偏移由机身共享，若只想改当前档位，可关闭共享偏移同步。请留意预览中需手动设置的参数。
- 「已读取」显示上次读取的机内名称，未命名时显示基础胶片模拟。「参数一致」表示可同步字段已经匹配，未执行写入。「已核对」表示写入后回读通过，或此次读取与本机已核对的记录一致。若提示「写入未确认」，先重新读取并核对机内设置，勿直接重试。
- 完整配方名称保存在本机。重新连接后点击「读取并备份」，仅当机身、固件、档位和参数匹配时显示对应记录。其他软件或手动设置的档位不根据基础胶片模拟猜测配方名。

## 公开版内容和出处

公开版自带 **8 套 FilmShelf 原创示例**、双语说明和程序生成的配色示意图，可完全离线使用。感谢 Ritchie Roesch 及 [Fuji X Weekly](https://fujixweekly.com/recipes/) 的配方作者、摄影师。

[来源索引](docs/SOURCES.md)收录 **459 条署名记录，对应 374 篇原文**，可按配方名找到作者、版本和原文。公开版不随附第三方配方库、照片、文章或译文。请遵守作者的[配方署名要求](https://fujixweekly.com/2021/01/11/dont-steal-my-stuff/)和[图文使用说明](https://fujixweekly.com/2019/12/19/tis-the-season-for-stealing/)。

FilmShelf 为独立项目，与 FUJIFILM、Fuji X Weekly 和各配方作者无隶属或代言关系。使用前请阅读[中英免责声明](docs/DISCLAIMER.md)及[相机组件许可与致谢](camera/LICENSES/NOTICE.md)。

## 构建公开版

Windows 10 / 11 x64 需要 Python 3.9 及以上、.NET Framework 4.8 和 WebView2 运行时。双击 MSI 安装，或将 ZIP 完整解压后启动 `FilmShelf.exe`。详见 [Windows 构建与测试说明](Windows/README.md)。

```powershell
python Windows/build.py --smoke
```

Apple 芯片 Mac 需要 Xcode 命令行工具和 python.org 的 Python 3.14 universal2 框架。构建脚本将应用、PKG 和 ZIP 放入 `.build/public`。应用采用本地临时签名，安装包未经 Developer ID 签名和 Apple 公证。

```bash
./build.sh --public
./tools/installer.sh --public
```

## English

FilmShelf is an independent offline app for Android ARM64, Windows x64 and Apple silicon Macs. The [Android preview](Android/README.md) supports button and gesture navigation with experimental USB OTG access for the X-T3, X-T2 and X-T20. RAW processing and JPEG export require the desktop app. Browse eight original bilingual examples, filter by camera, compare simulated looks against your RAW files and export JPEGs in batches. The [bibliography](docs/SOURCES.md) links to the original articles and credits their creators. Third-party photos, articles, translations and recipe databases are excluded from the public distribution.

Use **Get recipes → Download all** to save publicly accessible Fuji X Weekly settings and a representative sample locally. Select **Include all identifiable article photos** to fetch additional images. Use **Check for updates** for incremental refreshes or to resume. Bilingual parameter summaries are generated locally. Photos and articles belong to their creators. Respect the source site's terms and do not redistribute downloaded material.

Before connecting the camera, set Connection Setting → Connection Mode to USB RAW CONV./BACKUP RESTORE. Then connect it directly to your computer or OTG phone with a USB data cable.

Experimental USB support depends on the model, firmware and driver. Some cameras receive a complete settings backup. Save an independent backup first, compare displayed values with the camera and read the [disclaimer](docs/DISCLAIMER.md) before writing. FilmShelf has no affiliation with FUJIFILM or Fuji X Weekly.
