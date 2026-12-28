ISIS Windows x64 二次开发示例
===========================

如果只想使用 ISIS 或做整包测试，无需解压这份开发包。请直接运行 ISIS-Full-Test 里的 Run-All.cmd。

用途
----
使用随包附带的 MSYS2 UCRT64 GCC、C++ 头文件、导入库和启动代码，在 64 位 Windows 上离线重编 stats、spiceinit 和 campt 三个命令，调用同一批的 isis.dll。运行时仍采用 ISIS-Full-Test 的数据、插件和动态库。示例和主程序相互独立，不会覆盖主程序。

步骤
----
1. 将 Win64-SDK.zip 解压到本地盘的短目录，例如 D:\ISIS-GCC。完整保留 ucrt64 等目录。解压后 Build-Examples.cmd 应该直接位于 D:\ISIS-GCC。
2. 双击 Build-Examples.cmd。控制台会显示 GCC 版本。看到 Examples ready 后，检查 out 中三个程序是否存在。
3. 在 ISIS-Full-Test 中双击 Open-ISIS.cmd。在打开的窗口输入以下命令，盘符和目录请按实际情况修改。

    D:\ISIS-GCC\Check-Examples.cmd

   也可以在普通命令提示符中显式指定主程序目录，例如

    D:\ISIS-GCC\Check-Examples.cmd "E:\ISIS-Full-Test"

4. 脚本先核对 isis.dll，再调用 out 中的三个新程序。测试会在临时副本上核对统计量、为火星 CTX 影像加载系统高程模型和姿轨数据，并检查相机地面坐标。查看 out\test.json 和三个 .log。TEST 显示 STARTED 但未结束时请检查控制台错误。
5. 若要手动验证重编的命令，请从 Open-ISIS.cmd 打开的窗口运行，例如

    D:\ISIS-GCC\out\stats.exe from=..\samples\network\cube1.cub

重编其他命令
------------

解压 SDK 时建议使用本地短路径，预留 4 GB。下面的操作需要从 Open-ISIS.cmd 打开的窗口运行，这样 SDK 可以使用配套的 Python 和运行库。把 D:\ISIS-GCC 换为实际解压位置。可以只选感兴趣的命令。

    D:\ISIS-GCC\Build-Apps.cmd --list
    D:\ISIS-GCC\Build-Apps.cmd spiceinit cam2map cnet2dem
    D:\ISIS-GCC\Check-Apps.cmd spiceinit cam2map cnet2dem

若要编译并检查全部 367 个入口，在同一窗口依次执行

    D:\ISIS-GCC\Build-Apps.cmd --all --jobs 2
    D:\ISIS-GCC\Check-Apps.cmd --all --jobs 2

首次编译和检查会读取编译器、头文件及库以计算校验值。全量编译可能需要数小时。中断后在 Build-Apps.cmd 的参数中再加 --resume 会复用输入和输出均能核对的成功记录。共享头文件、编译器或链接库变动会触发重新编译。请先等上一个任务退出。

程序在 out\apps 中，编译与链接记录在 out\records 和 out\logs 中。out\build.json 汇总最近一次编译。修改源码后请检查该命令的最新记录。编译失败时已有 EXE 可能仍为上一次的版本，Check-Apps.cmd 会拒绝复用。

Check-Apps.cmd 核对重新编译的入口能否启动、帮助字段、Qt 参数窗口以及两个解压程序的预期响应。图形界面使用 Qt 离屏插件。结果记录在 out\checks.json、out\forms.tsv 和 out\parameters.tsv。未选的命令在表中标为 NOT_RUN。原版程序处理影像的整套检查仍由 Run-All.cmd 运行。要手动试用自己编译的入口，可以在同一窗口中运行

    D:\ISIS-GCC\out\apps\stats.exe from=..\samples\network\cube1.cub

以上 stats.exe 需要先用 Build-Apps.cmd 编译 stats 或全部入口。

用影像复核重编结果
------------------

完成全部命令编译后，在同一窗口执行

    D:\ISIS-GCC\Check-Products.cmd

该脚本抽取 34 个源码模块的 44 个应用入口，直接调用 GCC 新编译的程序。外部依赖和内部启动的子程序继续使用主版本。36 个流程包括从控制网插值 14 种 DEM 波段、火星 CTX 的选核标定投影和多个任务的影像导入。与主版本共用相同的 Linux 数值和像元基准。输出在 out\products.json。查看流程及所需命令，或只检查一个流程

    D:\ISIS-GCC\Check-Products.cmd --list
    D:\ISIS-GCC\Check-Products.cmd T-cnet2dem-default

编译边界
--------
三个示例使用 compile.rsp 和 link.rsp。其他入口使用 compile.rsp 及 apps-link.rsp 或 apps-raw.rsp。apps.json 列出对应上游目录和源码摘要。apps 下每个应用都有 main.cpp，另有 5 个应用依赖的 27 份源文件。多数算法已经编入 isis.dll。SDK 复用已有的 DLL、库和 Windows 启动代码。Windows 的 Process.h 和系统 process.h 文件名仅大小写不同，所以 ISIS 头文件需保留 -iquote 的搜索次序。请在副本中试改示例。

此 SDK 用于同一套 UCRT、libstdc++ 和 Qt 运行库下的应用层编译验证。它没有直接重编全部核心库或插件，也没有验证 MSVC 的 C++ ABI 兼容性。完整交叉编译材料见 sources 中的 Port.zip 和 Build-inputs.zip。
