ISIS 10.0.0 Windows x64 试用包
=============================

第六轮精度复测
--------------

本轮请直接双击 U 盘根目录的 Run-Precision.cmd。离线复核 14 项，另做 4 项回归。接好电源，看到 REVIEW 也请等待 FINISHED 18 / 18。下文介绍整套测试，专项完成后无须再运行整套。

HiRISE 先按历史姿态系数复核旧图、旧坐标及 9 个像元。R-hijitter-default 内还会自动用同一份原始输入另算一次，显式启用并检查可选的俯仰角速度换算、姿态表和相邻影像的配准效果。这项附加核验记在原用例下，无须再次双击。新旧两种模型的影像不可直接混用。相机核验还会自动检查水星边缘的 331 条视线。

单独运行 hijitter 时保持上游默认行为。只在需要试用俯仰角速度换算时，在当前命令提示符执行 set ISIS_HIJITTER_PITCH=rate，随后运行 hijitter。执行 set ISIS_HIJITTER_PITCH= 或关闭该窗口即可恢复默认。也可显式设置 legacy。独立调用 appjit 的参数含义沿用原版。

结果在 ISIS-Full-Test\results 的新批次中。请保留整个目录。report-zh.txt 和 diagnosis.tsv 分列原标准与独立核验，precision.tsv 保留历次对照口径。MATCH 表示本次观测符合列出的独立对照。出现 CHECK 表示差异或测量缺失，需要查看该行原因。原上游断言、旧影像和公开产品的差异仍会显示。双击会生成新批次。

完整测试
--------

1. 在 Windows 10 或 11 的 64 位系统中打开 U 盘根目录下的 ISIS-Full-Test。保留文件夹名和内部结构。用普通用户运行即可，包里带有 Python 和运行库。
2. 接上电源，确保系统临时目录所在磁盘有充足空间。建议至少留出 20 GB。完整测试可能需要数小时或更长时间。请保持电脑开机和 U 盘连接，不要合盖、关闭命令行或手动关闭测试窗口。在接通电源的 Windows 上，测试时会定期重置系统空闲睡眠计时器。电源计划不会改动，屏幕仍可自动关闭。需要保留空闲睡眠时可从命令提示符运行 Run-All.cmd --allow-sleep。
3. 接通互联网，双击 Run-All.cmd。程序会先检查运行库、测试脚本和数据文件清单，然后自动启动程序、处理影像、检查图形界面并对照结果。图形窗口会自行关闭。部分大影像处理可能长时间显示同一个名称。
4. 等待出现 FINISHED 和完成数量。看到 REVIEW、FAIL 或 SKIP 也请保留结果。在 results\REPORT.txt 查看中文摘要。遇到启动错误请保留 results\launcher-errors.log。
5. 按提示关闭窗口。在 Windows 中安全弹出 U 盘。切回 Linux 后插回原盘即可，无需手动整理报告。

其他入口
--------

Run-Offline.cmd
    全程使用本地数据。跳过三项外部服务检查。本机回环选核测试仍运行。

Resume-Test.cmd
    如果中断，双击此文件继续最近一次整套测试。为避免复用旧数据的结果，续跑会先读完并校验全部影像、核文件及像元基准，可能需要较长时间。只复用通过校验的同版本 PASS，重新检查其他项目。上次选择离线时仍然离线。要改成联网或开始新批次，请用 Run-All.cmd。中断前的批次也会保留。

Verify-Package.cmd
    可选。按 SHA256SUMS 读取所有交付文件，检查复制损坏。会读取数十 GB，正常测试无需先运行它。请保留最新的结果文件夹。

Open-ISIS.cmd
    打开已配置环境的本地 Windows 命令行，工作目录为包内的 work。测试完成后可手动试用。输入 exit 退出。命令行示例

    stats from=..\samples\network\cube1.cub
    qview -new ..\samples\network\cube1.cub
    spiceinit -help

    对自己的影像做 spiceinit 等会改写文件的操作前，先留一份原始副本。不要直接修改 data、samples、tests 或 validation 中的文件。

取出原始样例
------------

用 Excel 打开 validation\samples.tsv，按流程编号、主命令或文件名查找。表里列出了 samples 中每个文件的位置和校验值。不同流程可能共用同一份影像。流程编号为空的行只列出随包数据，不能按编号提取。

要单独试用某个流程，双击 Open-ISIS.cmd。在刚打开的窗口中输入下面第一行，会从 U 盘复制该流程在测试计划中声明的输入文件，并按测试使用的名字保存到新目录。复制后自动核对 SHA256。已有目录不会被覆盖。若重试，请在前两行使用相同的新目录名。

    ..\bin\python.exe -I -B -X utf8 ..\tests\copy_samples.py S-CTX-P01-chain "%TEMP%\isis-ctx-demo"
    cd /d "%TEMP%\isis-ctx-demo"
    mroctx2isis from=input\P01_001473_2479_XI_67N185W.img to=raw.cub
    spiceinit from=raw.cub shape=system attach=true
    ctxcal from=raw.cub to=iof.cub
    ctxevenodd from=iof.cub to=balanced.cub
    campt from=balanced.cub to=ground.pvl
    cam2map from=balanced.cub to=projected.cub pixres=mpp resolution=25
    stats from=projected.cub

这是火星 CTX 的手动操作示例。请确认每一步成功后再执行下一步。cam2map 可能要等数分钟。自动测试还会用 P01 指定平场做第二次标定。提取工具只复制输入文件，附加的临时列表、处理参数和标定文件由测试程序及 ISIS 环境提供。手工生成的文件留在你指定的目录。

使用其他任务数据
----------------

本包使用选定的真实影像、标定文件、SPICE 核和高程数据。它不能为任意时段、目标天体或分辨率提供所有任务的完整档案。如有额外的 ISISDATA 目录，可以在 Windows 命令行中从包根目录运行

    Open-ISIS.cmd "D:\ISIS_DATA"

选中直接包含 base 和各任务目录的那一级。首次加载时会在用户本地目录生成独立的 SpiceQL 索引。外部数据更新后可以用

    Index-Data.cmd "D:\ISIS_DATA"

在 Open-ISIS.cmd 打开的命令行中运行 downloadIsisData --help 可以查看下载选项。请使用独立的数据目录，按任务和所需时段下载。批量测试使用自身的数据，不会扫描个人目录。

以下命令仅从 base 选择一个时间核，下载到当前工作目录下的 demo-data\base\kernels\lsk。这个单文件示例不足以供影像选核使用。

    downloadIsisData base demo-data --include=/kernels/lsk/naif0012.tls --max-depth=3 --log-level=INFO

重复使用 --include 可以选择多个文件，--exclude 和 --no-kernels 优先排除文件。默认操作为复制。使用 -c sync 可能删除目标中的文件，请先用 --dry-run 预览。不要把下载目标设为随包的 data 目录。

网络和结果
----------

Run-All.cmd 的外网测试使用包内公开的火星 CTX 影像标签、MRO 轨道时间范围和火星高程文件请求，访问 USGS 相关服务。本机选核接口仅监听回环地址。服务中断或连接错误会单独记录。选用离线入口时不会调用外网测试。

每次运行创建一个带时间和随机编号的目录。results\LATEST.txt 记录最近成功开始测试的批次。每个批次包含 run.json、results.jsonl、results.csv、commands.tsv、summary.json、report-zh.txt 和日志。批次未跑完时仍可从已有的逐项记录判断进度。续跑或复核时请保留整个 results 目录。

可以用 Excel 打开最新批次内的下列表格。NOT_RUN 表示没有对应的运行记录。

commands.tsv
    每行列出一个应用或辅助脚本，区分程序启动、关联流程和预期拒绝检查。同一流程可能用到多个程序，请结合编号和日志定位问题。

parameters.tsv
    按顺序核对 357 个应用的 2,908 个参数名及帮助中列出的默认值和选项。isisui 转发 stats 的 6 个参数另列。参数表一致只说明命令接口相符，具体运算结果请查看相应的处理流程。

forms.tsv
    核对 357 个命令和 isisui stats 的图形参数窗。测试程序在后台创建窗口，确认标题、尺寸、窗口类型和退出码。含有这些参数窗的命令需同时通过命令行帮助与窗口检查。另有 15 项独立窗口检查，部分会自动打开示例文件。

spiceinit.tsv
    逐次列出 53 个本地流程中显式安排的 55 次 spiceinit 调用、形状模式和整条流程的结果。退出码为 0 表示这次命令正常退出。后续的相机和影像检查仍可能发现差异。表末另列本机回环、USGS 选核、SpiceQL 和远程火星地形服务。

outputs.tsv
    核对 138 份实际输出，包括原始影像、控制网、表格、核目录和标签。部分另有公开文件可比。对两份 LROC NAC 标签，还按实际导出的影像检查文件名、大小、MD5、行列数和偏移。

    S-export-cassis 显式选用随包安装的原版 TGOCaSSIS.tpl。对具备所需标签、符合条件的单波段未投影 CaSSIS 影像，程序改用 TGOCaSSIS_BSQ.tpl 写入实际 .cub 文件名和尺寸。保留原模板和 Linux 两份 XML 对照，不重定向同名的自定义模板。CHECK-export-guard 复核自动选择、手动指定和自定义模板，并用两种读取方式核对整幅与裁剪影像。该检查不构成完整的 PDS4 入库认证。

retest.tsv
    首次 Windows 实测中异常退出的 3 项和需要复核的 29 项。每行保留当时状态与本轮结果，NOT_RUN 表示本轮没有该项记录。结果均来自本轮日志。超差像元分别列出原始和修正版 Linux 对照。report-zh.txt 补充说明 CTX 太阳黄经的直接轨道计算、THEMIS 星下点方位角的向量复算和 ringspt 逐列差异。独立计算不会覆盖原始断言。

numerics.tsv
    复核 THEMIS 局部半径的六个标准差，以及 Minnaert 模型在 18 个相位角的拟合系数和归一化相位曲线。表中同时给出 Linux 原值、独立复算值和本次测量。保留原有判定标准。

official-files.tsv
    汇总公开测试档案中的 1,214 份参考文件。1,204 份安排了检查，另 10 份是手工测试、延期或占位说明。每份只出现一次。Linux 和本次输出分别与公开文件对照，判断相同仍可能有数值差别。

published.tsv 和 ancillary.tsv
    前者列出公开影像的逐像元比较和 ISIS cubediff 结果。后者列出表格、标签和其他产物。它还包含 5 份源码参考，其中 4 份 HiRISE 文件在通用档案中有不同的同名版本，表末标注了来源。上游 textdiff 检查行数、字段及数值。WITHIN 仍可能含有不同的文字，请同时查看换行统一后的文件比较。以上各表中的文件数会重叠，不能累加到用例数。

PASS    此用例要求的检查通过。命令帮助、窗口可见性、图像运算与 C++ 断言分开计数。
REVIEW  检查发现差异。即使 Linux 也遇到相同问题，仍保留差异。
FAIL    程序异常退出、超时、没有预期产物或服务检查失败等。
SKIP    显式跳过。未返回完整记录、上游默认禁用和未选择的项目另列。

覆盖说明
--------

本包只包含 ISIS 移植及其依赖。基于项目使用的 ISIS 10.0.0 asp_4 源码构建。它是实验性 Windows x64 原生版本。命令覆盖、自动化比对和界面抽查都有限度。处理正式测绘产品前，应使用自己任务的已知结果复核。随附的 Linux 对照和 Wine 预检不能代替这台电脑启动 Windows 后的测试。

整套计划有 2,050 项，分组与单项请勿相加。367 项检查命令或工具能否启动，另有 1,005 个处理流程，其中包含对错误输入的检查。1,115 份栅格有逐像元对照，符合条件的单波段影像出现行数差异时，还会列出公共区域与边缘的情况。275 个 C++ 组包含上游默认启用的 1,744 个用例。另有 358 个独立类测试，编号以 OBJ- 开头，分别与 Linux 实测输出和上游数值基准对照。上游默认禁用的 4 个用例不计入上述数字。其余项目覆盖图形窗口、脚本、库、相机模型和联网功能等。

CHECK-jpeg 按 JPEG 文件头读取真实尺寸，将导入的三个波段和 GDAL 直接解码、Linux 输出逐像元比较。CHECK-equalizer 先确认三幅 THEMIS 影像在缺少必要重叠时会被拒绝，再用六幅 KAGUYA 影像验证不指定固定影像时的匀色。两项均为补充检查，上游原来停用的断言继续单列。

S-CTX-P01-chain 从火星 CTX 原始影像 P01_001473_2479_XI_67N185W 开始，检查导入、自动选核和 MOLA 地形、两套平场、奇偶列校正、定位、投影和统计。另从原始记录中的暗像元、查找表、标定文件和随影像保存的太阳位置表复算，核对每个阶段的像元。结果在报告的“火星 CTX 原始影像与标定复算”中。

CHECK-bindings 会用阿波罗 15 号的月球影像检查 Python 接口。它会读写标签，将 CUB 转为 GeoTIFF 再转回 CUB，核对 10,000 个像元、拍摄时间和相机信息，并检查含中文的文件名和参数。Python 示例见 sources 内 Port.zip 中的 README.md。

CHECK-filesystem 还会写出 jitterfit 的中文文件名配准表、统计、系数和残差，核对影像中的系数，并用一幅月球影像和两种角度波段排列复算 lronacpho。它也检查 8 种错误情况，包括不存在的波段和无法创建的输出文件。CHECK-export-guard 另检查导出的元数据文件与原图或其他输出重名时能否阻止覆盖。测试只操作临时副本。

土星环默认投影用例在 300 秒内未结束时，会继续等同一个进程，最长再等 900 秒。报告单列原等待是否超时、实际等待时间和最终断言结果。

开发阶段的预检摘要见 validation\evidence\PREFLIGHT.txt。它与本机重新运行后生成的 results\REPORT.txt 分开放置。36 个流程使用另行编译、带修正的 Linux 应用作为对照。本轮预检摘要只覆盖列出的专项和回归用例。另有 10 个流程对同一次 Windows 输出同时使用两套 Linux 数值基准，任一基准有差异都会列出。

用 Excel 可以打开 validation\commands.tsv，查看每个手册名称对应的程序和测试编号。隼鸟二号 ONC 标定工具的手册名称 hyb2oncal 与安装名称 hyb2onccal 都可以在 Open-ISIS.cmd 中使用。

详细测试列表见 tests\plan.json。validation\upstream-coverage.json 说明各命令和上游测试中目标命令的对应关系。源码、编译方法和第三方说明在 sources 中。可选的 Win64-SDK.zip 支持在 Windows 本机用 GCC 重编 367 个应用入口，复用随包的 Clang 核心库。另含 stats、spiceinit 和 campt 三个真实数据示例。仅做整套测试无需解压。主程序、测试及 SDK 都可以在不安装 Linux、虚拟机或 WSL 的情况下运行。
