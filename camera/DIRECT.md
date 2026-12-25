# USB 配方档位

本模块只处理静态照片档位，按 [Fuji X Weekly 公布的兼容型号](https://fujixweekly.com/2026/08/20/new-send-recipes-to-your-camera-directly-from-the-fuji-x-weekly-app/) 与富士机身手册列入 20 款候选机身。接线后还要成功读取实际档位。不同固件表现可能不同。以下是尝试连接的范围，未逐台进行实机测试。

| 机身自定义档位 | 型号 |
| --- | --- |
| C1–C7 | X-Pro3、X100V、X-T4、X-E4、X-T30 II、X-H2S、X-H2、X-T5、X100VI、X-T50、X-E5、X-T30 III、GFX100RF |
| C1–C6 | GFX100S、GFX 50S II、GFX100 II、GFX100S II |
| C1–C4 | X-S10、X-S20、X-M5 |

- **连接前**　先在机身保存尚未保存的菜单修改。使用数据线连接一台相机，选择 USB RAW CONV./BACKUP RESTORE，关闭其他占用设备的软件。相机只返回部分属性、缺少机身编号或无法确认档位时停止。X-Pro3 固件 2.00 有访问失败报告。
- **读取和备份**　通过 USB 选档器依次读取每个机内档位，逐次回读所选序号，并在完成后恢复原 USB 选档器。这个序号可能与拍摄时实际使用的档位不同。读取和预览会切换 USB 编辑目标，均不下发配方内容。
- **写入**　一次选择一个档位，先预览并确认。程序重新确认机型、机身编号摘要、固件和各档设置，保留原始备份后再逐项下发。每次发送前复核选档器。白平衡偏移属于档位中当前选定的白平衡模式。色温优先于红蓝偏移。如果切换了白平衡或胶片模拟，前后值相同的偏移或色调也可能需要重新应用。
- **恢复**　恢复本应用在同机身、同固件保存的各档配方名称和当时有效的配方参数。只有发生变化的档位会写入。快照不含整机设置、未选白平衡模式的偏移、完整拍摄配置、档位空置状态或胶片拨盘的 FS1–FS3。关闭颗粒时比较关闭状态，不恢复隐藏的颗粒尺寸。ISO、曝光补偿、测量自定义白平衡、文件类型和多重曝光步骤仍须手动处理。
- **实机复核**　保持供电与连接。高动态范围所需的 ISO、动态范围优先状态或 HEIF 等都可能使机身拒绝部分参数。此接口逐个写入属性，发生错误时可能已经写入一部分。程序会保留写前备份并中止，禁止盲目重复写入。成功表示本次 USB 读取的有效配方参数一致。请在相机重新选择目标档，检查相关项目，重启后确认保存并试拍。带胶片模拟拨盘的机型请把拨盘设在 C。
- **隔离测试**　在项目根目录执行 `python3 -I -S -B camera/test_direct.py -v`，测试替身不接触物理相机。用合成 USB 应答验证档位数量、字段顺序、依赖关系、复核结果、拒绝和恢复，并对离线数据库所有目标机型的静态配方逐一预检。

## 协议依据

独立编写的 Python 实现通过随包提供的 fujistuff USB 传输使用标准 PTP 属性指令。0xD18C 只选择目标档位。0xD18D 处理名称。配方字段采用 0xD190 至 0xD1A2 之间的白名单，避开实时拍摄属性。机身返回的属性列表可能不完整，直接读值和选档回读是运行时验证依据。机身拒绝或返回未知值会导致操作停止，程序不会试写未知属性。

- zgrimz 与贡献者的 [Fujifilm PTP reference](https://github.com/zgrimz/fujifilm-ptp-reference) 按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 许可发布文档。查阅其[机身实测与社区报告](https://github.com/zgrimz/fujifilm-ptp-reference/blob/main/docs/07-cameras.md)、[属性编码](https://github.com/zgrimz/fujifilm-ptp-reference/blob/main/docs/03-encodings.md)、[选档与依赖关系](https://github.com/zgrimz/fujifilm-ptp-reference/blob/main/docs/04-custom-slots.md)及[客户端建议](https://github.com/zgrimz/fujifilm-ptp-reference/blob/main/docs/11-client-implementation.md)，据此整理了限于可见配方参数的读写和恢复规则。
- [FilmKit](https://github.com/eggricesoy/filmkit/blob/master/QUICK_REFERENCE.md) 的 X100VI 协议说明、[Fuji X Weekly 操作指南](https://fujixweekly.com/2026/09/18/how-to-use-the-new-recipe-transfer-feature-in-the-fuji-x-weekly-app-a-practical-guide/)。
- 其他机型档位数参考富士手册的 [X-Pro3](https://fujifilm-dsc.com/en/manual/x-pro3/menu_shooting/image_quality_setting/)、[X-T4](https://fujifilm-dsc.com/en/manual/x-t4/menu_shooting/image_quality_setting/)、[X-E4](https://fujifilm-dsc.com/en/manual/x-e4/menu_shooting/image_quality_setting/)、[X-H2S](https://fujifilm-dsc.com/en/manual/x-h2s/about_this_camera/parts/)、[X-T30 III](https://fujifilm-dsc.com/en/manual/x-t30-iii/menu_shooting/image_quality_setting/)、[GFX 50S II](https://fujifilm-dsc.com/en/manual/gfx50s-ii/about_this_camera/parts/) 和 [GFX100S II](https://fujifilm-dsc.com/en/manual/gfx100s-ii/about_this_camera/parts/)。

