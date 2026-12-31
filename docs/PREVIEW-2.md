# Preview 2 · 第七轮 Windows 实测与适用范围

[返回首页](../README.md) · [下载预览版和开发附件](https://github.com/lihengshuai1023/ISIS-Windows/releases/tag/v10.0.0-win64-preview2) · [编译指南](../BUILD.md)

## 这次更新了什么

- **地形求交**　[DemShape](../windows-src/isis/src/base/objs/DemShape/DemShape.cpp) 与[等距圆柱投影地形](../windows-src/isis/src/base/objs/EquatorialCylindricalShape/EquatorialCylindricalShape.cpp)增加非法射线检查，对近地表斜视情况沿视线检查前景遮挡。交点变化会影响局部角度、分辨率和投影边缘像元。
- **相机和抖动校正**　[spiceinit](../windows-src/isis/src/base/apps/spiceinit/main.cpp) 在显式传入 CK 时为当前线程切换旋转计算方式，离开作用域后恢复。[hijitter](../windows-src/isis/src/mro/apps/hijitter/main.cpp) 保留默认俯仰模式，可显式选择速率换算。见[角度函数说明](../third_party/angles/README.md)。
- **PVL 模板与 VIMS**　修复[模板的复制、赋值与释放](../windows-src/isis/src/core/src/Pvl.cpp)，输出时避免在调用方留下临时对象的地址。第七轮校准和未校准 VIMS 导入均通过，另检查了 51 项模板行为。
- **编译输入**　重新生成 SWIG 接口。三个 C++ 封装文件和三个 Python 文件的内容均未改变，四项生成记录更新了 `Pvl.h` 的输入校验值。请使用本版本附带的 `Build-inputs.zip`。

## Windows 实机记录

| 范围 | 执行 | PASS | REVIEW | FAIL | SKIP | 上游 C++ 子测试 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [第六轮全量](validation/round6-full.csv) | 2,050 | 2,034 | 16 | 0 | 0 | 1,739 通过，5 失败 |
| [第七轮专项](validation/round7-targeted.csv) | 13 | 4 | 9 | 0 | 0 | 18 通过，5 失败 |

测试计划按组统计上游 C++ 用例。组内有未通过的断言时，该组计为 REVIEW。表中的 FAIL 表示执行失败、超时等情况。独立核验的 MATCH 只表示该项附加对照吻合，原判定保留。两轮结果不能相加或相减。

第六轮全量测试含三项外网检查，USGS 远程选核、SpiceQL 查询 MRO 核和远程火星 DEM 均通过。本地 `spiceinit` 调用正常退出 55/55 次。第七轮选取 11 项地形等差异及两项 VIMS 导入复测，未重跑其余 2,037 项，也未复测外网服务。

### 第七轮 9 项待复核

| 用例 | 实机原判定与附加对照 |
| --- | --- |
| `T-mocproc-case01`、`T-mocproc-case02` | 第三幅影像分别有 4,270 和 2,825 个像元超差。实机像元流与预检记录有变化，需重新逐像元核对。 |
| `T-fx-camera` | 三幅影像分别有 197、128、74 个像元超差，需重新比对。 |
| `CPP-TgoCassisModuleTests` | 单帧投影有一个子测试未通过，原始断言与预检记录有变化。 |
| `CPP-FunctionalTestsPhotomet` | 4 个子测试的上游角度断言未通过，4 个独立对照通过。 |
| `S-Apollo15-camstats`、`S-Apollo15-caminfo` | 斜视分辨率与旧基准不同，按相同算法复算的 175 和 177 个字段分别吻合。 |
| `T-cnettable-append` | 分辨率列有差异，同算法复算的 5,335 个字段吻合。 |
| `OBJ-ApolloMetricCamera` | 纬度与旧常量有差异，独立地形复算的经纬度偏差均在 10⁻¹⁰ 度以内。 |

第七轮共检查 25 幅影像，15 幅逐字节相同、5 幅在容差内、5 幅超差。对照的 18,908,460 个波段像元中有 7,494 个超差。上表前四个用例的附加核验结果为 CHECK，其余五个为 MATCH。另有 4 项原标准通过，两项 VIMS 导入、光度拟合和经度端点测试。

### CaSSIS 补充实验

[四通道逐项数据](validation/round7-cassis.csv)单独统计。默认模式下 PAN、NIR、BLU、RED 各有 42、248、147、213 个超差像元。扩展精度模式下前三个通道逐字节相同，RED 有 1 个像元相差约 7.45 × 10⁻⁹，在容差内。此实验没有更改主计划的断言或通过数。

## 追溯范围

- 第六轮全量批次 `20261229-061037Z-618bbff6`，构建摘要前缀 `c45475812158`。详见[原 16 项复核方法](../DIAGNOSIS-16.md)。
- 第七轮批次 `20261231-020932Z-43ca9196`，构建摘要前缀 `c829d7bad667`。详见[本轮专项设计](../DIAGNOSIS-11.md)和[上轮精度排查](../DIAGNOSIS-14.md)。
- 公开 CSV 仅提取用例、应用、类别、判定和检查次数，未上传实测原始目录或任务影像。CaSSIS 表保留模式、通道与像元统计。
- 公开免安装包中的 367 个应用和 `isis.dll` 均为 AMD64 PE 文件，逐个与第七轮测试包的 SHA-256 核对一致。SDK 的 `isis.dll` 记录与本版匹配。公开包未附任务数据或专项测试工具。
- 解压公开 ZIP 后按清单核对 7,060 个文件，并在 Wine 下通过 `Self-Test.cmd --quiet`，100 个有效像元、均值 50.5。此项只验证基础读写和统计。精简版仍需单独在原生 Windows 上验证。
