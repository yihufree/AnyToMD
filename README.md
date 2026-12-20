# AnyToMD

Windows 平台下的多格式文档转 Markdown 图形工具，基于 Python、Tkinter、MarkItDown 以及 Firecrawl AnyDoc / pdf-inspector 构建，目标是让常见文档在图形界面中完成可控、可验证、可预览的 Markdown 转换。

## 项目目标

- 面向 Windows 用户提供可直接操作的桌面式转换工具
- 支持单文件与批量转换
- 支持多种转换策略，以兼顾内容提取、图文混排与版式保真
- 优先保证转换效果与稳定性，而不是为统一流程牺牲结果

## 当前定位

- 当前版本：v0.1.10（版本日期 20261219；最新构建 20261220）
- 平台：Windows
- 语言：Python
- 图形框架：Tkinter / customtkinter / ttk
- 打包工具：PyInstaller（打包脚本统一以 `sys.executable -m PyInstaller` 执行，避免本机多套 Python 环境混用导致依赖清单错位）
- 主程序：`AnyToMD_main.py`（**文件名固定不变**；项目版本号统一由源码内 `APP_VERSION` / `APP_VERSION_DATE` 常量控制，不再随版本号改名）
- 打包脚本：`AnyToMD_build.py`（唯一打包入口；生成的 EXE 名为 `AnyToMD_v{APP_VERSION}_{打包当日YYYYMMDD}.exe`）
- 体积审计脚本：`build_size_audit.py`
- 回归脚本：`regression_smoke.py`
- 依赖声明：`requirements.txt`（宽松版本声明）；依赖锁定：`requirements-lock.txt`（已验证环境的精确版本闭包，打包与复现环境推荐优先使用）
- PyInstaller 规格参考：`AnyToMD_v0.1.10_20261219.spec`（由 PyInstaller 生成的分析规格，供核对，实际打包入口仍为 `AnyToMD_build.py`）；历史 `AnyToMD_v0.1.7_20260902.spec` 保留作参考

## 主要能力

- 支持 PDF、Word、Excel、PPT、HTML、HTM、MHTML 等多类文档转换（含旧版 Office 格式 .doc / .xls / .ppt；其中 .xls 首选 xlrd 直接解析、.ppt 兜底依赖 AnyDoc 引擎）
- Excel 转换不依赖 pandas：.xlsx 首选 AnyDoc 原生引擎；.xls 首选 xlrd 直接解析生成 Markdown 表格（多工作表标题、空表占位、日期/布尔/竖线转义/单元格换行处理）；.xls 无法解析（如加密、损坏或缺少 xlrd）时提示“请另存为 .xlsx 后转换（先转 XLSX）”
- PDF 矢量短楷体拟声字修正（R63方案A）：1~2 字短楷体倾斜行放宽方向过滤并保留，同页相邻同字单字楷体旁注合并为一行紧凑引用，避免漫画类拟声字漏识别
- 支持单文件转换与批量转换
- 支持转换后 Markdown 预览
- 支持“文档输出模式”与“图片输出策略”组合控制
- 支持图片嵌入、图片落地、OCR 等扩展能力
- 支持五种文档输出模式：智能转换（图文并存）、保持版式（页面转图片）、保留图像、保留文字、保留文字（含 OCR）
- smart 模式图片经 MarkItDown 返回空结果时自动回退 OCR（`_ocr_image_bytes`，优先 RapidOCR，其次 Tesseract）
- 支持 MarkItDown 0.1.10 归档解压限制（单成员/累计上限）在设置页动态调整（PDF 输入大小限制随之生效）
- DOC/DOCX/PPTX 原位图片以完整 data URI 内嵌保留，不再因 MarkItDown 归档限制丢失（CLI/API 失败时先按放宽限制重试，再走 AnyDoc 兜底）
- 支持可选 RapidOCR 3.10.1 高精度 OCR（默认关闭，模型缺失或运行异常自动回退 Tesseract，不自动联网下载模型）
- RapidOCR 模型管理：设置页回显当前/默认模型目录；“下载地址”窗口提供每个模型 1 个主地址 + 2 个备用地址，支持复制、直接下载（自动校验 SHA256）与全部地址检测，当前模型保存目录随设置动态更新
- 浏览器导出的书签 HTML（Netscape 格式）走专用解析路径，保留文件夹层级、备注与链接

## 增强引擎与关键能力

- **AnyDoc 引擎**（Firecrawl AnyDoc，纯 Rust，不依赖 pandas）：`.xlsx` 首选的 Excel 转换引擎（转义、日期、布尔等输出质量优于 pandas 路线），同时作为 Office 文档（DOC/DOCX/XLSX/XLS/PPT/PPTX）在其他转换方法均失败时的自动兜底，保留标题层级与表格结构；不支持旧版 `.xls`
- **xlrd 引擎**：`.xls` 首选直接解析（不依赖 pandas，由 MarkItDown 可选依赖自动收集进 EXE），逐工作表输出 Markdown 表格；解析失败或无 xlrd 时回退提示另存为 `.xlsx`
- **pdf-inspector 引擎**（Firecrawl pdf-inspector，纯 Rust）：纯文本型 PDF 的智能识别（detect_pdf）与高质量 Markdown 输出；设置页新增「PDF 引擎策略」下拉：自动(默认) / 图文混排优先 / pdf-inspector优先（仅作用于智能转换模式，保持版式与扫描件 OCR 路径不变）
- **MarkItDown 0.1.10**（2026-12-19）：升级推荐引擎版本，支持归档/PDF 资源限制显式配置，并与旧版接口保持兼容；DOC/DOCX/PPTX 原位图片以完整 data URI 内嵌保留，不再因归档限制丢失
- **RapidOCR 3.10.1 可选高精度 OCR**（2026-12-18 接入）：设置页可启用并配置模型目录；需本地三模型齐全且 SHA256 校验通过，默认关闭；未启用、模型缺失或异常时自动回退 Tesseract
- **RapidOCR 模型下载与检测窗口**：设置页“下载地址”打开“RapidOCR 模型下载地址与检测”，每个模型提供 1 个主地址和 2 个备用地址，支持复制、直接下载到模型目录（`.part` 临时文件 + SHA256 校验 + 原子落盘）和检测全部地址；头部“当前模型保存目录”随设置页模型目录动态更新，内容超出一屏时支持垂直滚动条/滚轮

## 当前稳定性结论

- PDF 当前已形成专用图文混排转换路径，优先保证图文混合与相对位置保留；pdf-inspector 作为纯文本型 PDF 的补充引擎（默认自动模式，仅 text_based 触发）
- Word 当前整体转换效果较稳定；AnyDoc 作为 Office 转换的最终兜底
- Excel 已实现无 pandas 转换：`.xlsx` 首选 AnyDoc、`.xls` 首选 xlrd（多工作表/空表占位/日期/布尔/竖线转义/换行均已验证）；单文件与批量链路一致，失败时回退 MarkItDown 与 AnyDoc 兜底
- PDF 矢量短楷体拟声字最小修正（R63方案A）已合入：仅放宽 1~2 字短楷体倾角行并合并相邻同字单字旁注，其余页面文本逐字符保持不变
- HTML / HTM / MHTML 已补充图文混排与书签导出专用处理；书签文件采用 HTMLParser 事件流 + DL 栈结构化解析（不依赖 DOM 树容错，完整还原全部文件夹与可点击链接，避免旧版 markitdown 对深层 HTML 的纯文本回退），回归与真实 Chrome 导出文件验证通过
- 工程整体可编译、可运行，当前更应优先做验证补强而不是频繁改动主流程

## 本地数据与日志

- 设置文件：`~/.markitdown_gui_settings.json`（仅保存在本机）
- 日志文件：`~/.anytomd_logs/anytomd_app.log`（UTF-8，单文件约 2MB，最多 3 份历史备份自动轮转）
- 日志自动脱敏：用户主目录路径替换为 `~`；URL 的查询参数与片段（`?...`、`#...`）在写入日志前移除；单条日志超长截断（保留前 2000 字符并标注 `...(truncated)`）
- 设置页提供“打开日志目录”和“清除日志”按钮；清除前二次确认，仅删除日志目录下的 `anytomd_app.log*` 文件，不会影响其他文件
- 本程序无遥测、使用统计或后台上传；网络请求仅用于用户主动触发或已确认的功能（例如远程图片下载、RapidOCR 模型下载）

## 快速开始

### 方式一：直接运行 Python 主程序

```bash
python .\AnyToMD_main.py
```

### 方式二：运行已打包程序

- 打包成功后输出到 `dist/AnyToMD_v{APP_VERSION}_{打包当日YYYYMMDD}.exe`（当前版本 v0.1.10，例如打包日期为 20261219 时文件名为 `AnyToMD_v0.1.10_20261219.exe`）
- 外置模型/外置运行库模式还需将对应外置目录与 EXE 放在同一级目录；当前 `dist/` 已提供 v0.1.10 模式 1 全内置单 EXE 最新产物 `AnyToMD_v0.1.10_20261220.exe`（含 RapidOCR 代码/依赖与 3 个模型以及 xlrd / AnyDoc 等全部模块），旧版 `AnyToMD_v0.1.10_20261219.exe` 保留作参考，重新构建仍按方式三执行

### 方式三：重新打包（三种产品形态）

```powershell
# 推荐优先使用锁定依赖（精确版本、可复现）；requirements.txt 为宽松声明
python -m pip install -r .\requirements-lock.txt
python .\AnyToMD_build.py
```

脚本启动后会交互选择 RapidOCR 打包方式（直接回车默认 1）：

| 选择 | 产品形态 | EXE 内置内容 | 需随 EXE 同级分发的外置目录 | 打包后 `dist/` 自动生成 |
| --- | --- | --- | --- | --- |
| `1` | 全内置单 EXE | RapidOCR 代码/依赖 + 3 个模型全部内置，设置页启用即可 | 无 | 仅 EXE |
| `2` | 模型外置 | RapidOCR 代码/依赖内置，不含 3 个模型 | `AnyToMD_OCR_models/`（放入 3 个 ONNX 模型） | 模型目录与 `模型下载说明.txt` |
| `3` | 外置运行库 + 模型 | 不含 RapidOCR 代码、运行库与模型 | `AnyToMD_OCR_runtime/` + `AnyToMD_OCR_models/` | 运行库目录（含 `外置运行库说明.txt`）、模型目录（尝试从打包环境拷贝模型并附 `模型下载说明.txt`） |

- **详细步骤、产物结构、模型准备、分发方式与验收清单见 [docs/打包指南.md](docs/打包指南.md)**。
- 打包注意：请在**与依赖安装完全相同的单一 Python 环境**中运行。脚本内部统一以 `sys.executable -m PyInstaller` 执行打包，从机制上避免“依赖收集解释器与 PyInstaller 解释器不一致”的问题；若本机装有多个 Python 版本或无关的 torch/torchvision/pandas 等大库，建议使用干净虚拟环境打包，以免分析阶段加载无关二进制。
- 切换产品形态时，请先另存上一次产物并清理 `dist/` 中残留的 `AnyToMD_OCR_models/`、`AnyToMD_OCR_runtime/`，避免不同形态目录混用。
- 依赖说明：`requirements.txt` 与 `requirements-lock.txt` 均不包含 pandas（开发与运行都不需要）；开发环境仍需 MarkItDown（锁定 0.1.10）、xlrd（锁定 2.0.2）与 Firecrawl AnyDoc（锁定 0.2.4），xlrd 在打包时由 MarkItDown 可选依赖自动收集进 EXE。

## 使用说明

- 简要使用指南见 [docs/使用指南.md](docs/使用指南.md)
- 三种产品形态详细打包方法见 [docs/打包指南.md](docs/打包指南.md)
- 审核结论与注意事项见 [docs/审核报告与注意事项.md](docs/审核报告与注意事项.md)
- 项目结构图清单见 [docs/项目结构图清单.md](docs/项目结构图清单.md)

## 仓库建议文档

- 项目仓库：<https://github.com/yihufree/AnyToMarkdown>
- 贡献规范：[CONTRIBUTING.md](CONTRIBUTING.md)
- 安全说明：[SECURITY.md](SECURITY.md)
- 变更记录：[CHANGELOG.md](CHANGELOG.md)

## 已知重点注意事项

- PDF 相关转换代码目前视为冻结区，未经明确批准不建议改动
- 书签处理模块（Chrome/Netscape 书签 HTML 解析与渲染）自 2026-09-02 起为逻辑锁定区，与 PDF 冻结区同等待遇：未经专门批准禁止修改（模块内已置根因与思路注释）
- Word / PPT 的部分“保持版式”能力依赖本机 Office 与 COM 环境
- HTML / HTM / MHTML 的“保持版式”能力依赖 Edge 或 Chrome 无头打印能力
- 浏览器导出的书签 HTML 已有专用转换分支（HTMLParser 事件流 + DL 栈，完整保留文件夹层级与可点击链接；解析失败自动以 HTML 内嵌形式兜底），仍建议用真实样本复核
- OCR 模式默认依赖 Tesseract 安装与对应语言包；可选启用 RapidOCR 3.10.1（需本地模型通过 SHA256 校验，模型目录默认 EXE 同级 `AnyToMD_OCR_models`，源码运行为 `~/.anytomd_ocr_models`）
- 设置页“下载地址”窗口可查看、复制、下载 RapidOCR 模型（每个模型 1 个主地址 + 2 个备用地址，下载后校验 SHA256）并检测全部地址，当前模型保存目录随设置动态更新；程序不会自动联网下载模型，未启用/模型缺失/校验失败/运行异常时自动回退 Tesseract
- 三种产品形态（全内置单 EXE / 模型外置 / 外置运行库+模型）的打包与分发方法见 [docs/打包指南.md](docs/打包指南.md)；外置目录需与 EXE 保持同级，未放运行库或模型时 RapidOCR 自动回退 Tesseract，不影响其他功能
- 设置页可调整 MarkItDown 归档单成员上限与累计解压上限（默认放宽以兼容旧版行为，PDF 输入大小限制随单成员上限生效）
- 文件选择框已包含旧版 .xls / .ppt 类型（.xls 首选 xlrd 直接解析，失败时提示“请另存为 .xlsx 后转换（先转 XLSX）”；.ppt 兜底依赖 AnyDoc 引擎；未安装 AnyDoc 时功能检查会提示“不完全支持”）
- Excel（.xlsx）若存在空工作表会被 AnyDoc 省略、合并表头可能产生空白表头行，属 AnyDoc 既有行为；`.xls` 与 `.xlsx` 转换均不需要 pandas
- 打包体积控制说明：onnxruntime 仅收集运行所需原生二进制（tools / transformers / datasets 等已排除）；AnyDoc / pdf-inspector 的原生 .pyd 由打包脚本按实际安装位置收集，避免换机后“未安装”误报；项目不依赖 pandas（requirements.txt / requirements-lock.txt 均不含 pandas，打包脚本排除 pandas），xlrd 由 markitdown 可选依赖自动收集
- “图片输出策略”并不是对所有格式、所有模式都完全等价生效
- AnyDoc / pdf-inspector 均为可选增强引擎：未安装时自动回退到原有转换链路，不影响任何现有功能
- 设置页「检查功能完整性」可查看 AnyDoc / pdf-inspector 的安装状态与功能完整性
- 本地设置与日志保存在用户主目录（`~/.markitdown_gui_settings.json`、`~/.anytomd_logs/`），日志自动脱敏并限制体积；可在设置页“打开日志目录”或“清除日志”（仅删除 `anytomd_app.log*`）

## 回归验证

```bash
python -m py_compile .\AnyToMD_main.py .\AnyToMD_build.py .\regression_smoke.py
python .\regression_smoke.py
```

> 说明：回归中包含真实样本级校验（PDF/Word/PPT/HTML/MHTML 各输出模式、书签链接保留等），部分用例结果依赖本机实际引擎能力；smart 模式图片经 MarkItDown 返回空输出时已自动回退 OCR（Tesseract/RapidOCR），若本机无可用 OCR 则结果仍可能为空，请结合本机环境判断。

## 许可证

- 本软件为个人开发，产权属于开发者本人（仓库中作者名称为昵称，权利人为昵称对应的实际开发者）
- 授权范围：仅授予个人、可撤销、不可转让、非独占且非商业的合法使用权利，不转让本产品所有权；任何超出个人非商业目的的使用（含任何单位或个人未经授权将软件或改头换面的项目用于营利或非法用途）均须另行取得作者具体的、单独的、书面授权，未明示的其他一切权利均由作者保留
- 本软件为个人开发，开发者不承担任何责任，使用风险由用户自行承担
- 仓库当前未附带独立 `LICENSE` 文件；正式公开前如需采用标准开源许可证，应另行补充授权说明文件
