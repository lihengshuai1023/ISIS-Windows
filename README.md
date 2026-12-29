# ISIS Windows x64 · Preview 1

Independent native Windows port of ISIS 10.0.0 (asp_4). Unofficial community preview. Original port contributions are MIT licensed. Upstream and bundled components retain their own terms. See [Build](BUILD.md) and [third-party notes](THIRD-PARTY.md).

这是一个独立 Windows 移植工程，面向 Windows 10/11 x64。固定的上游提交为 `4f24a9ac5e51c736ba8822f9e3402ea26c721405`。核心使用 Clang 21、LLD 和 UCRT。无需在 Windows 上安装 Linux 或 WSL。

## Windows 移植说明

**[在线阅读（含流程图）](docs/PORTING.md)** · **[下载 Word 版（6 页）](https://github.com/lihengshuai1023/ISIS-Windows/raw/refs/heads/main/docs/PORTING.docx)**

以 `spiceinit` 为例，介绍如何在 Linux 上交叉编译原生 Windows 程序、处理依赖和跨平台差异，并用四轮 Windows 实测说明哪些结果已经验证、哪些精度问题仍待复核。

## 浏览与修改 C++ 源码

[全部 367 个应用索引](windows-src/APPLICATIONS.md) · [Windows 源码树](windows-src/) · [最初适配的 238 个文件](windows-src/PORT-CHANGES.md)

例如 [spiceinit](windows-src/isis/src/base/apps/spiceinit/spiceinit.cpp)、[campt](windows-src/isis/src/base/apps/campt/campt.cpp)、[qview](windows-src/isis/src/qisis/apps/qview/main.cpp) 和 [Camera](windows-src/isis/src/base/objs/Camera/Camera.cpp)。编辑后按 [构建说明](BUILD.md) 使用 `--use-checked-in`，否则默认流程会从上游归档重新生成构建副本。

## 试用

从 [Releases](https://github.com/lihengshuai1023/ISIS-Windows/releases/tag/v10.0.0-win64-preview1) 下载并完整解压 ISIS-Windows-x64-preview1.zip，在可写位置运行 Self-Test.cmd。它用 1 至 100 生成临时影像，调用 raw2isis 和 stats，预期平均值 50.5。Open-Qview.cmd 打开图形查看器，Open-ISIS.cmd 打开独立命令行。参见 [使用说明](portable/START-HERE.txt)。

精简包不含任务数据。需要相机、选核或地形功能时，传入已准备好的外部 ISISDATA 根目录。原版科学数据和验证集不随源码发布。

## 开发

- [编译与打包](BUILD.md)：离线输入、Linux 交叉编译、Windows SDK、验证方法。
- src/ 与 tools/：兼容代码、源码适配与构建流程，入口是 tools/offline_build.py。
- portable/：独立运行环境和打包脚本；tests/、launchers/ 与 [FULL-KIT.md](FULL-KIT.md) 针对原完整测试包。历史测试文档里提到的 USB、Linux 基准、SDK 示例影像并不包含在精简版中。
- [MIT 许可证](LICENSE) · [第三方说明](THIRD-PARTY.md) · [贡献和报告问题](CONTRIBUTING.md)。

## 验证范围

原第四轮 Windows 专项共 18 项，均完成但仍为 REVIEW。注意 HiRISE 抖动、拼接边界、相机统计和地形阴影的基准差异。新精简包只做了 Wine 下的无数据影像自检，不等同于已完成 Windows 实机验收。原整包的测试结果不自动继承到精简版。

## 许可范围

MIT 适用于本项目有权授权的原创移植代码、脚本和文档。上游 ISIS、第三方库及其派生部分保留各自条款。完整程序和开发包并非全部采用 MIT。特别是 Triangle，商业产品集成须另行核实授权；随版本免费提供的 Notices.zip 包含修改说明、源文件和目标文件。详见 [第三方说明](THIRD-PARTY.md)。
