# ISIS Windows x64 · Preview 1

Independent native Windows port of ISIS 10.0.0 (asp_4). This is a source snapshot for review, not an official upstream release. Licensing of new port code is pending. See [Build](BUILD.md) and [third-party notes](THIRD-PARTY.md).

这是一个独立 Windows 移植工程，面向 Windows 10/11 x64。固定的上游提交为 `4f24a9ac5e51c736ba8822f9e3402ea26c721405`。核心使用 Clang 21、LLD 和 UCRT。无需在 Windows 上安装 Linux 或 WSL。

## 试用

完整解压 ISIS-Windows-x64-preview1.zip，在可写位置运行 Self-Test.cmd。它用 1 至 100 生成临时影像，调用 raw2isis 和 stats，预期平均值 50.5。Open-Qview.cmd 打开图形查看器，Open-ISIS.cmd 打开独立命令行。参见 [使用说明](portable/START-HERE.txt)。

精简包不含任务数据。需要相机、选核或地形功能时，传入已准备好的外部 ISISDATA 根目录。原版科学数据和验证集不随源码发布。

## 开发

- [编译与打包](BUILD.md)：离线输入、Linux 交叉编译、Windows SDK、验证方法。
- src/ 与 tools/：兼容代码、源码适配与构建流程，入口是 tools/offline_build.py。
- portable/：独立运行环境和打包脚本；tests/、launchers/ 与 [FULL-KIT.md](FULL-KIT.md) 针对原完整测试包。历史测试文档里提到的 USB、Linux 基准、SDK 示例影像并不包含在精简版中。
- [许可证草案](LICENSE-DRAFT.md) · [第三方说明](THIRD-PARTY.md) · [贡献和报告问题](CONTRIBUTING.md)。

## 验证范围

原第四轮 Windows 专项共 18 项，均完成但仍为 REVIEW。注意 HiRISE 抖动、拼接边界、相机统计和地形阴影的基准差异。新精简包只做了 Wine 下的无数据影像自检，不等同于已完成 Windows 实机验收。原整包的测试结果不自动继承到精简版。
