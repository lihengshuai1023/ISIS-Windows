# 第十一轮实机验证

[当前全量结果](docs/PREVIEW-3.md) · [本轮基准](BASELINES-11.md)。下文保留早期构建和验证过程。

# ISIS 10.0.0 asp_4 的 Windows x64 移植

本目录包含移植源码、构建工具和测试程序。交付目录的 README.txt 介绍专项和完整测试入口。程序以 64 位 Windows PE 文件运行，随附 UCRT 版依赖、Qt 插件和 Python。使用者无需安装 WSL、虚拟机、Wine 或开发工具。

## 第六轮专项

请从 U 盘根目录双击 Run-Precision.cmd。上轮 14 项 REVIEW 和 4 项回归一次完成，无须联网。HiRISE 保持上游默认行为，另在独立子进程中通过 ISIS_HIJITTER_PITCH=rate 验证可选的俯仰角速度换算。原始断言结果和独立核验分列，见 [14 项逐项排查](DIAGNOSIS-14.md) 和 [实机复测说明](USB-HANDOFF.md)。

## 第五轮专项与复核

本轮复测 18 项，见 [逐项说明](PRECISION-18.md)。主程序仍为原生 x64，复测使用包内数据，无须外网。旧版的全流程判定和阈值均保留。用逐项记录的内容摘要、构建和计划标识核验回传，在报告中分别说明 Wine 和 Windows 的实际运行结果。精度诊断的完整性另行检查。

- [角度库和构建说明](third_party/angles/README.md)列出精确计算的适用范围、指令分派和普通调用路径。应用和两份库分别链接，均使用同一版本的 isisangles.dll。
- `python3 -B tools/angle_check.py` 需要 mpmath。它生成两套独立数值基准，然后可用 `python3 -B tools/materialize.py --scripts` 放入构建目录。发布包已内置生成的数据。
- `python3 -B tools/precision_probe.py <测试包目录> <输出目录>` 使用当前编译树生成 Windows 和 Linux 两个探针，读取同一批 13 个位置。Windows 测试包使用 tests/precision-probe.exe。Linux 对照和两端程序摘要在 tests/plan.json 的 precision.optics 段。
- HiRISE 的原有 9 个位置只用于处理结束后的诊断，坐标来自第四轮记录。核对时对每幅原始输出流和控制流分别计算摘要，并直接取出两个整数，保留双方写盘前的坐标、DN 和编码。三条流程共用同一批测点。所有整数像元仍逐一比较。
- 单独指定 CK 重新运行 spiceinit 时，在本次调用范围内使用生成姿态核所采用的角度计算。自动选择内核、联网选择内核与默认的其他命令保持各自原有设置。对照时将 CK 注释、实际数据段和重读后的 InstrumentPointing 表分开核验。
- 目录名中的加号会保留。文件名末尾的加号仍可指定波段等属性。可用包内的 Python 运行 `tools/path_attribute_test.py` 并传入一个全新的工作目录，核对中英文路径、加号、斜杠、反斜杠和波段选择下的统计值以及本地选核输出。

可在开发机运行 `tools/precision_followup.py`，依次传入第四轮包、第四轮实机批次、第五轮包、修正地形的 Linux radii.raw。该工具检查 18 项的来源、历史坐标与 2,050 条测试定义是否保留。另用 `tools/radius_stress.py` 做半径压力测试，包含无效像元、仅一个有效点、逆序、常量和微小半径变化。测试程序链接实际 Statistics 实现。

## 版本和范围

源快照为 oleg-alexandrov/ISIS3 的提交 `4f24a9ac5e51c736ba8822f9e3402ea26c721405`，与本项目采用的 Linux 参考版本一致。asp_4 是 ISIS 的构建标记。本次交付只包含 ISIS、所需依赖和验证材料。原始源包、版本锁和适配过程均保留。这是实验性移植版。

| 内容 | 核查方法 |
| --- | --- |
| 367 个应用程序 | validation/source-manifest.json 中列出源码，bin 下为单独的 EXE，程序界面取自相应的应用 XML。[USGS 10.0.0 手册](https://isis.astrogeology.usgs.gov/10.0.0/Application/alpha.html)有 365 个应用名称，另有两个 ShadowCam 程序。隼鸟二号 ONC 标定程序在上游应用目录及 XML 的 name 属性中叫 hyb2oncal，源码目录、XML 文件名和安装的 EXE 使用 hyb2onccal。命令行也提供 hyb2oncal.cmd 别名。 |
| 107 个 ISIS 插件入口 | 测试加载插件，另有 USGSCSM 模型接口对照。 |
| 批处理 | tests/plan.json 和 validation/case-index.json 列出每个程序的用例。命令启动、有效输入、预期拒绝、窗口和服务分开验证。 |
| 参数帮助 | 逐行对照 357 个应用的 `-help` 结果。parameters.tsv 列出 2,908 个参数的顺序、名称和程序显示的默认值或选项，同时记录整段帮助文本的 SHA-256。另用 `isisui stats -help` 转发 6 个字段。不涵盖所有取值组合。 |
| Qt 参数窗 | 357 个普通应用各运行一次 `-gui`，另检查 `isisui stats -gui`。在打包的 Qt 离屏插件上检查可见的 Isis::Gui、标题、尺寸、模态状态和进程退出码。与帮助命令合并为一个启动用例，记录在 forms.tsv。15 个单独的窗口用例仍使用桌面后端。未逐一操作参数和菜单。 |
| 上游应用测试 | validation/upstream-coverage.json 对照 630 个 Makefile。620 个包含 906 次目标应用调用，另 10 个为手工操作或占位项。参数、文件名和 shell 后处理可能不同。调用覆盖不能证明所有输出均与上游真值相同。 |
| 对照影像和文件 | 1,005 个流程的首组 Linux 对照含 1,115 份栅格，合计 4,666,574,630 个波段像元。额外检查 138 份原始影像、控制网和文本。公开通用参考档案另有 1,214 份文件，详见下文。 |
| 上游 GoogleTest | 共 244 个编译单元，其中主测试 237 个，Core 5 个，SensorUtilities 2 个。两端逐名核对 1,748 个测试，常规运行其中 1,744 个，合计 275 个执行组。保留 4 个默认禁用标记，另在开发阶段分别运行这 4 项。 |
| 独立类测试 | 358 份 unitTest.cpp 分别构建可执行文件。355 份由上游配置选用，另有 PvlToken、PvlTokenizer、SpecialPixel 三个补充程序。每个程序只在独立临时目录中的副本上运行。validation/class-index.json 记录输入来源、排除规则和容差。 |
| 真实数据 | 按所测目标与时段选择的影像、几何核、标定和地形数据。附带数据不能覆盖所有任务的完整存档。通过 Open-ISIS.cmd 指定其他 ISISDATA，可在独立目录重建索引。 |

可以在 `validation/samples.tsv` 中查看盘内全部样例文件。每个流程按输入名称列出，共用的文件可能有多行。未直接出现在流程输入列表的文件，流程编号留空。用 `tests/copy_samples.py` 从测试计划中选出一个编号，校验后将其输入文件以流程使用的名字复制到新目录。中文路径和命令示例见随包的 README.txt。

## 任务数据下载

Windows 运行时从 UTF-16 环境变量取得 SpiceQL 的缓存和任务数据目录，允许临时目录或用户目录带有中文。CSPICE 的 f2c 文件操作在打开、重开、检查和删除文件时调用宽字符接口。索引创建和跨进程重开通过 CHECK-external-index 分开核对。移动文件后应重新生成外部索引，具体入口见随包 README.txt。

segment 向 crop 传递文件路径时按完整参数加引号。FileList 允许整行的双引号路径，并识别含空格或逗号且确实存在的 Windows 绝对文件名，其他行沿用原有的分词和注释规则。CHECK-segments 会用两幅水星影像检查多段匹配、控制点记录和合并结果。

在 Open-ISIS.cmd 中运行 `downloadIsisData base demo-data --include=/kernels/lsk/naif0012.tls --max-depth=3 --log-level=INFO`，可以在独立工作目录试下载一个时间核。其他数据按需要另选。请在单独的目标目录中操作，下载完后可通过 Index-Data.cmd 更新对应目录的本机索引。

tools/download_cli.py 在构建时适配上游下载脚本。显式包含模式会取代默认文件集合，重复指定的包含模式都生效。排除规则先判断，每个任务单独生成规则，all 模式兼容不含历史数据的配置。ls、lsd 和 size 只向 rclone 传一个位置，默认 copy 不传仅供 sync 使用的重命名选项。sync 可能删除目标内的文件，使用前请确认目标并执行 --dry-run。

CHECK-download 在隔离的本地数据上检查 7 组复制规则、列表、大小、同步预览和空选项拒绝。再通过下载脚本的 Python 接口核对默认远端、内存配置、中文文件名和目录不存在时的错误码。内存配置文件先写完并关闭，子进程退出后清理。只调用包内的 rclone.exe。开发阶段另对公开的 naif0012.tls 进行限量联网下载并核对完整内容。批量测试的三个外部服务项目单独列出。

## Python 接口与标签读写

Open-ISIS.cmd 配置好环境后可以在同一窗口运行 `python -I`，再输入以下示例。它从随包的阿波罗 15 号影像读出仪器信息。

```python
from pathlib import Path
import os
from isiscore import isiscore
path = Path(os.environ["ISISROOT"]) / "samples/upstream/photomet/cropped.cub"
label = isiscore.Pvl()
label.read(str(path))
data = label.toJson()
print(data["Root"]["IsisCube"]["Instrument"])
copy = isiscore.Pvl()
copy.readObject(copy, data["Root"])
```

tools/python_types.i 为 astroset、isiscore 生成 Python 绑定。Pvl.toJson() 返回保留顺序的字典，Pvl.readObject() 接收其中的根对象内容。Qt 字符串在转换时按 UTF-8 字节长度处理。tools/gui.py 将程序参数保存在对象内，供批处理再次读取。tools/pvl_windows.py 处理标签关键字、异常信息和直接使用 GDAL 时的驱动及资源管理。tools/windows.py 为两处 GeoTIFF 标签写入准备了以空指针结尾的列表。

CHECK-bindings 检查两个 Python 包的安装记录，比较原始标签、从字典重建的标签和另存后读回的标签。用独立进程在导入 osgeo 前读取影像。随后对比 CUB、GeoTIFF 和读回的 CUB 中的 10,000 个浮点像元与原始影像单个数据块的字节，核查拍摄时间、目标和相机。另外用可控的火星投影检查地面分辨率、比例尺和原点，验证不等分辨率拒绝并释放文件句柄。

开发时另用 tools/python_upstream.py 运行上游 pytests/test_IsisDownload.py 和 python_bindings/tests/test_install.py。前者有两对同名定义，pytest 实际收集三个测试，使用原文件内的模拟进程。后者检查模块、pip show 及 findFeaturesSegment.py -H 的输出。仅在临时副本中调整脚本位置、Python 解释器及离线 pip 的路径，保留断言。预检信息见 validation/evidence/data-controls.json 的 python_upstream。使用构建时的独立 pytest 和 pip 目录，用户运行不需要安装两者。这六项开发检查单独统计。

tools/windows_locale.py 在开发阶段将副本置于单独的 Wine 盘符根目录，在另一个盘符的中文及空格临时目录中运行 31 项离线检查。run.json 的 work_profile 记录实际临时路径的特征，不含用户目录名称。该批次包括本机选核接口，另存于 validation/evidence/data-controls.json 的 locale 中。它不计入整套预检数量，也不能代替 U 盘读写和 Windows 实机测试。

## 随包源码

* Port.zip 含本移植工程、测试、版本锁、启动器及移植说明。预检资料放在 validation/evidence 中。可从 PREFLIGHT.txt 查看预检摘要。
* Build-inputs.zip 含固定版本的 ISIS、CSPICE、ALE、SpiceQL、CSM、USGSCSM、自然邻域插值库、GoogleTest 等构建输入，MSYS2 依赖，Linux 构建工具包及固定的代码生成结果。manifest.json 逐文件记录 SHA-256。
* Notices.zip 收录上游许可证、作者与第三方说明。请查阅各库的原始条款，特别是 Triangle 源文件头及 NAIF 的相关说明。
* Win64-SDK.zip 供应用层试编。将它解压到本地盘短路径，运行 Build-Examples.cmd。在 Open-ISIS.cmd 打开的终端中执行该 SDK 的 Check-Examples.cmd。三个示例程序在独立的 out 目录里，核对结果见 out/test.json。若要重编其他程序，请从 Open-ISIS.cmd 的窗口运行 SDK 里的 Build-Apps.cmd 与 Check-Apps.cmd，传入命令名或 --all。详见 SDK 的 README.txt。

SDK 采用 MSYS2 UCRT64 的 GCC 16.2 和随包导入库，调用与主版本相同的 isis.dll。该 SDK 支持编译 367 份 main.cpp 和 5 个程序额外依赖的 27 份源文件。编译与启动结果和主版本分开记录。stats、spiceinit 和 campt 另行核对真实数据。完整核心库采用 Clang 21 和 LLD 交叉编译。直接切换到 MSVC 还需要处理 C++ ABI、运行库、依赖和构建选项，现阶段尚未验证。

## 在 Linux 上离线重编原生程序

以下操作只针对希望重建 Windows 版的开发者。验证环境为 Ubuntu 26.04 x86_64、Python 3.14、dpkg-deb 及常用 GNU 工具。宿主机需要能加载 Clang 21 的 libclang-cpp.so.21.1 与 libLLVM.so.21.1 等本机运行库。归档包含编译器工具包和目标依赖，未包含整个 Linux 系统。保留 Python 断言，源码及构建路径使用不带空格或 shell 特殊字符的普通本地目录，建议留出 25 GB 以上。

将主目录中的 sources 路径替换成实际挂载路径。第一次使用独立的新目录。

```bash
sources="/path/to/ISIS-Full-Test/sources"
work="$HOME/isis-win64-work"
mkdir -p "$work/port"
python3 -B -m zipfile -e "$sources/Port.zip" "$work/port"
cd "$work/port/isis-full-windows"
export ISIS_PORT_BUILD="$work/build"
python3 -B tools/offline_build.py "$sources/Build-inputs.zip" "$ISIS_PORT_BUILD" --jobs 3 --with-tests --with-objects
python3 -B tools/check_delivery.py
```

构建工具会在指定目录内校验、解压和构建。相同归档支持在原构建目录增量重跑。可先用 --prepare 代替 --jobs 3 --with-tests --with-objects，只验证准备过程。最终运行库和应用在 `$ISIS_PORT_BUILD/install`，C++ 测试程序在 `$ISIS_PORT_BUILD/build/gtest/full/isis-tests.exe`，独立类测试在 `$ISIS_PORT_BUILD/build/object-tests/pe/类名/unitTest.exe`。科学数据、完整测试计划和数值参考位于交付包中，离线编译不会下载或重算它们。保持原始交付包和 results 不变，试编时使用独立副本。

离线构建会核对 Qt、Protobuf 和 SWIG 生成文件的原输入。若改动涉及这些输入，应在开发环境中重新生成并更新对应清单。tools/stage.py、rebuild.py 和 bindings.py 保留生成路径。修改头文件、接口或上游版本时建议使用新的构建目录。

## 移植实现

* tools/stage.py 生成独立构建副本，tools/patches.py 及相邻模块处理 Windows 路径、动态插件、子进程、Qt 窗口、资源和平台接口。src/win_main.cpp 负责宽字符入口、UTF-8、程序路径和嵌入式 Python 的库搜索。
* tools/paths.py 和 windows.py 适配含盘符的参数、宽字符文件路径、HRSC 子程序与大网格位索引。tools/foundation.py 按指针宽度适配 Triangle 的地址对齐和标记运算，保留随机数计算。tools/missions.py 处理网络库和投影高度等差异。tools/angles.py 及 third_party/angles 实现选定几何计算的跨平台舍入适配。
* 为了和本机 Linux 参考环境使用相同版本的 BRISK 描述子，把 OpenCV 运行库和头文件锁定到 4.12.0。早期试验使用 4.13.0 时，三幅相同影像虽检出相同数量的特征点，后续匹配的候选集已经不同，基础矩阵求解失败。两端使用 4.12.0，测试影像产生 50 个有效控制点。保留原始筛选阈值。
* tools/aml_fixes.py 使 jitterfit 的 TO 按普通文件写入，使 lronacpho 的 BACKPLANE 按带有可选波段说明的立方体读取，提前验证三层的数量、位置和长宽。appjit、spicefit、isisexport 出错时保留对应的输入文件与错误原因。isisexport 防止元数据文件、输出、指定模板和输入重名。
* CHECK-filesystem 内含可选文件参数的附加检查。tools/reference_tools.py --optional 和 tools/optional_control.py 为它生成独立的 Linux 数值对照。tests/optional_io.py 读取与上游禁用的 jitterfit 测试相同的一组模拟数据，检查 60 行配准、60 行残差、3 行系数、立方体标签和统计文件。整数标识与统计逐项相同，浮点值的相对容差为 1e-11，系数的绝对容差为 1e-18，其他数值为 1e-12。另对 400×400 的 LRO NAC 影像按 2014 年经验公式计算应有的亮度，并逐像元验证直接读取及按 +3,4,2 选取角度的两次输出。原 GoogleTest 的独立判定仍见 disabled-diagnostics.json。
* tools/disabled_control.py 和 tests/image_exercises.py 对上游默认停用的两个样例增加独立检查。CHECK-jpeg 从原始 JPEG 文件头解析宽高及波段数，将 std2isis 导入的三个颜色波段按名称和次序与 GDAL 解码、Linux 栅格逐像元核对。上游断言中的 126×126 与随附源文件的 200×200 不同。CHECK-equalizer 使用原三幅 THEMIS 缩小图，核实每个波段只有两组有效重叠，且无固定影像时拒绝求解。另用六幅 KAGUYA MI-VIS 影像对照同一次计算和先 CALCULATE 再 APPLY 的输出。每个波段按 PVL 写出的增益、偏移量和平均值复算，并还原为刻度 0.013 的 16 位有符号值，单独核对空值。对比 Linux 稀疏求解的 90 个输出参数时用 1e-11 的绝对容差，影像像元和标定要求完全一致。两个补充用例列入常规检查，原上游停用项的判定继续保留。
* tests/class_dates.py 对 ProcessExportPds4 的 XML 日志检查修改日期。在原始 Linux 全文中只替换报告中指出的日期，校验整份新文本的 SHA-256、变化次数及完整的日历日期格式。匹配时解释日期差异，原判定仍为 REVIEW。
* tools/upstream_cpp.py 记录十个上游测试文件的适配。hist 测试行以冒号分隔，解析器将盘符后的内容与盘符重新连接，然后核对完整路径。涉及预转换 NAIF 交换文件、Windows 环境变量、标准流命名、子程序扩展名以及使用真实 spiceserver 的本机回环端点。Windows 的 CaSSIS 测试按点号分隔时分秒读取文件，标签里的观测时间保持不变。土星环默认投影用例保留原 300 秒等待，若超时则允许同一进程再运行 900 秒。tests/watchdog.py 在报告中区分原等待超时和最终断言结果，并在续测和回读时核对计时日志。只在测试副本中写文件。Isisminer 和 Jigsaw 的用例使用单独进程以隔离进程全局状态。
* tools/object_build.py 记录独立类测试代码适配。tools/object_data.py 和 object_stage.py 处理真实输入及原始真值文件。tests/class_compare.py 按各类的 .truth.TOL 和 unitTest.exclude 处理差异，无单独容差时使用 1e-8 的绝对容差。保留两项独立判定。其一仿照上游 textdiff.py 比较数值和字段数量，其二核对 Linux 运行输出的全部字段。validation/class-linux.zip 收录去掉本机路径后的 Linux 输出和状态。上游某些真值允许很大误差，例如 GroundGrid。请同时看原始差值与相应影像检查。
* 独立类测试中，路径匹配允许 Windows 盘符和非拉丁字母，Qt 调试信息重定向到标准错误流。Mariner 10 的相机检查还会在 Windows 的独立副本中暂时隐藏相机 A 标定表，检查构造失败时返回可识别的错误。移植版在构造失败时撤销畸变模型的注册，避免相机析构时再次释放。Voyager 也向调用方报告标定表错误。
* EXE 先读取自己旁边的同名 XML，再到 ISISROOT/bin/xml 中查找。测试程序在中文子目录中将自带 XML 的统计程序和安装版统计结果逐项核对。自编程序放在包外时请先通过 Open-ISIS.cmd 配置路径。
* 默认 SPICE 选核、外部 ISISDATA、回环选核及外网服务分别验证。联网检查使用公开 CTX 数据和火星相关请求。服务不可达时保留失败信息。Run-Offline.cmd 跳过三项外网请求。
* 影像检查逐波段比较尺寸、类型、全部像元与标定信息，具体规则见 tests/pixels.py、checks.py、comparison.py 和 driver.py。报告区分字节一致、容差内、超差和格式不同。参考值来自另行运行的 Linux 版本。
* Windows 文件名不允许带冒号，tgocassisstitch 在输出文件名中将时、分、秒以点号分隔。tools/upstream_cpp.py 仅在 Windows 测试源码中将两个测试文件的三处预期路径同步为点号。观测时间、输入标签和影像及时间断言均不变。
* tests/file_network.py 对文件大小达到 512 KiB 的 Windows 控制网，分别为 cnetbin2pvl 和 cnetdiff 设置 1,800 秒上限。原来的 300 秒上限仍用于其他辅助比较。日志记录每个进程的耗时和退出码。极区样例有 9,702 个控制点，展开为 97,030 行 PVL。PvlKeyword 复用同一线程内的空白字符校验规则。
* 对控制网中没有有效调整后坐标的点，PointDistanceFilter 依照参考量测计算地表坐标。有效结果按点编号保存到本次调用结束，避免 U 盘上重复读影像和建立相机。tools/distance_control.py 使用相同的克莱门汀号控制网，比较两端的点编号、量测信息及逐对距离。没有全局缓存。
* 对 10 个敏感流程，分别以常规及修正后的 Linux 实现检查同一批 Windows 输出。修正内容包括 DEM 接口宽度和指定 THEMIS 流程的空边界舍入。W- 用例单列局部双线性插值。LROC 的父影像采样与投影相机的高度修正也有独立的对照设置。任一对照出现差异都保留记录。

* 另有 36 个流程以 12 个修正后单独编译的 Linux 应用生成对照。tools/reference_audit.py 在独立副本上用安装版和修正版重跑同一检查。validation/evidence/data-controls.json 的 applications 记录两个版本各自的通过、差异和失败，包括对原版 apollofindrx 和 eisstitch 设置的 65 秒超时。基准中的检查包括清理临时文件等修正后才有的行为，两组计数仅用于解释参考值。phoemplocal 另用奇异值分解核查拟合。
* S-CTX-P01-chain 读取完整的上游 P01_001473_2479_XI_67N185W 样例。每条原始记录含 16 个暗像元和 4,080 个成像像元，共 4,096 行。先用 spiceinit 选择系统地形并附上轨道、指向和太阳位置表，再用 ctxcal 分别读取默认平场和 P01 平场。对默认结果运行 ctxevenodd、campt、cam2map 和 stats，目标投影为正弦投影，每像元 25 米。
* tests/ctx_check.py 用 NumPy 和 GDAL 独立复算该观测。按原字节和 ctxsqroot_001.lut 解码，逐条核对 65,536 个参考暗像元。按两通道分别计算行均值。使用曝光时间、太阳位置表和闰秒核推算 I/F 比例，按样本起始位置读取两个平场文件。根据默认标定结果的奇数列和偶数列均值计算补偿量。导入影像、两套标定结果和奇偶列校正结果各核对 16,711,680 个像元。浮点比较按 32 位存储值检查，包括特殊像元。独立复算复用随产品保存的轨道信息，无法独立证明轨道数据正确。投影结果另与 Linux 逐像元对照。
* S-CaSSIS-beneath 使用五幅相同的观测，明确经纬度范围，切换为下层拼接，同时检查强度和来源编号。S-HiRISE-pair-real 将相邻两条 RED4 和 RED5 转为实数后，用局部双线性插值处理并裁剪，核对转换前后两组产品及校正标志。保留原来的自动拼图、三条 CCD 的有符号整数检查与相机指向核导出。
* tools/cassis_grid.py 对五幅已投影的 CaSSIS 影像调用 Linux 原版拼接程序，并将自动计算范围的取整规则与 Windows 端对齐。分别核对强度图与来源编号图的尺寸、原点、标定、全部像元、末行空值和输入影像编号。通用参考中四个输入文件名的差异保存在 data-controls.json 的 cassis_grid 中。
* tools/radius_control.py 在独立编译的 camstats 内按行列记录 Viking 影像的 10,000 个半径值，逐点数据放在 validation/evidence/radius-samples.tsv 中。tools/radius_audit.py 分别按旧公式、两遍中心化和精确有理数求和重算样本标准差，并核对测量程序和交付程序的输出。旧公式用两个很大的数相减，可能损失有效数字。这里单列原始半径的差与计算方差引入的差，保留原 GoogleTest 结果。
* tools/barscale_control.py 补充两个已停用的比例尺示例。加边试验按 padctr 注释中的原参数，对 photomet 目录下的同名水星 MDIS 影像加边并裁剪，逐像元检查原图区域和两端输出。叠加试验所需旧图缺失，使用随包的火星地图并调整几何参数。二者都用修正后的 Linux 应用作对照，未执行旧的手工判读，不计入原始上游测试的覆盖数。
* tools/camera_roundoff.py 另用 campt 读取 Clipper 推扫相机和 Dawn VIR 的原始测试影像，将 13 个像点依次转换成经纬度并反算行列。另在经度不变的条件下，分别输入三处上游参考纬度与 Linux 实测纬度，检查反算行列的变化。结果保存在 data-controls.json 的 camera_roundoff 中，精度受文本输出限制。该诊断保留原用例状态。
* tests/geometry_review.py 在比较影像交叠区域时检查顶点坐标、方向和闭合环起点。对 GoogleTest 输出的 WKB 按坐标的二进制值比较，对独立类测试输出的 WKT 按打印的坐标逐字核对。tests/mosaic_review.py 另行用 automos 拼接两份裁剪相关的测试影像，核对地图变换参数、公共区域的全部像元和边缘空值。这些说明不会覆盖原始断言或改变差异状态。

## 如何阅读影像和文件对照

以实际流程为单位的通过条件和公开档案的文件比较分别记录。前者用交付包中的数据及明确列出的算法配置生成 Linux 对照。后者覆盖 [USGS 测试数据](https://asc-isisdata.s3.us-west-2.amazonaws.com/isis_testData/) 中本版对应的 629 个通用参考目录。目录和文件的来源由 tools/public_control.py 和 tools/official_products.py 核查。历史用例的输入、任务核、路径、命令参数和 shell 后处理可能不同。不能只凭对公开文件的比较结果判断移植是否正确。

* 每一批 results 中的 official-files.tsv 将 1,214 份参考文件一一对应到检查方式、流程编号和两端结果。有 620 份影像用 cubediff，44 份控制网用 cnetdiff，47 份二进制文件用 SHA-256，450 份文本用上游 textdiff，43 份诊断日志对照消息。另 10 份是操作说明、延期或占位文件。发生异常和未运行时单列，不计作有效比较。不同表格的数字可能重叠。
* published.tsv 记录 410 个流程中 620 份公开影像的栅格和标定信息。根据测试文件选择 cubediff 的绝对 DN 容差，102 份沿用 Makefile 指定值，518 份使用默认 1e-8。比较前按原文件哈希核对复原结果。读取早期 PVL 文件时仅在临时副本中处理结束标记。程序返回 0 时仍检查 Compare 字段。
* outputs.tsv 另将 92 个流程中的 37 份 RAW、3 份 IMG、59 份控制网、39 份文本直接与 Linux 对照。原始影像比字节。网络以 cnetbin2pvl 解析，保留点号、顺序、量测和标志，归一化运行时间、用户名及程序路径。低覆盖率清单按序列号对齐，另记原始排列和哈希。
* CSV、XSD、核数据库和 isisexport 导出标签经规定的格式统一后严格比较。核目录中的运行时间、路径根及 PVL 分行允许变化。两份 LROC NAC 标签只有在文件名、大小、MD5、行列数与偏移逐项匹配实际 BSQ 影像后，才归一化文件大小、校验值和生成时间，保留原始哈希和拍摄时刻。
* 显式指定上游 TGOCaSSIS.tpl 仍会写入档案 .img 文件名及固定的 2048 列、256 行，因此 S-export-cassis 仍标记 REVIEW。Windows 的 `isisexport from=frame.cub to=product.xml` 会为符合条件的未投影、单波段、小端实数 CaSSIS 影像自动选择 TGOCaSSIS_BSQ.tpl。需具备标准的 Instrument、Archive、BandBin、曝光时长和中心波长标签。偏移从实际输出立方体的 StartByte 取得。CHECK-export-guard 对自动选择及手动指定的输出分别使用 GDAL 的 ISIS3 和 PDS4 驱动，逐像元核对 64 列、218 行的样例与 41 列、113 行的裁剪区，并对照 Linux 显式指定模板的结果。这项检查仅验证样例内容与回读。
* retest.tsv 标出首轮 Windows 实测中异常退出及待复核的 32 项。回盘分析会从本轮日志重算表格。CTX 的短时太阳位置缓存只在两点差分病态且速度一致时使用已有速度，另用独立 SPK 位置和速度核对太阳黄经。地面方位角在非极点和不同经线的普通位置采用切平面计算，避免接近天底点时连续两次反余弦放大误差。同经线、反经线和极点保留原有约定。THEMIS 样例还会用三维向量投影复算。ringspt 原始文本摘要与逐列检查同时保留。
* ancillary.tsv 补查 279 个流程中的 463 份文件，含通用档案的 458 份和源码快照中的 5 份，涵盖表格、标签、中间命令和控制网合并等产物。tools/text_routes.py 只提取支持的调用与指定参数，tests/text_execution.py 对副本执行相应步骤。上游 textdiff.py 检查行列结构和可识别的数字，不保证普通文字相同。请同时看字节哈希、仅统一换行后的比较和取值步骤。对于经过截位、路径替换或标签整理的样本，哈希对应表中说明的处理结果。
* 源码快照中 isisminer 的 badgeomfix.csv 补充了通用档案中缺少的一个目录，两处来源合计涉及全部 630 个上游测试目录。HiRISE 默认抖动校正的 cktable.csv、red4.stats.pvl、red5.stats.pvl 及 red6.stats.pvl 在两处来源同名但内容有别。对每个版本分别运行原始 textdiff，保留源文件哈希。源码中的 5 份不计入 official-files.tsv 的 1,214 份。
* numerics.tsv 单独核对两个统计和拟合问题。tools/themis_control.py 分别以原版和替换 camstats 子程序的 Linux 环境运行相同 thmbasemap1 流程，核实各自输出影像的全部像元。Windows 在相机采样时用在线方差计算，独立对照以两遍计算样本标准差。tools/minnaert_fit.py 用与原程序相同的模拟 Hapke 数据，消去线性比例因子，在 18 个相位角下分别用二分法求解 K 的一阶最优条件。这是同一数值目标的独立算法核对，适用于所选的无偏移 Minnaert 样例。优化器的收敛精度和测试的输出容差分开保留。
* 43 份诊断记录取自 110 个流程。按顺序比较以双星号标记的错误类型和消息行内容，统一路径分隔符及空白后记录摘要。COUNT、CLASSES、BODY 分别表示条数、类别或消息内容有别。MESSAGES 仅表示提取的消息匹配。
* 对单波段 32 位无符号整数或浮点影像，仅在宽度、类型、标定及地理变换匹配且 Linux 参考下边缘多出若干行时检查公共区域与额外行中的空值。即使公共像元一致也保留尺寸差异。主检查、公开参考、双对照的计数分别记录。

## 复核

在 Linux 侧先用本工程的 usb_report.py 检查返回盘。第一个参数为留存的本地交付包，第二个参数为 U 盘挂载目录。它会比对交付标识、文件清单和测试计划，列出历次结果与中断记录，标记最近一次批次。读取器不会执行返回盘上的程序。

```bash
python3 -B tools/usb_report.py /path/to/local/ISIS-Full-Test /path/to/usb
```

开发环境的 validation/evidence/modules.tsv 按源码目录列出 35 个应用模块和 3 个只含独立类测试的模块。跨模块流程分别计入相关模块。正向检查包括数据、界面和服务，排除预期拒绝。该表不把通用程序归到某次输入影像所属的任务，也不包含上游 GoogleTest。Windows 回盘后，tools/usb_report.py 用本地清单和回盘记录重新统计，--json 的 modules 字段含每一项关联和未运行状态。

每次完成测试都会生成 commands.tsv。文件按程序列出启动结果和关联用例，不把预期拒绝计为正常应用处理。多程序流程会计入所有关联的程序，须查看日志确定问题位置。读盘时按逐项日志重新生成并核对这份表。开发环境的预检表单独放在 validation/evidence/commands.tsv。validation/evidence/spiceinit.tsv 列出 53 个本地流程内显式安排的 55 次 spiceinit 调用。退出码与整个流程的数值判定分列，另有本机回环、USGS 选核、SpiceQL 和远程高程检查。返回盘的同类实测汇总见该批次的 spiceinit.tsv 或 usb_report.py 的 --json 输出中的 navigation。

也可以用 review.py 单独检查最近一次结果。可带 --run 指定旧批次，或用 --json 输出完整的未运行项和差异。

```bash
python3 -B tools/review.py /path/to/local/ISIS-Full-Test --results /path/to/usb/ISIS-Full-Test/results
```

正常完成并全部通过返回 0，有需检查的项目返回 1，缺项或一致性异常返回 2。对 Wine 的开发预检需显式加 --wine。Wine 运行结果和 Linux 对照均不能用作 Windows 实机验收。每次测试都绑定计划、程序、插件、脚本和科学数据清单。续跑仅复用同平台同版本的完整 PASS，之前的批次保留。

开发者重新生成整包时需要相应的 Linux 参考环境、任务数据和测试输入。tools/observation_modes.py 从上游样例生成三项补充流程，tools/materialize.py 生成基础计划。使用 tools/roundtrip.py --capture 再 --apply 追加 32 个流程的 34 份栅格检查，每次基础计划变更后应使用独立的 roundtrip 暂存区。tools/replay.py 重跑 Linux 对照，tools/ctx_reference.py 读取同一批 CTX 影像结果并生成辐射校正复算记录，tools/public_run.py 核查公开影像，tools/output_capture.py、file_networks.py、text_capture.py 和 text_check.py 收集及核对补充文件，tools/themis_control.py 与 minnaert_fit.py 生成独立数值对照，tools/cassis_template.py 生成附加模板和回读对照，tools/parameter_control.py 读取 Linux 应用帮助，tools/qa_probe.py 采集两端的用例清单，tools/object_probe.py 生成独立类测试对照，tools/distribution.py 使用 --cpp-linux、--cpp-windows 和 --class-linux 指向对应目录并汇集独立副本，tools/seal.py 检查程序和输入并计算构建标识。工具依赖的任务数据和目录见 tools/layout.py、data.py、qa_assets.py、qa_orbits.py。重编独立的开发程序不会使原交付包内的校验和自动更新。
