# FilmShelf · 富士胶片库

按机型查找富士胶片配方，管理相机自定义档位。支持 Android ARM64、Windows x64 和 Apple 芯片 Mac。桌面版可用自己的 RAF 文件比较配方效果，批量导出 JPEG。界面默认中文，可切换英文，配方名中英并列。

[下载发行版](https://github.com/sky163zy/FilmShelf/releases) · [Android 指南](Android/README.md) · [Windows 指南](Windows/README.md) · [USB 机型与限制](camera/README.md) · [配方来源与署名](docs/SOURCES.md) · [免责声明](docs/DISCLAIMER.md)

> **连接相机前**　请先在相机的「连接设定 → 连接模式」中将 USB 模式设为「USB RAW 转换／备份恢复」，再用数据线直连电脑或支持 OTG 的安卓手机。如果已连接，请在没有读写任务时拔下数据线，设置后重新连接。关闭其他占用相机的软件，再打开「我的相机」。

## 1.7.0 · 本地配方导入与导出

[下载 1.7.0](https://github.com/sky163zy/FilmShelf/releases/tag/v1.7.0) · [格式与示例](docs/FORMAT.md) · [Android 指南](Android/README.md)

公开版内置 8 套原创双语配方及程序绘制的配色示意图。所有配方操作在本机进行，不访问外部配方网站。旧版的在线采集和更新功能已移除，升级不会删除或自动加载旧版缓存。

1. 在桌面左栏、安卓胶片库或「设置」中打开 **导入与导出**，选择本地 JSON 或 CSV。可先导出「原创示例」作为模板，表格文件请保存为 CSV UTF-8。
2. 相同配方自动跳过，同名不同参数分别保存。无法识别的字段或机型会中止整批导入，已有配方保留。文件中的适配机型由用户提供，请核对后再应用。
3. 在详情页导出单套，或选择全部配方、收藏、已导入、原创示例。只交换文字及参数，不包含相机设置备份、个人照片或收藏标记。作者和来源仅作文字展示。
4. Mac 导入库位于 `~/Library/Application Support/FilmShelf/Public/Imported`，Windows 为 `%LOCALAPPDATA%\FilmShelf\Public\Imported`。Android 使用应用私有目录，请在卸载前自行导出。

Android 9+ ARM64 支持 USB OTG、三键与手势导航。安卓端目前仅对 X-T3、X-T2 和 X-T20 开放实验性通信，通过了模拟测试，尚未实机确认。RAW 冲洗和批量 JPEG 导出仅限桌面版。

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

## 来源与使用权限

请仅导入及分享有权使用的资料。请勿提交私人数据库、备份和照片。参阅[示例来源](docs/SOURCES.md)、[免责声明](docs/DISCLAIMER.md)和[相机组件许可与致谢](camera/LICENSES/NOTICE.md)。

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

FilmShelf runs offline on Android ARM64, Windows x64 and Apple silicon Macs. The public edition ships with eight original examples and generated illustrations. Open **Import & export** to exchange local UTF-8 JSON or CSV files. Export examples for a template. See the [format guide](docs/FORMAT.md). No website importer or automatic migration of old caches is included.

Desktop builds support RAW previews and JPEG batch export. Before connecting, set USB mode to **USB RAW CONV./BACKUP RESTORE**. Save an independent manufacturer backup first. Experimental USB transfers may overwrite unrelated settings. Check the [device notes](camera/README.md) and [disclaimer](docs/DISCLAIMER.md).
