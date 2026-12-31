# Windows x64 角度函数库

本目录包含 glibc 2.43 的双精度角度函数、hypot、表和头文件。原文件的著作权声明保留在各文件中。Windows 适配于 2026-12-28 至 2026-12-29 修改。遵循 GNU LGPL 2.1 或更新版本，许可证全文见 COPYING.LESSERv2。

## 来源与变更

源包为 Ubuntu glibc-source 2.43-2ubuntu2.9，deb 的 SHA-256 为
`2860bb818f79f1afc0ce3116ca799f937b41df35e120d83cb19fd343c0d8bd28`。
其中 glibc-2.43.tar.xz 的 SHA-256 为
`4376e2272213690d21483da2cffbd8c19280c7d812c1adbcdcb06fc30d6fd44e`。

对应的上游目录为 sysdeps/ieee754/dbl-64。

| 本地文件 | 来源 |
| --- | --- |
| narrow.c | s_sin.c 中的正弦和余弦 |
| table.c | sincostab.c |
| tan.c | s_tan.c |
| atan.c | s_atan.c |
| atan2.c | e_atan2.c |
| inverse.c | e_asin.c 中的反正弦和反余弦 |
| asincos.tbl、powtwo.tbl、root.tbl、uasncs.h | 同名常量表和头文件 |
| norm.c | e_hypot.c 的双精度范数算法 |
| angles.c | Windows 入口、指令分派和边界处理 |

原文件中的内部符号别名、平台专用头文件和超大角度的归约路径已适配为本地符号、Windows 小端浮点布局和 UCRT。默认舍入模式下，正弦和余弦覆盖绝对值不超过 100,000,000 弧度的输入，正切和反正切覆盖绝对值不超过 16 的输入，反正弦和反余弦覆盖闭区间 [-1, 1]。域外、非有限输入或其他舍入模式回到运行库。角度分派器检查 CPU 和操作系统对向量寄存器的支持，再选择基础 x64 或 FMA。hypot 使用带残差修正的非 FMA 计算，并对很大和很小的输入缩放。

## 调用范围

保留 SensorUtilities 球面坐标、Apollo 全景拼接、MOC 广角畸变、SurfacePoint 与 DemShape 原有的指定调用。另将 ISIS 和 CSPICE 两个 DLL 内部的八个函数链接到 src/rotation_math.c。普通进程由未使用链接器包装的 isisangles.dll 调用 UCRT。这一分离可避免 PE 导入跳板从原函数重新进入包装函数。其他程序的运行库和系统 DLL 不变。

hijitter、appjit、spicefit、ringspt、camstats 和 thmbasemap1 在建立相机前开启精确计算。hijitter 和 thmbasemap1 向它们启动的子进程传递 ISIS_PRECISE_ROTATIONS=1。作为库调用 camstats 时，线程局部开关在离开计算范围时恢复。测试入口清除继承的覆盖值。异构硬件仍可能有末位差异。

通过 spiceinit 的命令或界面显式指定 CK 时，仅在这次处理所在的线程使用统一角度计算。处理完成或异常退出均恢复之前的设置。未指定 CK 的自动选核与网络模式保留原有设置。

## 修改、重编译与替换

配置交叉编译环境后从移植工程目录运行 `python3 -B tools/angles.py`。它同时生成独立 DLL、导入库和链接包装对象。只替换角度算法时可关闭正在使用该 DLL 的程序，把相同 ABI 的修改版 isisangles.dll 放在个人测试副本的 bin 目录。若更改接口或包装对象，需要重新链接两个调用库和相关命令，步骤见工程 README.md。项目允许为调试修改版而进行逆向工程。测试器绑定二进制摘要，避免跨构建复用结果。

采用 C 调用约定。angle_sin、angle_cos、angle_tan、angle_asin、angle_acos 和 angle_atan 接受一个 double。angle_atan2 和 angle_hypot 接受两个 double，先传 y 后传 x 给 atan2。这些函数均返回 double。带 angle_rotation_ 前缀的同名函数按当前模式分派，签名相同。angle_fma 和 angle_precise_rotations 无参数，返回 int。angle_enable_rotations 无参数且无返回值。angle_local_rotations 接受一个 int，返回旧线程状态。

## 独立复核

tools/angle_check.py 用 mpmath 的 90 位十进制精度生成两组基准，CHECK-angles 保留原 20,980 个数值，新增 10,550 个数值。逐值检查是否处于独立结果相邻的一个双精度表示以内，另检查坐标轴、带符号的零、上下界、极小输入和线程隔离。tools/angles.py --baseline-test 生成单独的基础指令测试库。在两条路径上测试的是同一组基准，不能据此推断两条路径对所有图像均逐像元相同。
