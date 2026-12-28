# 来源和发布前检查

- ISIS 上游声明见 notices/ISIS/。移植工具在独立构建目录中对固定上游源码做变换，未随仓库直接提交整个上游。
- third_party/angles 是派生的数学计算组件，保留目录中的出处说明和 COPYING.LESSERv2。
- notices/ 保存部分原始文件，匹配的 Notices.zip 含更多依赖声明、许可和源材料。检查 NAIF、Qt、GCC 运行时及各依赖的具体版本、源码提供和再分发要求。
- 尤其注意 Notices.zip 中 sources/nn/triangle.c 的文件头。tools/foundation.py 对 Win64 指针宽度做了适配。保留来源、修改标识、源文件及目标文件并核实免费提供条件和商业系统限制。不能将整个二进制包视为采用新增代码的许可证。
- 本仓库的 MIT 许可不取代这些条款。下载时请保留 Notices.zip，二次分发前逐项核对。
- 源码与构建材料：Build-inputs.zip 的 archives、vendor 和 manifest.json；MSYS2 版本见 packages.lock.json 与 sdk.lock.json，对应 [MSYS2 源包](https://repo.msys2.org/mingw/sources/) 和 [构建配方](https://github.com/msys2/MINGW-packages)。Ubuntu 主机工具见 host-debs，源包按包名和版本查询 [Ubuntu 源码归档](https://launchpad.net/ubuntu)。
