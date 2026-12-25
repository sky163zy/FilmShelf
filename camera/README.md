# 富士 USB 机型识别、配方同步和备份恢复

富士胶片库通过内置 USB 组件在 Apple 芯片 Mac 和 Windows x64 电脑上离线工作。应用不上传拍摄内容或设置，不修改相机固件。以下为实验性支持范围。已在 Mac 上使用一台 X-T3 5.11 验证读取和备份。写入与恢复仅通过模拟测试。首次使用前请用富士官方工具另存设置，并拍下重要档位的菜单页面。

| 机型 | 本版尝试写入的条件 | 备份及恢复范围 |
| --- | --- | --- |
| X-T2 | 4.10 起，需匹配三代格式 | C1–C7 通过整机设置传输。白平衡偏移和名称保留机内值 |
| X-T20 | 2.00 起，需匹配三代格式。机身可能忽略自定义设置 | 与 X-T2 相同，须在机身重选档位检查 |
| X-T3 | 5.11，需匹配早期四代格式 | C1–C7 通过整机设置传输。可同步档名，按白平衡模式选择是否修改共享偏移 |
| X100F、X-E3、X-Pro2 | 本版分别从 2.00、1.20、5.00 起尝试三代格式 | 同 X-T2 |
| X-T30 | 需匹配早期四代档位格式及校验 | C1–C7 通过整机设置传输，保留共享白平衡偏移 |
| 另 20 款直连机型 | 需能按顺序选择并读取所有自定义档位，详见[机型列表与限制](DIRECT.md) | 按机型提供 4、6 或 7 档。只备份和恢复可读的静态照片配方字段 |

**首次连接请先读取。** 当读取值与机内菜单不一致时，请勿确认写入或恢复。整机备份机型在修改单个档位时也会回传整份相机设置。恢复会覆盖备份以后的其他改动。写入失败时切勿直接重试。

## X-T2 和 X-T20

[富士 X-T2 固件说明](https://www.fujifilm-x.com/global/support/download/firmware/cameras/x-t2/)在 4.10 条目中说明 X Acquire 可保存和读取自定义设置。[X-T20 固件说明](https://www.fujifilm-x.com/global/support/download/firmware/cameras/x-t20/)在 2.00 条目中列出备份功能，但[官方兼容说明](https://www.fujifilm-x.com/global/support/compatibility/cameras/x-t20/)将自定义设置列为例外。因此，达到固件门槛也无法保证相机能接受档位变更。手动设置入口为「图像质量设置 → 编辑 / 保存自定义设置」。

三代机身尝试使用 [grawji 公开的 X100F 档位记录及验证状态](https://github.com/p5k369/grawji/blob/main/docs/enable-bank-writing.md)。X-T2、X-T20、X-Pro2 和 X-E3 的具体布局仍属推测。应用要求头部机型一致、长度 5660 字节、七档均有可识别的字段。以首档胶片模拟偏移 3909、每档间隔 256 字节核对所有档位，配方修改限于模式、色温、胶片模拟、动态范围、色彩、锐度、明暗、颗粒和降噪对应的字节。保留共享偏移和名称。未使用 X-T3 的校验算法。X-T30 另行检查 33404 字节的早期四代布局和校验，仍需实测。

如果主动读取时发现不匹配的候选格式，应用会停止。对于头部机型正确但格式未知的候选备份，原始副本可能保存在备份文件夹内的 `Unrecognized` 子目录。此副本仅供本地检查，不能用于恢复。不要公开原始文件或机身编号。

## 机型识别

启动、插拔、唤醒、手动刷新时，macOS 的 IOKit 通知驱动程序检查富士 USB 设备。优先检查明确的产品名称，若名称通用，参考 [libgphoto2 设备表](https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/library.c#L2523-L2620) 中的富士产品标识符，例如 04cb:02cd（X-T2）、04cb:02d4（X-T20）、04cb:02dd（X-T3）、04cb:02fc（X-T5）。对共享的 04cb:02ea 或名称冲突的设备保留待识别状态，进一步交给 PTP。型号匹配保留 II、III、S、ES 等后缀。产品名称和标识符仅用于发现设备和展示操作入口。

如名称无法确定，应用发出只读的 identify 请求。它只在 USB 成像接口发送 PTP GetDeviceInfo，不打开备份会话，不返回机身编号。应用不自动下载设置。已连接多台、未知型号或缺少 USB 读写方案时禁止档位操作。旧连接返回的结果会被丢弃。写入仍单独核验实际机身与预览令牌。

「我的相机」下统一显示「配方」「备份」。不支持 USB 读写的机型仅显示对应配方与手动设置。新备份在同名 JSON 中写入机型，旧版缺少该字段时按当时唯一的 X-T3 格式处理。机型只作初筛，同一机型的其他机身仍不能恢复该备份。

## Windows USB 连接

- 请先在相机的「连接设定 → 连接模式」中将 USB 模式设为「USB RAW 转换／备份恢复」，再用数据线直连电脑。退出其他相机管理或导入工具。远程桌面会话下，应用只能看到 Windows 实际识别的 USB 设备。
- 使用 Windows 配置管理器枚举在场的富士 USB 设备。已知产品标识符可直接显示型号。若不能确定型号，应用只读查询 GetDeviceInfo。连接状态中使用本次运行的临时摘要区分设备，避免暴露设备的原始 PnP 路径。多台富士设备同时连接时暂停操作。
- 使用 Windows 便携设备接口 WPD 和 MTP 扩展传输，由系统管理 PTP 会话。只有设备已使用兼容 WinUSB 的驱动且未找到 WPD 接口时，才可尝试内置 libusb。应用不安装或更换驱动。若系统禁止相关指令，识别成功的相机也可能无法同步。失败时请检查连接模式并重新读取，请勿更换系统驱动或直接重复写入。
- 支持机型、档位数、固件限制和恢复范围与上表一致。Windows 实现使用模拟 USB 应答测试，尚未用实体机身确认。第三方实验性写入可能覆盖现有设置或仅部分生效。用户需核对读取内容、备份和变更明细，自行决定是否写入。
- 从项目根目录运行 `python -B camera/test_windows.py -v` 可检查 PnP 匹配、WPD 数据分块、机型切换、读写恢复和短传输保护。Windows 系统还会验证 COM 属性对象的 ABI。测试不枚举或操作实际相机。

实现依据为 Microsoft 的 [MTP 扩展说明](https://learn.microsoft.com/en-us/windows/win32/wpd_sdk/supporting-mtp-extensions)、[读取属性](https://learn.microsoft.com/en-us/windows/win32/wpd_sdk/issuing-the-getdevicepropvalue-command)和[设置属性](https://learn.microsoft.com/en-us/windows/win32/wpd_sdk/issuing-the-setdevicepropvalue-command)。COM 声明与常量根据 Windows SDK 和 Microsoft [windows 0.62.2](https://docs.rs/windows/0.62.2/windows/Win32/Devices/PortableDevices/index.html) 的公开接口核对。

## X-T3 读写条件

- 内置 CPython、libusb 和配方解析依赖，无需安装 Python、pip 包或 Homebrew。
- 只允许一台富士相机连接。X-T3 固件 5.11 可预览及尝试写入。若其他固件的备份仍能通过版本布局与校验检查，仅开放读取。
- 将相机的「连接设定 → 连接模式」设为「USB RAW 转换／备份恢复」。关闭可能占用相机的其他软件，电池充足后用数据线直连电脑。相机保持开启，完成期间勿拔线或关机。
- 首次写入前，建议先用富士官方工具另存一份设置备份，再在应用内读取并核对 C1–C7。优先在不常用档位测试。读回通过后，在机内重新选择该档，检查数值并试拍。

[富士 X-T3 中文手册](https://fujifilm-dsc.com/zhs/manual/x-t3/connections/computer/index.html)说明了连接和备份方式。[富士固件页](https://www.fujifilm-x.com/global/support/download/firmware/cameras/x-t3/)列出了 5.11。[fujistuff](https://pypi.org/project/fujistuff/0.1.1/) 作者报告在 Mac 上用 5.11 实测过整份备份读写。本项目未获富士官方认证。

## X-T3 识别与字段边界

模块用系统接口或 PyUSB 枚举富士 USB 设备，从每次 PTP 会话的 GetDeviceInfo 读取厂商、型号、固件、机身编号，再检查连接模式。固件值取自相机。[X-T3 5.11 的公开日志](https://github.com/eggricesoy/filmkit/issues/5)显示 X-T3 (5.11) 和 168 个属性，未提供新机型的直接档位接口。[早期固件的设备描述日志](https://github.com/gphoto/gphoto2/issues/367)可供核对字段顺序。测试夹具使用合成数据，不包含真实机身的备份。

| 能力 | 实现与限制 |
| --- | --- |
| 上游标记为 write | 档位名称、开尔文色温、除色温模式外的已识别白平衡偏移。机内名称仅使用可打印 ASCII，最长 25 个字符，长名会预先显示简写。 |
| 上游标记为 read | 胶片模拟、动态范围、色彩、高光、阴影、锐度、降噪、颗粒以外的彩色效果、白平衡模式和色温模式的偏移。这些值可解码及构造，写入效果需要实机核对。预览会标记发生变化的相关字段，确认实验性写入后才会发送。 |
| 颗粒强度 | 上游标记为 write，可设关、弱或强。 |
| 白平衡 | 每个模式共享一对红蓝偏移。同一模式下不同档位可能互相影响。可选择保留已存偏移。自定义测光白平衡或未列出的值会保留原值，并要求手动处理。 |
| 需另行检查 | ISO、曝光补偿、闪光灯、图像质量、画幅比例、黑白暖冷调整和其他补充说明不写入。动态范围优先级保留机内原状，如有需要请在相机上关闭。多重曝光只写入第一组参数，后续曝光需手动处理。 |

## 整机设置备份、写入与恢复

macOS 备份位于 `~/Library/Application Support/FilmShelf/Backups`，Windows 备份位于 `%LOCALAPPDATA%\FilmShelf\Backups`。请将同名的 .bin 和 .json 一起保留。原始备份可能含相机和镜头序列号，不应公开。应用使用机身编号摘要匹配设备。

- read 是主动读取，before 是每次下发前重新获取的原始备份，verified 是成功后的回读，check 是回读不一致时保留的现场副本。
- 预览将目标字段叠加在当前设置上。提交前再读一遍，检查同一机身和固件，比较所有非易变字节。若设置已改变或预览超过五分钟，需重新预览。每次仅允许一个任务。正常配方写入只会改变所选档位、经选择的共享白平衡偏移及备份校验字段。
- 恢复仅接受本程序保存、校验完整且与当前机身和固件一致的备份。恢复会同时覆盖其他档位及整机设置。无法解码的差异按字节数提示。早期四代机型恢复时沿用当前机身的易变字段，重新计算校验值。
- 读取、回传、回读各用独立的 USB 会话。回读会核对格式、适用的校验值和全部非易变字节。设备忽略参数、出现额外差异、校验失败或中途断线时，程序会保留原始备份并报错。请先检查相机并重新读取，程序不会自动重试或盲目回滚。

### X-T3 5.11 机身校验差异

部分 X-T3 的 USB 备份加法校验与固定公式有偏差。依据 [grawji 的增量校验处理](https://github.com/p5k369/grawji/pull/112)，FilmShelf 1.5.1 仅对已识别的 X-T3 5.11 从两次完整、一致的实时读取中获取本机校验基准。档位布局、枚举、长度或机身标识不符时停止。此模式显示实验性提示。提交前重新读取并匹配预览基准，回读时沿用同一基准核对两次读取及非易变字节。恢复时还会核对原始备份的摘要、机身、固件和基准。两次读取一致只能证明数据稳定，不能证明机身会接受写入。

写入并回读通过后，程序在本地备份目录单独保存该档配方的中英文名和参数摘要。重新读取时，只有机身、固件、档位和可见参数均匹配才显示已核对的配方名。该记录不参与设备通信，也不会替代原始备份。

## 本地调用与验证

从项目根目录运行以下离线检查。第一条只加载依赖，第二条使用合成的相机备份和模拟 USB 传输。两条都不会读写物理相机。

```sh
printf '%s' '{"action":"diagnose"}' | python3 -I -S -B camera/bridge.py
python3 -I -S -B camera/test_bridge.py -v
```

bridge.py 从标准输入读取一个 UTF-8 JSON 对象，向标准输出返回一个 JSON 对象。请读取 ok 判断结果，失败时包含 code、error 和 errorEN。除 diagnose 和 identify 外，应用均应提交当前检测到的 model。

| action | 补充输入 | 主要返回 |
| --- | --- | --- |
| diagnose | 无 | 解释器版本和档位数量 |
| identify | 无 | 只读探测所得 model 和可用的 firmware，不返回序列号 |
| read | 无 | firmware、slots、activeSlot、backup |
| backups | 无 | backups 文件名列表和 directory |
| preview | slot 为当前机型实际支持的 C 档，recipe 为库中记录，includeSharedWB 控制共享偏移 | 当前 slots、changes 差异、warnings 与 warningsEN、unverified 和 token |
| restorePreview | backup 为所列文件名 | 与当前机型恢复范围相符的差异及确认令牌 |
| commit | 传入预览 token、布尔值 confirm。若有实验字段，另需 allowUnverified | 仅确认并校验通过时返回 verified 为真、写入前 backup 和写后 readback |

无差异时不生成令牌。调用端必须让用户核对预览并明确确认。若无实机，测试程序不会伪装相机已连接。开发者可用 `python3 -I -B camera/make_vendor.py /tmp/filmshelf-wheels` 从指定目录的原始 wheel 重建离线依赖，缺少时脚本会向 PyPI 下载并核对固定摘要。许可和源码见 [第三方声明](LICENSES/NOTICE.md)。
