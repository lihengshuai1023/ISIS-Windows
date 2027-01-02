# ISIS Windows · 可编辑的 C++ 源码

[367 个应用入口](APPLICATIONS.md) · [本版适配清单](PORT-CHANGES.md) · [编译说明](../BUILD.md)

这里是 Preview 3 的 ISIS 与 SensorUtilities 运行时源码输入，共 1,482 个 .cpp 文件和 1,178 个头文件。ProcessRubberSheet.cpp 已更新至第十一轮实测版。[本版验证记录](../docs/PREVIEW-3.md)列出实测结果与适用范围。

- [isis/src](isis/src/)：按模块分类；apps 是命令入口和实现，objs 是共用类。以 [spiceinit](isis/src/base/apps/spiceinit/) 为例，main.cpp 负责启动，spiceinit.cpp 包含主要逻辑。
- [SensorUtilities](SensorUtilities/)：传感器工具库。额外的 Windows 兼容代码在 [../src](../src/)。
- Qt moc、UI 和 Protobuf 生成物、第三方库、上游测试、XML 和插件描述由原构建流程提供，不混入可编辑 C++ 源码。

## 修改与构建

从仓库根目录运行，使用 Preview 2 的开发附件，放在相邻的 Developer-Assets 目录。先参考 [BUILD.md](../BUILD.md) 检查环境及哈希。

```bash
export ISIS_PORT_BUILD="$HOME/isis-win64-edited"
python3 -B tools/offline_build.py ../Developer-Assets/Build-inputs.zip "$ISIS_PORT_BUILD" --prepare --use-checked-in
python3 -B tools/offline_build.py ../Developer-Assets/Build-inputs.zip "$ISIS_PORT_BUILD" --jobs 3 --use-checked-in
```

第一条 Python 命令只准备输入，第二条实际编译。现有源码直接复制到构建区，不重复执行 Windows 补丁。默认模式仍使用上游源码与 tools/patches.py。切勿直接编辑生成目录。

文件名单取自固定上游树；新增、重命名或删除编译单元需要同步更改构建清单逻辑。含 Q_OBJECT 的头文件受离线 Qt 生成物哈希约束，修改后需要在开发环境重建匹配的 moc 文件。提交时请说明对照输入与测试结果。

## 来源

上游版本 4f24a9ac5e51c736ba8822f9e3402ea26c721405。保留原有文件头、[上游声明](../notices/ISIS/LICENSE.md)、[作者](../notices/ISIS/AUTHORS.rst) 和[第三方许可](../THIRD-PARTY.md)。仓库 MIT 许可只适用于有权授权的原创部分。
