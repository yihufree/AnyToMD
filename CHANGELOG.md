# 变更记录

## v0.1.6-test1

### 已完成

- 完成主界面选项卡样式与布局优化
- 调整单文件页面布局，修复浏览按钮遮挡问题
- 完成 PDF 专用图文混排转换路径修复
- 恢复默认智能转换思路，确保 PDF 与 Word 更符合图文混合预期
- 完成 HTML / HTM / MHTML 图文混排、主内容优先与书签导出专用解析修复
- 增强回归脚本，补充 MHTML 与书签 HTML 验证
- 完成一轮工程级审核与仓库文档整理

## 2026-09-01 更新（v0.1.6 增强版）

### 新增功能

- **AnyDoc 兜底引擎**（Firecrawl AnyDoc，纯 Rust）：对 Office 文档（DOC/DOCX/XLS/XLSX/PPT/PPTX）在其他转换方法均失败时自动启用，保留标题层级与表格结构
- **pdf-inspector 引擎**（Firecrawl pdf-inspector，纯 Rust）：纯文本型 PDF 的智能识别与高质量 Markdown 输出
- 设置页新增「PDF 引擎策略」下拉：自动(默认) / 图文混排优先 / pdf-inspector优先（仅作用于智能转换模式，保持版式与扫描件 OCR 路径不变）
- 设置页新增「PDF引擎策略」持久化保存与加载

### 修复与改进

- 修正「功能完整性检查」报告中 `✗ 命令行DOCX不支持` 的误导性显示，补充说明"本软件通过API直接支持DOCX，无需命令行"
- 「功能完整性检查」新增 AnyDoc / pdf-inspector 引擎检测项、格式支持项与缺失建议
- 新增体积审计脚本 `build_size_audit.py`（打包后观察 EXE 体积与各模块贡献，不强制大小）
- 标题栏、关于页版本日期更新为 20260901
- 关于页内容更新：补充 AnyDoc / pdf-inspector 增强引擎说明

### 当前维护策略

- PDF 逻辑冻结
- 稳定优先，谨慎改动主转换流程
- 下一阶段重点验证 Word / PPT / Excel / 纯图片类样本效果与设置项边界

## 2026-09-02 更新（v0.1.7）

### 版本与工程结构

- 主程序文件名固定为 `AnyToMD_main.py`，不再随版本号变化；项目版本号统一由源码内 `APP_VERSION` / `APP_VERSION_DATE` 两个常量控制
- 打包脚本从主程序源码读取 `APP_VERSION` 生成 EXE 名（`AnyToMD_v{APP_VERSION}_{打包当日YYYYMMDD}.exe`），版本号升级只需改常量
- 打包命令统一为 `sys.executable -m PyInstaller`，从机制上杜绝“依赖收集解释器与 PyInstaller 解释器不一致”导致的双环境混用问题

### 新增功能

- 文件选择框与“添加文件夹”补充旧版格式类型：Excel 支持 `.xlsx;*.xls`、PowerPoint 支持 `*.pptx;*.ppt`（旧版 Office 兜底依赖 AnyDoc 引擎）

### 修复

- 修复浏览器书签 HTML 转 MD 链接丢失：书签文件改为 HTMLParser 事件流 + DL 栈结构化解析（不依赖 DOM 树容错，真实 Chrome 导出 4558 条链接完整还原），并绕开 markitdown 0.1.7 对深层 HTML 的纯文本回退；解析异常时自动以 HTML 内嵌形式兜底
- 修复书签 MD 深层条目被渲染为代码块的问题：书签渲染改为“标题承载层级 + 0 缩进分组列表”（不再按 DL 深度缩进 + 空行分隔，杜绝“空行后 ≥4 空格”被 Markdown 判为缩进代码块而显示为原始代码）；链接文本内 `[`/`]` 转义、URL 用尖括号包裹、`javascript:` 等危险协议降级为“标题 + 行内代码”展示
- PPT 智能（图文并存）增强：检测到 Office（PowerPoint）时先将 .ppt/.pptx 渲染为 PDF，再复用现有 PDF 图文混排引擎按页输出“文字 + 图块”混排（无 Office 自动回退 markitdown/anydoc 原路径）
- 修复 PPT 旧格式（.ppt）无法使用“保持版式”：.ppt 与 .pptx 一并接入 Office COM→PDF→整页图链路（需本机安装 PowerPoint）
- 修复打包后 AnyDoc / pdf-inspector 提示“未安装”：二者为 PyO3 单模块扩展，`--collect-all` 对其无效，改为按实际安装位置收集原生 `.pyd` 加入包内

### 打包优化

- onnxruntime 由整包 `--collect-all` 改为仅收集原生二进制（`--collect-binaries`），并排除 `onnxruntime.transformers / tools / datasets / quantization` 与 `transformers` 等巨型子模块，EXE 体积预计回落约 40+ MiB、构建时间显著缩短，同时降低打包分析阶段触发本机 torch/torchvision 等无关二进制加载的概率

### 维护策略

- PDF 逻辑冻结不变
- 打包环境建议固定单一 Python（推荐干净虚拟环境），避免多版本 Python 与无关科学计算库干扰
- 下一阶段：在统一环境下重建 EXE 实测体积与功能完整性，并继续补强 Excel / 旧版 Office / 纯图片类真实样本验证

## 2026-12-18 优化批次（v0.1.7 稳定化与安全体验改进）

### 安全与转换可靠性

- 音频文件（.mp3/.wav）转换前强制弹窗确认是否上传第三方（Google 语音识别），默认拒绝；批量含音频时统一确认一次，未确认一律跳过不联网
- 远程图片下载：新增下载总开关（默认开启，首次遇到远程图片时弹窗确认，每次会话仅确认一次）、单张上限可配置（默认 50MB，原硬编码 10MB）、下载超时可配置（默认 10 秒）；关闭或拒绝时不发起网络请求并保留原始远程链接；统一校验仅 http(s) 与状态码 200
- 本地图片路径边界校验补齐到其余 HTML 图片链路；设置页路径边界复选框补充关闭风险提示（默认保持开启，不改变原有安全逻辑）
- 临时资源统一登记与清理：启动清理遗留、转换结束清理、窗口关闭确认（转换中提示）；中间 .docx 改写至 %TEMP%，不再写入源目录；headless 浏览器使用独立临时用户数据目录
- Word COM 转换关闭交互弹窗、只读打开、关闭不保存，避免阻塞与改动源文档
- 修复 DOC 提取失败时把提示语当正文写入并误报成功的问题；无图片资产或空输出时不再创建空 images 目录/空文件并判失败
- Office 文末附图提取改为按需创建目录、内嵌模式不落盘；无图片资产不写空 md
- 批量直转统一走命名策略，避免绕过“跳过/自动重命名”覆盖已有文件；图片资源前缀改由最终输出文件名派生，避免批量自动重命名时冲突
- 工作线程状态栏更新改为经主线程调度，避免高负载界面异常；删除未引用的死方法 `extract_images_from_html` 与 `_md_has_any_image_link`
- 单文件覆盖确认文案补充说明同名 images 图片资源一并覆盖；文档输出模式标签注明仅作用于 Word/PPT/PDF 等文档类（Excel 始终智能转换）

### 设置与界面调整

- 设置页合并原“检查功能完整性”“安装/更新 MarkItDown”按钮为“重新检测转换引擎状态”：本地重新检测并刷新状态栏/状态标签与结果窗口，同时给出建议版本与可复制升级命令；仅源码运行环境经用户手动确认后可执行升级，打包 EXE 仅提示命令
- 移除未接线/行为等价的死设置：两处“保持格式（尽可能保留原始格式）”复选框及变量、“转换完成后自动预览结果”复选框及旧配置键（当前行为等价于始终自动预览）
- 新增“书签HTML内嵌兜底模式”设置：仅书签专用解析失败时生效，提供“白名单清洗（默认，保留结构与安全链接并清除脚本/事件/危险协议）”与“纯链接列表（最保守，仅输出链接）”两种选择
- 预览窗口直接显示文件大小阈值改为可配置（默认 1MB）；保存预览时规整末尾换行，避免 Text 控件附带额外结尾空行，使保存结果与转换输出一致

### PDF 锁定区评估结论

- B4（PDF 目录点线转义分支）：经代码定位与合成样本/真实 PDF 样本（347 页、72 页）前后对比评估，真实样本命中该模式为 0 行、修改前后输出无差异；按“收益不确定不修改”原则，本轮不修改 PDF 锁定区代码
- 书签内嵌兜底：经真实书签样本（4558 条链接）与恶意 HTML 样本实测，A 白名单清洗完整保留 91 个分组标题/92 层 DL 结构与 4543 条安全链接、去除 15 条非安全协议链接的 href 并清除脚本/事件/危险协议；C 纯链接列表输出 4558 条列表项且危险协议仅作不可点击行内代码展示；主书签解析路径（4543 条安全链接）未受影响

### 文档同步

- `docs/使用指南.md`：补充路径边界安全限制关闭风险、书签 HTML 内嵌兜底模式说明、转换引擎状态重新检测与升级提示说明，并更新旧按钮名称
- `docs/项目结构图清单.md`：同步当前顶层目录名与实际文档/记录/样本文件

## 2026-12-19 更新（v0.1.10）

### 版本与关于信息

- 版本升级为 v0.1.10（版本日期 20261219）；标题栏、关于页、状态栏与打包 EXE 文件名统一由 `APP_VERSION` / `APP_VERSION_DATE` 驱动
- “关于”页同步更新功能说明：补充 MarkItDown 0.1.10 归档/PDF 限制动态设置、RapidOCR 3.10.1 可选高精度 OCR（默认关闭、本地模型校验、异常回退 Tesseract、不自动联网）及 smart 模式图片空结果 OCR 回退；保留原有产权与免责声明

### 转换能力

- smart 模式图片（.png/.jpg/.jpeg）经 MarkItDown 返回空结果时自动回退 `_ocr_image_bytes`（优先 RapidOCR，其次 Tesseract）生成 Markdown，覆盖 API、单文件 CLI 与批量 CLI 路径；非图片格式保持原行为
- MarkItDown 推荐版本升级至 0.1.10：显式传入放宽的 `ArchiveLimits` / `PdfLimits` 兼容旧版行为；设置页新增归档单成员/累计解压上限动态设置并持久化，PDF 输入大小限制随单成员上限生效；旧版接口自动回退无参构造
- RapidOCR 3.10.1 可选接入：默认关闭；开启后需 3 个本地 ONNX 模型齐全且 SHA256 校验通过才启用，显式传入模型路径，不触发联网下载；模型缺失/校验失败/运行异常自动回退 Tesseract；设置页提供模型下载地址与 SHA256 查看
- 打包脚本新增 RapidOCR 三种模式（打包时交互选择）：全内置、外置模型、外置运行库+模型；外置模式自动在 `dist/` 生成对应目录与说明文件
- 设置页改用可滚动容器（CTkScrollableFrame / Canvas+Scrollbar），修复底部按钮被裁切（B14）；修正打包环境下 MarkItDown 版本检测显示 unknown
- PDF 锁定区内部实现未作修改

### 依赖与文档

- `requirements.txt` 更新 `markitdown>=0.1.10`，新增 `rapidocr==3.10.1` 及 pyclipper/shapely/omegaconf/antlr4-python3-runtime/opencv-python-headless/onnxruntime 依赖
- 同步更新 `README.md`、`CHANGELOG.md`、`docs/使用指南.md`（新增 6.7/6.8 设置说明与 OCR 回退说明）、`docs/项目结构图清单.md` 及 `.github` Issue/PR 模板

## 2026-12-19 补充更新（v0.1.10 关于页、RapidOCR 模型管理与仓库文档）

### 转换与恢复

- 修复 DOC/DOCX/PPTX 原位图片丢失：原位图片改为完整 data URI 内嵌保留，不再因 MarkItDown 归档限制被过滤；CLI/API 转换失败时先按放宽的归档/资源限制重试，仍失败再走 AnyDoc 兜底

### RapidOCR 模型管理与界面

- 设置页“RapidOCR 模型目录”文本框回显当前/默认目录（未配置时显示默认外置目录）；保存默认目录时归一化为空值以自动跟随默认目录，自定义目录原样保存
- 设置页“下载地址”窗口（“RapidOCR 模型下载地址与检测”）恢复并改进 3 个模型地址显示：只读地址框以白底黑字直接显示，支持选中复制；每个模型新增 2 个备用地址（共 1 主 + 2 备），每行均支持复制、直接下载到模型目录与状态提示
- 下载流程保持 `.part` 临时文件、SHA256 校验、原子落盘；新增检测全部 9 个地址并逐行更新状态与底部汇总；内容区增加垂直滚动条与鼠标滚轮支持
- 窗口头部“当前模型保存目录”改为动态绑定：设置页输入、浏览选择、清空回退默认或加载配置修改模型目录时实时刷新；复用已打开窗口时主动刷新；关闭/销毁窗口时移除监听，避免残留回调
- 打包外置模式的启动生成目录与说明文件逻辑与窗口模型目录显示保持一致；程序仍不自动联网下载模型

### 关于页与 GitHub 仓库文档

- “关于”页更新为最新 v0.1.10 能力说明：补充 DOC/DOCX/PPTX 原位图片 data URI 内嵌保留、RapidOCR 模型下载地址窗口（主/备地址、复制/下载/检测、SHA256、动态目录）及三种产品打包形态提示（全内置单 EXE / 内置代码+外置模型 / 外置运行库+模型），保留原有产权与免责声明
- 新增 `docs/打包指南.md`：详细说明三种产品形态的打包前准备、交互选择、内部处理、产物结构、模型准备与 SHA256、分发方式、目录优先级、验收清单与常见问题
- 同步更新 `README.md`（主要能力、三种打包模式对照表与文档索引）、`docs/使用指南.md`（2.3 重新打包、6.8 RapidOCR 模型管理与加载顺序、Word 原位图片提示、OCR 排障）、`docs/项目结构图清单.md`（打包指南、spec 文件、外置产物与模板说明）、`CONTRIBUTING.md`（发布前打包检查要求）及 `.github` Issue/PR 模板（补充产品形态与文档/打包检查项）

## 2026-12-19 更新（R54 第四批：工程化与低优先优化）

### 日志与隐私（P2-16）

- 日志写入统一脱敏：`print` 通道与日志文件过滤器双重处理，用户主目录替换为 `~`、URL 移除查询参数与片段、单条超长截断（保留前 2000 字符并标注 `...(truncated)`），同时避免二次截断破坏 JSON 日志
- 设置页（CustomTkinter 与 ttk 两套界面）新增“打开日志目录”“清除日志”按钮及说明；清除前二次确认，仅删除 `~/.anytomd_logs/anytomd_app.log*` 并重建日志
- “关于”页补充本地数据与日志说明：设置路径、日志路径与轮转规则、脱敏规则、无遥测与网络请求触发边界
- `README.md` 新增“本地数据与日志”章节，并同步重点注意事项

### 依赖与打包工程化（P2-15）

- `requirements.txt` 补齐 `firecrawl-anydoc==0.2.4`、`pdf-inspector==1.17.0` 顶层声明（此前仅在打包脚本检查清单中）
- 新增 `requirements-lock.txt`：从 `requirements.txt` 顶层依赖按已验证环境递归解析传递依赖闭包（共 91 项），锁定精确版本，不包含 torch/pandas 等无关大库；`README.md` 方式三安装命令改为优先使用锁定文件
- `AnyToMD_build.py` 缺失依赖自动安装时优先执行 `pip install -r requirements-lock.txt`，锁文件不存在时回退原逐库安装逻辑
- `AnyToMD_v0.1.10_20261219.spec` 移除写死的 `_anydoc.pyd` / `pdf_inspector.pyd` 绝对路径，改为按当前解释器 `importlib.util.find_spec` 动态定位，未定位到时输出 `[spec警告]`

### 回归与验证（P2-17）

- `regression_smoke.py` 新增 `test_round54_batch4_engineering_and_log_privacy`，覆盖日志脱敏、日志文件过滤器、打开/清除日志、`requirements.txt` / `requirements-lock.txt`、构建脚本锁文件引用与 spec 动态定位
- 本轮仅做静态与定位验证，未执行打包

## 2026-12-19 更新（R55：关于页与仓库文档一致性、打包脚本版本说明、全量回归与单 EXE 打包）

### 关于页一致性修订

- 移除“关于”页遗留的开发安装命令 `pip install -e 'packages/markitdown[all]'`
- 统一 CustomTkinter 与 ttk 两套界面“关于”页文案：HTML 行补充“书签 HTML（Chrome/Netscape 书签层级还原为 Markdown）”，致谢行补充仓库文档索引（README、CHANGELOG、docs 使用指南/打包指南/项目结构图清单、CONTRIBUTING、SECURITY）
- 保持作者昵称、GitHub 链接、项目名及个人非商业授权与免责声明原样

### 打包脚本版本日期说明统一

- `AnyToMD_build.py` 中 magika 依赖说明由“MarkItDown 0.1.7 硬依赖”同步为“0.1.7 起硬依赖，当前推荐 MarkItDown 0.1.10”
- 打包开始时输出当前软件版本、打包日期与输出 EXE 文件名，便于核对版本日期（输出名仍为 `AnyToMD_v{APP_VERSION}_{打包当日YYYYMMDD}.exe`）
- `AnyToMD_v0.1.10_20261219.spec` 保留手工维护版本（动态定位原生扩展与 numpy.libs DLL，不含本机绝对路径；历史 `AnyToMD_v0.1.7_20260902.spec` 保留不动）

### 仓库文档同步

- `README.md`：补充依赖锁文件与 PyInstaller 规格参考说明、GitHub 仓库地址；许可证章节与“关于”页个人非商业授权声明保持一致
- `docs/使用指南.md`：重新打包依赖安装改为优先 `requirements-lock.txt`；新增 6.9 本地数据与日志说明
- `docs/打包指南.md`：环境要求、关键文件与常见问题同步锁文件与规格文件说明，并在文末标注文档同步日期
- `CONTRIBUTING.md`、`SECURITY.md`、`.github/pull_request_template.md`、`.github/ISSUE_TEMPLATE/bug_report.md`：同步锁文件、日志路径与脱敏、仓库地址与安全反馈渠道
- `docs/项目结构图清单.md`：顶层结构补充 `requirements-lock.txt`，建议纳入仓库的核心文件补充锁文件
- `docs/审核报告与注意事项.md`：新增第 10 节工程化与日志隐私注意事项

### 验证与打包

- 执行语法检查与全量回归测试（`regression_smoke.py`）
- 采用模式 1（全内置单 EXE：含 RapidOCR 代码、依赖与 3 个模型）打包，产物为 `dist/AnyToMD_v0.1.10_20261219.exe`

## 2026-12-19 修复（R56：单 EXE 中 numpy 收集不完整导致 OCR 检测误报“未支持”）

### 问题
- 打包单 EXE 中“设置 → 重新检测转换引擎状态”显示“✗ OCR文字识别支持 - 未支持”，源码运行正常。

### 根因
- 打包环境 PyInstaller 6.0.0 自带的旧版 numpy 钩子与 numpy 2.5.1 不兼容：遗漏 `numpy.libs\msvcp140-*.dll` 私有运行库与 `numpy._core._exceptions` 等子模块，导致冻结环境中 `import numpy` 失败；`pytesseract` 仅捕获 `ModuleNotFoundError`，DLL 加载失败抛出的 `ImportError` 向上传播，被主程序判定为“未支持”。

### 修复
- `AnyToMD_build.py` 新增 `_add_numpy_collection_args()`：打包时添加 `--collect-submodules numpy`，并把 `numpy.libs` 目录下全部 DLL 通过 `--add-binary` 收集到 `numpy.libs`。
- `regression_smoke.py` R55 用例补充 numpy 收集参数断言；spec 断言改为校验自动生成的 EXE 名称与版本日期一致。

### 验证
- 单项测试：`NUMPY_ARGS_OK: 6`、`R56 SINGLE TEST OK`。
- 重新按模式 1 打包成功：`dist/AnyToMD_v0.1.10_20261219.exe`（约 264.48 MB）；归档已确认包含 `numpy.libs\msvcp140-*.dll`、`numpy.libs\libscipy_openblas*.dll`、`numpy._core._exceptions` 及 RapidOCR 3 个 ONNX 模型。

## 2026-12-20 全量回归修复（R57：恢复被自动生成覆盖的 spec）

- 全量回归首次失败于 R54 的 spec 断言：R56 重新打包时 PyInstaller 自动生成同名 `.spec` 并覆盖了手工维护版本，带入了本机绝对路径。
- 已备份自动生成的 spec，并恢复 `AnyToMD_v0.1.10_20261219.spec` 的手工维护版本：动态定位 `anydoc/_anydoc.pyd`、`pdf_inspector.pyd` 与 `numpy.libs/*.dll`，并保留 `collect_submodules('numpy')`，不含本机绝对路径。
- 单项 spec 校验通过后重跑全量回归测试，输出 `OK`，退出码 0。

## 2026-12-20 彻底修复（R58：打包 spec 隔离到 build/spec，不再覆盖仓库文件）

### 方案
- 在 `AnyToMD_build.py` 中新增项目目录基准 `project_dir`，将 PyInstaller 临时规格文件通过 `--specpath` 定向到 `build/spec/`；主程序、图标、图标 `--add-data` 与 Poppler 目录均改为绝对路径，确保临时 spec 位于子目录时资源仍可正确定位。
- 仓库根目录的 `AnyToMD_v0.1.10_20261219.spec` 作为手工维护的参考规格保持不变，后续每次打包无需再手工恢复。

### 验证
- 单项验证：`py_compile` 通过；模拟打包命令校验 `--specpath`、绝对路径主程序/图标/Poppler 全部正确（`R58 BUILD CMD CHECK OK`、`R58 SINGLE TEST OK`）；最小样例实测 `--specpath` 后根目录不生成 spec、`build/spec/dummy_app.spec` 生成且 EXE 正常产出；R55/R58 回归断言通过。
- 同步修订 `docs/打包指南.md` 中规格文件说明。

## 2026-12-20 更新（R63方案A：PDF 矢量短楷体拟声字最小修正；R64：Excel 无 pandas 化——.xlsx 首选 AnyDoc、.xls 首选 xlrd）

### PDF 矢量短楷体拟声字最小修正（R63方案A）

- 新增 `_is_pdf_geom_short_kaiti_line`、`_is_pdf_geom_single_char_kaiti_block`、`_merge_pdf_geom_single_char_aside_groups` 三个纯函数；`_build_pdf_geom_block` 对 1~2 字楷体倾斜短行放宽方向过滤；`_format_pdf_geom_aside_group` 将同页相邻的 ≥2 个相同单字楷体旁注合并为一行紧凑引用（如 `> 嗒 嗒 ...`）
- 样本验证：第 9 页 8 个“嗒”、第 98 页 4 个“嗒”全部保留，其余 468 页文本逐字符不变；PDF 其他路径未改动

### Excel 转换无 pandas 化（R64）

- `.xls` 首选 xlrd 直接读取生成 Markdown 表格：逐工作表输出 `##` 标题、空表输出“（空工作表）”、数字去除 `.0` 伪影、日期输出 `YYYY-MM-DD` / `YYYY-MM-DD HH:MM:SS`、布尔输出 `TRUE/FALSE`、单元格竖线转义 `\|`、单元格内换行转为 `<br>`；合并单元格保留左上角值（不做展开填充）
- `.xls` 无法解析（加密、损坏或缺少 xlrd）时不再静默失败，提示用户“请另存为 .xlsx 后转换（先转 XLSX）”
- `.xlsx` 首选 AnyDoc 原生引擎（不依赖 pandas，转义、日期、布尔、空值处理质量优于 MarkItDown/pandas 路线）；AnyDoc 不可用或失败时回退 MarkItDown CLI 与 API，再走兜底
- 修复单文件链路 `FileNotFoundError` 与 API 失败时直接 `raise` 的问题：改为伪失败并交由 AnyDoc 兜底，不再中断转换
- 单文件与批量链路同步采用相同的 Excel 引擎路由与失败提示；引擎状态面板、文件类型与所需模块映射同步更新（xlrd 缺失提示、AnyDoc 文案）
- 依赖结论：项目不依赖 pandas（`requirements.txt` / `requirements-lock.txt` 均不含 pandas，打包脚本排除 pandas；开发环境仍需 MarkItDown 0.1.10 与 xlrd 2.0.2，xlrd 由 MarkItDown 可选依赖自动收集进 EXE）

### 文档同步

- “关于”页（CustomTkinter 与 ttk 两套界面同步）：更新 Excel 引擎说明（.xlsx 首选 AnyDoc、.xls 首选 xlrd、不依赖 pandas、.xls 失败提示另存为 .xlsx）、AnyDoc 角色说明与 PDF 短楷体拟声字修正说明
- `README.md`、`docs/使用指南.md`、`docs/打包指南.md`、`docs/项目结构图清单.md`、`CONTRIBUTING.md`、`SECURITY.md`、`.github/ISSUE_TEMPLATE/bug_report.md`、`.github/pull_request_template.md` 同步最新进展、依赖说明（无 pandas、含 xlrd）与验证/打包要点
