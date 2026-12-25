# FilmShelf for Android

支持 Android 9 及以上的 ARM64 手机。请更新 Android System WebView。浏览和收藏配方无需相机，直连需要支持 USB Host / OTG 的手机及数据线。三键和手势导航按系统报告的可用区域排版，横屏、竖屏、挖孔与软键盘使用同一套边距计算。返回键或侧滑可逐层关闭详情和预览。

## 快速开始

1. 安装 [Android 公开测试版](https://github.com/sky163zy/FilmShelf/releases/tag/v1.6.0) 的 APK。公开版内置 8 套原创示例，默认中文。在「设置」可切换英文、获取公开配方和样片或增量更新。下载时请保持应用在前台。
2. **先将相机 USB 模式设为「USB RAW 转换／备份恢复」**。如已连接，请在没有进行传输时断开并重新连接。如手机有 OTG 开关，请打开。一次只接一台相机，允许 FilmShelf 访问 USB 设备。必要时在「我的相机」点「重新识别」。
3. 用富士官方工具在电脑另存备份。手机端点「读取并备份」，逐项与机身的 C1–C7 核对。如果读数有误，请停止操作。
4. 选择一个档位和配方，核对预览中的变化、共享设置及需手动调整的参数。选配方只会产生该档草稿。两次确认后才会回传机身设置，请保持供电并勿拔线。只有回读匹配时才会显示「已核对」。未确认时请查验机身和重新读取，勿盲目重试。
5. 在「备份」中选取同一机身和固件的备份，先预览再确认。**恢复会覆盖整份机身设置，包括其他档位及部分非配方设置。** 应用私有目录内的备份、下载内容和收藏会在卸载或清除数据时删除。两种版本的应用数据相互独立。

## 实验性 USB 支持

| 机型 | 固件检查 | 限制 |
| --- | --- | --- |
| X-T3 | 5.11 | 校验备份格式。可同步名称，同一白平衡模式的偏移可能影响其他档位 |
| X-T2 | 4.10 起 | 尝试三代设置布局，保留机内档名和白平衡偏移 |
| X-T20 | 2.00 起 | 同上，机身可能忽略自定义设置，请重选档位并核对 |

以上为应用的检查条件。安卓端仅完成模拟器与模拟 USB 测试，尚未在这三台实体机身上确认。三代布局依据其他型号的公开资料推定，详见[机型依据与风险](../camera/README.md)。不符合条件的机型可使用配方库手动设置。此版本暂未提供蓝牙和桌面版的 RAW 冲洗。

## 构建和测试

使用 JDK 17、Gradle 8.11.1、Android SDK Platform 35、Build Tools 35.0.0 和 Python 3.11 或更高版本。在仓库根目录执行以下命令，首次构建须联网获取依赖。

```sh
python3 -B Android/tests/test_mobile.py -v
cd Android
gradle assembleCommunityDebug
```

调试 APK 位于 `build/outputs/apk/community/debug/`。发行包使用 `gradle assembleCommunityRelease` 构建，再用自己的密钥和 Android SDK 的 `apksigner` 签名。请保留签名密钥用于后续升级，切勿提交密钥。`full` 变体只用于有权使用的本地完整库，需通过 `FILMSHELF_LIBRARY` 提供兼容的库目录，不参与公开分发。

原生 Java 处理 USB 授权、PTP 端点、系统栏和二次确认。本地 WebView 复用配方与档位界面，Chaquopy 嵌入 Python 运行相机协议、备份和更新逻辑。未连接设备时不会调用系统 USB 传输。在专用的 Android 14 或 15 ARM64 模拟器中安装上述调试版，选择中文、默认视图，断开所有物理 USB 设备。将 `ANDROID_SERIAL` 指向该模拟器，在 Android 目录执行 `bash tests/smoke.sh community`。可在系统切换为手势导航后执行 `EDGE_SWIPE=true bash tests/smoke.sh community`，用边缘滑动触发返回。测试需要软键盘，使用 Android 默认调试签名。测试所用的模拟设备和数据不打包进应用。

请阅读[来源与署名](../docs/SOURCES.md)、[免责声明](../docs/DISCLAIMER.md)和[依赖说明](../camera/LICENSES/NOTICE.md)。项目与 FUJIFILM 和 Fuji X Weekly 无隶属关系。公开包不含第三方配方库、样片或机身备份。
