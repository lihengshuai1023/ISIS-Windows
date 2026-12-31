# ISIS Windows x64 · Preview 2

[下载 Windows 免安装版](https://github.com/lihengshuai1023/ISIS-Windows/releases/download/v10.0.0-win64-preview2/ISIS-Windows-x64-preview2.zip) · [开发附件和校验值](https://github.com/lihengshuai1023/ISIS-Windows/releases/tag/v10.0.0-win64-preview2) · [实测结果](docs/PREVIEW-2.md) · [编译指南](BUILD.md)

ISIS 10.0.0（asp_4）的独立社区移植版，面向 Windows 10/11 x64。367 个应用使用 Clang 21、LLD 和 UCRT 构建，可以直接在 Windows 上运行，无需 WSL、虚拟机或单独安装 Python。上游提交为 `4f24a9ac5e51c736ba8822f9e3402ea26c721405`。

Unofficial native Windows port of ISIS 10.0.0. This preview still has differences against the scientific reference results. See [validation](docs/PREVIEW-2.md), [build instructions](BUILD.md) and [third-party notices](THIRD-PARTY.md).

## 试用

1. 把 `ISIS-Windows-x64-preview2.zip` 完整解压到可写目录，保留所有子目录。
2. 双击 `Self-Test.cmd`。程序用 100 个合成像元调用 `raw2isis` 和 `stats`，预期平均值为 50.5。
3. 双击 `Open-Qview.cmd` 查看本地 CUB 影像，或用 `Open-ISIS.cmd` 进入命令行。相机、选核和地形处理需要另备任务数据，可将 ISISDATA 根目录拖到 `Open-ISIS.cmd`。详见[使用说明](portable/START-HERE.txt)。

## 本版变化和验证范围

本版采用第七轮实测包的应用和核心库，更新了斜视地形求交、指定 CK 的旋转计算和 PVL 模板内存管理。高精度处理请先与所用 Linux 基准核对。

| Windows 实机测试 | 通过 | 待复核 | 执行失败 | 跳过 |
| --- | ---: | ---: | ---: | ---: |
| [第六轮全量，含联网](docs/validation/round6-full.csv) | 2,034 | 16 | 0 | 0 |
| [第七轮专项，离线](docs/validation/round7-targeted.csv) | 4 | 9 | 0 | 0 |

两轮的程序和测试范围不同。第七轮只运行了 13 项，尚未用本版在 Windows 上重跑全部 2,050 项。上游 C++ 断言差异计入对应测试组的待复核项。精简包单独在 Wine 下通过了合成影像自检。[逐项说明和 CaSSIS 对照](docs/PREVIEW-2.md)

## 移植说明与源码

- [移植原理与流程图](docs/PORTING.md) · [下载 Word 版](https://github.com/lihengshuai1023/ISIS-Windows/raw/refs/heads/main/docs/PORTING.docx)。两份原理说明以 Preview 1 为例，最新结果见 [Preview 2 记录](docs/PREVIEW-2.md)。
- [全部 367 个应用](windows-src/APPLICATIONS.md) · [可编辑源码](windows-src/) · [与上游不同的 245 个文件](windows-src/PORT-CHANGES.md)。例如 [spiceinit](windows-src/isis/src/base/apps/spiceinit/main.cpp)、[相机统计](windows-src/isis/src/base/apps/camstats/camstats.cpp)、[地形求交](windows-src/isis/src/base/objs/DemShape/DemShape.cpp) 和 [PVL](windows-src/isis/src/core/src/Pvl.cpp)。
- 修改 `windows-src/` 后，按[编译指南](BUILD.md)使用 `--use-checked-in`。默认流程从上游归档和 `tools/` 中的适配脚本生成源码。兼容代码在 `src/`。
- [完整测试包说明](FULL-KIT.md)涉及原验证环境。公开版不含任务数据、Linux 对照影像和完整测试语料。

## 许可范围

MIT 适用于本项目有权授权的原创移植代码、脚本和文档。上游 ISIS、第三方库及其派生部分保留各自条款。完整程序和开发包并非全部采用 MIT。特别是 Triangle，商业产品集成须另行核实授权。随版本免费提供的 Notices.zip 包含修改说明、源文件和目标文件。详见 [第三方说明](THIRD-PARTY.md)。

[贡献和报告问题](CONTRIBUTING.md) · [第三方说明](THIRD-PARTY.md) · [MIT 许可证](LICENSE)
