# Preview 3 · 第十一轮 Windows 全量实测

2027 年 1 月 2 日在 Windows 10 x64（10.0.19045）完整执行 2,050 项，耗时 136.4 分钟，包含三项联网测试，复用 0 项。此前一次启动在校验文件时收到键盘中断，尚未开始测试。下表仅统计完整批次 `20270102-075402Z-9b43d92b`。

| 判定方式 | 通过 | 待复核 | 失败 | 跳过 |
|---|---:|---:|---:|---:|
| 当前移植版基准 | 2,050 | 0 | 0 | 0 |
| 历史基准 | 2,019 | 31 | 0 | 0 |

[逐项判定](validation/round11/baseline.tsv) · [中文报告](validation/round11/report-zh.txt) · [原始逐项记录](validation/round11/results.jsonl) · [完整报表目录](validation/round11/) · [基准更新依据](../BASELINES-11.md)

本次共更新 31 项基准。上游原始 C++ 的 1,744 个子测试仍有 10 个失败，1,734 个通过。10 个独立对照全部通过。保留原始断言和历史差异，独立对照不修改上游测试。全量通过指移植版当前验收标准。实际任务还需要验证数据、核文件和绝对测绘精度。

## 关键结果

- MOC 前向图块投影默认启用边缘修正。四个场景分别恢复 142、212、3、5 个空值像元，合计 362 个。9 幅输出共 18,644,007 个像元，对修正版 Linux 基准超差 0 个。日常命令行可用 `set ISIS_MOC_EDGE=legacy` 回退。
- 高精度插值为默认值。skymap 的 32,118 个历史差异点与精确双线性坐标复算相符。该结论限于坐标插值。[双模式对照](validation/round11/review-29.tsv)
- [CaSSIS 四波段](validation/round11/cassis.tsv)共 8,785,953 个像元，只有 RED 一个像元相差一个单精度浮点间隔，超差和特殊值变化均为 0。
- HiRISE 保留上游俯仰默认模式，另行检查速率修正模式。全幅和裁剪图各自的 9 个跟踪点均匹配同算法基准，与旧公开 RED4 的差异仍单列。
- [联网测试](validation/round11/spiceinit.tsv)中的 USGS、SpiceQL、Terrain 本次均通过。外部服务的可用性会随时间变化。

## 下载与复现

[免安装包](https://github.com/lihengshuai1023/ISIS-Windows/releases/download/v10.0.0-win64-preview3/ISIS-Windows-x64-preview3.zip)内的 [367 个程序和核心库](validation/round11/application-sha256.txt)逐个匹配第十一轮完整测试包。免安装包在 Wine 中通过 raw2isis 和 stats 的 100 像元自检，平均值为 50.5。完整测试在 Windows 实机上使用含任务数据的验证包进行。公开压缩包不包含原始影像、核文件、地形数据或完整回放语料。

[构建说明](../BUILD.md)中的 Preview 2 开发附件继续适用。保留仓库专用的 `--use-checked-in` 构建方式。此次未从零执行完整离线重编。
