# ISIS Windows x64 · Preview 3

[下载 Windows 免安装版](https://github.com/lihengshuai1023/ISIS-Windows/releases/download/v10.0.0-win64-preview3/ISIS-Windows-x64-preview3.zip) · [发布说明和校验值](https://github.com/lihengshuai1023/ISIS-Windows/releases/tag/v10.0.0-win64-preview3) · [实测结果](docs/PREVIEW-3.md) · [编译指南](BUILD.md)

ISIS 10.0.0（asp_4）的独立社区移植版，面向 Windows 10/11 x64。367 个应用使用 Clang 21、LLD 和 UCRT 构建，可以直接在 Windows 上运行，无需 WSL、虚拟机或单独安装 Python。上游提交为 `4f24a9ac5e51c736ba8822f9e3402ea26c721405`。

Unofficial native Windows port of ISIS 10.0.0. This preview still has differences against the scientific reference results. See [validation](docs/PREVIEW-3.md), [build instructions](BUILD.md) and [third-party notices](THIRD-PARTY.md).

## 试用

1. 把 `ISIS-Windows-x64-preview3.zip` 完整解压到可写目录，保留所有子目录。
2. 双击 `Self-Test.cmd`。程序用 100 个合成像元调用 `raw2isis` 和 `stats`，预期平均值为 50.5。
3. 双击 `Open-Qview.cmd` 查看本地 CUB 影像，或用 `Open-ISIS.cmd` 进入命令行。相机、选核和地形处理需要另备任务数据，可将 ISISDATA 根目录拖到 `Open-ISIS.cmd`。详见[使用说明](portable/START-HERE.txt)。

## 本版变化和验证范围

2027 年 1 月 2 日，Windows 10 x64 实机联网执行 **2,050 项，按当前移植版基准全部通过**。历史判定为 2,019 项通过、31 项待复核。上游 C++ 原始子测试仍有 10 项失败，10 项独立对照通过。

默认启用高精度插值及 MOC 前向投影边缘修正。四个 MOC 场景恢复 362 个有效像元。HiRISE 仍采用上游俯仰默认模式。实测使用完整任务数据，免安装包仅含程序及基础自检。

[完整报告](docs/PREVIEW-3.md) · [2,050 项判定明细](docs/validation/round11/baseline.tsv) · [基准调整依据](BASELINES-11.md) · [历史版本](docs/PREVIEW-2.md)

## 移植说明与源码

- [移植原理与流程图](docs/PORTING.md) · [下载 Word 版](https://github.com/lihengshuai1023/ISIS-Windows/raw/refs/heads/main/docs/PORTING.docx)。两份原理说明以 Preview 1 为例，最新结果见 [Preview 3 记录](docs/PREVIEW-3.md)。
- [全部 367 个应用](windows-src/APPLICATIONS.md) · [可编辑源码](windows-src/) · [与上游不同的 245 个文件](windows-src/PORT-CHANGES.md)。例如 [spiceinit](windows-src/isis/src/base/apps/spiceinit/main.cpp)、[相机统计](windows-src/isis/src/base/apps/camstats/camstats.cpp)、[地形求交](windows-src/isis/src/base/objs/DemShape/DemShape.cpp) 和 [PVL](windows-src/isis/src/core/src/Pvl.cpp)。
- 修改 `windows-src/` 后，按[编译指南](BUILD.md)使用 `--use-checked-in`。默认流程从上游归档和 `tools/` 中的适配脚本生成源码。兼容代码在 `src/`。
- [完整测试包说明](FULL-KIT.md)涉及原验证环境。公开版不含任务数据、Linux 对照影像和完整测试语料。

## 许可范围

MIT 适用于本项目有权授权的原创移植代码、脚本和文档。上游 ISIS、第三方库及其派生部分保留各自条款。完整程序和开发包并非全部采用 MIT。特别是 Triangle，商业产品集成须另行核实授权。随版本免费提供的 Notices.zip 包含修改说明、源文件和目标文件。详见 [第三方说明](THIRD-PARTY.md)。

[贡献和报告问题](CONTRIBUTING.md) · [第三方说明](THIRD-PARTY.md) · [MIT 许可证](LICENSE)
