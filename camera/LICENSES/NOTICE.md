# USB 通信组件的第三方许可

本目录适用于相机通信模块。配方、摄影作品和商标的权利归各自权利人所有。

| 组件 | 用途和来源 | 许可文本 |
| --- | --- | --- |
| [CPython 3.14.3](https://www.python.org/downloads/release/python-3143/) | Python Software Foundation，macOS 版 USB 通信程序的内置解释器及标准库子集。Windows 版使用其应用包内的解释器，许可见对应发行包。 | [PSF License v2](CPython.txt) 及 [CPython 组件许可与致谢](CPython-components.txt) |
| [fujistuff 0.1.1](https://pypi.org/project/fujistuff/0.1.1/) | Fabian Baumgartner，2026。原样收录 __init__.py、blob.py、catalogue.py、ptp.py 和 cameras/xt3.yaml。该包的元数据将许可证标为 MIT，发布包未附单独的许可证文件。此处按项目元数据附标准 MIT 文本及作者署名。 | [MIT](fujistuff.txt) |
| [PyUSB 1.3.1](https://pypi.org/project/pyusb/1.3.1/) | USB 设备访问，保留 usb 下的 Python 源文件。 | [BSD-3-Clause](pyusb.txt) |
| [PyYAML 6.0.3](https://pypi.org/project/PyYAML/6.0.3/) | 读取随包提供的 X-T3 字段表，仅保留 yaml 下的 Python 源文件。 | [MIT](pyyaml.txt) |
| [libusb-package 1.0.30.1](https://pypi.org/project/libusb-package/1.0.30.1/) | 取自 macOS 11 arm64 和 Windows amd64 wheel，仅提取对应的 libusb 动态库。附打包项目的许可供参考。 | [Apache-2.0](libusb_package.txt) |
| [libusb 1.0.30](https://github.com/libusb/libusb/releases/tag/v1.0.30) | 原始动态库分别位于 vendor/libusb-1.0.dylib 和 vendor/libusb-1.0.dll。 | [LGPL-2.1 或更高版本](libusb.txt)，[完整对应源码](libusb-1.0.30.tar.bz2) |

vendor/modules.zip 内为未经修改的 Python 源文件。make_vendor.py 记录了各个原始 wheel 的 SHA-256。libusb 源码归档的 SHA-256 为 fea36f34f9156400209595e300840767ab1a385ede1dc7ee893015aea9c6dbaf。

libusb 运行时动态加载。可使用兼容的自编译版本替换项目 vendor 中的动态库，之后重新构建并本地签名 App。保留按 LGPL 许可修改该库及调试这些修改所需的权利。

fujistuff 的 XT3 字段表及传输实现注明参考了 [grawji](https://github.com/p5k369/grawji) 公开的设备参数和行为。项目未集成富士官方 SDK，也未使用蓝牙组件。

## CPython 打包说明

Copyright (c) 2001 Python Software Foundation; All Rights Reserved.

本版本的 FilmUSB 使用 python.org 的 macOS universal2 安装包。构建时仅保留 arm64 架构的解释器动态库和部分扩展，更新解释器动态库的安装标识，重新签名，并将用到的标准库源文件打包为 python314.zip。解释器源代码未改动。独立的 C 启动程序为 USB 任务启用隔离模式，只从应用包内加载 Python 依赖。应用不安装全局 Python，不修改用户的 Python 环境。
