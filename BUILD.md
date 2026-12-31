# 构建 Windows x64

代码仓库包含可编辑的 C++ 源码和移植脚本。离线构建还需要上游归档、宿主工具和目标依赖。从 [Preview 2](https://github.com/lihengshuai1023/ISIS-Windows/releases/tag/v10.0.0-win64-preview2) 下载 Build-inputs.zip、Notices.zip、Win64-SDK.zip，按 ASSETS.sha256 核对。三个附件请放在同一目录。新版 Pvl.h 的校验值已更新，旧版 Build-inputs.zip 会在 SWIG 生成物检查时停止。

## 选择源码

要编译仓库中 [windows-src](windows-src/) 的修改，请在下方 **每一条** `offline_build.py` 命令末尾追加 `--use-checked-in`，包括准备和正式编译。不要修改临时 build/stage。建议两种模式使用不同的构建目录。

不加此参数时，脚本会从固定上游版本自动适配。仓库中对 windows-src 的手工修改只在显式选择该目录时生效。两种模式都需要 Build-inputs.zip。现有单元的替换、Qt 和文件清单限制见 [源码指南](windows-src/README.md)。

## 1. Linux 主机

验证准备环境为 Ubuntu 26.04 x86_64、Python 3.14、dpkg-deb、GNU 工具，需能加载 libclang-cpp.so.21.1 和 libLLVM.so.21.1。保留 Python 断言，使用不含空格的路径，至少预留 25 GB。将 Developer-Assets 与仓库并排。以下命令从仓库根目录运行。

```bash
set -e
src="$PWD"
assets="$(realpath ../Developer-Assets)"
export ISIS_PORT_BUILD="$HOME/isis-win64-preview2"
(cd "$assets" && sha256sum -c "$src/ASSETS.sha256")
python3 -B tools/offline_build.py "$assets/Build-inputs.zip" "$ISIS_PORT_BUILD" --prepare
python3 -B tools/check_delivery.py
```

首次使用空目录。--prepare 核验归档清单，解包上游和工具，生成构建文件和部分库。成功标志为 Prepared Windows sources and build tools。它不完成所有链接。若版本变化，使用新构建目录。完整构建不加 --prepare：

```bash
python3 -B tools/offline_build.py "$assets/Build-inputs.zip" "$ISIS_PORT_BUILD" --jobs 3
python3 -B portable/package.py "$ISIS_PORT_BUILD/install" "$assets/Notices.zip" "$PWD/out/ISIS-Windows"
python3 -m zipfile -c out/ISIS-Windows-x64.zip out/ISIS-Windows
```

构建成功应有 367 个入口。可选 --with-tests --with-objects 构建上游测试程序。不会创建 Linux 对照影像。打包输出目录必须不存在。也可以把第一项参数换成现有匹配版本的 ISIS-Full-Test 路径，仅提取运行时。若改动了第三方库，必须同步更新 Notices.zip。缺少输入时请检查 ASSETS.sha256 和环境，勿跳过校验。

## 2. Windows 本机二次开发

解压 Win64-SDK.zip 到短路径，双击 Build-Examples.cmd，在 out 中生成 stats、spiceinit、campt。见 [SDK 说明](sdk/README.txt)。该路径使用 GCC 16.2 和已有 isis.dll，只重编应用入口。SDK 的影像回归脚本还需原测试包。精简版没有 samples 和配套测试索引。未验证用 MSVC 重编核心。

## 3. 验收

将压缩包解压到一台无 ISIS 安装的 Windows x64 电脑。运行 Self-Test.cmd --quiet，检查退出码为 0、100 个有效像元、平均值 50.5。再检查 Qview 打开本地 CUB、外部数据目录索引、选核和投影。修改数值算法时还应核对同一套数据的 Linux 输出。

Preview 2 使用第七轮 Windows 实测包中的应用和核心库重新封装。发布核验覆盖两种源码模式的 `--prepare`、61 项交付检查和解压后的 Wine 自检。本次发布没有从零重编并重新链接全部程序。见[实测范围和待复核项](docs/PREVIEW-2.md)。
