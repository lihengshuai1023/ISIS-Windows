# ISIS 的 Windows x64 原生移植说明

> 本文以 Preview 1 为例。查看[最新版本的变更和 Windows 实测](PREVIEW-2.md)及[匹配的编译步骤](../BUILD.md)。

我们在 Linux 上用交叉编译器，把 ISIS 的 C++ 源码编译为 Windows 能直接加载的 EXE 和 DLL。使用者解压后即可运行，无需在 Windows 安装 Linux、WSL、虚拟机或 Wine。

本文对应 [ISIS-Windows 源码](https://github.com/lihengshuai1023/ISIS-Windows/tree/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06) 的 `1f58fdf` 和 [Preview 1 发行包](https://github.com/lihengshuai1023/ISIS-Windows/releases/tag/v10.0.0-win64-preview1)。移植对象是 ISIS 10.0.0 的 `asp_4` 构建。`asp_4` 是版本标记，本次工作不包含整套 Ames Stereo Pipeline（ASP）。

## 一、怎样从同一套源码生成 367 个程序

`spiceinit.exe` 为影像配置几何数据，`campt.exe` 查询像点的地面坐标。两者共用影像读写和相机模型代码。我们保留独立入口，把共用实现编入 `isis.dll`。

```mermaid
flowchart TD
    subgraph host["Linux 构建主机"]
        A["上游源码与 Windows 补丁"] --> B["构建目录 build/stage"]
        C["已适配的 windows-src"] -->|"--use-checked-in"| B
        B --> D["Clang 21 编译，LLD 链接"]
        E["UCRT64 目标库及重编的科学计算库"] --> D
        D --> F["应用 EXE 与共享库 isis.dll"]
        F --> G["打包运行库、插件、XML 与资源"]
    end
    subgraph target["Windows x64"]
        G --> H["解压并启动"]
        I["外部任务数据"] -->|"相机、选核、地形处理"| H
    end
```

| 构建步骤 | 在这一步解决的问题 |
|---|---|
| 1. 固定输入 | [准备脚本](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/bootstrap.py#L1-L19)锁定与 Linux 对照版相同的上游提交 `4f24a9ac`，按 SHA-256 检查源码和依赖包，避免把版本变化误判成平台差异。 |
| 2. 整理源码 | [源码准备脚本](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/stage.py#L23-L68)按目录识别应用、头文件和插件，收集 XML 参数定义。在独立目录生成适配副本，保留上游原件用于对照。 |
| 3. 编译目标文件 | [编译配置](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/layout.py#L15-L26)指定 Clang 21、C++20 和目标 `x86_64-w64-windows-gnu`，从 MSYS2 UCRT64 环境取 Windows 头文件与库。 |
| 4. 链接程序 | Python 生成 Ninja 构建规则，Ninja 调用编译器和 LLD。[链接脚本](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/link.py#L44-L118)区分共享对象、程序入口和程序专属对象，生成核心 DLL 及各个 EXE。 |

依赖库也要面向同一目标平台。Qt、GDAL 等使用配套 Windows 库；[CSPICE 和 ALE](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/foundation.py)、[SpiceQL 和 USGSCSM](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/missions.py) 从源码编译。Linux 主机已有的 `.so` 文件不能直接当作 Windows DLL 使用。

### 如何确认交付物是 Windows 原生程序

逐个检查免安装包中的 367 个应用和 `isis.dll`，全部具有 Windows PE 文件头，机器类型为 `0x8664`（AMD64）。这 368 个文件的 SHA-256 也分别与第四轮实测包相同。这个检查确认了文件格式和二进制来源；精简后的目录能否独立工作，还要另做运行测试。

[运行时源码树](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/README.md)包含 1,482 个 C++ 实现文件和 1,178 个头文件。首次导入时有 [238 个文件](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/PORT-CHANGES.md)与固定上游版本不同。这个数字不包括额外编写的 Windows 启动代码、构建脚本和第三方库适配。

## 二、移动程序目录后，Windows 如何找到依赖

假设将免安装版从 `D:\ISIS` 移到 `E:\Tools\ISIS`。程序启动时要找到自己的 DLL、参数说明、插件和外部任务数据。因此不把开发机的绝对路径写进启动配置。

### 从 Windows 命令行进入 ISIS

[统一入口 win_main.cpp](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/src/win_main.cpp#L49-L120) 用 `GetModuleFileNameW` 取得实际 EXE 路径，由 `bin` 的上一级推算 `ISISROOT`。它把 Windows 宽字符参数转为 UTF-8，固定数值区域设置，最后调用原有 `main`。底层 [CSPICE 文件接口](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/src/spice_file.c#L1-L49)在访问文件时再把 UTF-8 路径转回宽字符，避免中文目录名在传递中丢失。

| 运行时问题 | 具体处理 |
|---|---|
| 参数界面从哪里来 | [Application.cpp](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/isis/src/base/objs/Application/Application.cpp#L107-L125) 去掉程序名末尾的 `.exe`，先找同目录 XML，再找 `bin/xml`。例如 `stats.exe` 读取 `stats.xml`。 |
| 子程序怎样启动 | [程序启动器](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/patches.py#L23-L29)补全 `.exe`，将程序路径和参数列表分开传给 Qt，减少空格及引号造成的路径误读。 |
| 如何复用已有窗口 | [Qview 的本地通信](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/src/SocketThread.cpp#L1-L32)使用 Qt 的本地服务和套接字。在 Windows 上它们通过命名管道传送文件名和窗口激活请求。 |
| 如何加载相机模型 | 构建时从插件描述中收集工厂函数名，写入 DLL 导出表。运行时[插件加载器](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/isis/src/base/objs/Plugin/Plugin.cpp#L39-L62)先查独立插件，再从 `isis.dll` 查找同名函数。 |

### 为什么不能只把 bin 发给别人

[运行库收集脚本](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/runtime.py#L58-L86)递归读取 EXE、DLL 和 Python 扩展的导入表，补齐非系统依赖。按名称动态加载的 Qt 平台插件、相机插件及 GDAL、PROJ 资源还要单独收集。缺少它们时，命令可能能启动，却在打开窗口或投影时失败。

[免安装打包脚本](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/portable/package.py)保留 `bin`、`lib`、`etc`、`3rdParty`、`appdata` 和 `share` 等目录，另附配置、启动器和第三方说明。包内自带 Python，主要用于配置环境和运行脚本，影像计算仍由原生程序及其库完成。

**判断缺的是程序还是数据。** 若 `stats -help` 无法加载参数，先查 `bin/xml` 和程序目录。若参数能显示，而 `spiceinit` 找不到姿态核，应再核对数据目录、任务和观测时间范围。

## 三、以 spiceinit 为例：从影像标签到相机模型

一幅行星影像要用来定位地面点，需要知道曝光时航天器在哪里、镜头朝向哪里，以及目标天体的形状。SPICE 核文件记录轨道、姿态、时钟等信息。`spiceinit` 的工作是为影像选出可用的几何数据，并确认相机能够据此建立。

### 在 Windows 上复现一次本地选核

准备一幅已导入 ISIS、带相机标签的CUB 影像，复制为 `D:\Images\scene-copy.cub`。**spiceinit 会写回输入文件。** 假设 `D:\ISIS_DATA` 下已有 `base\kernels` 和覆盖本次观测的任务数据。在程序目录的命令提示符运行第一行，再在新窗口运行第二行。

```bat
Open-ISIS.cmd "D:\ISIS_DATA"
spiceinit from="D:\Images\scene-copy.cub" web=no attach=yes
```

[启动脚本](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/portable/environment.py#L20-L87)将应用路径和数据路径分开。`ISISROOT` 指向程序目录，`ISISDATA` 指向外部数据根目录。脚本按数据目录建立独立的 SpiceQL 索引。此索引不包含轨道或姿态数据本身，也不能补齐缺失的核文件。

### 跟着代码看这条命令

**1. 读取参数。** Windows 入口把参数交给 [Isis.h](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/isis/src/base/objs/Isis/Isis.h#L88-L109) 中的 `main`。应用框架解析 XML 后调用 [IsisMain](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/isis/src/base/apps/spiceinit/main.cpp#L12-L16)。这个入口很短，只取出界面参数、准备日志，再调用 `spiceinit`。

**2. 识别任务并筛选候选核。** [处理函数](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/isis/src/base/apps/spiceinit/spiceinit.cpp#L47-L153)以读写方式打开影像，利用任务名称翻译表和影像标签定位任务。`WEB=NO` 走本地 `KernelDb` 路径，按观测与质量条件寻找姿态核（CK）、轨道核（SPK）和其他核。`WEB=YES` 则调用远程服务。

**3. 试建相机。** [tryKernels](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/isis/src/base/apps/spiceinit/spiceinit.cpp#L470-L546) 将候选信息写入标签的 `Kernels` 组，调用 `icube->camera()`。若创建失败，异常处理会恢复原核信息；成功后记录几何数据来源。指定 `ATTACH=YES` 时，还会写入指向、位置等缓存表。

**4. 核对几何结果。** 可用 [campt](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/isis/src/base/apps/campt/campt.cpp) 在已知有效像点上计算地面坐标，再与相同影像、相同核版本和地形模型的 Linux 输出比较。只看退出码，无法判断位置误差。

例如，切换 `WEB` 测试的是选核方式；切换 `SHAPE` 测试的是目标表面模型。若同时更换这两个条件，坐标发生变化时就很难判断差异来自核文件还是高程模型。

## 四、三个跨平台问题及修复方法

### 1. 64 位程序里，地址仍可能被截断

`cnet2dem` 的自然邻域插值会调用 Triangle 建立三角网。原实现把指针转成 `unsigned long`，利用地址低位记录标志。Linux x64 常用的 LP64 模型中，这个类型和指针均为 64 位。Windows x64 采用 LLP64，指针是 64 位，`long` 仍为 32 位。高位一旦丢失，再转回指针就可能写入错误地址。

[构建脚本](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/foundation.py#L26-L37)在副本中将地址运算、掩码和对齐变量改用 `uintptr_t`，加入大小断言，保留随机数种子和生成函数的数值类型。第一轮 Windows 实测中，单独的自然邻域插值与包含 14 种算法的整组输出，像元均与 Linux 逐字节一致。

### 2. 强制转换指针，不能扩大变量的存储空间

在数字高程模型（DEM）求交中，CSPICE 的 `surfpt_c` 要向输出参数写入整型的 `SpiceBoolean`。原调用把一字节的 C++ `bool` 地址强转为该指针，函数写入时可能越界。这是跨平台测试暴露的上游隐患，在 Linux 对照端也需要检查。

[适配后的 DemShape.cpp](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/isis/src/base/objs/DemShape/DemShape.cpp#L219-L225) 直接声明接口所需的变量，传入真实地址：

```cpp
SpiceBoolean status = SPICEFALSE;
surfpt_c(observerPos.data(), lookDirection.data(), r, r, r,
         newIntersectPt, &status);
```

### 3. 同时检查缓冲区、资源释放和参数状态

| 首轮故障 | 修改与第二轮 Windows 验证 |
|---|---|
| Blob 和 GeoTIFF 读写崩溃 | 为 [GDAL 元数据列表](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/windows.py#L420-L464)补齐空指针结束标记，由拥有者关闭数据集。[多波段读写](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/src/GdalWindows.inc)按每一波段的有效交集复制，检查边界和空值掩膜。两组分别通过 5 项和 11 项测试。 |
| IsisAml 参数处理崩溃 | 清空参数后，排斥条件可能引用空列表。[修正逻辑](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tools/paths.py#L36-L50)先判断列表非空再取首项。该项正常退出，1,667 行输出与 Linux 对照一致。 |

这些修改各自需要不同的证据：进程不崩溃说明执行恢复正常；像元、掩膜和几何坐标才反映处理结果是否正确。

## 五、怎样判断 Windows 结果是否可信

开发时先用 Wine 在 Linux 主机上运行 Windows 程序，尽早发现启动错误和崩溃。随后将测试包转到 Windows 实机，运行标准用例，再把结果带回与 Linux 基准核对。[结果复用逻辑](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/tests/resume.py#L8-L23)会检查版本、计划摘要和运行选项，防止不同批次混用。

### 四轮 Windows 实机记录

| 批次与范围 | 总数 | 通过 | 待复核 | 失败 | 本轮发现 |
|---|---:|---:|---:|---:|---|
| 第一轮全量 | 2,045 | 2,013 | 29 | 3 | 367 个应用均能启动，三组测试崩溃。 |
| 第二轮全量 | 2,050 | 2,028 | 19 | 3 | 原崩溃项通过，三项联网请求未能解析主机。 |
| 第三轮专项 | 23 | 5 | 18 | 0 | 联网三项和两项导出检查通过。 |
| 第四轮精度 | 18 | 0 | 18 | 0 | 18 项仍待复核，其中包含 5 个未通过的 C++ 子测试。 |

数据来源：2026 年 12 月的四轮 Windows 实测报告，批次尾码依次为 `e32741f1`、`7cc78c2a`、`a0900dcf`、`0e4a5915`。四轮均无跳过。后两轮只运行选定项目，不能相加，也不能代替新版全量测试。

### 为什么同一次抖动校正会得到不同的差异数

第四轮 [HiRISE 抖动校正](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/PRECISION-18.md)的默认流程处理 1.02 亿个像元。为减小大行号下的数值抵消，我们把全局坐标方程改为在[局部矩形内按四角权重插值](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/src/BilinearWarp.inc)。与原 Linux 全局解算基准相比，Windows 有 **949 个像元超差**。让 Linux 也改为局部插值后，再与 Windows 比较，差异缩小到 **9 个像元**。这两次比较回答的是不同问题。

在这 9 处重新计算插值，发现两边的数值恰好落在取整边界的两侧，写入后各差一个整数编码。用对应差异重建的像元序列与实测摘要相同。这能解释同算法下的量化差异，但不能证明新旧算法等价。使用另一套修正地形接口的全局解算基准时，默认流程仍有 6,979,699 个像元超差。

**适用边界：** 已验证 Windows 原生程序可以执行多类任务。涉及高精度定位、抖动校正和拼接边界的研究，仍需固定影像、核版本、地形模型和插值方法，再比较两端结果。

## 六、如何修改源码并复现构建

### 先确定要修改哪一层

从[应用索引](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/windows-src/APPLICATIONS.md)定位 `main.cpp`。若要改变选核顺序，继续看同目录的 `spiceinit.cpp`；若多个命令都读不了中文路径，先查统一入口和文件访问代码。

| 目标 | 应使用的方式 |
|---|---|
| 复现原适配流程 | 默认从固定上游源码生成副本，再自动应用补丁。适合审查某一处修改如何产生。 |
| 编译自己修改的 C++ | 修改 `windows-src` 中的文件。准备和编译时均使用 `--use-checked-in`，不再重复打补丁。 |
| 只在 Windows 改入口 | [Windows SDK](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/sdk/README.txt) 用 GCC 16.2 重编应用入口，复用已有核心库。修改已链接进 `isis.dll` 的实现，需要重编核心库。 |

### 在 Linux 上构建修改后的版本

使用含 `windows-src` 的主分支。按[编译说明](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/BUILD.md)准备 Python 3.14 和工具链，将 `Developer-Assets` 放在仓库旁。从仓库根目录运行，首次使用空构建目录。

```bash
set -e
assets="$(realpath ../Developer-Assets)"
export ISIS_PORT_BUILD="$HOME/isis-win64-edited"
build_isis() {
  python3 -B tools/offline_build.py "$assets/Build-inputs.zip" \
    "$ISIS_PORT_BUILD" --use-checked-in "$@"
}
build_isis --prepare
build_isis --jobs 3
```

第一条 `build_isis` 命令仅准备输入，第二条才编译并链接到 `$ISIS_PORT_BUILD/install`。若修改带 `Q_OBJECT` 的头文件，可能需要重新生成匹配的 Qt 元对象代码。

### 怎样检查新构建

按编译说明打包后，在可写目录解压并运行 [Self-Test.cmd](https://github.com/lihengshuai1023/ISIS-Windows/blob/1f58fdf5efee3f9d2e26ab4d7b9080d9c53b6d06/portable/environment.py#L89-L106)。它把 1 至 100 写成一幅 10 × 10 影像，用 `raw2isis` 转换，再由 `stats` 计算，预期均值为 50.5。该自检已在 Wine 下通过。精简包仍需 Windows 独立验收；自检不涵盖相机、选核和地形计算。
