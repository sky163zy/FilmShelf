# FilmShelf · Windows x64

## 打开应用

1. 使用 Windows 10 或 11 x64。请确认有 .NET Framework 4.8 和 [Microsoft Edge WebView2 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)。便携包内含 Python、RAW 解码、USB 模块及本地资料。首次使用无需安装 Python。
2. 双击 MSI 为当前用户安装，从开始菜单启动 FilmShelf。可在 Windows 设置的「应用」中卸载。使用便携版时，将 ZIP 完整解压到本地文件夹，再双击 `FilmShelf.exe`。请保留同级的 DLL 和文件夹。当前程序没有代码签名，打开前请核对来源和 SHA-256。
3. 胶片库默认中文，按机型筛选后可查看兼容机型和各项菜单值。按 **Ctrl+3** 打开「RAW 冲洗」，按 **Ctrl+O** 选择一张或多张 RAF、JPEG、PNG 或 TIFF。选择配方，拖动分隔线比较，再设定 JPEG 尺寸、质量和输出目录。先试导一张，检查明暗与颜色。Windows 版使用 LibRaw，结果可能与相机和 Mac 不同。

## 本地导入与导出

打开左栏「导入与导出」，选择本地 JSON 或 CSV 文件。可导出单条配方、收藏、导入库、示例或全部配方。请参考[格式说明](../docs/FORMAT.md)。新库保存在 `%LOCALAPPDATA%\FilmShelf\Public\Imported`。升级不读取或删除旧库。

## 连接相机

**请先在相机的「连接设定 → 连接模式」中将 USB 模式设为「USB RAW 转换／备份恢复」，再用数据线直连电脑。** 关闭其他相机软件。若之前已插线，确认没有读写任务后拔线，设置好再重新连接。「我的相机」会根据连接情况刷新。读取前先用官方工具保存独立备份。确认读取内容与机内一致后再预览写入或恢复。若只识别到机型，请参阅 [USB 说明](../camera/README.md)。应用不会替换 USB 驱动。不要在写入时断线、休眠或关闭电源。

偏好保存在 `%LOCALAPPDATA%\FilmShelf`，备份在其中的 `Backups` 文件夹。请保管好备份，不要上传至公开仓库。参阅[来源](../docs/SOURCES.md)和[免责声明](../docs/DISCLAIMER.md)。

## 从源码构建

在包含本目录的仓库根目录运行下列命令。构建需要 64 位 Windows、.NET Framework 4.8、Python 3.9 或更新版本。带 `--smoke` 的构建会打开实际窗口，检查配方卡片及 USB 机型配置后自动退出，不连接相机。

```powershell
python Windows/build.py --smoke
Get-FileHash .build/dist/FilmShelf-1.7.0-Windows-x64.zip
# 可选，使用 WiX Toolset 3.14.1 的工具目录制作 MSI
python Windows/installer.py .build/dist/FilmShelf-1.7.0-Windows-x64.zip --wix .build/wix/tools
```

脚本使用系统 C# 编译器，下载固定版本的 CPython、WebView2 SDK、NumPy、Pillow 和 rawpy，核对 SHA-256 后打包。离线构建可按 [prepare.py](prepare.py) 的 `ARCHIVES` 清单预置文件到 `.build/win-deps`。测试使用包内的解释器。没有桌面的构建环境可省略 `--smoke`。

## English

Extract the entire Windows x64 archive and run `FilmShelf.exe` next to its DLLs. Requires .NET Framework 4.8 and the Microsoft Edge WebView2 Runtime. Select English in the app. Use **Ctrl+3** to open the editor and **Ctrl+O** to choose photos. Preview a single export before starting a batch. USB write and restore are experimental. Check the [device notes](../camera/README.md), [attribution](../docs/SOURCES.md) and [disclaimer](../docs/DISCLAIMER.md).
