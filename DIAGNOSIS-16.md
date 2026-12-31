# ISIS Windows 本地复核方法

复核起点是 Windows 实机批次 `20261229-061037Z-618bbff6`。该批次在 2,050 项中有 16 项 REVIEW，其中 4 个 C++ 测试组涉及 5 个失败子测试。其余 12 项为工作流或对象测试。原始 1,744 个有效 GoogleTest 和原始结果继续保留。

## 判定规则

- 原标准按旧产品、Linux 参考结果和原版 `isis-tests.exe` 判定。独立核验另列 MATCH 或 CHECK。两种判定可同时为 REVIEW 和 MATCH。
- 4 个 C++ 组必须逐条核实上游失败的 13 条断言，核对源码位置、变量、数值、阈值和重复次数。缺少、调换或增加一条都会使对照不通过。新增的 `science-checks.exe` 包含 5 个名字带 Control 后缀的测试，单独运行并保留日志。原组中的其他子测试仍须全部通过。
- 再跑 4 个已通过用例，覆盖环坐标、HiRISE 局部插值、立体像对和影像重叠。专项共 20 项。返回结果时先核对构建标识、计划、完整性和原始状态，再查看 `diagnosis.tsv`。未完成的批次不得用于宣称整批通过。

## 五个 C++ 子测试

| 子测试 | 原因 | 怎样验证 |
| --- | --- | --- |
| UnitTestImagePolygonBoundary | 旧轮廓常量与可见地表不符。扩展采样又发现旧求交器会跳过前景，甚至落到星体背面。 | 程序沿斜视射线从近到远找首交点。用水星原始高程网格独立求解，再由五个顶点复算外接框和质心。原角度容差仍为 10⁻⁶ 度，新增 24 条可见性检查。 |
| FunctionalTestCamstatsDefaultParameters | 旧算法由两个大数相减得到方差，旧标准差常量保留了消去误差。 | 原常量 54.219159576357 米。独立用 10,000 个半径样本求样本标准差，结果约 54.220475176746 米。检查实际报告值与二遍计算的误差小于 10⁻¹⁰ 米。 |
| FunctionalTestShadowTime | 旧缓存允许只覆盖部分 2×2 插值窗口，求交计数与修复后的算法不同。 | 原断言为 10,223 ± 30。另以完整读取且禁用快速缓存的 Linux 实现复核，要求恰好 10,177 次，并核对全部 10,000 个输出像元。 |
| ClipperPushBroomCameraNacTest | 两条旧纬度常量与当前 Linux 和 Windows 的末位值相差 9 和 7 个双精度间隔。 | 保留 EXPECT_DOUBLE_EQ，单独核对第 37 和 45 行两个位置。正反算、视线及三轴椭球求交另验。 |
| ClipperPushBroomCameraWacTest | 同一位置的旧纬度、经度常量分别相差 6 和 13 个双精度间隔。 | 第 96 和 97 行分别检查。NAC 与 WAC 共 8 个位置，三轴椭球交点由 90 位精度独立计算。 |

## 另外十二项

| 案例 | 归因和核对方法 |
| --- | --- |
| S-network-noproj | 上游将 CSPICE 整型布尔输出写入较窄的 C++ 布尔存储。保留修复，核对修正后的 Linux 栅格。 |
| R-thmproc-vis | 旧地形求交和网格边界取整共同作用，旧基准的一幅图有 826 个超差像元。核对九幅输出。 |
| W-R-thmproc-vis | 同场景的局部插值路径独立跑九幅图。826 个位置与上一条发生在同一产品，不重复计为新影像问题。 |
| T-thmbasemap1-dayonly | 旧方差算法。复算三组半径并比对日间影像。 |
| T-thmbasemap1-nightonly | 旧方差算法。复算夜间流程的三组半径并比对夜间影像。 |
| T-tgocassismos-default | 旧网格各多 4,490 个空值。主图和来源编号图各核对 13,595,720 个公共区像元，并检查旧边缘只有空值。 |
| OBJ-ProcessMapMosaic | 旧网格多一行 2,215 个空值。核对原点、像元尺寸与全部 7,243,050 个公共区像元。 |
| R-hijitter-default | 兼容上游默认俯仰模式。分开检查同算法的影像编码、35 条配准、1,701 个姿态时刻和公开产品差异。仅在附加流程中显式设置 `ISIS_HIJITTER_PITCH=rate`。 |
| T-hijitter-withCrop | 旧全局插值参考和当前局部插值不同。对同一插值方式逐像元比较，历史 9 个位置逐一核查。 |
| OBJ-DawnVirCamera | 旧中心纬度常量与当前 Linux 相差约 8.09 × 10⁻¹² 度。检查全文、5 个位置的正反算及独立三轴椭球交点。 |
| OBJ-DatabaseFactory | Windows 包额外提供 QMYSQL。核对插件的创建和释放，另用 SQLite 验证提交、回滚及读取。未连接外部 MySQL 服务器。 |
| OBJ-ProcessExportPds4 | 25 处 modification_date 取自执行时钟。记录 UTC 起止时刻，允许跨午夜，重建整份 97,628 字节的输出并核对摘要。其他字段和空白都须保留。 |

## 开发复现

1. 用常规移植流程准备核心库和 GoogleTest 的编译产物。使用 `tools/science_checks.py` 和 `tools/science_checks.py --linux` 构建两套附加测试。四份上游源文件均核对哈希。
2. `tools/science_stage.py` 接受旧包、本地独立副本和修复后的库路径，只为本地预检装配，保留第六版归档。用 `tools/diagnosis_control.py` 加 `--previous` 对照原版工作流、半径样本、相机输入和数据摘要。
3. 用 `tools/visibility_audit.py` 核对边缘加密样本，使用 `--uniform` 另验分层随机样本。`tools/mdis_grid.py` 读取同一幅影像每个像元中心的相机视线，独立计算可见性和交点。所有位置差是给定相机与高程网格的数值差，不是绝对测绘精度。
4. 用 `tools/science_regression.py` 对批次副本注入缺失断言、错误数值、时间和影像等变化，验证记录器会拒绝异常。原始批次只读。

本地 Wine 结果和原生 Windows 实机结果分别记录。HiRISE 相邻 CCD 配准改善不能替代绝对地面控制，也未证明重现了历史公开产品的全部生产步骤。
