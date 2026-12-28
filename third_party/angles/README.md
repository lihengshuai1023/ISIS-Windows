# Windows x64 角度函数库

本目录保留 IBM Accurate Mathematical Library 在 glibc 2.43 中的五个双精度函数、表和头文件。原文件的著作权声明保留在各文件中。修改日期为 2026-12-28。遵循 GNU LGPL 2.1 或更新版本，许可证全文见 COPYING.LESSERv2。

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
| angles.c | 项目新增的 Windows DLL 入口、分派和边界处理 |

适配代码去掉了 glibc 内部的符号别名、平台专用头文件和超大幅角的归约路径，改用本地符号名、Windows 小端浮点布局和 UCRT 支持。依赖四舍六入五成双的分支只在默认舍入模式下启用。非有限输入、其他舍入模式及一元函数中绝对值大于 16 的参数走运行库。分派器检测 CPU 指令和操作系统保存的向量寄存器状态，在 x64 基础路径和 FMA 路径之间选择。

使用范围限于 SensorUtilities 的球面转直角坐标、Apollo 全景影像拼接的拟合与变换、MOC 广角畸变模型、SurfacePoint 与 DemShape 中的指定角度计算。CSPICE 和系统数学库继续使用各自的实现。异构硬件的舍入仍可能不同。

## 修改、重编译与替换

在配置好本项目的交叉编译环境后，从移植工程目录运行 `python3 -B tools/angles.py`。所有源文件和编译选项均已随包提供。输出为 `$ISIS_PORT_BUILD/install/bin/isisangles.dll` 及对应的导入库。也可以在独立目录使用相同 ABI 的自编译版本。关闭正在使用 DLL 的程序，将修改版放在个人副本的 bin 目录，再通过 Open-ISIS.cmd 直接运行应用。保留原始测试包以便对照。

导出接口为 C 调用约定，angle_sin、angle_cos、angle_tan 和 angle_atan 接受一个 double，angle_atan2 接受两个 double，均返回 double。angle_fma 无参数，返回 int。项目允许为调试修改版而进行逆向工程。测试器会识别二进制内容变更，防止跨构建复用旧结果。生成新测试版本的步骤见工程 README.md。

独立基准由 tools/angle_check.py 用 90 位十进制精度的 mpmath 生成。CHECK-angles 在运行时检查 4,196 组输入、20,980 个数值和坐标轴符号，允许与独立基准相差一个相邻的双精度值。
