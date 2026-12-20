import os
import subprocess
import sys
import importlib.util
import site
import glob
import datetime  # 2026-04-01 16:45:00 修改：用于“固定内容+日期”的输出文件名
import re  # 2026-04-01 16:45:00 修改：用于从主文件名解析版本号
import shutil  # 2026-12-18 23:30 新增：外置RapidOCR运行库/模型目录生成与拷贝所需

# 2026-12-18 23:30 新增：RapidOCR 打包模式常量与辅助函数（作用：打包时由用户选择全内置/外置模型/外置运行库+模型；目的：按需控制EXE体积与部署复杂度）
_RAPIDOCR_OCR_MODE_ALL = 'all'
_RAPIDOCR_OCR_MODE_EXTERNAL_MODELS = 'external_models'
_RAPIDOCR_OCR_MODE_EXTERNAL_RUNTIME = 'external_runtime'
_RAPIDOCR_MODEL_DIR_NAME = 'AnyToMD_OCR_models'
_RAPIDOCR_RUNTIME_DIR_NAME = 'AnyToMD_OCR_runtime'
_RAPIDOCR_MODEL_FILES = {
    'det': 'PP-OCRv6_det_small.onnx',
    'cls': 'ch_ppocr_mobile_v2.0_cls_mobile.onnx',
    'rec': 'PP-OCRv6_rec_small.onnx',
}
_RAPIDOCR_MODEL_URLS = {
    'det': 'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/det/PP-OCRv6_det_small.onnx',
    'cls': 'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv4/cls/ch_ppocr_mobile_v2.0_cls_mobile.onnx',
    'rec': 'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/rec/PP-OCRv6_rec_small.onnx',
}
_RAPIDOCR_MODEL_SHA256 = {
    'det': '090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f',
    'cls': 'e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c',
    'rec': '6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884',
}
_RAPIDOCR_RUNTIME_PACKAGES = ['rapidocr', 'cv2', 'pyclipper', 'shapely', 'omegaconf', 'antlr4', 'colorlog']

def select_ocr_packaging_mode():
    """交互选择 RapidOCR 打包方式（返回 all / external_models / external_runtime）"""
    print("\n请选择 RapidOCR 打包方式：")
    print("  1. 全内置：RapidOCR代码/依赖 + 3个OCR模型全部打包进EXE（开箱即用，EXE体积约增大70~90MiB）")
    print("  2. 内置RapidOCR（不含模型）：EXE含RapidOCR代码与依赖；运行时自动生成 AnyToMD_OCR_models 目录，用户自行放入模型（未放模型自动回退Tesseract）")
    print("  3. 外置RapidOCR+模型：EXE不含RapidOCR/依赖/模型；运行时自动生成 AnyToMD_OCR_runtime 与 AnyToMD_OCR_models 目录，用户拷入文件后可用（未放置自动回退Tesseract）")
    choice = input("请输入 1/2/3（直接回车默认1）: ").strip()
    if choice == '2':
        return _RAPIDOCR_OCR_MODE_EXTERNAL_MODELS
    if choice == '3':
        return _RAPIDOCR_OCR_MODE_EXTERNAL_RUNTIME
    return _RAPIDOCR_OCR_MODE_ALL

def _get_package_location(pkg_name):
    """返回 (is_dir, path)：目录包返回目录路径，单文件模块返回文件路径；未安装返回None"""
    try:
        spec = importlib.util.find_spec(pkg_name)
    except Exception:
        return None
    if spec is None:
        return None
    locations = list(getattr(spec, 'submodule_search_locations', None) or [])
    for loc in locations:
        if loc and os.path.isdir(loc):
            return True, os.path.abspath(loc)
    origin = getattr(spec, 'origin', None)
    if origin and os.path.isfile(origin):
        return False, os.path.abspath(origin)
    return None

def _add_rapidocr_bundled_args(cmd, include_models):
    """为内置RapidOCR模式添加收集参数（include_models=False时排除models目录只带代码与yaml配置）"""
    if include_models:
        cmd.extend(["--collect-all", "rapidocr"])
    else:
        cmd.extend(["--collect-submodules", "rapidocr"])
        location = _get_package_location("rapidocr")
        if location and location[0]:
            pkg_dir = location[1]
            for data_name in ("config.yaml", "default_models.yaml"):
                data_path = os.path.join(pkg_dir, data_name)
                if os.path.isfile(data_path):
                    cmd.extend(["--add-data", f"{data_path};rapidocr"])
                else:
                    print(f"警告: 未找到 rapidocr 数据文件 {data_path}")
        else:
            print("警告: 未找到 rapidocr 包目录，无法添加配置文件")
    cmd.extend(["--hidden-import", "rapidocr", "--hidden-import", "rapidocr.inference_engine",
                "--hidden-import", "rapidocr.inference_engine.base",
                "--hidden-import", "rapidocr.inference_engine.onnxruntime"])
    for dep_pkg in ("cv2", "pyclipper", "shapely", "omegaconf", "antlr4", "colorlog"):
        cmd.extend(["--collect-all", dep_pkg])
    print("已添加 RapidOCR 内置收集参数（" + ("含模型" if include_models else "不含模型，模型外置") + "）")

def _add_numpy_collection_args(cmd):  # 2026-12-19 22:20 修改：R56——修复单EXE中numpy导入失败导致OCR检测误报“未支持”（作用：补全numpy子模块与numpy.libs目录私有DLL；目的：PyInstaller 6.0.0旧numpy钩子不兼容numpy 2.5.1，会遗漏numpy._core._exceptions及msvcp140-*.dll）
    """为旧版 PyInstaller 补充 numpy 2.x 所需的子模块与 numpy.libs DLL 收集参数"""
    cmd.extend(["--collect-submodules", "numpy"])
    location = _get_package_location("numpy")
    if location and location[0]:
        libs_dir = os.path.join(os.path.dirname(location[1]), "numpy.libs")
        added = 0
        if os.path.isdir(libs_dir):
            for dll in sorted(glob.glob(os.path.join(libs_dir, "*.dll"))):
                cmd.extend(["--add-binary", f"{dll};numpy.libs"])
                added += 1
        print(f"已添加 numpy 收集参数（子模块 + numpy.libs DLL: {added} 个）")
    else:
        print("警告: 未找到 numpy 包目录，仅添加 --collect-submodules numpy")

def _write_model_guide(model_dir):
    """在模型目录写入说明文件（供用户查看模型下载地址与SHA256）"""
    os.makedirs(model_dir, exist_ok=True)
    guide_path = os.path.join(model_dir, '模型下载说明.txt')
    lines = ['AnyToMD RapidOCR 模型目录说明', '', '将以下3个模型文件拷贝到本目录（文件名必须一致）：']
    for key in ('det', 'cls', 'rec'):
        lines.append(_RAPIDOCR_MODEL_FILES[key])
        lines.append(f'  下载地址: {_RAPIDOCR_MODEL_URLS[key]}')
        lines.append(f'  SHA256: {_RAPIDOCR_MODEL_SHA256[key]}')
    lines.extend(['', '说明：程序不会自动联网下载模型；模型缺失或校验失败会自动回退 Tesseract。'])
    try:
        with open(guide_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
    except Exception as e:
        print(f"警告: 写入模型说明失败: {e}")

def _write_runtime_guide(runtime_dir):
    """在外置运行库目录写入说明文件"""
    os.makedirs(runtime_dir, exist_ok=True)
    guide_path = os.path.join(runtime_dir, '外置运行库说明.txt')
    lines = [
        'AnyToMD 外置 RapidOCR 运行库目录说明',
        '',
        '本目录需包含 rapidocr、cv2、pyclipper、shapely（含shapely.libs）、omegaconf、antlr4、colorlog 等包目录/文件。',
        '可直接使用打包脚本在 dist 目录生成的同名目录内容。',
        f'模型文件请放到同级的 {_RAPIDOCR_MODEL_DIR_NAME} 目录（详见其中“模型下载说明.txt”）。',
        '未放置运行库或模型时，勾选RapidOCR也会自动回退 Tesseract，不影响其他功能。',
    ]
    try:
        with open(guide_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
    except Exception as e:
        print(f"警告: 写入外置运行库说明失败: {e}")

def _copy_package_to_dir(pkg_name, dest_root):
    """将已安装包（含同级的 <pkg>.libs）拷贝到外置运行库目录"""
    location = _get_package_location(pkg_name)
    if not location:
        print(f"警告: 未找到包 {pkg_name}，无法拷贝到外置运行库目录")
        return False
    is_dir, path = location
    try:
        if is_dir:
            dest = os.path.join(dest_root, pkg_name)
            if os.path.exists(dest):
                shutil.rmtree(dest)
            shutil.copytree(path, dest, ignore=shutil.ignore_patterns('__pycache__'))
            parent = os.path.dirname(path)
            for libs_dir in glob.glob(os.path.join(parent, f"{pkg_name}.libs")):
                if os.path.isdir(libs_dir):
                    dest_libs = os.path.join(dest_root, os.path.basename(libs_dir))
                    if os.path.exists(dest_libs):
                        shutil.rmtree(dest_libs)
                    shutil.copytree(libs_dir, dest_libs)
        else:
            shutil.copy2(path, os.path.join(dest_root, os.path.basename(path)))
        print(f"已拷贝外置运行库: {pkg_name}")
        return True
    except Exception as e:
        print(f"警告: 拷贝 {pkg_name} 失败: {e}")
        return False

def _prepare_external_ocr_dirs_after_build(ocr_mode):
    """打包完成后按模式生成dist外置目录与说明（全内置模式无需生成）"""
    dist_dir = os.path.abspath('dist')
    if ocr_mode == _RAPIDOCR_OCR_MODE_EXTERNAL_MODELS:
        _write_model_guide(os.path.join(dist_dir, _RAPIDOCR_MODEL_DIR_NAME))
        print(f"已生成外置模型目录: {os.path.join(dist_dir, _RAPIDOCR_MODEL_DIR_NAME)}（内含模型下载说明.txt）")
    elif ocr_mode == _RAPIDOCR_OCR_MODE_EXTERNAL_RUNTIME:
        runtime_dir = os.path.join(dist_dir, _RAPIDOCR_RUNTIME_DIR_NAME)
        os.makedirs(runtime_dir, exist_ok=True)
        for pkg in _RAPIDOCR_RUNTIME_PACKAGES:
            _copy_package_to_dir(pkg, runtime_dir)
        _write_runtime_guide(runtime_dir)
        print(f"已生成外置运行库目录: {runtime_dir}")
        models_dir = os.path.join(dist_dir, _RAPIDOCR_MODEL_DIR_NAME)
        location = _get_package_location("rapidocr")
        copied = 0
        if location and location[0]:
            src_models = os.path.join(location[1], 'models')
            os.makedirs(models_dir, exist_ok=True)
            for model_name in _RAPIDOCR_MODEL_FILES.values():
                src = os.path.join(src_models, model_name)
                if os.path.isfile(src):
                    shutil.copy2(src, os.path.join(models_dir, model_name))
                    copied += 1
        _write_model_guide(models_dir)
        print(f"已生成外置模型目录: {models_dir}（已拷贝模型数: {copied}/3）")

def _parse_version_from_main_filename(main_filename: str) -> str:  # 2026-04-01 16:45:00 修改：从主文件名解析版本号用于打包输出名称
    basename = os.path.basename(str(main_filename or ""))
    match = re.search(r'_v(\d+(?:\.\d+)+)', basename)
    if not match:
        return "0.0.0"
    parts = match.group(1).split(".")
    normalized_parts = []
    for part in parts:
        try:
            normalized_parts.append(str(int(part)))
        except Exception:
            break
    while len(normalized_parts) < 3:
        normalized_parts.append("0")
    return ".".join(normalized_parts[:3])

def _get_app_version_from_source(main_script: str) -> str:  # 2026-09-02 修改：主文件改为固定名 AnyToMD_main.py 后，版本号从源码中的 APP_VERSION 常量读取
    """从主程序源码读取 APP_VERSION 常量作为打包版本号（主文件名不再包含版本号）"""
    try:
        with open(str(main_script), encoding="utf-8") as f:
            content = f.read()
        match = re.search(r'^APP_VERSION\s*=\s*["\'](\d+\.\d+(?:\.\d+)?)["\']', content, re.MULTILINE)
        if match:
            return match.group(1)
    except Exception as e:
        print(f"警告: 无法从 {main_script} 读取 APP_VERSION: {e}")
    # 降级：回退到旧的文件名解析（对无版本文件名将返回 0.0.0）
    return _parse_version_from_main_filename(main_script)

def check_dependencies():
    """检查依赖是否安装，如果没有安装则提示安装"""
    # 需要检查的库
    required_libraries = [
        'python-docx',  # 用于处理Word文档
        'pdf2image',    # 用于PDF转图片
        'python-pptx',  # 用于处理PPT
        'beautifulsoup4', # 用于解析HTML
        'requests',     # 用于下载网络图片
        'pillow',       # 图像处理
        'pdfplumber',   # PDF文本提取,20250324新增
        'PyPDF2',       # PDF处理，20250324新增
        'html2text',    # HTML转Markdown，20250324新增
        'pywin32',      # Windows COM接口，20250324新增    
        'pypdfium2',   # 2026-03-29 14:14:24 修改：与requirements对齐，统一使用pypdfium2
        'customtkinter',
        'markitdown',   # 2026-03-29 14:14:24 修改：构建/运行关键依赖检查补齐
        'pyinstaller',  # 2026-03-29 14:14:24 修改：构建关键依赖检查补齐
        'docx2python',  # 2026-09-01 新增：.doc 格式备用提取（此前缺失导致功能检查显示未支持）
        'pytesseract',  # 2026-09-01 新增：OCR 文字识别包装器（此前缺失导致功能检查显示未支持）
        'firecrawl-anydoc',  # 2026-09-01 新增：AnyDoc 兜底引擎
        'pdf-inspector',     # 2026-09-01 新增：pdf-inspector 引擎
        'magika',            # 2026-09-02 新增：MarkItDown 0.1.7 硬依赖（缺失会导致版本/引擎显示 unknown）  # 2026-12-19 16:23 修改：R55——版本说明同步为当前推荐 MarkItDown 0.1.10（0.1.7 起即为硬依赖，当前仍为运行依赖）
        'onnxruntime',       # 2026-09-02 新增：magika 的 ML 推理依赖，需随 magika 一起打包
        'rapidocr',          # 2026-12-18 23:30 新增：RapidOCR 3.10.1 高精度OCR（打包/生成外置运行库所需）
        'pyclipper',         # 2026-12-18 23:30 新增：RapidOCR 依赖
        'shapely',           # 2026-12-18 23:30 新增：RapidOCR 依赖
        'omegaconf',         # 2026-12-18 23:30 新增：RapidOCR 依赖
        'antlr4',            # 2026-12-18 23:30 新增：omegaconf 依赖
        'opencv-python-headless',  # 2026-12-18 23:30 新增：RapidOCR 图像处理依赖（导入名cv2）
    ]
    # 20250324新增
    # 可选但推荐的库
    optional_libraries = [
        'pandoc',       # 强大的文档转换工具
        'textract',
    ]
    #20250324新增结束

    
    missing_libraries = []
    import importlib  # 2026-03-29 14:14:24 修改：补齐通用依赖检查，避免列表中大量库未被实际校验
    module_name_map = {  # 2026-03-29 14:14:24 修改：包名与导入名映射
        'python-docx': 'docx',
        'python-pptx': 'pptx',
        'beautifulsoup4': 'bs4',
        'pillow': 'PIL',
        'pyinstaller': 'PyInstaller',
        'pywin32': 'win32api',
        'firecrawl-anydoc': 'anydoc',   # 2026-09-01 新增：PyPI 包名 firecrawl-anydoc，导入名 anydoc
        'pdf-inspector': 'pdf_inspector',  # 2026-09-01 新增：PyPI 包名 pdf-inspector，导入名 pdf_inspector
        'opencv-python-headless': 'cv2',  # 2026-12-18 23:30 新增：RapidOCR 图像处理依赖包名映射
    }
    
    for lib in required_libraries:
        try:
            module_name = module_name_map.get(lib, lib)  # 2026-03-29 14:14:24 修改：统一按映射导入
            module = importlib.import_module(module_name)  # 2026-03-29 14:14:24 修改：通用导入检查
            if lib == 'python-docx':
                print(f"✓ docx 库已安装，版本: {getattr(module, '__version__', '未知')}")
            elif lib == 'pdf2image':
                print(f"✓ pdf2image 库已安装，版本: {getattr(module, '__version__', '未知')}")
            elif lib == 'python-pptx':
                print(f"✓ pptx 库已安装，版本: {getattr(module, '__version__', '未知')}")
            elif lib == 'beautifulsoup4':
                print(f"✓ beautifulsoup4 库已安装，版本: {getattr(module, '__version__', '未知')}")
            elif lib == 'requests':
                print(f"✓ requests 库已安装，版本: {getattr(module, '__version__', '未知')}")
            elif lib == 'pillow':
                print(f"✓ pillow 库已安装，版本: {getattr(module, '__version__', '未知')}")
            else:
                print(f"✓ {lib} 库已安装")
        except ImportError:
            missing_libraries.append(lib)
            print(f"✗ {lib} 库未安装")
    
    # 检查poppler是否安装（pdf2image的依赖）
    try:
        from pdf2image.pdf2image import pdfinfo_from_path
        print("✓ pdf2image可用且poppler路径可能已正确配置")
    except:
        print("✗ poppler可能未安装或路径未正确配置。这是pdf2image的必需依赖。")
        print("  Windows用户：从https://github.com/oschwartz10612/poppler-windows/releases下载并配置")
        print("  Linux用户：使用包管理器安装，如：sudo apt-get install poppler-utils")
        print("  macOS用户：使用Homebrew安装，如：brew install poppler")
    
    # 检查是否存在图标文件
    if not os.path.exists('icon.ico'):
        print("✗ 警告：未找到icon.ico文件，将使用默认图标")
    else:
        print("✓ 图标文件已找到")
    
    # 如果有缺失的库，提示安装
    if missing_libraries:
        print("\n需要安装以下Python库:")
        for lib in missing_libraries:
            print(f"  pip install {lib}")
        
        # 询问是否自动安装
        choice = input("\n是否自动安装缺失的库? (y/n): ").strip().lower()
        if choice == 'y':
            # 2026-12-19 16:00 修改：R54第四批P2-15——优先按锁定依赖安装（作用：保证依赖版本可复现；目的：避免逐库安装拉取漂移版本或引入无关大库；锁文件缺失时回退原逐库安装逻辑）
            lock_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'requirements-lock.txt')
            if os.path.isfile(lock_file):
                print(f"正在按锁定依赖安装：{lock_file}")
                subprocess.run([sys.executable, "-m", "pip", "install", "-r", lock_file], check=True)
                print("锁定依赖安装完成")
            else:
                for lib in missing_libraries:
                    print(f"正在安装 {lib}...")
                    subprocess.run([sys.executable, "-m", "pip", "install", lib], check=True)
                    print(f"{lib} 安装完成")
        else:
            print("请手动安装缺失的库后再运行")
            return False
    
    return True

def get_markitdown_path():
    """获取markitdown包的路径"""
    try:
        import markitdown
        markitdown_path = os.path.dirname(markitdown.__file__)
        print(f"找到markitdown路径: {markitdown_path}")
        return markitdown_path
    except ImportError:
        print("无法导入markitdown，请确保已正确安装")
        return None

def test_pdf2image():
    """测试pdf2image是否正常工作（无需实际调用poppler）"""
    try:
        import pdf2image
        print("pdf2image 模块已加载")
        
        # 仅检查模块是否存在必要的函数，不实际调用
        if hasattr(pdf2image, 'convert_from_path') and hasattr(pdf2image, 'convert_from_bytes'):
            print("pdf2image 基本功能正常")
        else:
            print("警告: pdf2image 似乎缺少某些功能")
        
        return True
    except Exception as e:
        print(f"pdf2image 测试失败: {str(e)}")
        return False

def _collect_native_extension_binaries(cmd):  # 2026-09-02 新增：PyO3 单模块扩展（anydoc/pdf_inspector）原生二进制收集
    """将 anydoc/pdf_inspector 的原生 .pyd 按实际文件位置加入打包。
    这两个包是 PyO3 单模块分发（顶层模块即包，非目录结构），--collect-all 对其无效
    （日志提示 not a package 被跳过），导致 EXE 中缺失 .pyd、换机即报“未安装”。
    """
    for pkg in ("anydoc", "pdf_inspector"):
        try:
            mod = importlib.import_module(pkg)
            pkg_file = getattr(mod, "__file__", "") or ""
            base_dir = os.path.dirname(os.path.abspath(pkg_file))
            if not os.path.isdir(base_dir):
                continue
            added = False
            for fname in sorted(os.listdir(base_dir)):
                if fname.lower().endswith(".pyd"):
                    pyd_path = os.path.abspath(os.path.join(base_dir, fname))
                    cmd.extend(["--add-binary", f"{pyd_path};."])
                    added = True
            if added:
                print(f"已添加原生扩展二进制: {pkg} -> {base_dir}")
            else:
                print(f"警告: 未在 {base_dir} 找到 {pkg} 的 .pyd 文件")
        except Exception as e:
            print(f"警告: 收集 {pkg} 原生二进制失败: {e}")

def build_executable(ocr_mode=_RAPIDOCR_OCR_MODE_ALL):
    """执行打包命令（ocr_mode: all全内置 / external_models外置模型 / external_runtime外置RapidOCR+模型）"""
    # 2026-12-20 10:32 修改：R58——统一以脚本所在目录为基准解析主程序/图标/规格目录（作用：将PyInstaller自动生成的spec定向到build/spec，避免覆盖仓库手工维护的版本；目的：彻底解决每次打包后spec被覆盖导致R54回归失败的问题）
    project_dir = os.path.dirname(os.path.abspath(__file__))
    icon_path = os.path.join(project_dir, "icon.ico")
    spec_dir = os.path.join(project_dir, "build", "spec")
    os.makedirs(spec_dir, exist_ok=True)
    print(f"PyInstaller 临时规格文件输出目录: {spec_dir}")
    main_script = os.path.join(project_dir, "AnyToMD_main.py")  # 2026-09-02 修改：主文件改为固定名（不再随版本号变化），确保项目稳定；2026-12-20 10:32 修改：R58——改用绝对路径以配合--specpath
    app_version = _get_app_version_from_source(main_script)  # 2026-09-02 修改：版本号从源码 APP_VERSION 常量读取（主文件名不再含版本号）
    build_date = datetime.datetime.now().strftime("%Y%m%d")  # 2026-04-01 16:45:00 修改：日期采用 YYYYMMDD
    exe_name = f"AnyToMD_v{app_version}_{build_date}"  # 2026-04-01 16:45:00 修改：输出文件名=固定内容+版本+日期
    print(f"当前软件版本: v{app_version}，打包日期: {build_date}，输出文件: {exe_name}.exe")  # 2026-12-19 16:23 新增：R55——打包开始时明确显示版本/日期/输出文件名（作用：便于核对版本与日期；目的：统一版本日期说明，避免误判产物）

    # 获取markitdown路径
    markitdown_path = get_markitdown_path()
    
    # 构建基本命令
    # 2026-09-02 修改：统一用当前解释器运行 PyInstaller（sys.executable -m PyInstaller），
    # 根除“build.py 由 Python3.12 执行、PATH 中的 pyinstaller 却来自 Python3.13”导致的双环境混用
    # （此前日志：markitdown 路径命中 3.12，而 PyInstaller 运行于 3.13，出现大量 Hidden import not found）
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--noconsole",
        # 2026-12-20 10:32 修改：R58——图标与规格目录改为绝对路径/独立目录（作用：spec定向往build/spec且相对资源可正确定位；目的：仓库根目录手工维护的spec不再被自动生成文件覆盖）
        "--icon=" + icon_path,
        "--add-data", f"{icon_path};.",
        "--specpath", spec_dir,
        # markitdown 相关导入
        "--hidden-import", "markitdown",
    ]
    
    # 如果找到markitdown路径，添加其子模块
    if markitdown_path:
        # 添加markitdown的所有子模块
        for root, dirs, files in os.walk(markitdown_path):
            for file in files:
                if file.endswith('.py') and file != '__init__.py':
                    module_name = os.path.splitext(file)[0]
                    full_module = f"markitdown.{module_name}"
                    cmd.extend(["--hidden-import", full_module])
                    print(f"添加隐藏导入: {full_module}")
    
    # 添加其他必要的隐藏导入
    additional_imports = [
        # 文档处理相关导入
        "docx",
        "docx2python",
        "pdfminer",
        "pdfplumber",
        "PyPDF2",
        "html2text",
        "PIL",
        "openpyxl",
        "pptx",
        "bs4",
        "lxml",
        "pytesseract",
        "pdf2image",  # 确保pdf2image被正确导入
        "pdf2image.pdf2image",  # pdf2image的主模块
        "fitz",
        "pydub",
        "speech_recognition",
        "customtkinter",
        # 系统相关导入
        "win32api",
        "win32con",
        # COM相关导入
        "win32com",
        "win32com.client",
        "pythoncom",
        # 图像处理相关
        "PIL.Image",
        "PIL.ExifTags",
        # PDF处理相关
        "pdfminer.high_level",
        "pdfminer.layout",
        # 音频处理相关
        "pydub.AudioSegment",
        # OCR相关
        "pytesseract.pytesseract",
        # 2026-09-01 新增：AnyDoc 兜底引擎（PyO3 原生扩展，需 hidden-import 收集 .pyd）
        "anydoc",
        "anydoc._anydoc",
        # 2026-09-01 新增：pdf-inspector 引擎（PyO3 原生扩展，需 hidden-import 收集 .pyd）
        "pdf_inspector",
        "pdf_inspector.pdf_inspector",
    ]
    
    for imp in additional_imports:
        cmd.extend(["--hidden-import", imp])
    
    # 添加打包设置
    cmd.extend([
        # 打包设置
        "--clean",
        f"--name={exe_name}",  # 2026-04-01 16:45:00 修改：动态输出名称
        main_script,  # 2026-04-01 16:45:00 修改：使用统一的主脚本变量
    ])
    
    # 收集完整的包（--collect-all 仅适用于目录式 package）
    collect_packages = [
        "markitdown",
        "docx",
        "docx2python",
        "pdfminer",
        "pdfplumber",
        "PyPDF2",
        "html2text",
        "openpyxl",
        "pptx",
        "bs4",
        "lxml",
        "win32com",
        "PIL",
        "pytesseract",
        "pdf2image",  # 确保收集pdf2image包
        "fitz",
        "pydub",
        "speech_recognition",
        "magika",        # 2026-09-02 新增：MarkItDown 0.1.7 硬依赖，需 collect-all 收集 .pyd 与模型数据  # 2026-12-19 16:23 修改：R55——版本说明同步为当前推荐 MarkItDown 0.1.10（0.1.7 起即为硬依赖，当前仍为运行依赖）
    ]

    for pkg in collect_packages:
        cmd.extend(["--collect-all", pkg])

    # 2026-12-19 22:20 修改：R56——补充numpy子模块与numpy.libs私有DLL（作用/目的：修复单EXE内numpy导入失败，避免pytesseract误报未支持及RapidOCR不可用）
    _add_numpy_collection_args(cmd)

    # 2026-12-18 23:30 新增：按用户选择的RapidOCR打包模式添加收集/排除参数（作用：全内置或模型外置时内置RapidOCR，外置运行库模式完全排除；目的：按需控制EXE体积）
    if ocr_mode in (_RAPIDOCR_OCR_MODE_ALL, _RAPIDOCR_OCR_MODE_EXTERNAL_MODELS):
        _add_rapidocr_bundled_args(cmd, include_models=(ocr_mode == _RAPIDOCR_OCR_MODE_ALL))

    # 2026-09-02 修改：onnxruntime 不再 --collect-all，只收集原生二进制（核心 DLL/capi，配合 PyInstaller 官方 hook）。
    # 原因：--collect-all onnxruntime 会把 tools/transformers/datasets 等数百子模块全部打入，
    # 造成 EXE 体积暴增约 40+ MiB、构建时间翻倍（20→37 分钟），并间接触发 torch/transformers 依赖链扫描。
    cmd.extend(["--collect-binaries", "onnxruntime"])
    # 2026-09-02 修改：anydoc/pdf_inspector 是 PyO3 单模块扩展（非目录包），--collect-all 无效，
    # 改为按实际文件位置 --add-binary 收集原生 .pyd，避免 EXE 缺失扩展导致换机后“检查功能完整性”报未安装
    _collect_native_extension_binaries(cmd)
        
    # 排除不需要的庞大科学计算和机器学习包，以减小可执行文件体积
    excluded_modules = [
        "torch",
        "torchvision",
        "torchaudio",
        "tensorflow",
        "keras",
        "scipy",
        "sklearn",
        "matplotlib",
        "PyQt5",
        "PySide6",
        "pandas",
        "sympy",
        "IPython",
        "jupyter",
        "notebook",
        "botocore",
        "boto3",
        "pydantic",
        "numba",
        "spacy",
        "xgboost",
        "tensorboard",
        "lightgbm",
        # 2026-09-02 修改：排除 onnxruntime 巨型子模块与 torch/transformers 链，
        # 体积瘦身，并避免 PyInstaller 分析时加载本机 torchvision._C.pyd 触发“无法定位程序输入点”弹窗
        "onnxruntime.transformers",
        "onnxruntime.tools",
        "onnxruntime.datasets",
        "onnxruntime.quantization",
        "transformers"
    ]
    
    # 2026-12-18 23:30 修改：cv2不再无条件排除，改为仅外置运行库模式排除RapidOCR整条依赖链（作用/目的：全内置与模型外置模式需内置RapidOCR及其依赖）
    if ocr_mode == _RAPIDOCR_OCR_MODE_EXTERNAL_RUNTIME:
        excluded_modules.extend(_RAPIDOCR_RUNTIME_PACKAGES)
    for mod in excluded_modules:
        cmd.extend(["--exclude-module", mod])
        
    poppler_added = False
    # 2026-12-20 10:32 修改：R58——Poppler目录按项目目录查找并以绝对路径源、相对目标名传入（作用：配合--specpath避免相对路径按spec目录解析失败；目的：保证生成的临时spec仍能正确定位Poppler资源）
    for poppler_path in sorted(glob.glob(os.path.join(project_dir, "poppler*"))):
        if not os.path.isdir(poppler_path):
            continue
        poppler_bin = os.path.join(poppler_path, "Library", "bin")
        if os.path.exists(os.path.join(poppler_bin, "pdftoppm.exe")):
            poppler_dir = os.path.basename(poppler_path)
            cmd.extend(["--add-data", f"{poppler_path};{poppler_dir}"])
            print(f"已将本地 Poppler 依赖包含在打包中: {poppler_dir}")
            poppler_added = True
            break
    
    try:
        print("开始打包，这可能需要几分钟...")
        # 在打包前再次测试pdf2image功能
        if test_pdf2image():
            print("pdf2image功能验证通过，继续打包...")
        else:
            print("警告: pdf2image功能测试失败，打包可能不完整")
            response = input("是否继续打包? (y/n): ")
            if response.lower() != 'y':
                print("打包已取消")
                sys.exit(0)
                
        subprocess.run(cmd, check=True)
        print("\n打包成功！EXE文件位于 dist 目录")
        print(f"完整路径: {os.path.abspath(os.path.join('dist', f'{exe_name}.exe'))}")  # 2026-04-01 16:45:00 修改：输出路径与动态名称一致
        # 2026-12-18 23:30 新增：按模式在dist生成外置模型/外置运行库目录及说明（作用/目的：外置模式部署目录开箱生成，降低部署复杂度）
        _prepare_external_ocr_dirs_after_build(ocr_mode)
    except subprocess.CalledProcessError as e:
        print(f"打包失败: {str(e)}")
        sys.exit(1)

if __name__ == "__main__":
    if not check_dependencies():
        sys.exit(1)
    # 2026-12-18 23:30 新增：打包前由用户选择RapidOCR打包方式（作用/目的：按选择生成对应体积/部署形态的EXE）
    selected_ocr_mode = select_ocr_packaging_mode()
    build_executable(selected_ocr_mode)
    input("按回车键退出...")
