import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import os
import threading
import subprocess
import sys
import webbrowser
import builtins
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import tempfile
import shutil
import glob
import atexit  # 2026-12-18 21:09 新增：B17——模块退出时注册清理临时资源（作用：正常/异常退出尽量清理临时文件；目的：减少%TEMP%残留）
# 下一行为新增
# 暂未使用 import time
import json
import re
import hashlib  # 2026-12-18 23:22 新增：RapidOCR模型SHA256校验所需

_MARKITDOWN_SENTINEL = object()  # 2026-03-29 13:41:12 修改：延迟导入markitdown，避免启动硬依赖崩溃
_MARKITDOWN = _MARKITDOWN_SENTINEL

def _get_markitdown():
    global _MARKITDOWN
    if _MARKITDOWN is not _MARKITDOWN_SENTINEL:
        return _MARKITDOWN
    try:
        import markitdown as module
    except Exception:
        module = None
    _MARKITDOWN = module
    return module

def _get_markitdown_version():
    module = _get_markitdown()
    if module is None:
        return "unknown"
    return getattr(module, "__version__", "unknown")

def _get_markitdown_version_display():  # 2026-04-01 18:10:00 修改：关于页版本显示仅保留数字与点（去除右侧字母后缀）
    version_text = str(_get_markitdown_version() or "")
    match = re.match(r'^\s*(\d+(?:\.\d+)*)', version_text)
    return match.group(1) if match else "unknown"

_MARKITDOWN_RECOMMENDED_VERSION = '0.1.10'  # 2026-12-18 21:52 新增：B14方案2——建议的 MarkItDown 引擎版本（作用：本地比较并给出升级提示；目的：不自动联网、不影响离线使用）

def _is_frozen_runtime():  # 2026-12-18 21:52 新增：B14方案2——判断是否为 PyInstaller 打包的运行环境（作用：仅源码环境允许手动执行更新）
    return bool(getattr(sys, 'frozen', False))

def _get_markitdown_upgrade_command():  # 2026-12-18 21:52 新增：B14方案2——生成可复制的 MarkItDown 升级命令（作用：供结果窗口展示/复制/手动执行；目的：不静默改动用户环境）
    if _is_frozen_runtime():
        return 'python -m pip install --upgrade "markitdown[all]"'
    python_exe = sys.executable or 'python'
    if ' ' in python_exe:
        python_exe = f'"{python_exe}"'
    return f'{python_exe} -m pip install --upgrade "markitdown[all]"'

def _parse_version_tuple(version_text):  # 2026-12-18 21:52 新增：B14方案2——从版本文本中提取数字版本元组
    match = re.search(r'(\d+(?:\.\d+)*)', str(version_text or ''))
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split('.'))

def _compare_markitdown_version(current_version=None):  # 2026-12-18 21:52 新增：B14方案2——比较当前版本与建议版本，返回 outdated/ok/unknown
    if current_version is None:
        current_version = _get_markitdown_version()
    current = _parse_version_tuple(current_version)
    recommended = _parse_version_tuple(_MARKITDOWN_RECOMMENDED_VERSION)
    if not current or not recommended:
        return 'unknown'
    length = max(len(current), len(recommended))
    current = current + (0,) * (length - len(current))
    recommended = recommended + (0,) * (length - len(recommended))
    if current < recommended:
        return 'outdated'
    return 'ok'

APP_VERSION = "0.1.10"          # 2026-12-19 00:25 修改：项目版本由0.1.7升级为0.1.10（作用：统一标题栏/关于页/状态栏/打包文件名版本来源；目的：发布包含MarkItDown 0.1.10、RapidOCR与smart图片OCR回退的新版本）
APP_VERSION_DATE = "20261219"  # 2026-12-19 00:25 修改：版本日期由20260902更新为20261219（作用：与0.1.10版本升级同步；目的：标识本次发布日期）

_MARKITDOWN_CLI_TIMEOUT = 600  # 2026-03-29 13:41:12 修改：外部转换命令增加超时，防止卡死
_AUDIO_FILE_EXTENSIONS = ('.mp3', '.wav')  # 2026-12-18 20:35 修改：N1方案B——音频转换前必须弹窗确认上传第三方（Google 语音识别），默认拒绝，未经确认禁止转换（作用：防止静默外传音频；目的：满足数据安全底线）
_IMAGE_FILE_EXTENSIONS = ('.png', '.jpg', '.jpeg')  # 2026-12-19 00:25 新增：图片扩展名集合（作用：供smart模式图片空结果OCR回退统一判断；目的：覆盖界面支持的图片格式）
_REMOTE_IMAGE_MAX_MB_DEFAULT = 50  # 2026-12-18 20:54 修改：远程图片单张下载上限默认由10MB调整为50MB并改为可配置（作用：避免10MB限制过严；目的：允许用户在设置中调整上限）
_REMOTE_IMAGE_MAX_MB_MIN = 1  # 2026-12-18 20:54 新增：远程图片单张下载上限允许设置的最小值(MB)
_REMOTE_IMAGE_MAX_MB_MAX = 1024  # 2026-12-18 20:54 新增：远程图片单张下载上限允许设置的最大值(MB)
_REMOTE_IMAGE_MAX_BYTES = _REMOTE_IMAGE_MAX_MB_DEFAULT * 1024 * 1024  # 2026-12-18 20:54 修改：兜底远程图片大小上限常量改为跟随默认值（设置不可用时使用）
_REMOTE_IMAGE_TIMEOUT_SEC_DEFAULT = 10  # 2026-12-18 21:08 新增：远程图片下载超时默认秒数（保持原硬编码行为，可在设置中调整）
_REMOTE_IMAGE_TIMEOUT_SEC_MIN = 1  # 2026-12-18 21:08 新增：远程图片下载超时允许设置的最小秒数
_REMOTE_IMAGE_TIMEOUT_SEC_MAX = 300  # 2026-12-18 21:08 新增：远程图片下载超时允许设置的最大秒数
_PREVIEW_DISPLAY_MAX_MB_DEFAULT = 1  # 2026-12-18 21:08 新增：预览窗口直接显示文件大小阈值默认值(MB，保持原1MB行为，可在设置中调整)
_PREVIEW_DISPLAY_MAX_MB_MIN = 1  # 2026-12-18 21:08 新增：预览直接显示阈值允许设置的最小值(MB)
_PREVIEW_DISPLAY_MAX_MB_MAX = 50  # 2026-12-18 21:08 新增：预览直接显示阈值允许设置的最大值(MB)
_REMOTE_IMAGE_DOWNLOAD_ENABLED_DEFAULT = True  # 2026-12-18 21:42 新增：B9完整版——远程图片下载总开关默认开启（作用：默认保留远程图片下载能力；目的：首次遇到时弹窗确认，关闭后一律不下载）
_REMOTE_IMAGE_CONFIRM_LOCK = threading.Lock()  # 2026-12-18 21:42 新增：B9完整版——首次远程图片确认弹窗互斥锁（作用：避免并发时重复弹窗；目的：确保每次会话只确认一次）

# 2026-12-19 15:48 新增：R53第三批P0-6/P0-7——安全加固常量与纯函数（作用：集中定义离线渲染/内网阻断默认值及URL/主机/内容校验规则；目的：默认保持现有功能能力，容错加固且便于单项测试）
_OFFLINE_BROWSER_RENDER_DEFAULT = False  # 保版式渲染离线模式默认关闭（开启后不加载外部网络资源，版式可能不完整）
_REMOTE_IMAGE_BLOCK_PRIVATE_DEFAULT = False  # 禁止下载内网/私有地址远程图片默认关闭（保留内网文档图片下载能力）
_REMOTE_IMAGE_MAX_REDIRECTS = 5  # 远程图片下载手动跟随重定向的最大跳数
_REMOTE_IMAGE_BROWSER_FLAGS = (  # 无头浏览器不伤渲染的后台抑制参数（仅抑制非渲染网络行为，旧版浏览器忽略未知参数）
    '--disable-background-networking',
    '--disable-component-update',
    '--disable-sync',
    '--disable-extensions',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-default-apps',
    '--disable-features=Translate,OptimizationHints,MediaRouter',
)
_REMOTE_IMAGE_OFFLINE_HOST_RULES = '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost'  # 离线渲染时阻断外部域名解析（保留localhost）
_REMOTE_IMAGE_PRIVATE_NETS = (  # 仅在开启“禁止内网/私有地址远程图片”时额外阻断的私有网段
    '10.0.0.0/8',
    '172.16.0.0/12',
    '192.168.0.0/16',
    'fc00::/7',
)

def _is_blocked_remote_image_ip(ip_text, block_private=False):
    # 2026-12-19 15:48 新增：R53第三批P0-7——判断IP地址是否属于回环/链路本地/未指定（始终阻断）或私有网段（按开关阻断）
    try:
        import ipaddress
        ip_obj = ipaddress.ip_address(str(ip_text or '').strip().strip('[]'))
        mapped = getattr(ip_obj, 'ipv4_mapped', None)
        if mapped is not None:
            ip_obj = mapped
        if ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_unspecified:
            return True
        if block_private:
            for net_text in _REMOTE_IMAGE_PRIVATE_NETS:
                if ip_obj in ipaddress.ip_network(net_text):
                    return True
        return False
    except Exception:
        return False

def _is_blocked_remote_image_host(host, block_private=False, resolve_dns=True):
    # 2026-12-19 15:48 新增：R53第三批P0-7——判断主机名是否应阻断（本机名始终阻断；IP字面量直接判断；域名按DNS解析结果判断，解析失败按原请求处理）
    host = str(host or '').strip().strip('[]').lower().rstrip('.')
    if not host:
        return True
    if host == 'localhost' or host == 'localhost.localdomain' or host.endswith('.localhost'):
        return True
    try:
        import ipaddress
        ipaddress.ip_address(host)
        return _is_blocked_remote_image_ip(host, block_private=block_private)
    except Exception:
        pass
    if resolve_dns:
        try:
            import socket
            infos = socket.getaddrinfo(host, None)
        except Exception:
            return False
        for info in infos:
            try:
                addr = info[4][0]
            except Exception:
                continue
            if _is_blocked_remote_image_ip(addr, block_private=block_private):
                return True
    return False

def _validate_remote_image_url(url, block_private=False, resolve_dns=True):
    # 2026-12-19 15:48 新增：R53第三批P0-7——校验远程图片URL（仅http/https、主机非空且未被阻断），通过返回规范URL，否则返回None
    try:
        import urllib.parse
        raw = str(url or '').strip()
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme.lower() not in ('http', 'https'):
            return None
        host = parsed.hostname
        if not host:
            return None
        if _is_blocked_remote_image_host(host, block_private=block_private, resolve_dns=resolve_dns):
            return None
        return raw
    except Exception:
        return None

def _sanitize_url_for_display(url, max_len=120):
    # 2026-12-19 15:48 新增：R53第三批P0-7——URL脱敏展示/日志（去除用户信息、查询串与片段，超长截断；作用：避免token/参数泄露到弹窗与日志）
    try:
        import urllib.parse
        parsed = urllib.parse.urlparse(str(url or '').strip())
        netloc = parsed.netloc.rsplit('@', 1)[-1]
        sanitized = f'{parsed.scheme}://{netloc}{parsed.path}'
    except Exception:
        sanitized = str(url or '').split('?', 1)[0].split('#', 1)[0]
    if len(sanitized) > max_len:
        sanitized = sanitized[:max_len] + '...'
    return sanitized

def _detect_remote_image_magic(data):
    # 2026-12-19 15:48 新增：R53第三批P0-7——按文件头魔数识别常见图片格式（作用：识别下载内容是否确为图片；目的：防止错误页/非图片内容被保存为图片）
    if not data or len(data) < 4:
        return None
    head = bytes(data[:512])
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'jpeg'
    if head.startswith((b'GIF87a', b'GIF89a')):
        return 'gif'
    if head.startswith(b'RIFF') and len(head) >= 12 and head[8:12] == b'WEBP':
        return 'webp'
    if head.startswith(b'BM'):
        return 'bmp'
    if head.startswith((b'II*\x00', b'MM\x00*')):
        return 'tiff'
    if head.startswith((b'\x00\x00\x01\x00', b'\x00\x00\x02\x00')):
        return 'ico'
    if len(head) >= 12 and head[4:8] == b'ftyp':
        brand = head[8:12]
        if brand in (b'avif', b'avis', b'heic', b'heix', b'hevc', b'hevx', b'mif1', b'msf1', b'heim', b'heis'):
            return 'avif/heif'
    try:
        text_head = head.decode('utf-8', errors='ignore').lstrip('\ufeff \t\r\n').lower()
        if text_head.startswith('<svg') or (text_head.startswith('<?xml') and '<svg' in text_head) or (text_head.startswith('<!--') and '<svg' in text_head):
            return 'svg'
    except Exception:
        pass
    return None

def _is_valid_remote_image_content(data, content_type=''):
    # 2026-12-19 15:48 新增：R53第三批P0-7——校验远程下载内容是否为图片（魔数命中即放行；否则仅接受image/*响应头；明确非图片拒绝）
    if not data:
        return False
    if _detect_remote_image_magic(data):
        return True
    ctype = str(content_type or '').split(';', 1)[0].strip().lower()
    if ctype == 'image/svg+xml':
        try:
            return '<svg' in bytes(data[:1024]).decode('utf-8', errors='ignore').lower()
        except Exception:
            return False
    if ctype.startswith('image/'):
        return True
    return False

DOCUMENT_OUTPUT_MODE_LABELS = {
    'smart': '智能转换（图文并存）',
    'layout': '保持版式（页面转图片）',
    'image': '保留图像（仅提取图片）',
    'text': '保留文字（仅提取文字）',
    'text_ocr': '保留文字（含识别文字）'
}
DOCUMENT_OUTPUT_MODE_KEYS = {label: key for key, label in DOCUMENT_OUTPUT_MODE_LABELS.items()}

# 2026-09-01 新增：PDF 引擎策略（仅作用于智能转换模式）
PDF_ENGINE_STRATEGY_LABELS = ['自动', '图文混排优先', 'pdf-inspector优先']
PDF_ENGINE_STRATEGY_DEFAULT = '自动'

# 2026-12-18 21:52 新增：B-书签内嵌兜底模式（锁定区经批准：默认A白名单清洗，可选C纯链接列表）
BOOKMARK_INLINE_MODE_LABELS = {
    'whitelist': '白名单清洗（保留书签结构，推荐）',
    'link_list': '纯链接列表（仅输出链接）'
}
BOOKMARK_INLINE_MODE_DEFAULT = 'whitelist'

# 2026-12-19 10:50 新增：R45需求1——图文混排中图片内容识别三档策略（作用：定义图片内文字/表格/公式的输出方式；目的：默认保留原图不识别，用户可动态切换“原图+识别”或“仅结构化替代”）
MIXED_IMAGE_CONTENT_MODE_LABELS = {
    'origin': '保留原图（不识别图片内容）',
    'origin_ocr': '原图+识别（保留原图并附加识别内容）',
    'ocr_only': '仅结构化替代（用识别内容替换原图）',
}
MIXED_IMAGE_CONTENT_MODE_DEFAULT = 'origin'

# 2026-12-19 10:50 新增：R45需求2——原文档布局样式保真目标优先级（作用：控制PDF智能转换的视觉/语义取舍；目的：用户可按需选择语义保真/混合保真/视觉外观优先）
LAYOUT_FIDELITY_LABELS = {
    'semantic': '语义保真优先（结构化文字+表格，默认）',
    'hybrid': '混合保真（整页快照+结构化文字）',
    'visual': '视觉外观优先（整页快照图片；等效于“保持版式”的PDF效果）',  # 2026-12-19 11:30 修改：R46方案A/视觉外观档——注明与“保持版式”等效（作用：说明该档只作用于PDF智能转换且效果等同保持版式的PDF整页快照；目的：消除与文档输出模式“保持版式”的功能重复困惑）
}
LAYOUT_FIDELITY_DEFAULT = 'semantic'

# 2026-12-18 23:22 新增：MarkItDown 0.1.10 归档/PDF资源限制放宽默认值（作用：显式放宽0.1.10新增默认限制以兼容0.1.7行为；目的：可在设置中动态调整以适应不同文档）
_ARCHIVE_MEMBER_LIMIT_MB_DEFAULT = 1024  # 单个归档成员/PDF输入上限默认(MB)
_ARCHIVE_MEMBER_LIMIT_MB_MIN = 1
_ARCHIVE_MEMBER_LIMIT_MB_MAX = 16384
_ARCHIVE_TOTAL_LIMIT_MB_DEFAULT = 4096  # 归档累计解压上限默认(MB)
_ARCHIVE_TOTAL_LIMIT_MB_MIN = 1
_ARCHIVE_TOTAL_LIMIT_MB_MAX = 65536
_ARCHIVE_LIMITS_FIXED = {  # 其他放宽项（不单独暴露设置，保持与PoC验证值一致）
    'max_entries': 1000000,
    'max_depth': 64,
    'max_compression_ratio': 1000.0,
}
_PDF_LIMITS_RELAXED = {  # PDF字符限制放宽值（兼容0.1.7无限制行为）
    'max_chars_per_page': 1000000,
    'max_total_chars': 100000000,
    'max_output_chars': 100000000,
}

# 2026-12-18 23:22 新增：RapidOCR 3.10.1 接入常量与辅助函数（作用：外置模型目录/SHA256预检/运行库定位；目的：开关开启时安全使用RapidOCR，缺模型或异常自动回退Tesseract，绝不自动联网下载模型）
_RAPIDOCR_MODEL_FILES = {
    'det': 'PP-OCRv6_det_small.onnx',
    'cls': 'ch_ppocr_mobile_v2.0_cls_mobile.onnx',
    'rec': 'PP-OCRv6_rec_small.onnx',
}
_RAPIDOCR_MODEL_SHA256 = {
    'det': '090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f',
    'cls': 'e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c',
    'rec': '6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884',
}
_RAPIDOCR_MODEL_URLS = {
    'det': 'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/det/PP-OCRv6_det_small.onnx',
    'cls': 'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv4/cls/ch_ppocr_mobile_v2.0_cls_mobile.onnx',
    'rec': 'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/rec/PP-OCRv6_rec_small.onnx',
}
# 2026-12-19 01:53 修改：R36——新增各模型备用下载地址（作用：主地址失效/变化时可切换备用地址下载与检测；目的：提高模型下载成功率，下载后仍统一按同一SHA256校验）
_RAPIDOCR_MODEL_BACKUP_URLS = {
    'det': [
        'https://www.modelscope.cn/api/v1/models/RapidAI/RapidOCR/repo?Revision=v3.10.0&FilePath=onnx/PP-OCRv6/det/PP-OCRv6_det_small.onnx',
        'https://modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/det/PP-OCRv6_det_small.onnx',
    ],
    'cls': [
        'https://www.modelscope.cn/api/v1/models/RapidAI/RapidOCR/repo?Revision=v3.10.0&FilePath=onnx/PP-OCRv4/cls/ch_ppocr_mobile_v2.0_cls_mobile.onnx',
        'https://modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv4/cls/ch_ppocr_mobile_v2.0_cls_mobile.onnx',
    ],
    'rec': [
        'https://www.modelscope.cn/api/v1/models/RapidAI/RapidOCR/repo?Revision=v3.10.0&FilePath=onnx/PP-OCRv6/rec/PP-OCRv6_rec_small.onnx',
        'https://modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/rec/PP-OCRv6_rec_small.onnx',
    ],
}
_RAPIDOCR_MODEL_DIR_NAME = 'AnyToMD_OCR_models'  # 外置模型目录名（EXE同级）
_RAPIDOCR_RUNTIME_DIR_NAME = 'AnyToMD_OCR_runtime'  # 外置RapidOCR运行库目录名（EXE同级）
_RAPIDOCR_SENTINEL = object()
_RAPIDOCR = _RAPIDOCR_SENTINEL
_RAPIDOCR_INIT_LOCK = threading.Lock()

def _get_rapidocr_external_model_dir():
    """默认外置模型目录：EXE运行取EXE同级AnyToMD_OCR_models，源码运行取用户目录~/.anytomd_ocr_models"""
    if _is_frozen_runtime():
        return os.path.join(os.path.dirname(os.path.abspath(sys.executable)), _RAPIDOCR_MODEL_DIR_NAME)
    return os.path.join(os.path.expanduser('~'), '.anytomd_ocr_models')

def _get_rapidocr_external_runtime_dirs():
    """外置RapidOCR运行库候选目录（仅打包选择外置RapidOCR模式时需要）"""
    dirs = []
    if _is_frozen_runtime():
        dirs.append(os.path.join(os.path.dirname(os.path.abspath(sys.executable)), _RAPIDOCR_RUNTIME_DIR_NAME))
    dirs.append(os.path.join(os.path.expanduser('~'), '.anytomd_ocr_runtime'))
    return dirs

def _get_rapidocr_module():
    """延迟导入RapidOCR（作用：未启用/未打包时不产生导入依赖；目的：兼容外置RapidOCR运行库）"""
    global _RAPIDOCR
    if _RAPIDOCR is not _RAPIDOCR_SENTINEL:
        return _RAPIDOCR
    module = None
    try:
        import rapidocr as module
    except Exception:
        module = None
    if module is None:
        for runtime_dir in _get_rapidocr_external_runtime_dirs():
            if os.path.isdir(os.path.join(runtime_dir, 'rapidocr')):
                try:
                    if runtime_dir not in sys.path:
                        sys.path.append(runtime_dir)
                    if hasattr(os, 'add_dll_directory'):
                        try:
                            os.add_dll_directory(runtime_dir)
                        except Exception:
                            pass
                    import rapidocr as module
                    break
                except Exception:
                    module = None
    _RAPIDOCR = module
    return module

# 2026-12-19 01:35 新增：R34——RapidOCR模型下载地址检测/直接下载辅助函数（作用：供“下载地址”窗口复制、点击下载与检测使用；目的：及时发现地址失效或内容变化，并保证下载文件SHA256一致）
def _format_model_size(num_bytes):
    try:
        value = float(num_bytes)
    except Exception:
        return ''
    if value < 1024:
        return f'{int(value)} B'
    for unit in ('KB', 'MB', 'GB'):
        value /= 1024.0
        if value < 1024.0 or unit == 'GB':
            return f'{value:.1f} {unit}'
    return f'{value:.1f} GB'


def _get_response_disposition_filename(response):  # 2026-12-19 01:35 新增：R34——提取响应头中的下载文件名（作用：判断返回文件是否变化；目的：辅助检测地址是否被替换）
    try:
        disposition = str(response.headers.get('Content-Disposition', '') or '')
    except Exception:
        return ''
    match = re.search(r'filename\s*=\s*"?([^";]+)"?', disposition, re.IGNORECASE)
    if not match:
        return ''
    return os.path.basename(match.group(1).strip())


def _validate_rapidocr_model_response(response, expected_filename=''):  # 2026-12-19 01:35 新增：R34——校验响应状态/类型/文件名（作用：检测地址是否失效或内容变化；目的：避免下载网页或错误文件）
    status = getattr(response, 'status_code', 0)
    if status != 200:
        return False, f'HTTP {status}，下载地址可能已失效或发生变化'
    try:
        content_type = str(response.headers.get('Content-Type', '') or '').lower()
    except Exception:
        content_type = ''
    if 'text/html' in content_type:
        return False, '返回网页而非模型文件，下载地址可能已变化'
    actual_name = _get_response_disposition_filename(response)
    if expected_filename and actual_name and actual_name.lower() != expected_filename.lower():
        return False, f'返回文件名不一致（期望 {expected_filename}，实际 {actual_name}），地址可能已变化'
    try:
        content_length = response.headers.get('Content-Length')
        if content_length is not None and int(content_length) <= 0:
            return False, '返回文件大小为0，下载地址可能已变化'
    except Exception:
        pass
    return True, ''


def _check_rapidocr_model_url(url, expected_filename='', timeout=15):  # 2026-12-19 01:35 新增：R34——检测单个模型下载地址（作用：用户点击“检测全部地址”时执行；目的：不下载整个文件即可发现地址失效/发生变化）
    try:
        import requests
    except Exception as e:
        return False, f'缺少 requests 库，无法检测: {e}'
    try:
        response = requests.get(url, timeout=(10, timeout), stream=True, allow_redirects=True)
        try:
            ok, reason = _validate_rapidocr_model_response(response, expected_filename)
            if not ok:
                return False, reason
            length_text = ''
            try:
                content_length = response.headers.get('Content-Length')
                if content_length is not None:
                    length_text = f'，大小 {_format_model_size(int(content_length))}'
            except Exception:
                pass
            return True, f'可访问（地址有效且文件名一致{length_text}）'
        finally:
            try:
                response.close()
            except Exception:
                pass
    except Exception as e:
        return False, f'无法连接（{type(e).__name__}: {e}），地址可能已变化或网络异常'


def _download_rapidocr_model_file(url, dest_path, expected_sha256='', expected_filename='', progress_callback=None, timeout=30):  # 2026-12-19 01:35 新增：R34——直接下载模型并校验SHA256（作用：用户点击“下载到模型目录”时使用；目的：原子写入并拒绝内容变化/不完整文件）
    try:
        import requests
    except Exception as e:
        return False, f'缺少 requests 库，无法下载: {e}'
    dest_path = os.path.abspath(dest_path)
    part_path = dest_path + '.part'
    response = None
    try:
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        response = requests.get(url, timeout=(15, timeout), stream=True, allow_redirects=True)
        ok, reason = _validate_rapidocr_model_response(response, expected_filename)
        if not ok:
            return False, reason
        try:
            total = int(response.headers.get('Content-Length') or 0)
        except Exception:
            total = 0
        digest = hashlib.sha256()
        downloaded = 0
        with open(part_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                f.write(chunk)
                digest.update(chunk)
                downloaded += len(chunk)
                if progress_callback is not None:
                    try:
                        progress_callback(downloaded, total)
                    except Exception:
                        pass
        if expected_sha256 and digest.hexdigest().lower() != str(expected_sha256).lower():
            return False, 'SHA256校验失败（返回文件内容与预期不一致，地址或模型文件可能已变化）'
        os.replace(part_path, dest_path)
        return True, f'下载完成并SHA256校验通过：{dest_path}'
    except Exception as e:
        return False, f'下载失败（{type(e).__name__}: {e}）'
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
        try:
            if os.path.exists(part_path):
                os.remove(part_path)
        except Exception:
            pass

def _write_rapidocr_model_guide(model_dir):
    """在模型目录写入说明文件（仅当不存在时；作用：告知所需模型与下载地址；目的：便于用户自行放置模型）"""
    guide_path = os.path.join(model_dir, '模型下载说明.txt')
    if os.path.exists(guide_path):
        return
    lines = [
        'AnyToMD RapidOCR 模型目录说明',
        '',
        '将以下3个模型文件拷贝到本目录（文件名必须一致）：',
    ]
    for key in ('det', 'cls', 'rec'):
        lines.append(f"{_RAPIDOCR_MODEL_FILES[key]}")
        lines.append(f"  下载地址: {_RAPIDOCR_MODEL_URLS[key]}")
        lines.append(f"  SHA256: {_RAPIDOCR_MODEL_SHA256[key]}")
    lines.extend([
        '',
        '说明：程序不会自动联网下载模型；也可随软件外置分发模型文件。',
        '在软件“设置”页勾选“启用 RapidOCR 高精度OCR”后使用；模型缺失或校验失败会自动回退 Tesseract。',
    ])
    try:
        with open(guide_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
    except Exception:
        pass

def _write_rapidocr_runtime_guide(runtime_dir):
    """在外置运行库目录写入说明（仅当不存在时；作用：告知如何放置外置RapidOCR运行文件）"""
    guide_path = os.path.join(runtime_dir, '外置运行库说明.txt')
    if os.path.exists(guide_path):
        return
    lines = [
        'AnyToMD 外置 RapidOCR 运行库目录说明',
        '',
        '当打包选择“外置RapidOCR+模型”模式时，RapidOCR 与 cv2/pyclipper/shapely/omegaconf/antlr4 等运行文件不进入EXE，',
        '需要放在本目录下（可整体拷贝打包时生成的同名目录，或以 pip 安装 rapidocr==3.10.1 后拷贝对应包目录）：',
        '  rapidocr\\ 、cv2\\ 、pyclipper\\ 、shapely\\ 、shapely.libs\\ 、omegaconf\\ 、antlr4\\ 等',
        '模型文件请放到同级的 AnyToMD_OCR_models 目录（详见其中“模型下载说明.txt”）。',
        '',
        '未放置运行库时，勾选RapidOCR也会自动回退 Tesseract，不影响其他功能。',
    ]
    try:
        with open(guide_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
    except Exception:
        pass

def _ensure_rapidocr_external_dirs_on_startup():
    """冻结运行时自动创建外置OCR目录（作用：外置模型/外置运行库模式下运行EXE即可得到待拷贝目录；目的：降低部署复杂度且不联网）
    注意：仅检查打包目录文件，不导入rapidocr，避免未启用OCR时拖慢启动。"""
    if not _is_frozen_runtime():
        return
    try:
        base = getattr(sys, '_MEIPASS', None) or ''
        pkg_dir = os.path.join(base, 'rapidocr') if base else ''
        bundled_models_ok = bool(pkg_dir) and all(
            os.path.isfile(os.path.join(pkg_dir, 'models', name)) for name in _RAPIDOCR_MODEL_FILES.values()
        )
        if not bundled_models_ok:
            ext_models = _get_rapidocr_external_model_dir()
            os.makedirs(ext_models, exist_ok=True)
            _write_rapidocr_model_guide(ext_models)
        # 打包时两个内置模式都会带rapidocr的yaml数据目录；外置RapidOCR模式不带该目录
        runtime_bundled = bool(pkg_dir) and os.path.isdir(pkg_dir)
        if not runtime_bundled:
            runtime_dir = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), _RAPIDOCR_RUNTIME_DIR_NAME)
            os.makedirs(runtime_dir, exist_ok=True)
            _write_rapidocr_runtime_guide(runtime_dir)
    except Exception:
        pass

def _get_log_directory():
    # 2026-12-19 16:00 新增：R54第四批P2-16——统一获取日志目录（作用：日志写入、打开目录与清除日志共用同一路径；目的：避免路径不一致）
    return os.path.join(os.path.expanduser('~'), '.anytomd_logs')

def _sanitize_log_text(text, max_len=2000):
    # 2026-12-19 16:00 新增：R54第四批P2-16——日志文本脱敏（作用：主目录替换为~、URL移除查询串与片段、超长截断；目的：避免本地日志记录敏感路径与令牌参数并控制单条日志体积）
    try:
        result = str(text)
    except Exception:
        result = ''
    try:
        home = os.path.expanduser('~')
        if home and home != '~':
            parts = [part for part in re.split(r'[\\/]+', home.strip('\\/')) if part]
            if parts:
                home_pattern = r'[\\/]+'.join(re.escape(part) for part in parts)
                result = re.sub(home_pattern, '~', result, flags=re.IGNORECASE)
    except Exception:
        pass

    def _strip_url_query(match):
        url = match.group(0)
        cut_positions = [pos for pos in (url.find('?'), url.find('#')) if pos >= 0]
        if cut_positions:
            url = url[:min(cut_positions)]
        return url

    try:
        result = re.sub("https?://[^\\s'\"<>]+", _strip_url_query, result, flags=re.IGNORECASE)
    except Exception:
        pass
    if max_len and len(result) > max_len:
        result = result[:max_len] + '...(truncated)'
    return result

class _LogSanitizingFilter(logging.Filter):
    # 2026-12-19 16:00 新增：R54第四批P2-16——日志文件脱敏过滤器（作用：兜底对所有直接写入日志记录的内容脱敏；目的：即使绕过print写入也不泄露敏感路径/参数）
    def filter(self, record):
        try:
            message = record.getMessage()
            if isinstance(message, str) and message.lstrip().startswith('{"event"'):
                return True  # print通道已脱敏与截断，避免二次截断破坏JSON
            record.msg = _sanitize_log_text(message)
            record.args = ()
        except Exception:
            pass
        return True

def _create_module_logger():
    logger = logging.getLogger("anytomd.app")
    logger.setLevel(logging.INFO)
    for handler in list(logger.handlers):
        try:
            if getattr(getattr(handler, 'stream', None), 'closed', False):
                logger.removeHandler(handler)
                handler.close()
        except Exception:
            try:
                logger.removeHandler(handler)
            except Exception:
                pass
    if logger.handlers:
        return logger
    log_dir = _get_log_directory()  # 2026-12-19 16:00 修改：R54第四批P2-16——统一使用日志目录函数（作用/目的：写入、打开与清除共用路径）
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, 'anytomd_app.log')
    file_handler = RotatingFileHandler(log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding='utf-8')
    file_handler.setFormatter(logging.Formatter('%(asctime)s | %(levelname)s | %(message)s'))
    file_handler.addFilter(_LogSanitizingFilter())  # 2026-12-19 16:00 新增：R54第四批P2-16——日志文件脱敏兜底（作用：过滤直接写入日志的内容；目的：防止主目录/URL参数泄露）
    logger.addHandler(file_handler)
    logger.propagate = False
    return logger

_APP_LOGGER = _create_module_logger()
_BUILTIN_PRINT = builtins.print

def _rebuild_module_logger():
    global _APP_LOGGER
    logger = logging.getLogger("anytomd.app")
    for handler in list(logger.handlers):
        try:
            handler.close()
        except Exception:
            pass
        try:
            logger.removeHandler(handler)
        except Exception:
            pass
    _APP_LOGGER = _create_module_logger()
    return _APP_LOGGER

def print(*args, **kwargs):
    # 2026-12-19 16:00 修改：R54第四批P2-16——写入日志前统一脱敏与截断（作用：避免日志记录主目录与URL查询串；目的：保护用户隐私并控制单条日志长度；控制台输出保持原样）
    message = _sanitize_log_text(" ".join(str(item) for item in args))
    try:
        _APP_LOGGER.info(json.dumps({"event": "console", "message": message}, ensure_ascii=False))
    except Exception:
        try:
            _rebuild_module_logger().info(json.dumps({"event": "console", "message": message}, ensure_ascii=False))
        except Exception:
            pass
    return _BUILTIN_PRINT(*args, **kwargs)

ctk = None
try:
    import customtkinter as ctk
except Exception:
    try:
        import site
        user_site = site.getusersitepackages()
        if user_site and os.path.isdir(user_site) and user_site not in sys.path:
            sys.path.append(user_site)
        import customtkinter as ctk
    except Exception:
        ctk = None

class _SnapshotVarProxy:  # 2026-12-19 17:10 新增：R52第二批P1-13——转换期间Tk变量快照代理（作用：get返回启动快照值、set转发原变量、其他属性透传；目的：工作线程不再直接访问Tk变量，且转换中修改界面不影响本次任务）
    __slots__ = ('_original', '_value')

    def __init__(self, original, value):
        self._original = original
        self._value = value

    def get(self):
        return self._value

    def set(self, value):
        try:
            self._original.set(value)
        except Exception:
            pass

    def __getattr__(self, name):
        return getattr(self._original, name)


_CONVERSION_SNAPSHOT_VAR_NAMES = (  # 2026-12-19 17:10 新增：R52第二批P1-13——转换期间需用快照代理替换的界面变量清单（作用：覆盖主线程UI设置与转换逻辑读取的所有变量；目的：worker全程读取冻结快照）
    'input_path_var', 'output_path_var', 'extract_images_var',
    'batch_output_var', 'batch_extract_images_var', 'batch_auto_open_folder_var', 'batch_overwrite_policy_var',
    'default_output_var', 'auto_open_folder_var', 'embed_images_var', 'enable_path_boundary_var',
    'remote_image_download_enabled_var', 'remote_image_max_mb_var', 'remote_image_timeout_var',
    'remote_image_block_private_var', 'offline_render_var',  # 2026-12-19 15:48 修改：R53第三批P0-6/P0-7——新增离线渲染与禁止内网远程图片开关纳入任务快照（作用：worker全程读取转换启动时的冻结配置；目的：与P1-13线程安全策略保持一致）
    'preview_display_max_mb_var', 'archive_member_limit_mb_var', 'archive_total_limit_mb_var',
    'rapidocr_enabled_var', 'rapidocr_model_dir_var',
    'image_output_policy_var', 'document_output_mode_var', 'pdf_engine_strategy_var',
    'mixed_image_content_mode_var', 'layout_fidelity_var', 'bookmark_inline_mode_var',
)

class MarkItDownApp:
    def __init__(self, root):
        self.root = root
        self.use_ctk = ctk is not None and isinstance(root, ctk.CTk)
        self.logger = _APP_LOGGER
        self.root.title(f'AnyToMarkDown 文档转换工具 v{APP_VERSION} 版 【yifree {APP_VERSION_DATE}】')  # 2026-09-02 修改：标题栏版本号改为项目自身版本常量（与MarkItDown引擎版本分离）
        self.root.iconbitmap(default=self.resource_path('icon.ico') if hasattr(sys, '_MEIPASS') else None)
        # 2026-12-19 17:10 新增：R52第二批P0-2/P1-13——在创建任何UI控件前初始化转换并发/取消/快照状态（作用：保证UI创建时登记控件可用；目的：为原子互斥与线程隔离打基础）
        self._ensure_conversion_state()
        
        # 设置主题和样式
        self.setup_styles()
        
        # 设置窗口大小和位置
        window_width = 1000
        screen_width = root.winfo_screenwidth()
        screen_height = root.winfo_screenheight()
        min_window_height = 660  # 2026-04-01 18:45:00 修改：主窗口最小高度略缩小（更协调）
        max_window_height = max(min_window_height, int(screen_height * 0.9))
        window_height = min(max_window_height, 720)  # 2026-04-01 18:45:00 修改：默认窗口高度略缩小（更协调）
        x = (screen_width - window_width) // 2
        y = (screen_height - window_height) // 4
        self.root.geometry(f'{window_width}x{window_height}+{x}+{y}')
        self.root.minsize(800, min_window_height)
        
        # 创建主框架
        if self.use_ctk:
            self.main_frame = ctk.CTkFrame(self.root)
            self.main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        else:
            self.main_frame = ttk.Frame(self.root, padding="10") 
            self.main_frame.pack(fill=tk.BOTH, expand=True)
        
        # 创建标题和说明
        self.create_header()
        
        # 创建选项卡
        self.create_notebook()
        
        # 创建状态栏
        self.create_statusbar()
        self.root.update_idletasks()
        content_height = self.root.winfo_reqheight() + 16
        calibrated_height = max(min_window_height, min(content_height, max_window_height))
        if calibrated_height != window_height:
            y = max(0, (screen_height - calibrated_height) // 4)
            self.root.geometry(f'{window_width}x{calibrated_height}+{x}+{y}')
        # 2026-12-18 23:22 新增：RapidOCR外置目录自动准备（作用：冻结运行时若模型/运行库外置则自动生成待拷贝目录与说明；目的：简化外置部署，不联网不下载）
        try:
            _ensure_rapidocr_external_dirs_on_startup()
        except Exception:
            pass
        
        # 初始化变量
        self.current_file = None
        self.output_folder = None
        self.conversion_in_progress = False
        self._audio_upload_confirmed = False  # 2026-12-18 20:35 修改：N1方案B——本次转换是否已获用户明确确认上传音频至第三方（默认拒绝）
        self._remote_image_session_permission = None  # 2026-12-18 21:42 新增：B9完整版——本次会话远程图片下载确认结果（None=未询问，True=允许，False=拒绝；作用：首次遇到远程图片才弹窗；目的：避免重复询问）
        self.batch_files = []
        # 临时文件和目录管理
        self.temp_files = []
        self.temp_dirs = []
        # 2026-12-18 21:09 修改：B17——启动时清理已知命名遗留临时资源，并登记退出清理（作用：异常退出后不留垃圾；目的：统一临时资源管理）
        self._cleanup_stale_temp_resources()
        atexit.register(self._cleanup_temp_resources)
        # 2026-12-18 21:09 修改：B18——拦截窗口关闭事件，转换中提示确认，退出前清理临时资源
        if hasattr(self.root, 'protocol'):
            self.root.protocol("WM_DELETE_WINDOW", self._on_close_window)
        
        # 支持的文件类型
        self.file_types = [  # 2026-09-02 修改：为旧版 .ppt/.xls 补充类型（与 AnyDoc 兜底引擎能力一致，此前漏列导致文件选择框与“添加文件夹”均无法选到 .ppt/.xls）
            ('所有支持的文件', '*.pdf;*.pptx;*.ppt;*.docx;*.doc;*.xlsx;*.xls;*.png;*.jpg;*.jpeg;*.mp3;*.wav;*.html;*.htm;*.mhtml;*.mht;*.csv;*.json;*.xml;*.zip'),
            ('PDF 文档', '*.pdf'),
            ('PowerPoint 文档', '*.pptx;*.ppt'),
            ('Word 文档', '*.docx;*.doc'),  # 添加.doc支持
            ('Excel 文档', '*.xlsx;*.xls'),
            ('图片文件', '*.png;*.jpg;*.jpeg'),
            ('音频文件', '*.mp3;*.wav'),
            ('HTML 文件', '*.html;*.htm;*.mhtml;*.mht'),
            ('文本文件', '*.csv;*.json;*.xml'),
            ('压缩文件', '*.zip')
        ]
        
        # 初始化markitdown功能信息并进行初始检测
        self.markitdown_info = self.get_markitdown_info()
        self.run_initial_feature_check()
        
        # 统一更新状态栏信息
        version = self.markitdown_info.get('version', '未知')
        features = self.markitdown_info.get('features_text', '基本转换')
        self.markitdown_status_var.set(f'已集成 Microsoft MarkItDown v{version} ({features})')
        if self.use_ctk and hasattr(self, 'markitdown_status_label'):
            self.markitdown_status_label.configure(text=self.markitdown_status_var.get())
        
        print(f"MarkItDown 版本: {version}")
        if self.markitdown_info.get('all_params'):
            print(f"支持的参数: {', '.join(self.markitdown_info['all_params'])}")

    def resource_path(self, relative_path):
        """获取资源的绝对路径，适用于PyInstaller打包后的情况"""
        try:
            base_path = sys._MEIPASS
        except Exception:
            # 改进：使用脚本所在目录而不是当前工作目录
            base_path = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(base_path, relative_path)

    def find_poppler_bin(self):
        bases = []
        if hasattr(sys, "_MEIPASS"):
            bases.append(sys._MEIPASS)
        # 改进：优先搜索脚本所在目录，确保在不同目录下运行都能找到
        script_dir = os.path.dirname(os.path.abspath(__file__))
        bases.append(script_dir)
        # 兼容性：保留当前目录搜索
        if os.path.abspath(".") != script_dir:
            bases.append(os.path.abspath("."))

        for base in bases:
            # 搜索 poppler 开头的目录
            for poppler_dir in sorted(glob.glob(os.path.join(base, "poppler*"))):
                # 检查 Windows 下典型的 Library/bin 路径
                poppler_bin = os.path.join(poppler_dir, "Library", "bin")
                if os.path.exists(os.path.join(poppler_bin, "pdftoppm.exe")):
                    return poppler_bin
                # 兼容：直接在 bin 下的情况
                poppler_bin_alt = os.path.join(poppler_dir, "bin")
                if os.path.exists(os.path.join(poppler_bin_alt, "pdftoppm.exe")):
                    return poppler_bin_alt
        return None

    def _is_path_within_dir(self, candidate_path, base_dir):
        try:
            candidate_norm = os.path.normcase(os.path.abspath(os.path.realpath(candidate_path)))
            base_norm = os.path.normcase(os.path.abspath(os.path.realpath(base_dir)))
            return os.path.commonpath([candidate_norm, base_norm]) == base_norm
        except Exception:
            return False

    def setup_styles(self):
        """设置应用程序的样式和主题"""
        if self.use_ctk:
            ctk.set_appearance_mode("System")
            ctk.set_default_color_theme("blue")
            return
        style = ttk.Style()
        
        # 尝试使用更现代的主题
        try:
            style.theme_use('vista')
        except tk.TclError:
            try:
                style.theme_use('xpnative')
            except tk.TclError:
                try:
                    style.theme_use('clam')
                except tk.TclError:
                    pass
        
        style.configure('TButton', font=('微软雅黑', 10), padding=(10, 7))  # 2026-04-01 17:20:00 修改：统一按钮字体与留白（更清爽）
        style.configure('Primary.TButton', font=('微软雅黑', 10, 'bold'), padding=(10, 7))  # 2026-04-01 17:20:00 修改：主按钮仅加粗，不强制配色
        
        # 自定义标签样式
        style.configure('TLabel', font=('微软雅黑', 10))  # 2026-04-01 17:20:00 修改：统一正文字号
        style.configure('Header.TLabel', font=('微软雅黑', 18, 'bold'), foreground='#000000')  # 2026-04-01 17:20:00 修改：标题更清晰
        style.configure('Subheader.TLabel', font=('微软雅黑', 11), foreground='#000000')  # 2026-04-01 17:20:00 修改：副标题更轻量
        style.configure('TLabelframe.Label', font=('微软雅黑', 10, 'bold'))  # 2026-04-01 17:20:00 修改：分组标题统一层级
        style.configure('TEntry', font=('微软雅黑', 10))  # 2026-04-01 17:20:00 修改：输入框字体统一
        style.configure('TCombobox', font=('微软雅黑', 10))  # 2026-04-01 17:20:00 修改：下拉框字体统一
        style.configure('Treeview', font=('微软雅黑', 10))  # 2026-04-01 17:20:00 修改：列表字体统一（如使用）
        
        # 自定义框架样式
        style.configure('Card.TFrame', relief='raised', borderwidth=1)  
        
        # 自定义进度条样式
        style.configure('TProgressbar', thickness=8)

    def _apply_notebook_menu_style(self, tab_names):
        if self.use_ctk:
            segmented = getattr(self.notebook, '_segmented_button', None)
            if segmented is None:
                return
            base_width = max(90, int((max(len(name) for name in tab_names) + 2) * 16))
            target_width = int(base_width * 1.26)
            total_width = 0
            buttons_dict = getattr(segmented, '_buttons_dict', {})
            for name in tab_names:
                button = buttons_dict.get(name)
                if button is not None:
                    height = button.cget('height') if str(button.cget('height')).isdigit() else 28
                    button_width = target_width
                    total_width += button_width
                    button.configure(width=button_width, height=max(26, int(height * 0.92)), font=('微软雅黑', 10, 'bold'), anchor='center')
            if total_width > 0:
                segmented.configure(dynamic_resizing=False, width=total_width)
            return
        style = ttk.Style()
        tab_width = max(9, int((max(len(name) for name in tab_names) + 2) * 1.2))
        style.configure('TNotebook', borderwidth=0)
        style.configure('TNotebook.Tab', font=('微软雅黑', 10, 'bold'), padding=(12, 10), anchor='center', justify='center', width=tab_width)  # 2026-04-01 17:20:00 修改：选项卡间距更接近 Win11 清爽风格

    def _ctk_group(self, parent, title):
        outer = ctk.CTkFrame(parent)
        title_label = ctk.CTkLabel(outer, text=title, font=('微软雅黑', 12, 'bold'))
        title_label.pack(anchor=tk.W, padx=12, pady=(10, 0))
        inner = ctk.CTkFrame(outer, fg_color="transparent")
        inner.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        return outer, inner

    def create_header(self):
        """创建应用程序标题和说明"""
        if self.use_ctk:
            header_frame = ctk.CTkFrame(self.main_frame)
            header_frame.pack(fill=tk.X, pady=(0, 6))  # 2026-04-01 19:40:00 修改：小幅收紧标题区留白

            title_label = ctk.CTkLabel(
                header_frame,
                text='AnyToMarkDown 文档转换工具',
                font=('微软雅黑', 20, 'bold')
            )
            title_label.pack(anchor=tk.N, pady=(10, 0))

            description = "将各种文档格式转换为 Markdown 格式，支持 PDF、PowerPoint、Word、Excel 等多种格式。"
            desc_label = ctk.CTkLabel(header_frame, text=description, font=('微软雅黑', 12))
            desc_label.pack(anchor=tk.N, pady=(6, 8))  # 2026-04-01 19:40:00 修改：小幅收紧标题区留白
            return
        header_frame = ttk.Frame(self.main_frame)
        header_frame.pack(fill=tk.X, pady=(0, 6))  # 2026-04-01 19:40:00 修改：小幅收紧标题区留白
        
        # 标题 修改每项为一行，删除具体版本号
        title_label = ttk.Label(
            header_frame, 
            text='AnyToMarkDown 文档转换工具',  
            style='Header.TLabel'
            # 如需要，上可改为：f'AnyToMarkDown 文档转换工具 v{markitdown.__version__}'
        )
        title_label.pack(anchor=tk.N, pady=(0, 0))
        
        # 说明
        description = "将各种文档格式转换为 Markdown 格式，支持 PDF、PowerPoint、Word、Excel 等多种格式。"
        desc_label = ttk.Label(header_frame, text=description, style='Subheader.TLabel')
        desc_label.pack(anchor=tk.N, pady=(6, 8))  # 2026-04-01 19:40:00 修改：小幅收紧标题区留白

    def create_notebook(self):
        """创建选项卡界面"""
        tab_names = ['单文件转换', '批量转换', '设置', '关于']
        if self.use_ctk:
            self.notebook = ctk.CTkTabview(self.main_frame)
            self.notebook.pack(fill=tk.BOTH, expand=True, pady=(5, 0))

            self.single_frame = self.notebook.add('单文件转换')
            self.create_single_file_tab()

            self.batch_frame = self.notebook.add('批量转换')
            self.create_batch_file_tab()

            self.settings_frame = self.notebook.add('设置')
            self.create_settings_tab()

            self.about_frame = self.notebook.add('关于')
            self.create_about_tab()
            self._apply_notebook_menu_style(tab_names)
            return
        self.notebook = ttk.Notebook(self.main_frame)
        self.notebook.pack(fill=tk.BOTH, anchor=tk.N, expand=True, pady=(6, 0))  # 2026-04-01 19:25:00 修改：减少选项卡下方留白，使页面更紧凑
        self._apply_notebook_menu_style(tab_names)
        
        # 单文件转换选项卡
        self.single_frame = ttk.Frame(self.notebook, padding=8)  # 2026-04-01 19:25:00 修改：减少内容区内边距，减少底部留白
        self.notebook.add(self.single_frame, text='单文件转换')
        self.create_single_file_tab()
        
        # 批量转换选项卡
        self.batch_frame = ttk.Frame(self.notebook, padding=8)  # 2026-04-01 19:25:00 修改：减少内容区内边距，减少底部留白
        self.notebook.add(self.batch_frame, text='批量转换')
        self.create_batch_file_tab()
        
        # 设置选项卡
        self.settings_frame = ttk.Frame(self.notebook, padding=8)  # 2026-04-01 19:25:00 修改：减少内容区内边距，减少底部留白
        self.notebook.add(self.settings_frame, text='设置')
        self.create_settings_tab()
        
        # 关于选项卡
        self.about_frame = ttk.Frame(self.notebook, padding=8)  # 2026-04-01 19:25:00 修改：减少内容区内边距，减少底部留白
        self.notebook.add(self.about_frame, text='关于')
        self.create_about_tab()
        for i in range(self.notebook.index('end')):
            self.notebook.tab(i, compound='center', padding=(12, 10))  # 2026-04-01 17:20:00 修改：统一 tab padding，避免与 style 配置不一致

    def create_single_file_tab(self):
        """创建单文件转换选项卡内容"""
        if self.use_ctk:
            left_panel = ctk.CTkFrame(self.single_frame)
            left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10), pady=(0, 0))

            file_group, file_frame = self._ctk_group(left_panel, '文件选择')
            file_group.pack(fill=tk.X, pady=(10, 20))

            input_frame = ctk.CTkFrame(file_frame, fg_color="transparent")
            input_frame.pack(fill=tk.X, pady=5)

            ctk.CTkLabel(input_frame, text='输入文件:').pack(side=tk.LEFT)
            self.input_path_var = tk.StringVar()
            input_entry = ctk.CTkEntry(input_frame, textvariable=self.input_path_var)
            input_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
            input_browse_btn = ctk.CTkButton(input_frame, text='浏览...', width=90, command=self.select_input_file)
            input_browse_btn.pack(side=tk.LEFT)
            # 2026-12-19 17:10 新增：R52第二批P0-2——登记单文件输入控件，转换中禁用（作用/目的：避免运行中修改路径）
            self._register_conversion_ui_widget(input_entry, 'normal')
            self._register_conversion_ui_widget(input_browse_btn, 'normal')

            output_frame = ctk.CTkFrame(file_frame, fg_color="transparent")
            output_frame.pack(fill=tk.X, pady=5)

            ctk.CTkLabel(output_frame, text='输出文件夹:').pack(side=tk.LEFT)
            self.output_path_var = tk.StringVar()
            output_entry = ctk.CTkEntry(output_frame, textvariable=self.output_path_var)
            output_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
            output_browse_btn = ctk.CTkButton(output_frame, text='浏览...', width=90, command=self.select_output_folder)
            output_browse_btn.pack(side=tk.LEFT)
            # 2026-12-19 17:10 新增：R52第二批P0-2——登记单文件输出控件，转换中禁用（作用/目的：避免运行中修改输出目录）
            self._register_conversion_ui_widget(output_entry, 'normal')
            self._register_conversion_ui_widget(output_browse_btn, 'normal')

            options_group, options_frame = self._ctk_group(left_panel, '转换选项')
            options_group.pack(fill=tk.X, pady=(0, 10))

            # 2026-12-18 21:35 删除：B15-①——移除未接线的“尽可能保留原始格式”复选框（原码备份见 workfilebak/B15_deleted_dead_settings_backup_20261218.py.txt）
            self.extract_images_var = tk.BooleanVar(value=True)
            # 2026-12-19 15:44 修改：R51第一批P1-8——提取勾选变化时刷新设置页文末附图方式置灰状态（作用：即时联动；目的：勾选/取消提取后提示与置灰同步）
            try:
                self.extract_images_var.trace_add('write', lambda *_: self._refresh_output_option_states())
            except Exception:
                pass
            extract_images_cb = ctk.CTkCheckBox(options_frame, text='提取并保存图片至images文件夹', variable=self.extract_images_var)
            extract_images_cb.pack(anchor=tk.W, pady=4)
            self._register_conversion_ui_widget(extract_images_cb, 'normal')  # 2026-12-19 17:10 新增：R52第二批P0-2——登记单文件提取选项，转换中禁用

            action_frame = ctk.CTkFrame(left_panel)
            action_frame.pack(fill=tk.X, pady=10)

            self.progress = ctk.CTkProgressBar(action_frame)
            self.progress.set(0)
            self.progress.pack(fill=tk.X, pady=(10, 10), padx=12)

            buttons_frame = ctk.CTkFrame(action_frame, fg_color="transparent")
            buttons_frame.pack(fill=tk.X, padx=12, pady=(0, 12))

            self.convert_btn = ctk.CTkButton(
                buttons_frame,
                text='开始转换',
                command=self.start_conversion
            )
            self.convert_btn.pack(side=tk.LEFT, padx=(0, 8))
            self._register_conversion_ui_widget(self.convert_btn, 'normal')  # 2026-12-19 17:10 新增：R52第二批P0-2——登记单文件转换按钮（转换中禁用）

            self.preview_btn = ctk.CTkButton(
                buttons_frame,
                text='预览结果',
                command=self.preview_markdown
            )
            self.preview_btn.pack(side=tk.LEFT)

            # 2026-12-19 17:10 新增：R52第二批P0-2——单文件页取消转换按钮（作用：转换中请求取消；目的：长任务可中止）
            self.cancel_conversion_btn = ctk.CTkButton(
                buttons_frame,
                text='取消转换',
                command=self.cancel_conversion
            )
            self.cancel_conversion_btn.pack(side=tk.LEFT, padx=(8, 0))
            self._set_widget_enabled(self.cancel_conversion_btn, False)

            right_panel = ctk.CTkFrame(self.single_frame)
            right_panel.pack(side=tk.RIGHT, anchor=tk.N, fill=tk.BOTH, expand=True, pady=(10, 10))

            preview_group, preview_frame = self._ctk_group(right_panel, 'Markdown 预览')
            preview_group.pack(fill=tk.BOTH, expand=True)

            self.preview_text = ctk.CTkTextbox(
                preview_frame,
                font=('Consolas', 10)
            )
            self.preview_text.pack(fill=tk.BOTH, expand=True)

            preview_controls = ctk.CTkFrame(preview_frame, fg_color="transparent")
            preview_controls.pack(fill=tk.X, pady=(10, 0))

            self.copy_btn = ctk.CTkButton(
                preview_controls,
                text='复制到剪贴板',
                command=self.copy_to_clipboard
            )
            self.copy_btn.pack(side=tk.LEFT, padx=(0, 8))

            self.save_btn = ctk.CTkButton(
                preview_controls,
                text='保存预览',
                command=self.save_preview
            )
            self.save_btn.pack(side=tk.LEFT)
            return
        # 左侧面板 - 文件选择和转换选项
        self.single_frame.grid_columnconfigure(0, weight=1, uniform='single_layout')
        self.single_frame.grid_columnconfigure(1, weight=1, uniform='single_layout')
        self.single_frame.grid_rowconfigure(0, weight=1)
        left_panel = ttk.Frame(self.single_frame)
        left_panel.grid(row=0, column=0, sticky='nsew', padx=(0, 8), pady=(6, 6))  # 2026-04-01 19:25:00 修改：减少上下留白，使界面更紧凑
        
        # 文件选择区域
        file_frame = ttk.LabelFrame(left_panel, text='文件选择', padding=10)
        file_frame.pack(fill=tk.X, pady=(0, 12))  # 2026-04-01 18:45:00 修改：减少分组下方留白，使进度条上方空白更小
        
        # 输入文件
        input_frame = ttk.Frame(file_frame)
        input_frame.pack(fill=tk.X, pady=(0, 8))  # 2026-04-01 17:50:00 修改：行间距更清爽

        ttk.Label(input_frame, text='输入文件:').pack(anchor=tk.W, pady=(0, 4))

        input_entry_row = ttk.Frame(input_frame)
        input_entry_row.pack(fill=tk.X)
        self.input_path_var = tk.StringVar()
        input_entry = ttk.Entry(input_entry_row, textvariable=self.input_path_var, width=40)
        input_entry.pack(fill=tk.X, expand=True)

        input_button_row = ttk.Frame(input_frame)
        input_button_row.pack(fill=tk.X, pady=(6, 0))  # 2026-04-01 17:50:00 修改：按钮区留白更协调
        browse_btn = ttk.Button(input_button_row, text='浏览...', command=self.select_input_file)
        browse_btn.pack(side=tk.RIGHT)
        # 2026-12-19 17:10 新增：R52第二批P0-2——登记单文件输入控件，转换中禁用（作用/目的：避免运行中修改路径）
        self._register_conversion_ui_widget(input_entry, 'normal')
        self._register_conversion_ui_widget(browse_btn, 'normal')

        # 输出文件夹
        output_frame = ttk.Frame(file_frame)
        output_frame.pack(fill=tk.X, pady=(0, 8))  # 2026-04-01 17:50:00 修改：行间距更清爽

        ttk.Label(output_frame, text='输出文件夹:').pack(anchor=tk.W, pady=(0, 4))

        output_entry_row = ttk.Frame(output_frame)
        output_entry_row.pack(fill=tk.X)
        self.output_path_var = tk.StringVar()
        output_entry = ttk.Entry(output_entry_row, textvariable=self.output_path_var, width=40)
        output_entry.pack(fill=tk.X, expand=True)

        output_button_row = ttk.Frame(output_frame)
        output_button_row.pack(fill=tk.X, pady=(6, 0))  # 2026-04-01 17:50:00 修改：按钮区留白更协调
        browse_output_btn = ttk.Button(output_button_row, text='浏览...', command=self.select_output_folder)
        browse_output_btn.pack(side=tk.RIGHT)
        # 2026-12-19 17:10 新增：R52第二批P0-2——登记单文件输出控件，转换中禁用（作用/目的：避免运行中修改输出目录）
        self._register_conversion_ui_widget(output_entry, 'normal')
        self._register_conversion_ui_widget(browse_output_btn, 'normal')
        
        # 转换选项
        options_frame = ttk.LabelFrame(left_panel, text='转换选项', padding=10)
        options_frame.pack(fill=tk.X, pady=(0, 4))  # 2026-04-01 19:10:00 修改：进一步减小分组下方留白
        
        # 2026-12-18 21:35 删除：B15-①——移除未接线的“尽可能保留原始格式”复选框（原码备份见 workfilebak/B15_deleted_dead_settings_backup_20261218.py.txt）
        
        # 提取图片选项
        self.extract_images_var = tk.BooleanVar(value=True)
        # 2026-12-19 15:44 修改：R51第一批P1-8——提取勾选变化时刷新设置页文末附图方式置灰状态（作用：即时联动；目的：勾选/取消提取后提示与置灰同步）
        try:
            self.extract_images_var.trace_add('write', lambda *_: self._refresh_output_option_states())
        except Exception:
            pass
        extract_images_cb = ttk.Checkbutton(
            options_frame, 
            text='提取并保存图片至images文件夹', 
            variable=self.extract_images_var
        )
        extract_images_cb.pack(anchor=tk.W, pady=4)  # 2026-04-01 17:50:00 修改：选项留白更清爽
        self._register_conversion_ui_widget(extract_images_cb, 'normal')  # 2026-12-19 17:10 新增：R52第二批P0-2——登记单文件提取选项，转换中禁用
        
        # 转换按钮和进度条
        action_frame = ttk.Frame(left_panel)
        action_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 10))  # 2026-04-01 20:05:00 修改：左侧操作区贴底，底部留白与右侧LabelFrame内边距对齐
        
        self.progress = ttk.Progressbar(action_frame, mode='determinate')
        self.progress.pack(fill=tk.X, pady=(15, 10))  # 2026-04-01 19:25:00 修改：进度条上下留白统一为10
        
        buttons_frame = ttk.Frame(action_frame)
        buttons_frame.pack(fill=tk.X, pady=(10, 0))  # 2026-04-01 19:55:00 修改：增大按钮上方间距，使左右按钮更易对齐
        
        self.convert_btn = ttk.Button(
            buttons_frame, 
            text='开始转换', 
            command=self.start_conversion,
            style='Primary.TButton'
        )
        self.convert_btn.pack(side=tk.LEFT, padx=(0, 8))  # 2026-04-01 17:50:00 修改：按钮间距更统一
        self._register_conversion_ui_widget(self.convert_btn, 'normal')  # 2026-12-19 17:10 新增：R52第二批P0-2——登记单文件转换按钮（转换中禁用）
        
        self.preview_btn = ttk.Button(
            buttons_frame, 
            text='预览结果', 
            command=self.preview_markdown
        )
        self.preview_btn.pack(side=tk.LEFT)

        # 2026-12-19 17:10 新增：R52第二批P0-2——单文件页取消转换按钮（作用/目的：同CTk分支）
        self.cancel_conversion_btn = ttk.Button(
            buttons_frame,
            text='取消转换',
            command=self.cancel_conversion
        )
        self.cancel_conversion_btn.pack(side=tk.LEFT, padx=(8, 0))
        self._set_widget_enabled(self.cancel_conversion_btn, False)
        
        # 右侧面板 - 预览区域
        right_panel = ttk.Frame(self.single_frame)
        right_panel.grid(row=0, column=1, sticky='nsew', padx=(8, 0), pady=(6, 6))  # 2026-04-01 19:25:00 修改：减少上下留白，使界面更紧凑
        right_panel.grid_columnconfigure(0, weight=1)
        right_panel.grid_rowconfigure(0, weight=1)
        
        preview_frame = ttk.LabelFrame(right_panel, text='Markdown 预览', padding=10)
        preview_frame.pack(fill=tk.BOTH, side=tk.TOP, anchor=tk.N, expand=True)  # 2026-04-01 18:35:00 修改：恢复右侧预览区自适应高度，并通过底部按钮对齐改善整体协调
        
        self.preview_text = scrolledtext.ScrolledText(
            preview_frame, 
            wrap=tk.WORD, 
            height=17,  # 2026-04-01 18:10:00 修改：预览框高度减少一行，使界面更协调
            font=('Consolas', 10)
        )
        self.preview_text.pack(fill=tk.BOTH, expand=True)
        
        preview_controls = ttk.Frame(preview_frame)
        preview_controls.pack(fill=tk.X, side=tk.BOTTOM, pady=(10, 0))  # 2026-04-01 20:05:00 修改：右侧按钮贴底，确保与左侧贴底按钮在同一基线
        
        self.copy_btn = ttk.Button(
            preview_controls, 
            text='复制到剪贴板', 
            command=self.copy_to_clipboard
        )
        self.copy_btn.pack(side=tk.LEFT, padx=(0, 8))  # 2026-04-01 17:50:00 修改：按钮间距更统一
        
        self.save_btn = ttk.Button(
            preview_controls, 
            text='保存预览', 
            command=self.save_preview
        )
        self.save_btn.pack(side=tk.LEFT)

    def create_batch_file_tab(self):
        """创建批量转换选项卡内容"""
        if self.use_ctk:
            left_panel = ctk.CTkFrame(self.batch_frame)
            left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))

            files_group, files_frame = self._ctk_group(left_panel, '计划转换文件列表')
            files_group.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

            self.files_listbox = tk.Listbox(
                files_frame,
                selectmode=tk.EXTENDED,
                font=('微软雅黑', 10),
                height=10
            )
            self.files_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            scrollbar = ttk.Scrollbar(files_frame, orient=tk.VERTICAL, command=self.files_listbox.yview)
            scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
            self.files_listbox.config(yscrollcommand=scrollbar.set)

            file_buttons_frame = ctk.CTkFrame(left_panel, fg_color="transparent")
            file_buttons_frame.pack(fill=tk.X, pady=(0, 5))

            ctk_add_files_btn = ctk.CTkButton(file_buttons_frame, text='添加文件', command=self.add_batch_files)
            ctk_add_files_btn.pack(side=tk.LEFT, padx=(0, 8))
            ctk_add_folder_btn = ctk.CTkButton(file_buttons_frame, text='添加文件夹', command=self.add_folder_files)
            ctk_add_folder_btn.pack(side=tk.LEFT, padx=(0, 8))
            ctk_remove_btn = ctk.CTkButton(file_buttons_frame, text='移除选中', command=self.remove_selected_files)
            ctk_remove_btn.pack(side=tk.LEFT, padx=(0, 8))
            ctk_clear_btn = ctk.CTkButton(file_buttons_frame, text='清空列表', command=self.clear_file_list)
            ctk_clear_btn.pack(side=tk.LEFT)
            # 2026-12-19 17:10 新增：R52第二批P0-2——登记批量列表操作按钮，转换中禁用（作用/目的：避免运行中改动待转换列表）
            self._register_conversion_ui_widget(ctk_add_files_btn, 'normal')
            self._register_conversion_ui_widget(ctk_add_folder_btn, 'normal')
            self._register_conversion_ui_widget(ctk_remove_btn, 'normal')
            self._register_conversion_ui_widget(ctk_clear_btn, 'normal')

            right_panel = ctk.CTkFrame(self.batch_frame)
            right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(0, 0))

            list_group, list_frame = self._ctk_group(right_panel, '转换不成功文件列表')
            list_group.pack(fill=tk.BOTH, anchor=tk.N, expand=True)

            pending_frame = ctk.CTkFrame(list_frame, fg_color="transparent")
            pending_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 5))

            self.pending_files_listbox = tk.Listbox(
                pending_frame,
                height=5,
                font=('微软雅黑', 9),
                selectmode=tk.SINGLE
            )
            scrollbar = ttk.Scrollbar(pending_frame, orient=tk.VERTICAL, command=self.pending_files_listbox.yview)
            self.pending_files_listbox.config(yscrollcommand=scrollbar.set)

            self.pending_files_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

            output_group, output_settings_frame = self._ctk_group(right_panel, '输出设置')
            output_group.pack(fill=tk.X, pady=5)

            output_path_frame = ctk.CTkFrame(output_settings_frame, fg_color="transparent")
            output_path_frame.pack(fill=tk.X, pady=0)

            ctk.CTkLabel(output_path_frame, text='输出文件夹:').pack(anchor=tk.W, pady=(0, 6))

            path_input_frame = ctk.CTkFrame(output_path_frame, fg_color="transparent")
            path_input_frame.pack(fill=tk.X)

            self.batch_output_var = tk.StringVar()
            output_entry = ctk.CTkEntry(path_input_frame, textvariable=self.batch_output_var)
            output_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
            batch_output_browse_btn = ctk.CTkButton(path_input_frame, text='浏览...', width=90, command=self.select_batch_output_folder)
            batch_output_browse_btn.pack(side=tk.RIGHT)
            # 2026-12-19 17:10 新增：R52第二批P0-2——登记批量输出路径控件，转换中禁用（作用/目的：避免运行中修改输出目录）
            self._register_conversion_ui_widget(output_entry, 'normal')
            self._register_conversion_ui_widget(batch_output_browse_btn, 'normal')

            options_frame = ctk.CTkFrame(output_settings_frame, fg_color="transparent")
            options_frame.pack(fill=tk.X, pady=(10, 0), anchor=tk.W)

            first_row = ctk.CTkFrame(options_frame, fg_color="transparent")
            first_row.pack(fill=tk.X, pady=4, anchor=tk.W)

            # 2026-12-18 21:35 删除：B15-①——移除批量页未接线的“尽可能保留原始格式”复选框（原码备份见 workfilebak/B15_deleted_dead_settings_backup_20261218.py.txt）
            self.batch_extract_images_var = tk.BooleanVar(value=True)
            # 2026-12-19 15:44 修改：R51第一批P1-8——批量提取勾选变化时刷新设置页文末附图方式置灰状态（作用/目的：同上）
            try:
                self.batch_extract_images_var.trace_add('write', lambda *_: self._refresh_output_option_states())
            except Exception:
                pass
            batch_extract_cb = ctk.CTkCheckBox(first_row, text='提取并保存图片至images文件夹', variable=self.batch_extract_images_var)
            batch_extract_cb.pack(side=tk.LEFT, padx=10)

            second_row = ctk.CTkFrame(options_frame, fg_color="transparent")
            second_row.pack(fill=tk.X, pady=4, anchor=tk.W)

            self.batch_auto_open_folder_var = tk.BooleanVar(value=True)
            batch_auto_open_cb = ctk.CTkCheckBox(second_row, text="转换完成后打开输出文件夹", variable=self.batch_auto_open_folder_var)
            batch_auto_open_cb.pack(side=tk.LEFT, padx=10)

            third_row = ctk.CTkFrame(options_frame, fg_color="transparent")
            third_row.pack(fill=tk.X, pady=4, anchor=tk.W)

            self.batch_overwrite_policy_var = tk.StringVar(value='跳过')  # 2026-03-29 13:41:12 修改：批量同名输出策略（默认跳过防误覆盖）
            ctk.CTkLabel(third_row, text="同名输出:").pack(side=tk.LEFT, padx=(10, 6))
            batch_overwrite_option = ctk.CTkOptionMenu(
                third_row,
                variable=self.batch_overwrite_policy_var,
                values=[
                    '跳过',
                    '覆盖',
                    '自动重命名'
                ],
                width=240
            )
            batch_overwrite_option.pack(side=tk.LEFT)
            # 2026-12-19 17:10 新增：R52第二批P0-2——登记批量选项控件，转换中禁用（作用/目的：避免运行中修改提取/打开文件夹/覆盖策略）
            self._register_conversion_ui_widget(batch_extract_cb, 'normal')
            self._register_conversion_ui_widget(batch_auto_open_cb, 'normal')
            self._register_conversion_ui_widget(batch_overwrite_option, 'normal')

            batch_action_frame = ctk.CTkFrame(right_panel)
            batch_action_frame.pack(fill=tk.X, pady=(5, 5))

            status_progress_frame = ctk.CTkFrame(batch_action_frame, fg_color="transparent")
            status_progress_frame.pack(fill=tk.X, pady=(10, 10), padx=12)

            self.batch_status_var = tk.StringVar(value='准备就绪')
            self.batch_status_label = ctk.CTkLabel(status_progress_frame, text=self.batch_status_var.get())
            self.batch_status_label.pack(side=tk.LEFT, padx=(0, 10))

            self.batch_progress = ctk.CTkProgressBar(status_progress_frame)
            self.batch_progress.set(0)
            self.batch_progress.pack(side=tk.LEFT, fill=tk.X, expand=True)

            self.batch_convert_btn = ctk.CTkButton(
                batch_action_frame,
                text='开 始 批 量 转 换',
                command=self.start_batch_conversion
            )
            self.batch_convert_btn.pack(side=tk.RIGHT, padx=12, pady=(0, 12))
            self._register_conversion_ui_widget(self.batch_convert_btn, 'normal')  # 2026-12-19 17:10 新增：R52第二批P0-2——登记批量转换按钮（转换中禁用）
            # 2026-12-19 17:10 新增：R52第二批P0-2——批量页取消按钮（作用：批量转换中请求取消；目的：可在文件间安全中止）
            self.batch_cancel_btn = ctk.CTkButton(
                batch_action_frame,
                text='取消批量转换',
                command=self.cancel_conversion
            )
            self.batch_cancel_btn.pack(side=tk.RIGHT, padx=(0, 8), pady=(0, 12))
            self._set_widget_enabled(self.batch_cancel_btn, False)
            return
        # 左侧面板 - 文件列表和操作
        left_panel = ttk.Frame(self.batch_frame)
        left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 12))  # 2026-04-01 17:35:00 修改：左右栏间距更舒展
    
        # 文件列表区域
        files_frame = ttk.LabelFrame(left_panel, text='计划转换文件列表', padding=10)
        files_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
    
        # 文件列表
        self.files_listbox = tk.Listbox(
            files_frame, 
            selectmode=tk.EXTENDED, 
            font=('微软雅黑', 10),
            height=10
        )
        self.files_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    
        # 滚动条
        scrollbar = ttk.Scrollbar(files_frame, orient=tk.VERTICAL, command=self.files_listbox.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.files_listbox.config(yscrollcommand=scrollbar.set)
    
        # 文件操作按钮
        file_buttons_frame = ttk.Frame(left_panel)
        file_buttons_frame.pack(fill=tk.X, pady=(0, 6))  # 2026-04-01 19:25:00 修改：减少底部留白，使页面更紧凑
    
        add_files_btn = ttk.Button(
            file_buttons_frame, 
            text='添加文件', 
            command=self.add_batch_files
        )
        add_files_btn.pack(side=tk.LEFT, padx=(0, 5))
    
        add_folder_btn = ttk.Button(
            file_buttons_frame, 
            text='添加文件夹', 
            command=self.add_folder_files
        )
        add_folder_btn.pack(side=tk.LEFT, padx=(0, 5))
    
        remove_btn = ttk.Button(
            file_buttons_frame, 
            text='移除选中', 
            command=self.remove_selected_files
        )
        remove_btn.pack(side=tk.LEFT, padx=(0, 5))
    
        clear_btn = ttk.Button(
            file_buttons_frame, 
            text='清空列表', 
            command=self.clear_file_list
        )
        clear_btn.pack(side=tk.LEFT)
        # 2026-12-19 17:10 新增：R52第二批P0-2——登记批量列表操作按钮，转换中禁用（作用/目的：同CTk分支）
        self._register_conversion_ui_widget(add_files_btn, 'normal')
        self._register_conversion_ui_widget(add_folder_btn, 'normal')
        self._register_conversion_ui_widget(remove_btn, 'normal')
        self._register_conversion_ui_widget(clear_btn, 'normal')
    
        # 右侧面板 - 分上下两部分
        right_panel = ttk.Frame(self.batch_frame)
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(0, 0))
    
        # 上部框架：文件列表和状态信息
        list_frame = ttk.LabelFrame(right_panel, text='转换不成功文件列表', padding=10)  # 2026-04-01 17:35:00 修改：分组内边距统一
        list_frame.pack(fill=tk.BOTH, anchor=tk.N, expand=True)
    
        # 状态标签和滚动列表
        status_frame = ttk.Frame(list_frame)
        status_frame.pack(fill=tk.X, anchor=tk.N, pady=(0, 8))  # 2026-04-01 17:35:00 修改：分组间距更清爽
    
        # 待转换文件列表
        pending_frame = ttk.Frame(list_frame)
        pending_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))  # 2026-04-01 17:35:00 修改：列表与分组间距更协调
    
        self.pending_files_listbox = tk.Listbox(
            pending_frame, 
            height=5,
            font=('微软雅黑', 9),
            selectmode=tk.SINGLE
        )
        scrollbar = ttk.Scrollbar(pending_frame, orient=tk.VERTICAL, command=self.pending_files_listbox.yview)
        self.pending_files_listbox.config(yscrollcommand=scrollbar.set)
    
        self.pending_files_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    
        # 下部框架：输出设置
        output_settings_frame = ttk.LabelFrame(right_panel, text='输出设置', padding=10)  # 2026-04-01 17:35:00 修改：分组内边距统一
        output_settings_frame.pack(fill=tk.X, pady=(6, 0))  # 2026-04-01 19:25:00 修改：减少分组间距，使页面更紧凑
    
        # 输出路径设置
        output_path_frame = ttk.Frame(output_settings_frame)
        output_path_frame.pack(fill=tk.X, pady=0)
    
        # 标签放在上方
        ttk.Label(output_path_frame, text='输出文件夹:').pack(anchor=tk.W, pady=(0, 8))  # 2026-04-01 17:35:00 修改：标签与输入区间距更协调
    
        # 输入框和浏览按钮的容器
        path_input_frame = ttk.Frame(output_path_frame)
        path_input_frame.pack(fill=tk.X)
    
        self.batch_output_var = tk.StringVar()
        output_entry = ttk.Entry(path_input_frame, textvariable=self.batch_output_var)
        output_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))  # 2026-04-01 17:35:00 修改：输入区留白更舒展
    
        batch_output_browse_btn = ttk.Button(
            path_input_frame,
            text='浏览...',
            command=self.select_batch_output_folder
        )
        batch_output_browse_btn.pack(side=tk.RIGHT)
        # 2026-12-19 17:10 新增：R52第二批P0-2——登记批量输出路径控件，转换中禁用（作用/目的：同CTk分支）
        self._register_conversion_ui_widget(output_entry, 'normal')
        self._register_conversion_ui_widget(batch_output_browse_btn, 'normal')
    
        # 转换选项
        options_frame = ttk.Frame(output_settings_frame)
        options_frame.pack(fill=tk.X, pady=(8, 0), anchor=tk.W)  # 2026-04-01 17:35:00 修改：选项区与上方间距更清爽
    
        # 第一行：前两个选项
        first_row = ttk.Frame(options_frame)
        first_row.pack(fill=tk.X, pady=2, anchor=tk.W)
    
        # 2026-12-18 21:35 删除：B15-①——移除批量页未接线的“尽可能保留原始格式”复选框（原码备份见 workfilebak/B15_deleted_dead_settings_backup_20261218.py.txt）
    
        self.batch_extract_images_var = tk.BooleanVar(value=True)
        # 2026-12-19 15:44 修改：R51第一批P1-8——批量提取勾选变化时刷新设置页文末附图方式置灰状态（作用/目的：同上）
        try:
            self.batch_extract_images_var.trace_add('write', lambda *_: self._refresh_output_option_states())
        except Exception:
            pass
        batch_extract_cb = ttk.Checkbutton(
            first_row, 
            text='提取并保存图片至images文件夹', 
            variable=self.batch_extract_images_var
        )
        batch_extract_cb.pack(side=tk.LEFT, padx=10)
    
        # 第二行：第三个选项
        second_row = ttk.Frame(options_frame)
        second_row.pack(fill=tk.X, pady=2, anchor=tk.W)
    
        self.batch_auto_open_folder_var = tk.BooleanVar(value=True)
        batch_auto_open_cb = ttk.Checkbutton(
            second_row,
            text="转换完成后打开输出文件夹", 
            variable=self.batch_auto_open_folder_var
        )
        batch_auto_open_cb.pack(side=tk.LEFT, padx=10)

        third_row = ttk.Frame(options_frame)
        third_row.pack(fill=tk.X, pady=2, anchor=tk.W)

        self.batch_overwrite_policy_var = tk.StringVar(value='跳过')  # 2026-03-29 13:41:12 修改：批量同名输出策略（默认跳过防误覆盖）
        ttk.Label(third_row, text="同名输出:").pack(side=tk.LEFT, padx=(10, 6))
        batch_overwrite_combo = ttk.Combobox(
            third_row,
            textvariable=self.batch_overwrite_policy_var,
            state='readonly',
            values=[
                '跳过',
                '覆盖',
                '自动重命名'
            ],
            width=16
        )
        batch_overwrite_combo.pack(side=tk.LEFT)
        # 2026-12-19 17:10 新增：R52第二批P0-2——登记批量选项控件，转换中禁用（作用/目的：同CTk分支；Combobox恢复态为readonly）
        self._register_conversion_ui_widget(batch_extract_cb, 'normal')
        self._register_conversion_ui_widget(batch_auto_open_cb, 'normal')
        self._register_conversion_ui_widget(batch_overwrite_combo, 'readonly')
    
        # 第四部分：进度条和按钮
        batch_action_frame = ttk.Frame(right_panel)
        batch_action_frame.pack(fill=tk.X, pady=(4, 4))  # 2026-04-01 19:25:00 修改：进一步减少底部留白，使界面更紧凑
    
        # 创建状态和进度条的容器
        status_progress_frame = ttk.Frame(batch_action_frame)
        status_progress_frame.pack(fill=tk.X, pady=(0, 6))  # 2026-04-01 19:25:00 修改：进一步减少进度区下方留白，使界面更紧凑
    
        # 状态标签放在左侧
        self.batch_status_var = tk.StringVar(value='准备就绪')
        batch_status_label = ttk.Label(status_progress_frame, textvariable=self.batch_status_var)
        batch_status_label.pack(side=tk.LEFT, padx=(0, 12))  # 2026-04-01 17:35:00 修改：状态与进度条间距更舒展
    
        # 进度条占据剩余空间
        self.batch_progress = ttk.Progressbar(status_progress_frame, mode='determinate')
        self.batch_progress.pack(side=tk.LEFT, fill=tk.X, expand=True)
    
        # 转换按钮保持右对齐
        self.batch_convert_btn = ttk.Button(
            batch_action_frame, 
            text='开 始 批 量 转 换', 
            command=self.start_batch_conversion,
            style='Primary.TButton'
        )
        self.batch_convert_btn.pack(side=tk.RIGHT, ipadx=12)  # 2026-04-01 17:35:00 修改：按钮水平留白更统一
        self._register_conversion_ui_widget(self.batch_convert_btn, 'normal')  # 2026-12-19 17:10 新增：R52第二批P0-2——登记批量转换按钮（转换中禁用）
        # 2026-12-19 17:10 新增：R52第二批P0-2——批量页取消按钮（作用/目的：同CTk分支）
        self.batch_cancel_btn = ttk.Button(
            batch_action_frame,
            text='取消批量转换',
            command=self.cancel_conversion
        )
        self.batch_cancel_btn.pack(side=tk.RIGHT, padx=(0, 8))
        self._set_widget_enabled(self.batch_cancel_btn, False)

    def create_settings_tab(self):
        """创建设置选项卡内容"""
        if self.use_ctk:
            # 2026-12-18 23:22 修改：B14设置页滚动——用CTkScrollableFrame包裹设置页内容（作用：内容超出可视高度时出现垂直滚动条；目的：避免底部“高级设置/重新检测转换引擎状态”被窗口高度裁切而找不到）
            self.settings_scroll = ctk.CTkScrollableFrame(self.settings_frame, fg_color="transparent")
            self.settings_scroll.pack(fill=tk.BOTH, expand=True)
            self.settings_content = self.settings_scroll
            general_group, general_frame = self._ctk_group(self.settings_scroll, '常规设置')
            general_group.pack(fill=tk.X, pady=(0, 10))

            default_output_frame = ctk.CTkFrame(general_frame, fg_color="transparent")
            default_output_frame.pack(fill=tk.X, pady=5)

            ctk.CTkLabel(default_output_frame, text='默认输出文件夹:').pack(side=tk.LEFT)

            self.default_output_var = tk.StringVar()
            default_output_entry = ctk.CTkEntry(default_output_frame, textvariable=self.default_output_var)
            default_output_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)

            ctk.CTkButton(default_output_frame, text='浏览...', width=90, command=self.select_default_output_folder).pack(side=tk.LEFT)

            self.auto_open_folder_var = tk.BooleanVar(value=True)
            ctk.CTkCheckBox(general_frame, text='转换完成后自动打开输出文件夹', variable=self.auto_open_folder_var).pack(anchor=tk.W, pady=4)

            # 2026-12-18 21:35 删除：B15-②——移除未接线的“转换完成后自动预览结果”勾选框（当前行为即始终自动预览；原码备份见 workfilebak/B15_deleted_dead_settings_backup_20261218.py.txt）
            self.embed_images_var = tk.BooleanVar(value=True)
            ctk.CTkCheckBox(
                general_frame,
                text='输出Markdown内嵌图片(Base64，不依赖images文件夹)',
                variable=self.embed_images_var
            ).pack(anchor=tk.W, pady=4)

            self.enable_path_boundary_var = tk.BooleanVar(value=True)  # 2026-03-29 13:41:12 修改：路径边界安全限制默认开启
            ctk.CTkCheckBox(
                general_frame,
                text='启用路径边界安全限制（建议保持开启；关闭后允许读取输出目录外资源，存在越界读取风险）',  # 2026-12-18 21:52 修改：B19——标签补充关闭风险提示（不改逻辑）
                variable=self.enable_path_boundary_var
            ).pack(anchor=tk.W, pady=4)

            # 2026-12-18 21:42 新增：B9完整版——远程图片下载总开关（作用：允许一键禁止下载远程图片；目的：让用户掌控远程图片网络访问）
            self.remote_image_download_enabled_var = tk.BooleanVar(value=_REMOTE_IMAGE_DOWNLOAD_ENABLED_DEFAULT)
            ctk.CTkCheckBox(
                general_frame,
                text='允许下载文档中的远程图片（默认开启，首次遇到时会弹窗确认）',
                variable=self.remote_image_download_enabled_var
            ).pack(anchor=tk.W, pady=4)

            # 2026-12-18 20:54 新增：远程图片单张下载上限设置项（作用：允许调整原10MB硬编码上限；目的：避免限制过严）
            remote_limit_frame = ctk.CTkFrame(general_frame, fg_color="transparent")
            remote_limit_frame.pack(fill=tk.X, pady=4)
            ctk.CTkLabel(remote_limit_frame, text='远程图片单张下载上限(MB):').pack(side=tk.LEFT)
            self.remote_image_max_mb_var = tk.StringVar(value=str(_REMOTE_IMAGE_MAX_MB_DEFAULT))
            ctk.CTkEntry(remote_limit_frame, textvariable=self.remote_image_max_mb_var, width=90).pack(side=tk.LEFT, padx=8)
            ctk.CTkLabel(remote_limit_frame, text=f'({_REMOTE_IMAGE_MAX_MB_MIN}~{_REMOTE_IMAGE_MAX_MB_MAX}，默认{_REMOTE_IMAGE_MAX_MB_DEFAULT})').pack(side=tk.LEFT)

            # 2026-12-18 21:08 新增：远程图片下载超时设置项（作用：替代固定10秒超时；目的：慢速网络可按需调整）
            remote_timeout_frame = ctk.CTkFrame(general_frame, fg_color="transparent")
            remote_timeout_frame.pack(fill=tk.X, pady=4)
            ctk.CTkLabel(remote_timeout_frame, text='远程图片下载超时(秒):').pack(side=tk.LEFT)
            self.remote_image_timeout_var = tk.StringVar(value=str(_REMOTE_IMAGE_TIMEOUT_SEC_DEFAULT))
            ctk.CTkEntry(remote_timeout_frame, textvariable=self.remote_image_timeout_var, width=90).pack(side=tk.LEFT, padx=8)
            ctk.CTkLabel(remote_timeout_frame, text=f'({_REMOTE_IMAGE_TIMEOUT_SEC_MIN}~{_REMOTE_IMAGE_TIMEOUT_SEC_MAX}，默认{_REMOTE_IMAGE_TIMEOUT_SEC_DEFAULT})').pack(side=tk.LEFT)

            # 2026-12-19 15:48 新增：R53第三批P0-7——禁止下载内网/私有地址远程图片高级开关（作用：默认关闭保持内网图片下载能力，开启后额外阻断私有网段；回环/链路本地始终阻断）
            self.remote_image_block_private_var = tk.BooleanVar(value=_REMOTE_IMAGE_BLOCK_PRIVATE_DEFAULT)
            ctk.CTkCheckBox(
                general_frame,
                text='禁止下载内网/私有地址远程图片（默认关闭；开启后阻断10/172.16/192.168等私网地址；回环/链路本地始终阻断）',
                variable=self.remote_image_block_private_var
            ).pack(anchor=tk.W, pady=4)

            # 2026-12-19 15:48 新增：R53第三批P0-6——保版式渲染离线开关（作用：默认关闭保持版式还原能力，开启后渲染时不加载外部网络资源；目的：敏感文档离线渲染）
            self.offline_render_var = tk.BooleanVar(value=_OFFLINE_BROWSER_RENDER_DEFAULT)
            ctk.CTkCheckBox(
                general_frame,
                text='保版式渲染时禁止外部网络资源（离线渲染，默认关闭；开启后远程图片/CSS/字体不加载，版式可能不完整）',
                variable=self.offline_render_var
            ).pack(anchor=tk.W, pady=4)

            # 2026-12-18 21:08 新增：预览直接显示大小阈值设置项（作用：替代固定1MB阈值；目的：允许用户按需调整预览上限）
            preview_limit_frame = ctk.CTkFrame(general_frame, fg_color="transparent")
            preview_limit_frame.pack(fill=tk.X, pady=4)
            ctk.CTkLabel(preview_limit_frame, text='预览直接显示上限(MB):').pack(side=tk.LEFT)
            self.preview_display_max_mb_var = tk.StringVar(value=str(_PREVIEW_DISPLAY_MAX_MB_DEFAULT))
            ctk.CTkEntry(preview_limit_frame, textvariable=self.preview_display_max_mb_var, width=90).pack(side=tk.LEFT, padx=8)
            ctk.CTkLabel(preview_limit_frame, text=f'({_PREVIEW_DISPLAY_MAX_MB_MIN}~{_PREVIEW_DISPLAY_MAX_MB_MAX}，默认{_PREVIEW_DISPLAY_MAX_MB_DEFAULT}；超过仅提示请在输出目录查看)').pack(side=tk.LEFT)

            # 2026-12-18 23:22 新增：B升级——MarkItDown归档/PDF解压限制设置（作用：动态调整0.1.10新增的资源限制；目的：兼容0.1.7无限制行为，适应不同大小文档）
            archive_member_frame = ctk.CTkFrame(general_frame, fg_color="transparent")
            archive_member_frame.pack(fill=tk.X, pady=4)
            ctk.CTkLabel(archive_member_frame, text='文档归档单个成员解压上限(MB):').pack(side=tk.LEFT)
            self.archive_member_limit_mb_var = tk.StringVar(value=str(_ARCHIVE_MEMBER_LIMIT_MB_DEFAULT))
            ctk.CTkEntry(archive_member_frame, textvariable=self.archive_member_limit_mb_var, width=90).pack(side=tk.LEFT, padx=8)
            ctk.CTkLabel(archive_member_frame, text=f'({_ARCHIVE_MEMBER_LIMIT_MB_MIN}~{_ARCHIVE_MEMBER_LIMIT_MB_MAX}，默认{_ARCHIVE_MEMBER_LIMIT_MB_DEFAULT})').pack(side=tk.LEFT)

            archive_total_frame = ctk.CTkFrame(general_frame, fg_color="transparent")
            archive_total_frame.pack(fill=tk.X, pady=4)
            ctk.CTkLabel(archive_total_frame, text='文档归档累计解压上限(MB):').pack(side=tk.LEFT)
            self.archive_total_limit_mb_var = tk.StringVar(value=str(_ARCHIVE_TOTAL_LIMIT_MB_DEFAULT))
            ctk.CTkEntry(archive_total_frame, textvariable=self.archive_total_limit_mb_var, width=90).pack(side=tk.LEFT, padx=8)
            ctk.CTkLabel(archive_total_frame, text=f'({_ARCHIVE_TOTAL_LIMIT_MB_MIN}~{_ARCHIVE_TOTAL_LIMIT_MB_MAX}，默认{_ARCHIVE_TOTAL_LIMIT_MB_DEFAULT}；作用于MarkItDown 0.1.10+的zip/Office/PDF限制)').pack(side=tk.LEFT)

            # 2026-12-18 23:22 新增：RapidOCR开关与外置模型目录设置（作用：启用高精度OCR并指定模型目录；目的：关闭或不可用时自动回退Tesseract）
            rapidocr_frame = ctk.CTkFrame(general_frame, fg_color="transparent")
            rapidocr_frame.pack(fill=tk.X, pady=(8, 2))
            self.rapidocr_enabled_var = tk.BooleanVar(value=False)
            ctk.CTkCheckBox(rapidocr_frame, text='启用 RapidOCR 高精度OCR（关闭或不可用时回退 Tesseract）', variable=self.rapidocr_enabled_var).pack(side=tk.LEFT)

            rapidocr_dir_frame = ctk.CTkFrame(general_frame, fg_color="transparent")
            rapidocr_dir_frame.pack(fill=tk.X, pady=4)
            ctk.CTkLabel(rapidocr_dir_frame, text='RapidOCR模型目录:').pack(side=tk.LEFT)
            self.rapidocr_model_dir_var = tk.StringVar(value=_get_rapidocr_external_model_dir())  # 2026-12-19 01:42 修改：R35——默认回显当前/默认模型目录（作用：文本框启动即显示有效目录；目的：解决未配置时目录框空白的问题）
            ctk.CTkEntry(rapidocr_dir_frame, textvariable=self.rapidocr_model_dir_var, width=430).pack(side=tk.LEFT, padx=8)
            ctk.CTkButton(rapidocr_dir_frame, text='浏览...', width=70, command=self._browse_rapidocr_model_dir).pack(side=tk.LEFT, padx=(0, 6))
            ctk.CTkButton(rapidocr_dir_frame, text='下载地址', width=80, command=self.show_rapidocr_model_help).pack(side=tk.LEFT)
            ctk.CTkLabel(general_frame, text='模型文件：det/cls/rec 三个onnx（点击“下载地址”查看）；留空则使用内置模型或默认外置目录，不会自动联网下载').pack(anchor='w')

            # 2026-12-19 16:00 新增：R54第四批P2-16——日志工具按钮（作用：让用户直接打开日志目录或清除日志；目的：日志可控且便于排查问题）
            log_tools_frame = ctk.CTkFrame(general_frame, fg_color="transparent")
            log_tools_frame.pack(fill=tk.X, pady=(6, 2))
            ctk.CTkButton(log_tools_frame, text='打开日志目录', width=110, command=self._open_log_directory).pack(side=tk.LEFT, padx=(0, 8))
            ctk.CTkButton(log_tools_frame, text='清除日志', width=90, command=self._clear_log_files).pack(side=tk.LEFT)
            ctk.CTkLabel(log_tools_frame, text='日志仅保存在本机 ~/.anytomd_logs（2MB×3自动轮转，敏感信息自动脱敏）', font=('微软雅黑', 10)).pack(side=tk.LEFT, padx=(10, 0))

            # 2026-12-19 11:30 修改：R46方案A——输出相关设置独立分组并补充作用域说明（作用：图片输出策略/文档输出模式/PDF引擎/图片内容识别/版式保真从常规设置移入“输出与智能转换策略”分组；目的：区分常规设置与输出策略，配合置灰联动避免无效组合误解）
            output_group, output_frame = self._ctk_group(self.settings_scroll, '输出与智能转换策略')
            output_group.pack(fill=tk.X, pady=(0, 10))

            self.image_output_policy_var = tk.StringVar(value='仅原位')  # 2026-03-29 13:41:12 修改：新增图片输出策略开关（默认仅原位）
            ctk.CTkLabel(output_frame, text='文末附图方式(仅智能转换；需勾选“提取并保存图片至images文件夹”，可与内嵌并存；整页快照模式不追加):').pack(anchor=tk.W, pady=(0, 2))  # 2026-12-19 11:30 修改：R46方案A——改名为文末附图方式并注明生效条件（作用：说明该策略只是文末附图方式；目的：避免与“保留图像（仅提取图片）”输出模式混淆）  # 2026-12-19 15:46 修改：R51第一批P1-8/P2-14——按P0-1统一收尾更新生效条件说明（作用：提取与内嵌可并存；整页快照不追加附图；目的：说明与实际行为一致）
            image_policy_menu = ctk.CTkOptionMenu(
                output_frame,
                variable=self.image_output_policy_var,
                values=[
                    '仅原位',
                    '仅补缺',
                    '全量附录'
                ],
                width=760
            )
            image_policy_menu.pack(anchor=tk.W, pady=(0, 2))
            self.image_policy_menu = image_policy_menu  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用
            ctk.CTkLabel(output_frame, text='仅原位：不在文末附图；仅补缺：文末补充正文未出现的图；全量附录：文末列出全部图片（仅智能转换下的PDF/Word/PPT生效）').pack(anchor=tk.W)

            self.document_output_mode_var = tk.StringVar(value=DOCUMENT_OUTPUT_MODE_LABELS['smart'])
            mode_save_row = ctk.CTkFrame(output_frame, fg_color="transparent")
            mode_save_row.pack(fill=tk.X, pady=(10, 2))
            mode_left = ctk.CTkFrame(mode_save_row, fg_color="transparent")
            mode_left.pack(side=tk.LEFT, fill=tk.X, expand=True)
            mode_right = ctk.CTkFrame(mode_save_row, fg_color="transparent")
            mode_right.pack(side=tk.RIGHT, padx=(8, 0))

            ctk.CTkLabel(mode_left, text='文档输出模式（总开关；Word/PPT/PDF等文档类生效，Excel始终智能转换）:').pack(anchor=tk.W, pady=(0, 2))  # 2026-12-19 11:30 修改：R46方案A——标签注明为总开关（作用：强调其决定以下智能转换选项是否生效；目的：便于理解层级关系）
            document_mode_cb = ctk.CTkOptionMenu(
                mode_left,
                variable=self.document_output_mode_var,
                values=list(DOCUMENT_OUTPUT_MODE_LABELS.values()),
                width=760
            )
            document_mode_cb.pack(anchor=tk.W)
            self.document_mode_cb = document_mode_cb  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用
            ctk.CTkLabel(mode_left, text='以下“智能转换”相关选项仅在文档输出模式=智能转换时生效，其他模式下自动置灰。').pack(anchor=tk.W, pady=(2, 0))  # 2026-12-19 11:30 新增：R46方案A——作用域提示（作用：告知置灰联动原因；目的：消除无效组合困惑）

            # 2026-09-01 新增：PDF 引擎策略（仅作用于智能转换模式）
            ctk.CTkLabel(mode_left, text='PDF引擎策略(仅PDF智能转换；版式保真为混合/视觉外观时忽略):').pack(anchor=tk.W, pady=(8, 2))  # 2026-12-19 11:30 修改：R46方案A——注明仅PDF且混合/视觉档时忽略（作用：明确实际作用域；目的：避免误以为对所有格式或所有版式档生效）
            self.pdf_engine_strategy_var = tk.StringVar(value=PDF_ENGINE_STRATEGY_DEFAULT)
            pdf_engine_menu = ctk.CTkOptionMenu(
                mode_left,
                variable=self.pdf_engine_strategy_var,
                values=PDF_ENGINE_STRATEGY_LABELS,
                width=760
            )
            pdf_engine_menu.pack(anchor=tk.W)
            self.pdf_engine_menu = pdf_engine_menu  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用

            # 2026-12-19 11:30 修改：R46方案A——书签兜底模式已移入“高级设置”分组（作用：与全局输出选项分离；目的：避免被误认为对所有文件生效）

            # 2026-12-19 10:50 新增：R45需求1——图文混排图片内容识别策略下拉框（作用：设置三档识别策略；目的：默认保留原图不识别，用户可动态切换）
            ctk.CTkLabel(mode_left, text='图文混排图片内容识别策略(仅智能转换；适用于PDF/Word/Excel/HTML等含图输出):').pack(anchor=tk.W, pady=(8, 2))  # 2026-12-19 11:30 修改：R46方案A——注明适用输出范围（作用：说明仅智能转换的含图输出生效；目的：避免与“保留文字（含识别文字）”混淆）
            self.mixed_image_content_mode_var = tk.StringVar(value=MIXED_IMAGE_CONTENT_MODE_LABELS[MIXED_IMAGE_CONTENT_MODE_DEFAULT])
            mixed_image_content_menu = ctk.CTkOptionMenu(
                mode_left,
                variable=self.mixed_image_content_mode_var,
                values=list(MIXED_IMAGE_CONTENT_MODE_LABELS.values()),
                width=760
            )
            mixed_image_content_menu.pack(anchor=tk.W)
            self.mixed_image_content_menu = mixed_image_content_menu  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用

            # 2026-12-19 10:50 新增：R45需求2——版式保真目标优先级下拉框（作用：设置语义保真/混合保真/视觉外观优先；目的：动态选择PDF智能转换布局样式策略）
            ctk.CTkLabel(mode_left, text='版式保真目标优先级(仅PDF智能转换):').pack(anchor=tk.W, pady=(8, 2))  # 2026-12-19 11:30 修改：R46方案A——注明仅PDF智能转换生效（作用：说明Word/HTML/PPT智能转换不受该项影响；目的：避免误解适用范围）
            self.layout_fidelity_var = tk.StringVar(value=LAYOUT_FIDELITY_LABELS[LAYOUT_FIDELITY_DEFAULT])
            layout_fidelity_menu = ctk.CTkOptionMenu(
                mode_left,
                variable=self.layout_fidelity_var,
                values=list(LAYOUT_FIDELITY_LABELS.values()),
                width=760
            )
            layout_fidelity_menu.pack(anchor=tk.W)
            self.layout_fidelity_menu = layout_fidelity_menu  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用

            # 2026-12-19 15:42 新增：R51第一批P1-8/P2-14——输出选项二级依赖与图片三控件语义提示（作用：动态说明置灰原因与控件分工；目的：不改布局结构、不合并控件）
            self.output_option_hint_var = tk.StringVar(value='')
            ctk.CTkLabel(mode_left, textvariable=self.output_option_hint_var, justify=tk.LEFT, wraplength=760).pack(anchor=tk.W, pady=(6, 0))

            ctk.CTkButton(mode_right, text='保存设置', command=self.save_settings, width=110).pack(anchor=tk.N, pady=(14, 0))  # 2026-04-01 19:40:00 修改：降低保存按钮上方留白，使页面更紧凑

            advanced_group, advanced_frame = self._ctk_group(self.settings_scroll, '高级设置')  # 2026-12-18 23:22 修改：B14设置页滚动——父容器改为滚动内容区（作用：高级设置随内容一起滚动；目的：保证按钮可滚动到可见位置）
            advanced_group.pack(fill=tk.X, pady=(0, 10))

            install_frame = ctk.CTkFrame(advanced_frame, fg_color="transparent")
            install_frame.pack(fill=tk.X, pady=5)

            self.markitdown_status_var = tk.StringVar(value='检查中...')
            self.markitdown_status_label = ctk.CTkLabel(install_frame, text=self.markitdown_status_var.get())
            self.markitdown_status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

            # 2026-12-18 21:52 修改：B14方案1+2——原“检查功能完整性”“安装/更新 MarkItDown”两按钮合并为“重新检测转换引擎状态”（本地检测+刷新状态+版本升级提示，升级仅在源码环境手动确认后执行）
            ctk.CTkButton(install_frame, text='重新检测转换引擎状态', command=self.show_features_status).pack(side=tk.LEFT)

            # 2026-12-19 11:30 修改：R46方案A——书签内嵌兜底模式从输出组移入高级设置（作用：仅书签专用解析失败时生效的选项独立放置；目的：避免被误当全局输出选项）
            ctk.CTkLabel(advanced_frame, text='书签HTML内嵌兜底模式（仅书签专用解析失败时生效）:').pack(anchor=tk.W, pady=(8, 2))
            self.bookmark_inline_mode_var = tk.StringVar(value=BOOKMARK_INLINE_MODE_LABELS[BOOKMARK_INLINE_MODE_DEFAULT])
            ctk.CTkOptionMenu(
                advanced_frame,
                variable=self.bookmark_inline_mode_var,
                values=list(BOOKMARK_INLINE_MODE_LABELS.values()),
                width=760
            ).pack(anchor=tk.W)

            # 2026-12-19 11:30 新增：R46方案A——文档输出模式变化时联动置灰/启用智能转换子选项（作用：非智能转换时自动置灰不生效项；目的：避免无效组合产生误解）
            try:
                self.document_output_mode_var.trace_add('write', lambda *_: self._refresh_output_option_states())
                # 2026-12-19 15:42 修改：R51第一批P1-8——版式保真变化时同步刷新PDF引擎策略二级置灰（作用/目的：保证二级联动即时生效）
                self.layout_fidelity_var.trace_add('write', lambda *_: self._refresh_output_option_states())
            except Exception:
                pass
            self._refresh_output_option_states()

            self.load_settings()
            return
        # 2026-12-18 23:22 新增：B14设置页滚动——ttk分支用Canvas+Scrollbar实现垂直滚动（作用：内容超出可视高度时可滚动；目的：避免底部“高级设置/重新检测转换引擎状态”被裁切）
        settings_canvas = tk.Canvas(self.settings_frame, highlightthickness=0)
        settings_vscroll = ttk.Scrollbar(self.settings_frame, orient=tk.VERTICAL, command=settings_canvas.yview)
        settings_canvas.configure(yscrollcommand=settings_vscroll.set)
        settings_vscroll.pack(side=tk.RIGHT, fill=tk.Y)
        settings_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.settings_canvas = settings_canvas
        settings_inner = ttk.Frame(settings_canvas)
        self.settings_content = settings_inner
        self._settings_canvas_window = settings_canvas.create_window((0, 0), window=settings_inner, anchor=tk.NW)
        settings_inner.bind('<Configure>', lambda _e: settings_canvas.configure(scrollregion=settings_canvas.bbox('all')))
        settings_canvas.bind('<Configure>', lambda e: settings_canvas.itemconfigure(self._settings_canvas_window, width=e.width))
        def _on_settings_mousewheel(event):  # 2026-12-18 23:22 新增：设置页鼠标滚轮滚动（作用：滚轮可滚动设置页；目的：提升可用性）
            try:
                settings_canvas.yview_scroll(int(-1 * (event.delta / 120)), 'units')
            except Exception:
                pass
        def _bind_settings_mousewheel(widget):  # 2026-12-18 23:22 新增：递归绑定滚轮事件到设置页所有子控件
            widget.bind('<MouseWheel>', _on_settings_mousewheel, add='+')
            for child in widget.winfo_children():
                _bind_settings_mousewheel(child)

        # 常规设置
        general_frame = ttk.LabelFrame(settings_inner, text='常规设置', padding=10)  # 2026-12-18 23:22 修改：父容器改为滚动内容区（配合设置页滚动）
        general_frame.pack(fill=tk.X, pady=(0, 10))  # 2026-04-01 19:25:00 修改：减少分组间距，使页面更紧凑
        
        # 默认输出文件夹
        default_output_frame = ttk.Frame(general_frame)
        default_output_frame.pack(fill=tk.X, pady=(0, 8))  # 2026-04-01 17:50:00 修改：行间距更协调
        
        ttk.Label(default_output_frame, text='默认输出文件夹:').pack(side=tk.LEFT)
        
        self.default_output_var = tk.StringVar()
        default_output_entry = ttk.Entry(default_output_frame, textvariable=self.default_output_var, width=40)
        default_output_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)  # 2026-04-01 17:50:00 修改：输入区留白更清爽
        
        default_browse_btn = ttk.Button(
            default_output_frame, 
            text='浏览...', 
            command=self.select_default_output_folder
        )
        default_browse_btn.pack(side=tk.LEFT)
        
        # 自动打开输出文件夹
        self.auto_open_folder_var = tk.BooleanVar(value=True)
        auto_open_folder_cb = ttk.Checkbutton(
            general_frame, 
            text='转换完成后自动打开输出文件夹', 
            variable=self.auto_open_folder_var
        )
        auto_open_folder_cb.pack(anchor=tk.W, pady=4)  # 2026-04-01 17:50:00 修改：选项留白更清爽
        
        # 2026-12-18 21:35 删除：B15-②——移除未接线的“转换完成后自动预览结果”勾选框（当前行为即始终自动预览；原码备份见 workfilebak/B15_deleted_dead_settings_backup_20261218.py.txt）

        self.embed_images_var = tk.BooleanVar(value=True)
        embed_images_cb = ttk.Checkbutton(
            general_frame,
            text='输出Markdown内嵌图片(Base64，不依赖images文件夹)',
            variable=self.embed_images_var
        )
        embed_images_cb.pack(anchor=tk.W, pady=4)  # 2026-04-01 17:50:00 修改：选项留白更清爽

        self.enable_path_boundary_var = tk.BooleanVar(value=True)  # 2026-03-29 13:41:12 修改：路径边界安全限制默认开启
        path_boundary_cb = ttk.Checkbutton(
            general_frame,
            text='启用路径边界安全限制（建议保持开启；关闭后允许读取输出目录外资源，存在越界读取风险）',  # 2026-12-18 21:52 修改：B19——标签补充关闭风险提示（不改逻辑）
            variable=self.enable_path_boundary_var
        )
        path_boundary_cb.pack(anchor=tk.W, pady=4)  # 2026-04-01 17:50:00 修改：选项留白更清爽

        # 2026-12-18 21:42 新增：B9完整版——远程图片下载总开关（作用：允许一键禁止下载远程图片；目的：让用户掌控远程图片网络访问）
        self.remote_image_download_enabled_var = tk.BooleanVar(value=_REMOTE_IMAGE_DOWNLOAD_ENABLED_DEFAULT)
        remote_download_cb = ttk.Checkbutton(
            general_frame,
            text='允许下载文档中的远程图片（默认开启，首次遇到时会弹窗确认）',
            variable=self.remote_image_download_enabled_var
        )
        remote_download_cb.pack(anchor=tk.W, pady=4)

        # 2026-12-18 20:54 新增：远程图片单张下载上限设置项（作用：允许调整原10MB硬编码上限；目的：避免限制过严）
        remote_limit_frame = ttk.Frame(general_frame)
        remote_limit_frame.pack(fill=tk.X, pady=4)
        ttk.Label(remote_limit_frame, text='远程图片单张下载上限(MB):').pack(side=tk.LEFT)
        self.remote_image_max_mb_var = tk.StringVar(value=str(_REMOTE_IMAGE_MAX_MB_DEFAULT))
        ttk.Entry(remote_limit_frame, textvariable=self.remote_image_max_mb_var, width=10).pack(side=tk.LEFT, padx=8)
        ttk.Label(remote_limit_frame, text=f'({_REMOTE_IMAGE_MAX_MB_MIN}~{_REMOTE_IMAGE_MAX_MB_MAX}，默认{_REMOTE_IMAGE_MAX_MB_DEFAULT})').pack(side=tk.LEFT)

        # 2026-12-18 21:08 新增：远程图片下载超时设置项（作用：替代固定10秒超时；目的：慢速网络可按需调整）
        remote_timeout_frame = ttk.Frame(general_frame)
        remote_timeout_frame.pack(fill=tk.X, pady=4)
        ttk.Label(remote_timeout_frame, text='远程图片下载超时(秒):').pack(side=tk.LEFT)
        self.remote_image_timeout_var = tk.StringVar(value=str(_REMOTE_IMAGE_TIMEOUT_SEC_DEFAULT))
        ttk.Entry(remote_timeout_frame, textvariable=self.remote_image_timeout_var, width=10).pack(side=tk.LEFT, padx=8)
        ttk.Label(remote_timeout_frame, text=f'({_REMOTE_IMAGE_TIMEOUT_SEC_MIN}~{_REMOTE_IMAGE_TIMEOUT_SEC_MAX}，默认{_REMOTE_IMAGE_TIMEOUT_SEC_DEFAULT})').pack(side=tk.LEFT)

        # 2026-12-19 15:48 新增：R53第三批P0-7——禁止下载内网/私有地址远程图片高级开关（作用：默认关闭保持内网图片下载能力，开启后额外阻断私有网段；回环/链路本地始终阻断）
        self.remote_image_block_private_var = tk.BooleanVar(value=_REMOTE_IMAGE_BLOCK_PRIVATE_DEFAULT)
        remote_block_private_cb = ttk.Checkbutton(
            general_frame,
            text='禁止下载内网/私有地址远程图片（默认关闭；开启后阻断10/172.16/192.168等私网地址；回环/链路本地始终阻断）',
            variable=self.remote_image_block_private_var
        )
        remote_block_private_cb.pack(anchor=tk.W, pady=4)

        # 2026-12-19 15:48 新增：R53第三批P0-6——保版式渲染离线开关（作用：默认关闭保持版式还原能力，开启后渲染时不加载外部网络资源；目的：敏感文档离线渲染）
        self.offline_render_var = tk.BooleanVar(value=_OFFLINE_BROWSER_RENDER_DEFAULT)
        offline_render_cb = ttk.Checkbutton(
            general_frame,
            text='保版式渲染时禁止外部网络资源（离线渲染，默认关闭；开启后远程图片/CSS/字体不加载，版式可能不完整）',
            variable=self.offline_render_var
        )
        offline_render_cb.pack(anchor=tk.W, pady=4)

        # 2026-12-18 21:08 新增：预览直接显示大小阈值设置项（作用：替代固定1MB阈值；目的：允许用户按需调整预览上限）
        preview_limit_frame = ttk.Frame(general_frame)
        preview_limit_frame.pack(fill=tk.X, pady=4)
        ttk.Label(preview_limit_frame, text='预览直接显示上限(MB):').pack(side=tk.LEFT)
        self.preview_display_max_mb_var = tk.StringVar(value=str(_PREVIEW_DISPLAY_MAX_MB_DEFAULT))
        ttk.Entry(preview_limit_frame, textvariable=self.preview_display_max_mb_var, width=10).pack(side=tk.LEFT, padx=8)
        ttk.Label(preview_limit_frame, text=f'({_PREVIEW_DISPLAY_MAX_MB_MIN}~{_PREVIEW_DISPLAY_MAX_MB_MAX}，默认{_PREVIEW_DISPLAY_MAX_MB_DEFAULT}；超过仅提示请在输出目录查看)').pack(side=tk.LEFT)

        # 2026-12-18 23:22 新增：B升级——MarkItDown归档/PDF解压限制设置（作用：动态调整0.1.10新增的资源限制；目的：兼容0.1.7无限制行为，适应不同大小文档）
        archive_member_frame = ttk.Frame(general_frame)
        archive_member_frame.pack(fill=tk.X, pady=4)
        ttk.Label(archive_member_frame, text='文档归档单个成员解压上限(MB):').pack(side=tk.LEFT)
        self.archive_member_limit_mb_var = tk.StringVar(value=str(_ARCHIVE_MEMBER_LIMIT_MB_DEFAULT))
        ttk.Entry(archive_member_frame, textvariable=self.archive_member_limit_mb_var, width=10).pack(side=tk.LEFT, padx=8)
        ttk.Label(archive_member_frame, text=f'({_ARCHIVE_MEMBER_LIMIT_MB_MIN}~{_ARCHIVE_MEMBER_LIMIT_MB_MAX}，默认{_ARCHIVE_MEMBER_LIMIT_MB_DEFAULT})').pack(side=tk.LEFT)

        archive_total_frame = ttk.Frame(general_frame)
        archive_total_frame.pack(fill=tk.X, pady=4)
        ttk.Label(archive_total_frame, text='文档归档累计解压上限(MB):').pack(side=tk.LEFT)
        self.archive_total_limit_mb_var = tk.StringVar(value=str(_ARCHIVE_TOTAL_LIMIT_MB_DEFAULT))
        ttk.Entry(archive_total_frame, textvariable=self.archive_total_limit_mb_var, width=10).pack(side=tk.LEFT, padx=8)
        ttk.Label(archive_total_frame, text=f'({_ARCHIVE_TOTAL_LIMIT_MB_MIN}~{_ARCHIVE_TOTAL_LIMIT_MB_MAX}，默认{_ARCHIVE_TOTAL_LIMIT_MB_DEFAULT}；作用于MarkItDown 0.1.10+的zip/Office/PDF限制)').pack(side=tk.LEFT)

        # 2026-12-18 23:22 新增：RapidOCR开关与外置模型目录设置（作用：启用高精度OCR并指定模型目录；目的：关闭或不可用时自动回退Tesseract）
        rapidocr_frame = ttk.Frame(general_frame)
        rapidocr_frame.pack(fill=tk.X, pady=(8, 2))
        self.rapidocr_enabled_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(rapidocr_frame, text='启用 RapidOCR 高精度OCR（关闭或不可用时回退 Tesseract）', variable=self.rapidocr_enabled_var).pack(side=tk.LEFT)

        rapidocr_dir_frame = ttk.Frame(general_frame)
        rapidocr_dir_frame.pack(fill=tk.X, pady=4)
        ttk.Label(rapidocr_dir_frame, text='RapidOCR模型目录:').pack(side=tk.LEFT)
        self.rapidocr_model_dir_var = tk.StringVar(value=_get_rapidocr_external_model_dir())  # 2026-12-19 01:42 修改：R35——默认回显当前/默认模型目录（作用：文本框启动即显示有效目录；目的：解决未配置时目录框空白的问题）
        ttk.Entry(rapidocr_dir_frame, textvariable=self.rapidocr_model_dir_var, width=60).pack(side=tk.LEFT, padx=8)
        ttk.Button(rapidocr_dir_frame, text='浏览...', width=8, command=self._browse_rapidocr_model_dir).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(rapidocr_dir_frame, text='下载地址', width=10, command=self.show_rapidocr_model_help).pack(side=tk.LEFT)
        ttk.Label(general_frame, text='模型文件：det/cls/rec 三个onnx（点击“下载地址”查看）；留空则使用内置模型或默认外置目录，不会自动联网下载').pack(anchor='w')

        # 2026-12-19 16:00 新增：R54第四批P2-16——日志工具按钮（作用：让用户直接打开日志目录或清除日志；目的：日志可控且便于排查问题）
        log_tools_frame = ttk.Frame(general_frame)
        log_tools_frame.pack(fill=tk.X, pady=(6, 2))
        ttk.Button(log_tools_frame, text='打开日志目录', width=14, command=self._open_log_directory).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(log_tools_frame, text='清除日志', width=10, command=self._clear_log_files).pack(side=tk.LEFT)
        ttk.Label(log_tools_frame, text='日志仅保存在本机 ~/.anytomd_logs（2MB×3自动轮转，敏感信息自动脱敏）').pack(side=tk.LEFT, padx=(10, 0))

        # 2026-12-19 11:30 修改：R46方案A——输出相关设置独立分组并补充作用域说明（作用：将图片输出策略/文档输出模式/PDF引擎/图片内容识别/版式保真移入“输出与智能转换策略”分组；目的：区分常规设置与输出策略，配合置灰联动避免无效组合误解）
        output_frame = ttk.LabelFrame(settings_inner, text='输出与智能转换策略', padding=10)
        output_frame.pack(fill=tk.X, pady=(0, 10))

        self.image_output_policy_var = tk.StringVar(value='仅原位')  # 2026-03-29 13:41:12 修改：新增图片输出策略开关（默认仅原位）
        ttk.Label(output_frame, text='文末附图方式(仅智能转换；需勾选“提取并保存图片至images文件夹”，可与内嵌并存；整页快照模式不追加):').pack(anchor=tk.W, pady=(0, 4))  # 2026-12-19 11:30 修改：R46方案A——改名并注明生效条件（作用：明确该策略只是文末附图方式；目的：避免与“保留图像（仅提取图片）”输出模式混淆）  # 2026-12-19 15:46 修改：R51第一批P1-8/P2-14——按P0-1统一收尾更新生效条件说明（作用/目的：同上）
        image_policy_cb = ttk.Combobox(
            output_frame,
            textvariable=self.image_output_policy_var,
            state='readonly',
            values=[
                '仅原位',
                '仅补缺',
                '全量附录'
            ],
            width=60
        )
        image_policy_cb.pack(anchor=tk.W, pady=(0, 2))
        self.image_policy_cb = image_policy_cb  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用
        ttk.Label(output_frame, text='仅原位：不在文末附图；仅补缺：文末补充正文未出现的图；全量附录：文末列出全部图片（仅智能转换下的PDF/Word/PPT生效）').pack(anchor=tk.W)

        self.document_output_mode_var = tk.StringVar(value=DOCUMENT_OUTPUT_MODE_LABELS['smart'])
        mode_save_row = ttk.Frame(output_frame)
        mode_save_row.pack(fill=tk.X, pady=(10, 4))  # 2026-04-01 17:50:00 修改：分组内留白更清爽
        mode_left = ttk.Frame(mode_save_row)
        mode_left.pack(side=tk.LEFT, fill=tk.X, expand=True)
        mode_right = ttk.Frame(mode_save_row)
        mode_right.pack(side=tk.RIGHT, padx=(8, 0))

        ttk.Label(mode_left, text='文档输出模式（总开关；Word/PPT/PDF等文档类生效，Excel始终智能转换）:').pack(anchor=tk.W, pady=(0, 2))  # 2026-12-19 11:30 修改：R46方案A——标签注明为总开关（作用：强调其决定以下智能转换选项是否生效；目的：便于理解层级关系）
        document_mode_cb = ttk.Combobox(
            mode_left,
            textvariable=self.document_output_mode_var,
            state='readonly',
            values=list(DOCUMENT_OUTPUT_MODE_LABELS.values()),
            width=60
        )
        document_mode_cb.pack(anchor=tk.W)
        self.document_mode_cb = document_mode_cb  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用
        ttk.Label(mode_left, text='以下“智能转换”相关选项仅在文档输出模式=智能转换时生效，其他模式下自动置灰。').pack(anchor=tk.W, pady=(2, 0))  # 2026-12-19 11:30 新增：R46方案A——作用域提示（作用：告知置灰联动原因；目的：消除无效组合困惑）

        # 2026-09-01 新增：PDF 引擎策略（仅作用于智能转换模式）
        ttk.Label(mode_left, text='PDF引擎策略(仅PDF智能转换；版式保真为混合/视觉外观时忽略):').pack(anchor=tk.W, pady=(8, 2))  # 2026-12-19 11:30 修改：R46方案A——注明仅PDF且混合/视觉档时忽略（作用：明确实际作用域；目的：避免误以为对所有格式或所有版式档生效）
        self.pdf_engine_strategy_var = tk.StringVar(value=PDF_ENGINE_STRATEGY_DEFAULT)
        pdf_engine_cb = ttk.Combobox(
            mode_left,
            textvariable=self.pdf_engine_strategy_var,
            state='readonly',
            values=PDF_ENGINE_STRATEGY_LABELS,
            width=60
        )
        pdf_engine_cb.pack(anchor=tk.W)
        self.pdf_engine_cb = pdf_engine_cb  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用

        # 2026-12-19 11:30 修改：R46方案A——书签兜底模式已移入“高级设置”分组（作用：与全局输出选项分离；目的：避免被误认为对所有文件生效）

        # 2026-12-19 10:50 新增：R45需求1——图文混排图片内容识别策略下拉框（作用：设置三档识别策略；目的：默认保留原图不识别，用户可动态切换）
        ttk.Label(mode_left, text='图文混排图片内容识别策略(仅智能转换；适用于PDF/Word/Excel/HTML等含图输出):').pack(anchor=tk.W, pady=(8, 2))  # 2026-12-19 11:30 修改：R46方案A——注明适用输出范围（作用：说明仅智能转换的含图输出生效；目的：避免与“保留文字（含识别文字）”混淆）
        self.mixed_image_content_mode_var = tk.StringVar(value=MIXED_IMAGE_CONTENT_MODE_LABELS[MIXED_IMAGE_CONTENT_MODE_DEFAULT])
        mixed_image_content_cb = ttk.Combobox(
            mode_left,
            textvariable=self.mixed_image_content_mode_var,
            state='readonly',
            values=list(MIXED_IMAGE_CONTENT_MODE_LABELS.values()),
            width=60
        )
        mixed_image_content_cb.pack(anchor=tk.W)
        self.mixed_image_content_cb = mixed_image_content_cb  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用

        # 2026-12-19 10:50 新增：R45需求2——版式保真目标优先级下拉框（作用：设置语义保真/混合保真/视觉外观优先；目的：动态选择PDF智能转换布局样式策略）
        ttk.Label(mode_left, text='版式保真目标优先级(仅PDF智能转换):').pack(anchor=tk.W, pady=(8, 2))  # 2026-12-19 11:30 修改：R46方案A——注明仅PDF智能转换生效（作用：说明Word/HTML/PPT智能转换不受该项影响；目的：避免误解适用范围）
        self.layout_fidelity_var = tk.StringVar(value=LAYOUT_FIDELITY_LABELS[LAYOUT_FIDELITY_DEFAULT])
        layout_fidelity_cb = ttk.Combobox(
            mode_left,
            textvariable=self.layout_fidelity_var,
            state='readonly',
            values=list(LAYOUT_FIDELITY_LABELS.values()),
            width=60
        )
        layout_fidelity_cb.pack(anchor=tk.W)
        self.layout_fidelity_cb = layout_fidelity_cb  # 2026-12-19 11:30 新增：R46方案A——保存控件引用供置灰联动使用

        # 2026-12-19 15:42 新增：R51第一批P1-8/P2-14——输出选项二级依赖与图片三控件语义提示（作用：动态说明置灰原因与控件分工；目的：不改布局结构、不合并控件）
        self.output_option_hint_var = tk.StringVar(value='')
        ttk.Label(mode_left, textvariable=self.output_option_hint_var, justify=tk.LEFT, wraplength=760).pack(anchor=tk.W, pady=(6, 0))
        
        save_settings_btn = ttk.Button(
            mode_right,
            text='保存设置', 
            command=self.save_settings,
            style='Primary.TButton'
        )
        save_settings_btn.pack(anchor=tk.N, pady=(14, 0))  # 2026-04-01 19:40:00 修改：降低保存按钮上方留白，使页面更紧凑
        
        # 高级设置
        advanced_frame = ttk.LabelFrame(settings_inner, text='高级设置', padding=10)  # 2026-12-18 23:22 修改：父容器改为滚动内容区（配合设置页滚动）
        advanced_frame.pack(fill=tk.X, pady=(0, 10))  # 2026-04-01 19:25:00 修改：减少分组间距，使页面更紧凑

        # 2026-12-19 11:30 修改：R46方案A——书签内嵌兜底模式从输出组移入高级设置（作用：仅书签专用解析失败时生效的选项独立放置；目的：避免被误当全局输出选项）
        bookmark_frame = ttk.Frame(advanced_frame)
        bookmark_frame.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(bookmark_frame, text='书签HTML内嵌兜底模式（仅书签专用解析失败时生效）:').pack(anchor=tk.W, pady=(0, 2))
        self.bookmark_inline_mode_var = tk.StringVar(value=BOOKMARK_INLINE_MODE_LABELS[BOOKMARK_INLINE_MODE_DEFAULT])
        bookmark_inline_cb = ttk.Combobox(
            bookmark_frame,
            textvariable=self.bookmark_inline_mode_var,
            state='readonly',
            values=list(BOOKMARK_INLINE_MODE_LABELS.values()),
            width=60
        )
        bookmark_inline_cb.pack(anchor=tk.W)
        
        # 转换引擎状态重新检测按钮（2026-12-18 21:52 B14：原“安装/更新 MarkItDown”按钮已合并移除）
        install_frame = ttk.Frame(advanced_frame)
        install_frame.pack(fill=tk.X, pady=(0, 8))  # 2026-04-01 17:50:00 修改：行间距更协调
        
        self.markitdown_status_var = tk.StringVar(value='检查中...')
        markitdown_status_label = ttk.Label(install_frame, textvariable=self.markitdown_status_var)
        markitdown_status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        # 2026-12-18 21:52 修改：B14方案1+2——原“检查功能完整性”“安装/更新 MarkItDown”两按钮合并为“重新检测转换引擎状态”（本地检测+刷新状态+版本升级提示，升级仅在源码环境手动确认后执行）
        check_features_btn = ttk.Button(
            install_frame,
            text='重新检测转换引擎状态',
            command=self.show_features_status
        )
        check_features_btn.pack(side=tk.LEFT, padx=(0, 8))  # 2026-04-01 17:50:00 修改：按钮间距更统一
        
        # 2026-12-19 11:30 新增：R46方案A——文档输出模式变化时联动置灰/启用智能转换子选项（作用：非智能转换时自动置灰不生效项；目的：避免无效组合产生误解）
        try:
            self.document_output_mode_var.trace_add('write', lambda *_: self._refresh_output_option_states())
            # 2026-12-19 15:42 修改：R51第一批P1-8——版式保真变化时同步刷新PDF引擎策略二级置灰（作用/目的：保证二级联动即时生效）
            self.layout_fidelity_var.trace_add('write', lambda *_: self._refresh_output_option_states())
        except Exception:
            pass
        self._refresh_output_option_states()

        _bind_settings_mousewheel(settings_inner)  # 2026-12-18 23:22 新增：设置页内容创建完成后统一绑定滚轮事件
        # 加载设置
        self.load_settings()

    def create_about_tab(self):
        """创建关于选项卡内容"""
        if self.use_ctk:
            about_content = ctk.CTkFrame(self.about_frame)
            about_content.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

            app_title = ctk.CTkLabel(
                about_content,
            text=f'软件版本 v{APP_VERSION}',  # 2026-09-02 修改：关于页软件版本改为项目自身版本APP_VERSION（原为MarkItDown引擎版本）
            font=('微软雅黑', 15, 'bold')  # 2026-04-01 18:10:00 修改：字号更小一号
            )
            app_title.pack(pady=(0, 10))

            version_label = ctk.CTkLabel(about_content, text=f'{APP_VERSION_DATE} HNZZ', font=('微软雅黑', 10))  # 2026-09-02 修改：版本日期改为APP_VERSION_DATE常量（统一YYYYMMDD）
            version_label.pack()

            description = (
                "AnyToMarkDown 工具用于将各种文档格式转换为 Markdown 格式。\n\n"
                "支持的文件格式包括：\n"
                "• PDF（含文本型/扫描件/版式保持等五种输出模式）\n"
                "• PowerPoint（.ppt/.pptx）\n"
                "• Word（.doc/.docx）\n"
                "• Excel（.xls/.xlsx）：.xlsx 首选 AnyDoc 引擎，.xls 首选 xlrd 直接解析生成 Markdown 表格（均不依赖 pandas；.xls 失败时提示先另存为 .xlsx）\n"
                "• 图片 (EXIF 元数据和 OCR；smart 模式 MarkItDown 返回空时自动回退 OCR)\n"
                "• 音频 (EXIF 元数据和语音转录)\n"
                "• HTML、HTM、MHTML；书签 HTML（Chrome/Netscape 书签层级还原为 Markdown）\n"
                "• 文本格式 (CSV, JSON, XML)\n"
                "• ZIP 文件 (遍历内容)\n\n"
                "增强引擎与关键能力：\n"
                "• PDF 图文混排：矢量图形中的 1~2 字短楷体拟声字放宽方向过滤并保留，同页相邻同字单字楷体旁注合并为一行紧凑引用\n"
                "• AnyDoc 引擎：.xlsx 等 Office 文档首选解析，其他方法均失败时自动兜底，保留标题层级与表格结构（不依赖 pandas）\n"
                "• pdf-inspector 引擎：纯文本型 PDF 的智能识别与高质量 Markdown 输出（设置页可选自动/图文混排优先/pdf-inspector优先）\n"
                "• MarkItDown 0.1.10 引擎：归档单成员/累计解压上限可在设置页动态调整（PDF 输入大小限制随之生效）；DOC/DOCX/PPTX 原位图片以完整 data URI 内嵌保留，不再因归档限制丢失\n"
                "• RapidOCR 3.10.1 可选高精度 OCR：默认关闭，需本地三模型齐全且 SHA256 校验通过；模型缺失或运行异常自动回退 Tesseract（不自动联网下载模型）\n"
                "• RapidOCR 模型管理：设置页回显当前/默认模型目录；“下载地址”窗口提供1个主地址和2个备用地址，支持复制、直接下载（自动校验 SHA256）和全部地址检测，当前模型保存目录随设置动态更新\n"
                "• 产品打包形态：支持全内置单 EXE、内置 RapidOCR 代码+外置模型、外置 RapidOCR 运行库+模型三种模式（详见仓库 docs/打包指南.md）\n\n"
                "本地数据与日志：\n"
                "• 设置保存于本机 ~/.markitdown_gui_settings.json；日志保存于本机 ~/.anytomd_logs/anytomd_app.log（约2MB×最多3份备份自动轮转）\n"
                "• 日志自动脱敏：用户主目录替换为 ~、URL 查询参数与片段移除、超长内容截断；设置页可“打开日志目录”或“清除日志”（仅删除 anytomd_app.log*）\n"
                "• 本程序无遥测与使用统计上报；网络请求仅用于用户主动触发或已确认的功能（如远程图片下载、RapidOCR 模型下载）\n\n"
                "• 本应用基于 Python 和 Tkinter 开发，使用了微软的 MarkItDown 库、Firecrawl AnyDoc、Firecrawl pdf-inspector、RapidOCR 以及其他多个与文档转换相关的库。一并表示感谢！\n"
                "• 仓库文档与更新记录：README.md（安装与使用）、CHANGELOG.md（更新记录）、docs/使用指南.md、docs/打包指南.md、docs/项目结构图清单.md、CONTRIBUTING.md、SECURITY.md\n"
                "本软件为个人开发，产权属于开发者本人（本页所示作者名称为昵称，权利人为昵称对应的实际开发者）。作者许可您一项个人的、可撤销的、不可转让的、非独占地和非商业的合法使用本产品的权利，您不享有本产品的所有权。作者基于本协议对您的授权仅为授权您个人以非商业的目的对于本产品进行使用，任何超出个人使用目的的使用行为都必须另行获得作者本人具体的、单独的、书面的授权，协议未明示授权的其他一切权利仍由我方保留，您在行使该等权利前须另行获得我方的书面许可，同时我方如未行使前述任何权利，并不构成对该权利的放弃。严禁任何单位和个人未经授权将软件（或将项目改头换面）用于营利或非法用途，否则将追究法律责任。本软件为个人开发，开发者不承担任何责任，请用户自行承担使用风险。\n"
                "💖🌹感谢您的使用！欢迎提出宝贵意见！😊 "
            )  # 2026-12-19 02:04 修改：R38——关于页补充DOC/DOCX/PPTX原位图片内嵌保留、RapidOCR模型下载地址窗口增强（主/备地址复制下载检测、SHA256、动态目录）及三种产品打包形态说明（作用：与v0.1.10最新功能一致；目的：让用户准确了解功能与部署形态）  # 2026-12-19 16:00 修改：R54第四批P2-16——关于页补充本地数据与日志说明（作用：明确设置/日志路径、脱敏规则、无遥测与网络触发边界；目的：提升隐私透明度）  # 2026-12-19 16:21 修改：R55——关于页移除遗留开发安装命令并统一双UI文案，补充书签HTML格式与仓库文档索引（作用：双UI文案一致、内容准确；目的：与v0.1.10仓库文档同步）  # 2026-12-20 14:09 修改：R67——关于页同步最新开发进展：补充 Excel .xlsx 首选 AnyDoc / .xls 首选 xlrd（不依赖 pandas、失败提示另存为 .xlsx）、AnyDoc 角色更新与 PDF 短楷体拟声字最小修正说明（作用：关于页与最新转换能力一致；目的：让用户准确了解引擎路由与限制）

            desc_text = ctk.CTkTextbox(
                about_content,
                font=('微软雅黑', 10)
            )
            desc_text.pack(fill=tk.BOTH, expand=True, pady=10)
            desc_text.insert(tk.END, description)
            desc_text.configure(state=tk.DISABLED)

            anytomd_links_frame = ctk.CTkFrame(about_content, fg_color="transparent")
            anytomd_links_frame.pack(fill=tk.X, pady=5)

            ctk.CTkLabel(anytomd_links_frame, text='AnyToMarkDown项目地址：').pack(side=tk.LEFT)
            anytomd_github_link = ctk.CTkLabel(anytomd_links_frame, text='AnyToMarkDown GitHub', text_color='blue')
            anytomd_github_link.pack(side=tk.LEFT, padx=8)
            anytomd_github_link.bind('<Button-1>', lambda e: webbrowser.open_new('https://github.com/yihufree/AnyToMarkdown'))

            links_frame = ctk.CTkFrame(about_content, fg_color="transparent")
            links_frame.pack(fill=tk.X, pady=10)

            ctk.CTkLabel(links_frame, text='MarkItDown 项目地址:').pack(side=tk.LEFT)

            pypi_link = ctk.CTkLabel(links_frame, text='Microsoft markitdown PyPI', text_color='blue')
            pypi_link.pack(side=tk.LEFT, padx=8)
            pypi_link.bind('<Button-1>', lambda e: webbrowser.open_new('https://pypi.org/project/markitdown/'))

            ctk.CTkLabel(links_frame, text='|').pack(side=tk.LEFT, padx=8)

            github_link = ctk.CTkLabel(links_frame, text='Microsoft markitdown GitHub', text_color='blue')
            github_link.pack(side=tk.LEFT, padx=8)
            github_link.bind('<Button-1>', lambda e: webbrowser.open_new('https://github.com/microsoft/markitdown'))
            return
        about_content = ttk.Frame(self.about_frame, padding=16)  # 2026-04-01 19:25:00 修改：减少内容区留白，使页面更紧凑
        about_content.pack(fill=tk.BOTH, expand=True)
        
        # 应用标题
        app_title = ttk.Label(
            about_content, 
            text=f'软件版本 v{APP_VERSION}',  # 2026-09-02 修改：关于页软件版本改为项目自身版本APP_VERSION（原为MarkItDown引擎版本）
            font=('微软雅黑', 15, 'bold')  # 2026-04-01 18:10:00 修改：字号更小一号
        )
        app_title.pack(pady=(0, 10))
        
        # 版本信息
        version_label = ttk.Label(
            about_content, 
            text=f'{APP_VERSION_DATE} HNZZ', # 2026-09-02 修改：版本日期改为APP_VERSION_DATE常量（统一YYYYMMDD）
            font=('微软雅黑', 10)
        )
        version_label.pack()
        
        # 分隔线
        separator = ttk.Separator(about_content, orient=tk.HORIZONTAL)
        separator.pack(fill=tk.X, pady=16)  # 2026-04-01 17:50:00 修改：分隔线留白更克制
        
        # 应用说明
        description = (
            "AnyToMarkDown 工具用于将各种文档格式转换为 Markdown 格式。\n\n"
            "支持的文件格式包括：\n"
            "• PDF（含文本型/扫描件/版式保持等五种输出模式）\n"
            "• PowerPoint（.ppt/.pptx）\n"
            "• Word（.doc/.docx）\n"
            "• Excel（.xls/.xlsx）：.xlsx 首选 AnyDoc 引擎，.xls 首选 xlrd 直接解析生成 Markdown 表格（均不依赖 pandas；.xls 失败时提示先另存为 .xlsx）\n"
            "• 图片 (EXIF 元数据和 OCR；smart 模式 MarkItDown 返回空时自动回退 OCR)\n"
            "• 音频 (EXIF 元数据和语音转录)\n"
            "• HTML、HTM、MHTML；书签 HTML（Chrome/Netscape 书签层级还原为 Markdown）\n"
            "• 文本格式 (CSV, JSON, XML)\n"
            "• ZIP 文件 (遍历内容)\n\n"
            "增强引擎与关键能力：\n"
            "• PDF 图文混排：矢量图形中的 1~2 字短楷体拟声字放宽方向过滤并保留，同页相邻同字单字楷体旁注合并为一行紧凑引用\n"
            "• AnyDoc 引擎：.xlsx 等 Office 文档首选解析，其他方法均失败时自动兜底，保留标题层级与表格结构（不依赖 pandas）\n"
            "• pdf-inspector 引擎：纯文本型 PDF 的智能识别与高质量 Markdown 输出（设置页可选自动/图文混排优先/pdf-inspector优先）\n"
            "• MarkItDown 0.1.10 引擎：归档单成员/累计解压上限可在设置页动态调整（PDF 输入大小限制随之生效）；DOC/DOCX/PPTX 原位图片以完整 data URI 内嵌保留，不再因归档限制丢失\n"
            "• RapidOCR 3.10.1 可选高精度 OCR：默认关闭，需本地三模型齐全且 SHA256 校验通过；模型缺失或运行异常自动回退 Tesseract（不自动联网下载模型）\n"
            "• RapidOCR 模型管理：设置页回显当前/默认模型目录；“下载地址”窗口提供1个主地址和2个备用地址，支持复制、直接下载（自动校验 SHA256）和全部地址检测，当前模型保存目录随设置动态更新\n"
            "• 产品打包形态：支持全内置单 EXE、内置 RapidOCR 代码+外置模型、外置 RapidOCR 运行库+模型三种模式（详见仓库 docs/打包指南.md）\n\n"
            "本地数据与日志：\n"
            "• 设置保存于本机 ~/.markitdown_gui_settings.json；日志保存于本机 ~/.anytomd_logs/anytomd_app.log（约2MB×最多3份备份自动轮转）\n"
            "• 日志自动脱敏：用户主目录替换为 ~、URL 查询参数与片段移除、超长内容截断；设置页可“打开日志目录”或“清除日志”（仅删除 anytomd_app.log*）\n"
            "• 本程序无遥测与使用统计上报；网络请求仅用于用户主动触发或已确认的功能（如远程图片下载、RapidOCR 模型下载）\n\n"
            "• 本应用基于 Python 和 Tkinter 开发，使用了微软的 MarkItDown 库、Firecrawl AnyDoc、Firecrawl pdf-inspector、RapidOCR 以及其他多个与文档转换相关的库。一并表示感谢！\n"
            "• 仓库文档与更新记录：README.md（安装与使用）、CHANGELOG.md（更新记录）、docs/使用指南.md、docs/打包指南.md、docs/项目结构图清单.md、CONTRIBUTING.md、SECURITY.md\n"
            "本软件为个人开发，产权属于开发者本人（本页所示作者名称为昵称，权利人为昵称对应的实际开发者）。作者许可您一项个人的、可撤销的、不可转让的、非独占地和非商业的合法使用本产品的权利，您不享有本产品的所有权。作者基于本协议对您的授权仅为授权您个人以非商业的目的对于本产品进行使用，任何超出个人使用目的的使用行为都必须另行获得作者本人具体的、单独的、书面的授权，协议未明示授权的其他一切权利仍由我方保留，您在行使该等权利前须另行获得我方的书面许可，同时我方如未行使前述任何权利，并不构成对该权利的放弃。严禁任何单位和个人未经授权将软件（或将项目改头换面）用于营利或非法用途，否则将追究法律责任。本软件为个人开发，开发者不承担任何责任，请用户自行承担使用风险。\n"
            "💖🌹感谢您的使用！欢迎提出宝贵意见！😊 "
        )  # 2026-12-19 02:04 修改：R38——关于页补充DOC/DOCX/PPTX原位图片内嵌保留、RapidOCR模型下载地址窗口增强（主/备地址复制下载检测、SHA256、动态目录）及三种产品打包形态说明（作用：与v0.1.10最新功能一致；目的：让用户准确了解功能与部署形态）  # 2026-12-19 16:00 修改：R54第四批P2-16——关于页补充本地数据与日志说明（作用：明确设置/日志路径、脱敏规则、无遥测与网络触发边界；目的：提升隐私透明度）  # 2026-12-19 16:21 修改：R55——关于页移除遗留开发安装命令并统一双UI文案，补充书签HTML格式与仓库文档索引（作用：双UI文案一致、内容准确；目的：与v0.1.10仓库文档同步）  # 2026-12-20 14:09 修改：R67——关于页同步最新开发进展：补充 Excel .xlsx 首选 AnyDoc / .xls 首选 xlrd（不依赖 pandas、失败提示另存为 .xlsx）、AnyDoc 角色更新与 PDF 短楷体拟声字最小修正说明（作用：关于页与最新转换能力一致；目的：让用户准确了解引擎路由与限制）
        
        desc_text = scrolledtext.ScrolledText(
            about_content, 
            wrap=tk.WORD, 
            width=60, 
            height=12, 
            font=('微软雅黑', 10)
        )
        desc_text.pack(fill=tk.BOTH, expand=True, pady=(10, 10))  # 2026-04-01 19:25:00 修改：减少说明区上下留白，使页面更紧凑
        desc_text.insert(tk.END, description)
        desc_text.config(state=tk.DISABLED)
        
        # 本项目GitHub链接
        anytomd_links_frame = ttk.Frame(about_content)
        anytomd_links_frame.pack(fill=tk.X, pady=(8, 6))  # 2026-04-01 17:50:00 修改：链接区留白更协调
        
        ttk.Label(anytomd_links_frame, text='AnyToMarkDown项目地址：').pack(side=tk.LEFT)
        
        anytomd_github_link = ttk.Label(
            anytomd_links_frame,
            text='AnyToMarkDown GitHub',
            foreground='blue',
            cursor='hand2'
        )
        anytomd_github_link.pack(side=tk.LEFT, padx=5)
        anytomd_github_link.bind('<Button-1>', lambda e: webbrowser.open_new('https://github.com/yihufree/AnyToMarkdown'))
        
        links_frame = ttk.Frame(about_content)
        links_frame.pack(fill=tk.X, pady=(10, 0))  # 2026-04-01 17:50:00 修改：底部留白更协调
        
        ttk.Label(links_frame, text='MarkItDown 项目地址:').pack(side=tk.LEFT)
        
        # PyPI 链接
        pypi_link = ttk.Label(
            links_frame, 
            text='Microsoft markitdown PyPI',
            foreground='blue', 
            cursor='hand2'
        )
        pypi_link.pack(side=tk.LEFT, padx=5)
        pypi_link.bind('<Button-1>', lambda e: webbrowser.open_new('https://pypi.org/project/markitdown/'))
        
        ttk.Label(links_frame, text='|').pack(side=tk.LEFT, padx=5)
        
        # GitHub 链接
        github_link = ttk.Label(
            links_frame, 
            text='Microsoft markitdown GitHub',
            foreground='blue', 
            cursor='hand2'
        )
        github_link.pack(side=tk.LEFT, padx=5)
        github_link.bind('<Button-1>', lambda e: webbrowser.open_new('https://github.com/microsoft/markitdown'))

    def create_statusbar(self):
        """创建状态栏"""
        if self.use_ctk:
            self.statusbar = ctk.CTkFrame(self.root)
            self.statusbar.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 0))

            self.status_var = tk.StringVar(value='就绪')
            self.status_label = ctk.CTkLabel(self.statusbar, text=self.status_var.get())
            self.status_label.pack(side=tk.LEFT, padx=12, pady=6)

            self.version_label = ctk.CTkLabel(self.statusbar, text=f'v{APP_VERSION}')  # 2026-09-02 修改：状态栏右下角版本号改为项目自身版本APP_VERSION（原为MarkItDown引擎版本）
            self.version_label.pack(side=tk.RIGHT, padx=12, pady=6)
            return
        self.statusbar = ttk.Frame(self.root, relief=tk.SUNKEN, padding=(10, 4))  # 2026-04-01 19:40:00 修改：状态栏留白再收紧一点，使页面更紧凑
        self.statusbar.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 0))
        
        self.status_var = tk.StringVar(value='就绪')
        status_label = ttk.Label(self.statusbar, textvariable=self.status_var)
        status_label.pack(side=tk.LEFT)
        
        version_label = ttk.Label(self.statusbar, text=f'v{APP_VERSION}')  # 2026-09-02 修改：状态栏右下角版本号改为项目自身版本APP_VERSION（原为MarkItDown引擎版本）
        version_label.pack(side=tk.RIGHT)

    def show_features_status(self):
        """显示功能完整性检查结果"""
        # 2026-12-18 21:52 修改：B14方案1——重新检测时刷新版本/功能信息及状态栏、状态标签（作用：复用为“重新检测转换引擎状态”；目的：检测结果与界面状态实时一致）
        try:
            self.markitdown_info = self.get_markitdown_info()
        except Exception:
            pass
        info = self.markitdown_info if isinstance(getattr(self, 'markitdown_info', None), dict) else {}
        version = info.get('version', '未知')
        features = info.get('features_text', '基本转换')
        status_text = f'已集成 Microsoft MarkItDown v{version} ({features})'
        if hasattr(self, 'markitdown_status_var'):
            try:
                self.markitdown_status_var.set(status_text)
            except Exception:
                pass
        if getattr(self, 'use_ctk', False) and hasattr(self, 'markitdown_status_label'):
            try:
                self.markitdown_status_label.configure(text=status_text)
            except Exception:
                pass
        if hasattr(self, 'status_var'):
            try:
                self.status_var.set(f'转换引擎状态已重新检测：MarkItDown v{version}')
            except Exception:
                pass
        if hasattr(self, 'run_initial_feature_check'):
            try:
                self.run_initial_feature_check()
            except Exception:
                pass
        # 更准确的模块与功能映射关系
        required_modules = {
            'python-docx': {
                'name': 'Word文档支持 (DOCX)',
                'desc': '支持 .docx 格式文档的转换',
                'module': 'docx'
            },
            'docx2python': {
                'name': 'Word文档支持 (DOC)',
                'desc': '通过 docx2python 提供 .doc 格式文档的部分支持',
                'module': 'docx2python'
            },
            'pywin32': {
                'name': 'Word文档转换支持',
                'desc': '通过 win32com 支持 .doc 转 .docx 的自动转换',
                'module': 'win32com'
            },
            'pdfminer.six': {
                'name': 'PDF文档基础支持',
                'desc': '支持 PDF 文档的文本内容提取',
                'module': 'pdfminer'
            },
            'pdf2image': {
                'name': 'PDF图像提取支持',
                'desc': '支持从 PDF 提取图像内容',
                'module': 'pdf2image'
            },
            'Pillow': {
                'name': '图像处理支持',
                'desc': '支持图像处理和格式转换',
                'module': 'PIL'
            },
            'openpyxl': {
                'name': 'Excel文档支持',
                'desc': '支持 .xlsx 格式文档的转换',
                'module': 'openpyxl'
            },
            'python-pptx': {
                'name': 'PowerPoint文档支持',
                'desc': '支持 .pptx 格式文档的转换',
                'module': 'pptx'
            },
            'beautifulsoup4': {
                'name': 'HTML文档支持',
                'desc': '支持HTML文档的解析和转换',
                'module': 'bs4'
            },
            'lxml': {
                'name': 'XML解析支持',
                'desc': '提供高级XML解析能力',
                'module': 'lxml'
            },
            'pytesseract': {
                'name': 'OCR文字识别支持',
                'desc': '支持从图像中提取文字',
                'module': 'pytesseract'
            },
            'pydub': {
                'name': '音频处理支持',
                'desc': '支持音频文件处理',
                'module': 'pydub'
            },
            'SpeechRecognition': {
                'name': '语音识别支持',
                'desc': '支持将语音转录为文本',
                'module': 'speech_recognition'
            },
            'firecrawl-anydoc': {  # 2026-09-01 新增：AnyDoc 兜底引擎
                'name': 'AnyDoc 兜底引擎',
                'desc': 'Office 文档其他方法失败时自动启用（保留标题层级与表格结构）',
                'module': 'anydoc'
            },
            'xlrd': {  # 2026-12-20 13:40 新增：R64——旧版Excel(.xls)直接解析引擎（不依赖pandas）
                'name': 'Excel旧版文档支持 (XLS)',
                'desc': '支持 .xls 格式文档直接生成 Markdown 表格',
                'module': 'xlrd'
            },
            'pdf-inspector': {  # 2026-09-01 新增：pdf-inspector 引擎
                'name': 'pdf-inspector 引擎',
                'desc': '纯文本型 PDF 的智能识别与高质量 Markdown 输出',
                'module': 'pdf_inspector'
            }
        }
        
        # 获取markitdown版本和命令行功能
        version_info = ""
        cmd_features = []
        try:
            module = _get_markitdown()
            version_info = f"MarkItDown 版本: {_get_markitdown_version()}" if module is not None else "MarkItDown 未安装"
            help_text = ""
            try:
                help_process = subprocess.run(
                    ["markitdown", "--help"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                help_text = help_process.stdout + help_process.stderr
            except Exception:
                help_text = ""
            
            # 分析命令行支持的功能
            if "--extract-images" in help_text or "--images" in help_text:
                cmd_features.append("✓ 命令行图像提取支持")
            else:
                cmd_features.append("✗ 命令行图像提取不支持")
                
            if "pdf" in help_text.lower():
                cmd_features.append("✓ 命令行PDF支持")
            else:
                cmd_features.append("✗ 命令行PDF不支持")
                
            if "docx" in help_text.lower():
                cmd_features.append("✓ 命令行DOCX支持")
            else:
                cmd_features.append("✗ 命令行DOCX不支持 (本软件通过API直接支持DOCX，无需命令行)")
                
            # 分析命令行支持的选项
            options = re.findall(r'--([\w-]+)', help_text)
            cmd_features.append(f"可用选项: {', '.join(options)}")
                
        except Exception as e:
            version_info = f"无法获取MarkItDown版本: {str(e)}"
        
        # 验证模块和功能
        status = []
        
        for pkg_name, pkg_info in required_modules.items():
            module_name = pkg_info['module']
            module_display_name = pkg_info['name']
            module_desc = pkg_info['desc']
            
            try:
                # 尝试导入模块
                __import__(module_name)
                
                # 进行更深入的功能检测
                if module_name == 'docx':
                    # 检测python-docx的功能
                    try:
                        import docx
                        docx.Document
                        status.append(f"✓ {module_display_name} - 已完整支持")
                    except Exception:
                        status.append(f"⚠ {module_display_name} - 模块存在但功能受限")
                
                elif module_name == 'win32com':
                    # 检测pywin32的功能
                    try:
                        import win32com.client
                        status.append(f"✓ {module_display_name} - 已完整支持")
                    except Exception:
                        status.append(f"⚠ {module_display_name} - 模块存在但功能受限")
                
                elif module_name == 'pdf2image':
                    # 检测pdf2image功能是否完整
                    try:
                        import pdf2image
                        # 尝试使用核心功能，这会检查poppler依赖是否可用
                        test_success = False
                        try:
                            # 创建一个非常小的PDF样本用于测试
                            with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as pdf_file:
                                pdf_path = pdf_file.name
                                try:
                                    import fitz
                                    doc = fitz.open()
                                    doc.new_page(width=200, height=200)
                                    doc.save(pdf_path)
                                    doc.close()
                                except Exception:
                                    pdf_file.write(b"%PDF-1.0\n%EOF\n")
                        
                            try:
                                pdf2image.pdfinfo_from_path(pdf_path)
                                test_success = True
                            except Exception:
                                poppler_bin = self.find_poppler_bin()
                                if poppler_bin:
                                    pdf2image.pdfinfo_from_path(pdf_path, poppler_path=poppler_bin)
                                    test_success = True
                        except Exception:
                            pass
                        finally:
                            # 清理临时文件
                            try:
                                os.unlink(pdf_path)
                            except:
                                pass
                        
                        if test_success:
                            status.append(f"✓ {module_display_name} - 已完整支持 (包括Poppler)")
                        else:
                            # 再次尝试带有内置poppler路径的测试
                            poppler_path = self.find_poppler_bin()
                            if poppler_path:
                                status.append(f"✓ {module_display_name} - 已完整支持 (使用内置Poppler)")
                            else:
                                status.append(f"⚠ {module_display_name} - 模块存在但缺少Poppler依赖")
                    except Exception:
                        status.append(f"⚠ {module_display_name} - 模块存在但功能受限")
                
                elif module_name == 'pytesseract':
                    # 检测OCR功能
                    try:
                        import pytesseract
                        # 检查tesseract是否可用
                        pytesseract.get_tesseract_version()
                        status.append(f"✓ {module_display_name} - 已完整支持")
                    except Exception:
                        status.append(f"⚠ {module_display_name} - 模块存在但缺少Tesseract OCR")
                
                else:
                    # 一般模块，仅检查导入成功
                    status.append(f"✓ {module_display_name} - 已支持")
                
            except ImportError:
                status.append(f"✗ {module_display_name} - 未支持")
        
        # 文件类型支持检测
        file_type_status = []
        
        # 检测基本文件类型支持
        file_types = {
            '.pdf': '基于pdfminer和pdf2image',
            '.docx': '基于python-docx',
            '.doc': '基于pywin32自动转换',
            '.pptx': '基于python-pptx',
            '.xlsx': '基于AnyDoc引擎（不依赖pandas，2026-12-20更新）',  # 2026-12-20 13:40 修改：R64——.xlsx首选AnyDoc解析，不再依赖pandas
            '.png': '基于PIL',
            '.jpg': '基于PIL',
            '.jpeg': '基于PIL',
            '.html': '基于beautifulsoup4',
            '.htm': '基于beautifulsoup4',
            '.mp3': '基于pydub和SpeechRecognition（转换前需确认上传第三方Google语音识别）',  # 2026-12-18 20:35 修改：N1方案B——功能检测说明如实披露需上传第三方
            '.wav': '基于pydub和SpeechRecognition（转换前需确认上传第三方Google语音识别）',  # 2026-12-18 20:35 修改：N1方案B——功能检测说明如实披露需上传第三方
            '.ppt': '基于AnyDoc兜底引擎(2026-09-01新增)',
            '.xls': '基于xlrd直接解析（失败时提示另存为.xlsx，2026-12-20新增）',  # 2026-12-20 13:40 修改：R64——.xls首选xlrd解析，不再依赖pandas
        }
        
        for ext, desc in file_types.items():
            supported = True
            required_modules = []
            
            # 根据文件类型设置所需模块
            if ext == '.pdf':
                required_modules = ['pdfminer', 'pdf2image']
            elif ext == '.docx':
                required_modules = ['docx']
            elif ext == '.doc':
                required_modules = ['win32com', 'docx2python']
            elif ext == '.pptx':
                required_modules = ['pptx']
            elif ext == '.xlsx':
                required_modules = ['anydoc']  # 2026-12-20 13:40 修改：R64——.xlsx首选AnyDoc引擎（不依赖pandas）
            elif ext in ['.png', '.jpg', '.jpeg']:
                required_modules = ['PIL']
            elif ext in ['.html', '.htm']:
                required_modules = ['bs4', 'lxml']
            elif ext in ['.mp3', '.wav']:
                required_modules = ['pydub', 'speech_recognition']
            elif ext == '.ppt':
                required_modules = ['anydoc']
            elif ext == '.xls':  # 2026-12-20 13:40 修改：R64——.xls首选xlrd直接解析（不依赖pandas）
                required_modules = ['xlrd']
            
            # 检查所需模块是否都存在
            for module in required_modules:
                try:
                    __import__(module)
                except ImportError:
                    supported = False
                    break
            
            if supported:
                file_type_status.append(f"✓ {ext} 文件类型支持 ({desc})")
            else:
                file_type_status.append(f"✗ {ext} 文件类型不完全支持 (缺少依赖)")
        
        # 显示结果（2026-12-18 21:52 修改：B14方案1——复用结果窗口并刷新内容，避免重复开窗）
        result_window, result_text = self._get_features_result_window()
        
        result_text.insert(tk.END, "MarkItDown功能完整性检查结果:\n\n")
        result_text.insert(tk.END, f"{version_info}\n\n")
        
        result_text.insert(tk.END, "命令行工具功能 (注: 本软件通过API直接处理，不依赖命令行受限功能):\n")
        for line in cmd_features:
            result_text.insert(tk.END, line + "\n")
        
        result_text.insert(tk.END, "\n依赖模块状态:\n")
        for line in status:
            result_text.insert(tk.END, line + "\n")
        
        result_text.insert(tk.END, "\n文件类型支持状态:\n")
        for line in file_type_status:
            result_text.insert(tk.END, line + "\n")
        
        # 添加GUI自体功能状态
        result_text.insert(tk.END, "\nGUI功能状态:\n")
        result_text.insert(tk.END, "✓ 单文件转换 - 支持所有文件类型\n")
        result_text.insert(tk.END, "✓ 批量转换 - 支持所有文件类型\n")
        result_text.insert(tk.END, "✓ 图片提取增强 - 通过多种方法支持图片提取\n")
        result_text.insert(tk.END, "✓ 预览功能 - 支持转换后的Markdown预览\n")
        # 2026-09-01 新增：增强引擎功能状态
        try:
            import anydoc
            result_text.insert(tk.END, f"✓ AnyDoc兜底引擎 - 已就绪 (版本 {getattr(anydoc, '__version__', '未知')})\n")
        except Exception:
            result_text.insert(tk.END, "⚠ AnyDoc兜底引擎 - 未安装，Office兜底转换不可用\n")
        try:
            import pdf_inspector
            result_text.insert(tk.END, f"✓ pdf-inspector引擎 - 已就绪 (版本 {getattr(pdf_inspector, '__version__', '未知')})\n")
        except Exception:
            result_text.insert(tk.END, "⚠ pdf-inspector引擎 - 未安装，纯文本PDF引擎策略不可用\n")
        
        # 添加建议
        result_text.insert(tk.END, "\n功能增强建议:\n")
        
        # 检查并提供建议
        suggestions = []
        
        try:
            import pdf2image
            try:
                poppler_path = self.find_poppler_bin()
                if not poppler_path:
                    raise Exception("poppler not found")
            except:
                suggestions.append("- 建议：虽然内置了部分处理，但在某些环境下安装外部Poppler工具可增强PDF图像提取: https://github.com/oschwartz10612/poppler-windows/releases")
        except ImportError:
            suggestions.append("- 安装pdf2image模块以支持PDF图像提取: pip install pdf2image")
        
        try:
            import pytesseract
            try:
                pytesseract.get_tesseract_version()
            except:
                suggestions.append("- 安装Tesseract OCR以支持图像文字识别: https://github.com/UB-Mannheim/tesseract/wiki")
        except ImportError:
            suggestions.append("- 安装pytesseract模块以支持OCR: pip install pytesseract")
        
        # 2026-09-01 新增：增强引擎缺失建议
        try:
            import anydoc
        except ImportError:
            suggestions.append("- 安装AnyDoc兜底引擎以增强Office文档转换: pip install firecrawl-anydoc")
        try:
            import pdf_inspector
        except ImportError:
            suggestions.append("- 安装pdf-inspector引擎以增强纯文本PDF转换: pip install pdf-inspector")
        
        # 添加通用建议
        suggestions.append("- 使用命令 'pip install markitdown[all]' 安装所有依赖")
        suggestions.append("- 确保系统PATH中包含所有必要的外部工具")
        
        for suggestion in suggestions:
            result_text.insert(tk.END, suggestion + "\n")

        # 2026-12-18 21:52 新增：B14方案2——检测后提示建议版本与可复制升级命令（作用：给出明确升级指引；目的：EXE 内只提示，源码环境手动确认后才执行更新）
        current_version = info.get('version', '未知')
        version_state = _compare_markitdown_version(current_version)
        upgrade_cmd = _get_markitdown_upgrade_command()
        frozen = _is_frozen_runtime()
        result_text.insert(tk.END, "\n引擎版本与升级提示:\n")
        result_text.insert(tk.END, f"- 当前 MarkItDown 版本: {current_version}\n")
        result_text.insert(tk.END, f"- 建议版本: {_MARKITDOWN_RECOMMENDED_VERSION}\n")
        result_text.insert(tk.END, f"- 可复制升级命令: {upgrade_cmd}\n")
        if version_state == 'outdated':
            result_text.insert(tk.END, "- 检测结果: 当前版本低于建议版本，可按需升级后重新检测。\n")
        elif version_state == 'ok':
            result_text.insert(tk.END, "- 检测结果: 当前版本不低于建议版本，无需升级。\n")
        else:
            result_text.insert(tk.END, "- 检测结果: 无法解析当前版本号，请人工核对后决定是否升级。\n")
        if frozen:
            result_text.insert(tk.END, "- 说明: 当前为打包 EXE 运行环境，不支持在程序内更新；如需升级请在源码环境执行上述命令后重新打包。\n")
        else:
            result_text.insert(tk.END, "- 说明: 当前为源码运行环境，仅当前版本低于建议版本时可点击下方按钮，手动确认后执行升级。\n")
        if hasattr(self, '_features_upgrade_var'):
            try:
                self._features_upgrade_var.set(upgrade_cmd)
            except Exception:
                pass
        if hasattr(self, '_features_upgrade_btn'):
            try:
                self._features_upgrade_btn.configure(state=('normal' if (version_state == 'outdated' and not frozen) else 'disabled'))
            except Exception:
                pass

        result_text.config(state=tk.DISABLED)

    # 2026-12-18 21:52 新增：B14方案1——复用/创建功能检测结果窗口及升级命令操作栏
    def _get_features_result_window(self):
        """获取功能检测结果窗口（已存在则清空复用，不重复新建）"""
        result_window = getattr(self, '_features_result_window', None)
        if result_window is not None:
            try:
                if bool(result_window.winfo_exists()):
                    result_text = getattr(self, '_features_result_text', None)
                    if result_text is not None:
                        result_text.config(state=tk.NORMAL)
                        result_text.delete(1.0, tk.END)
                        result_window.deiconify()
                        result_window.lift()
                        result_window.focus_set()
                        return result_window, result_text
            except Exception:
                pass
        result_window = tk.Toplevel(self.root)
        result_window.title('功能完整性检查 / 转换引擎状态')
        result_window.geometry('600x640')

        action_frame = tk.Frame(result_window)
        action_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 10))
        upgrade_var = tk.StringVar(value=_get_markitdown_upgrade_command())
        upgrade_entry = tk.Entry(action_frame, textvariable=upgrade_var, state='readonly')
        upgrade_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        copy_btn = tk.Button(action_frame, text='复制升级命令', command=self._copy_markitdown_upgrade_command)
        copy_btn.pack(side=tk.LEFT, padx=(6, 0))
        upgrade_btn = tk.Button(action_frame, text='执行升级（源码环境，需确认）', command=self._run_markitdown_upgrade)
        upgrade_btn.pack(side=tk.LEFT, padx=(6, 0))

        result_text = scrolledtext.ScrolledText(
            result_window,
            wrap=tk.WORD,
            font=('微软雅黑', 10)
        )
        result_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        self._features_result_window = result_window
        self._features_result_text = result_text
        self._features_upgrade_var = upgrade_var
        self._features_upgrade_btn = upgrade_btn
        return result_window, result_text

    # 2026-12-18 21:52 新增：B14方案2——复制升级命令到剪贴板
    def _copy_markitdown_upgrade_command(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(_get_markitdown_upgrade_command())
            if hasattr(self, 'status_var'):
                self.status_var.set('升级命令已复制到剪贴板')
        except Exception as e:
            messagebox.showerror('复制失败', f'复制升级命令时出错:\n{str(e)}')

    # 2026-12-18 21:52 新增：B14方案2——仅源码环境且经用户手动确认后执行 MarkItDown 升级
    def _run_markitdown_upgrade(self):
        if _is_frozen_runtime():
            messagebox.showinfo('提示', '当前为打包 EXE 运行环境，不支持在程序内更新。\n请按检测结果中的升级命令在源码环境手动升级后重新打包。')
            return
        if getattr(self, '_markitdown_upgrade_in_progress', False):
            messagebox.showinfo('提示', 'MarkItDown 升级正在进行中，请稍候...')
            return
        cmd = [sys.executable, '-m', 'pip', 'install', '--upgrade', 'markitdown[all]']
        confirm = messagebox.askyesno(
            '确认升级 MarkItDown',
            '即将联网执行以下命令升级 MarkItDown 及其全部依赖：\n\n'
            + subprocess.list2cmdline(cmd)
            + '\n\n注意：升级会修改当前 Python 环境并可能引入不兼容；升级完成后需重新启动本程序并重新检测。\n是否继续？'
        )
        if not confirm:
            return
        self._markitdown_upgrade_in_progress = True
        if hasattr(self, 'status_var'):
            try:
                self.status_var.set('正在升级 MarkItDown，请稍候...')
            except Exception:
                pass
        threading.Thread(target=self._markitdown_upgrade_worker, args=(cmd,), daemon=True).start()

    # 2026-12-18 21:52 新增：B14方案2——升级命令工作线程（避免阻塞界面；完成后回主线程提示）
    def _markitdown_upgrade_worker(self, cmd):
        ok = False
        tail = ''
        try:
            creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=_MARKITDOWN_CLI_TIMEOUT,
                creationflags=creationflags
            )
            ok = (proc.returncode == 0)
            tail = ((proc.stdout or '') + '\n' + (proc.stderr or '')).strip()
        except Exception as e:
            ok = False
            tail = str(e)
        self._markitdown_upgrade_in_progress = False

        def notify():
            if ok:
                messagebox.showinfo('升级完成', 'MarkItDown 升级命令执行成功。\n请重新启动本程序后再次点击“重新检测转换引擎状态”。')
                if hasattr(self, 'status_var'):
                    try:
                        self.status_var.set('MarkItDown 升级命令执行完成，请重启后重新检测')
                    except Exception:
                        pass
            else:
                messagebox.showwarning('升级失败', 'MarkItDown 升级命令执行失败（可能为网络/权限/环境限制）。\n' + tail[-800:])
                if hasattr(self, 'status_var'):
                    try:
                        self.status_var.set('MarkItDown 升级失败')
                    except Exception:
                        pass
        try:
            if hasattr(self, 'root') and hasattr(self.root, 'after'):
                self.root.after(0, notify)
            else:
                notify()
        except Exception:
            pass

    # 2026-12-18 21:52 删除：B14方案1——移除占位方法 install_markitdown（原按钮仅提示“已包含所需组件”；升级能力改由检测结果的升级命令手动执行）

    def select_input_file(self):
        """选择输入文件"""
        file_path = filedialog.askopenfilename(
            title='选择要转换的文件',
            filetypes=self.file_types
        )
        
        if file_path:
            self.input_path_var.set(file_path)
            self.current_file = file_path
            
            # 如果没有设置输出文件夹，则使用默认输出文件夹或输入文件所在文件夹
            if not self.output_path_var.get():
                if self.default_output_var.get():
                    self.output_path_var.set(self.default_output_var.get())
                else:
                    self.output_path_var.set(os.path.dirname(file_path))
            
            self.status_var.set(f'已选择文件: {os.path.basename(file_path)}')

    def select_output_folder(self):
        """选择输出文件夹"""
        folder_path = filedialog.askdirectory(title='选择输出文件夹')
        
        if folder_path:
            self.output_path_var.set(folder_path)
            self.output_folder = folder_path
            self.status_var.set(f'输出文件夹: {folder_path}')

    def select_batch_output_folder(self):
        """选择批量转换的输出文件夹"""
        folder_path = filedialog.askdirectory(title='选择批量转换输出文件夹')
        
        if folder_path:
            self.batch_output_var.set(folder_path)
            self.status_var.set(f'批量转换输出文件夹: {folder_path}')

    def select_default_output_folder(self):
        """选择默认输出文件夹"""
        folder_path = filedialog.askdirectory(title='选择默认输出文件夹')
        
        if folder_path:
            self.default_output_var.set(folder_path)
            self.status_var.set(f'默认输出文件夹: {folder_path}')

    def add_batch_files(self):
        """添加批量转换文件"""
        file_paths = filedialog.askopenfilenames(
            title='选择要批量转换的文件',
            filetypes=self.file_types
        )
        
        if file_paths:
            for file_path in file_paths:
                if file_path not in self.batch_files:
                    self.batch_files.append(file_path)
                    self.files_listbox.insert(tk.END, os.path.basename(file_path))
            
            self.status_var.set(f'已添加 {len(file_paths)} 个文件到批量转换列表')

    def add_folder_files(self):
        """添加文件夹中的所有支持文件"""
        folder_path = filedialog.askdirectory(title='选择包含要转换文件的文件夹')
        
        if not folder_path:
            return
        
        # 获取所有支持的文件扩展名
        extensions = []
        for _, ext_list in self.file_types[1:]:  # 跳过第一个"所有支持的文件"
            extensions.extend(ext_list.split(';'))
        
        # 去掉 * 号
        extensions = [ext[1:] for ext in extensions]
        
        added_count = 0
        
        for root, _, files in os.walk(folder_path):
            for file in files:
                file_ext = os.path.splitext(file)[1].lower()
                if file_ext in extensions:
                    file_path = os.path.join(root, file)
                    if file_path not in self.batch_files:
                        self.batch_files.append(file_path)
                        self.files_listbox.insert(tk.END, os.path.basename(file))
                        added_count += 1
        
        self.status_var.set(f'已从文件夹添加 {added_count} 个文件到批量转换列表')

    def remove_selected_files(self):
        """移除选中的文件"""
        selected_indices = self.files_listbox.curselection()
        
        if not selected_indices:
            return
        
        # 从后往前删除，避免索引变化
        for i in sorted(selected_indices, reverse=True):
            del self.batch_files[i]
            self.files_listbox.delete(i)
        
        self.status_var.set(f'已移除 {len(selected_indices)} 个文件')

    def clear_file_list(self):
        """清空文件列表"""
        self.batch_files = []
        self.files_listbox.delete(0, tk.END)
        self.status_var.set('已清空文件列表')

    def _confirm_audio_upload(self):
        """N1方案B：音频转换前弹窗告知将上传至第三方 Google 语音识别，默认拒绝、每次确认"""
        # 2026-12-18 20:35 新增：确认框默认“否”，取消则不转换、不联网；异常情况一律视为拒绝
        try:
            return bool(messagebox.askyesno(
                '音频转换需上传至第三方服务',
                '转换音频文件（.mp3/.wav）时，本工具会将音频内容上传至第三方 Google 语音识别服务进行联网转写。\n\n'
                '请确认音频不含敏感信息并同意上传；离线环境或不同意上传时请选择“否”。\n\n'
                '是否确认上传并继续转换？（默认“否”：不转换该音频，不发起任何联网请求）',
                default=messagebox.NO,
                icon='warning'
            ))
        except Exception:
            return False  # 2026-12-18 20:35 修改：弹窗异常一律按拒绝处理

    def _ensure_conversion_state(self):  # 2026-12-19 17:10 新增：R52第二批P0-2/P1-13——延迟初始化转换状态（作用：兼容__init__早期调用与测试__new__构造；目的：保证锁/取消事件/快照字段始终存在）
        if not hasattr(self, '_conversion_state_lock'):
            self._conversion_state_lock = threading.Lock()
        if not hasattr(self, '_conversion_cancel_event'):
            self._conversion_cancel_event = threading.Event()
        if not hasattr(self, '_temp_resources_lock'):
            self._temp_resources_lock = threading.Lock()
        if not hasattr(self, '_active_conversion_task_id'):
            self._active_conversion_task_id = 0
        if not hasattr(self, '_active_conversion_thread'):
            self._active_conversion_thread = None
        if not hasattr(self, '_active_snapshot'):
            self._active_snapshot = None
        if not hasattr(self, '_snapshot_var_originals'):
            self._snapshot_var_originals = {}
        if not hasattr(self, '_conversion_ui_widgets'):
            self._conversion_ui_widgets = []
        if not hasattr(self, '_last_mode_failure_reason'):
            self._last_mode_failure_reason = None
        # 2026-12-19 15:40 新增：R52第二批P1-11——初始化过程提示列表与当前是否批量标记（作用/目的：记录静默回退/模式失败原因并在结果中可见，兼容__new__构造）
        if not hasattr(self, '_conversion_notices'):
            self._conversion_notices = []
        if not hasattr(self, '_current_conversion_is_batch'):
            self._current_conversion_is_batch = False

    def _register_conversion_ui_widget(self, widget, normal_state='normal'):  # 2026-12-19 17:10 新增：R52第二批P0-2——登记转换期间需禁用的界面控件（作用：转换中锁定输入/批量列表操作/设置入口；目的：避免与运行中任务冲突）
        if widget is None:
            return widget
        if not hasattr(self, '_conversion_ui_widgets') or self._conversion_ui_widgets is None:
            self._conversion_ui_widgets = []
        try:
            self._conversion_ui_widgets.append((widget, normal_state))
        except Exception:
            pass
        return widget

    def _set_conversion_controls_busy(self, busy):  # 2026-12-19 17:10 新增：R52第二批P0-2——统一禁用/恢复转换相关控件（作用：转换中禁用入口并启用取消按钮；目的：避免并发启动与列表被修改）
        widgets = list(getattr(self, '_conversion_ui_widgets', []) or [])
        for item in widgets:
            try:
                if isinstance(item, tuple) and len(item) == 2:
                    widget, normal_state = item
                else:
                    widget, normal_state = item, 'normal'
                if widget is None:
                    continue
                state = 'disabled' if busy else normal_state
                try:
                    widget.configure(state=state)
                except Exception:
                    try:
                        widget.configure(state=tk.DISABLED if busy else tk.NORMAL)
                    except Exception:
                        pass
            except Exception:
                pass
        for cancel_name in ('cancel_conversion_btn', 'batch_cancel_btn'):
            btn = getattr(self, cancel_name, None)
            if btn is not None:
                try:
                    self._set_widget_enabled(btn, busy)
                except Exception:
                    pass
        if not busy:
            for widget_name in ('convert_btn', 'preview_btn', 'batch_convert_btn'):
                widget = getattr(self, widget_name, None)
                if widget is not None:
                    try:
                        self._set_widget_enabled(widget, True)
                    except Exception:
                        pass

    def _snapshot_conversion_settings(self, input_file=None, output_folder=None, is_batch=False, audio_confirmed=False):  # 2026-12-19 17:10 新增：R52第二批P0-2/P1-13——主线程冻结启动配置（作用：启动瞬间读取并保存全部相关设置；目的：转换全程按启动配置执行，不受后续界面修改影响）
        self._ensure_conversion_state()
        snapshot = {
            'task_id': 0,
            'is_batch': bool(is_batch),
            'input_file': input_file,
            'output_folder': output_folder,
            'input_files': list(getattr(self, 'batch_files', []) or []),
            'audio_upload_confirmed': bool(audio_confirmed),
        }
        for name in _CONVERSION_SNAPSHOT_VAR_NAMES:
            var_obj = getattr(self, name, None)
            if var_obj is None:
                continue
            try:
                snapshot[name] = var_obj.get()
            except Exception:
                pass
        return snapshot

    def _install_snapshot_proxies(self, snapshot):  # 2026-12-19 17:10 新增：R52第二批P1-13——把实例上的Tk变量替换为快照代理（作用：worker及内部/锁定函数读取变量均拿到冻结值；目的：不触碰Tk变量且不改动锁定区函数代码）
        self._restore_snapshot_proxies()
        originals = {}
        for name in _CONVERSION_SNAPSHOT_VAR_NAMES:
            var_obj = getattr(self, name, None)
            if var_obj is None or isinstance(var_obj, _SnapshotVarProxy):
                continue
            if isinstance(snapshot, dict) and name in snapshot:
                value = snapshot.get(name)
            else:
                try:
                    value = var_obj.get()
                except Exception:
                    continue
            originals[name] = var_obj
            try:
                setattr(self, name, _SnapshotVarProxy(var_obj, value))
            except Exception:
                originals.pop(name, None)
        self._snapshot_var_originals = originals

    def _restore_snapshot_proxies(self):  # 2026-12-19 17:10 新增：R52第二批P1-13——恢复原始Tk变量（作用：转换结束后界面变量恢复可正常读写；目的：保证后续操作使用最新界面设置）
        originals = getattr(self, '_snapshot_var_originals', None) or {}
        for name, var_obj in list(originals.items()):
            try:
                setattr(self, name, var_obj)
            except Exception:
                pass
        self._snapshot_var_originals = {}

    def _try_begin_conversion(self, snapshot):  # 2026-12-19 17:10 新增：R52第二批P0-2——原子占位（作用：锁内检查并置位转换状态、生成任务ID、安装快照代理；目的：消除检查与启动之间竞态，快速连点只启动一个任务）
        self._ensure_conversion_state()
        if not isinstance(snapshot, dict):
            snapshot = {}
        with self._conversion_state_lock:
            if getattr(self, 'conversion_in_progress', False):
                return 0
            self.conversion_in_progress = True
            self._active_conversion_task_id = int(getattr(self, '_active_conversion_task_id', 0) or 0) + 1
            task_id = self._active_conversion_task_id
            snapshot['task_id'] = task_id
            self._active_snapshot = snapshot
            self._audio_upload_confirmed = bool(snapshot.get('audio_upload_confirmed', False))
            try:
                self._conversion_cancel_event.clear()
            except Exception:
                pass
            self._install_snapshot_proxies(snapshot)
        try:
            self._set_conversion_controls_busy(True)
        except Exception:
            pass
        return task_id

    def _build_worker_snapshot_fallback(self, is_batch=False):  # 2026-12-19 17:10 新增：R52第二批P1-13——直接调用工作函数（无启动快照）的兼容快照（作用：保持回归测试/旧内部调用兼容；目的：生产启动路径始终走主线程快照）
        self._ensure_conversion_state()
        input_file = None
        output_folder = None
        try:
            if is_batch:
                if hasattr(self, 'batch_output_var'):
                    output_folder = self.batch_output_var.get()
            else:
                if hasattr(self, 'input_path_var'):
                    input_file = self.input_path_var.get()
                if hasattr(self, 'output_path_var'):
                    output_folder = self.output_path_var.get()
        except Exception:
            pass
        snapshot = self._snapshot_conversion_settings(
            input_file=input_file,
            output_folder=output_folder,
            is_batch=is_batch,
            audio_confirmed=bool(getattr(self, '_audio_upload_confirmed', False)),
        )
        snapshot['task_id'] = 0
        return snapshot

    def _is_conversion_cancelled(self):  # 2026-12-19 17:10 新增：R52第二批P0-2——读取协作式取消标志
        event = getattr(self, '_conversion_cancel_event', None)
        try:
            return bool(event is not None and event.is_set())
        except Exception:
            return False

    def cancel_conversion(self):  # 2026-12-19 17:10 新增：R52第二批P0-2——取消当前转换（作用：置位取消事件并在界面/批量状态提示；目的：长任务可在安全检查点中止）
        if not getattr(self, 'conversion_in_progress', False):
            return
        event = getattr(self, '_conversion_cancel_event', None)
        if event is None:
            return
        try:
            event.set()
        except Exception:
            return
        try:
            is_batch = bool((getattr(self, '_active_snapshot', None) or {}).get('is_batch'))
            if is_batch:
                self.root.after(0, lambda: self._update_ui(status='正在取消批量转换...', is_batch=True))
            else:
                self._update_ui(status='正在取消转换...')
        except Exception:
            pass

    def _finish_conversion_task(self, task_id=None, is_batch=False):  # 2026-12-19 17:10 新增：R52第二批P0-2/P1-13——统一收尾（作用：主线程还原快照代理、复位互斥/音频确认/控件/进度并清理临时资源；目的：取代worker直接操作Tk与共享状态）
        self._ensure_conversion_state()

        def finalize():
            with self._conversion_state_lock:
                if task_id and getattr(self, '_active_conversion_task_id', 0) and task_id != self._active_conversion_task_id:
                    return
                self._restore_snapshot_proxies()
                self._active_snapshot = None
                self._active_conversion_thread = None
                self.conversion_in_progress = False
                self._audio_upload_confirmed = False
                try:
                    self._conversion_cancel_event.clear()
                except Exception:
                    pass
            try:
                self._set_conversion_controls_busy(False)
            except Exception:
                pass
            try:
                if hasattr(self, '_refresh_output_option_states'):
                    self._refresh_output_option_states()
            except Exception:
                pass
            for widget_name in ('convert_btn', 'preview_btn', 'batch_convert_btn'):
                widget = getattr(self, widget_name, None)
                if widget is not None:
                    try:
                        self._set_widget_enabled(widget, True)
                    except Exception:
                        pass

            def reset_progress():
                try:
                    if is_batch:
                        progress_widget = getattr(self, 'batch_progress', None)
                        if progress_widget is not None:
                            self._set_progress_percent(progress_widget, 0)
                        status_var = getattr(self, 'batch_status_var', None)
                        if status_var is not None:
                            status_text = status_var.get()
                            if status_text.startswith('成功完成') or '批量转换完成' in status_text or status_text.startswith('已取消'):
                                status_var.set('准备就绪')
                                if getattr(self, 'use_ctk', False) and hasattr(self, 'batch_status_label'):
                                    self.batch_status_label.configure(text=status_var.get())
                    else:
                        progress_widget = getattr(self, 'progress', None)
                        if progress_widget is not None:
                            self._set_progress_percent(progress_widget, 0)
                        status_var = getattr(self, 'status_var', None)
                        if status_var is not None and status_var.get() in ['转换完成', '转换成功', '已取消转换']:
                            self._update_ui(status='就绪')
                except Exception:
                    pass

            try:
                self.root.after(5000 if is_batch else 3000, reset_progress)
            except Exception:
                pass
            try:
                self._cleanup_temp_resources()
            except Exception:
                pass

        try:
            self.root.after(0, finalize)
        except Exception:
            finalize()

    def start_conversion(self):
        """开始单文件转换"""
        self._ensure_conversion_state()  # 2026-12-19 17:10 修改：R52第二批P0-2——确保并发状态字段存在（作用/目的：兼容早期构造与测试）
        if self.conversion_in_progress:
            messagebox.showinfo('提示', '转换正在进行中，请等待完成')
            return
        
        input_file = self.input_path_var.get()
        output_folder = self.output_path_var.get()
        
        if not input_file:
            messagebox.showwarning('警告', '请选择要转换的文件')
            return
        
        if not output_folder:
            messagebox.showwarning('警告', '请选择输出文件夹')
            return
        
        if not os.path.exists(input_file):
            messagebox.showerror('错误', '输入文件不存在')
            return
        
        # 2026-12-18 20:35 修改：N1方案B——单文件音频转换前必须明确确认上传第三方，默认拒绝（主线程弹窗，未确认直接终止）
        # 2026-12-19 17:10 修改：R52第二批P0-2——音频确认阶段改用局部变量（作用：避免在校验阶段提前污染正在运行任务的共享确认状态；目的：仅启动成功后由原子占位写入_audio_upload_confirmed）
        audio_confirmed = False
        if os.path.splitext(input_file)[1].lower() in _AUDIO_FILE_EXTENSIONS:
            if not self._confirm_audio_upload():
                messagebox.showinfo('已取消', '未确认上传至第三方语音识别服务，已取消该音频文件的转换（未发起任何联网请求）。')
                self.status_var.set('已取消音频转换（未确认上传第三方）')
                return
            audio_confirmed = True
        
        if not os.path.exists(output_folder):
            try:
                os.makedirs(output_folder)
            except Exception as e:
                messagebox.showerror('错误', f'创建输出文件夹失败: {str(e)}')
                return

        # 以下为新添加文件覆盖检验
        # ... existing code ...
        output_filename = os.path.splitext(os.path.basename(input_file))[0] + '.md'
        output_path = os.path.join(output_folder, output_filename)
        
        # 新增覆盖校验
        if os.path.exists(output_path):
            # 2026-12-18 21:01 修改：B11——覆盖确认文案补充说明images同名图片资源一并覆盖（作用：避免静默覆盖图片资源；目的：让用户在覆盖前知情）
            # 2026-12-19 17:50 修改：R52第二批P1-9阶段一——覆盖确认文案补充“旧图不自动删除”说明（作用/目的：避免用户误以为覆盖会清理未被引用的旧图片，防止误删预期落空）
            response = messagebox.askyesno("文件存在", f"{output_path} 已存在，是否覆盖？\n（如存在 images 目录，其中的同名图片资源将一并覆盖；旧 images 中未被新结果引用的图片不会自动删除，以避免误删）")
            if not response:
                self.status_var.set("用户取消覆盖操作")
                return
        # ... existing code ...        
        # 新添加文件覆盖检验结束

        # 2026-12-19 17:10 修改：R52第二批P0-2/P1-13——启动前主线程冻结配置并原子占位，再传入快照启动工作线程（作用：消除启动竞态并保证worker不读Tk变量；目的：快速连点只启动一个任务、转换中改界面不影响本任务）
        snapshot = self._snapshot_conversion_settings(
            input_file=input_file,
            output_folder=output_folder,
            is_batch=False,
            audio_confirmed=audio_confirmed
        )
        task_id = self._try_begin_conversion(snapshot)
        if not task_id:
            messagebox.showinfo('提示', '转换正在进行中，请等待完成')
            return
        # 在新线程中启动转换
        thread = threading.Thread(target=self.convert_file, kwargs={'snapshot': snapshot}, daemon=True)
        try:
            self._active_conversion_thread = thread
            thread.start()
        except Exception as e:
            self._finish_conversion_task(task_id=task_id, is_batch=False)
            messagebox.showerror('错误', f'启动转换线程失败: {str(e)}')

    def handle_doc_file(self, doc_file):
        """将.doc文件转换为.docx格式"""
        try:
            # 显示转换提示
            self._update_ui(status='正在转换 DOC 到 DOCX...')
            
            # 生成输出路径
            # 2026-12-18 20:46 修改：B1——中间 .docx 改写到 %TEMP% 临时文件并登记清理，不再写在源文件同目录、不覆盖源目录同名 .docx
            temp_docx = tempfile.NamedTemporaryFile(prefix='anytomd_doc_', suffix='.docx', delete=False)
            temp_docx.close()
            docx_file = temp_docx.name
            self._register_temp_file(docx_file)
            
            # 使用更健壮的方法转换文件
            import win32com.client
            import pythoncom
            
            # 初始化COM环境
            pythoncom.CoInitialize()
            
            word = None
            doc = None
            try:
                # 创建Word应用实例
                word = win32com.client.DispatchEx("Word.Application")  # 2026-12-18 20:46 修改：B1——改用 DispatchEx 创建独立实例，避免附着用户已打开的 Word 会话
                word.Visible = False
                word.DisplayAlerts = 0  # 2026-12-18 20:46 修改：B1——关闭Word交互弹窗，避免转换被提示框阻塞
                self._apply_office_automation_security(word, is_word=True)  # 2026-12-19 15:48 新增：R53第三批P0-6——禁用宏、不更新打开时外部链接（作用/目的：降低.doc转.docx时恶意文档风险，容错不阻断转换）
                
                # 尝试打开文档
                doc = self._open_word_com_document(word, os.path.abspath(doc_file))  # 2026-12-19 15:48 修改：R53第三批P0-6——只读且不加入最近文件/不弹转换确认（作用：避免最近文件泄露，参数不支持时回退原方式）
                
                # 保存为.docx
                doc.SaveAs2(docx_file, FileFormat=16)  # 16 代表 .docx 格式
                
                self._update_ui(status='DOC 到 DOCX 转换成功')
                return docx_file
            except Exception as e:
                # 捕获并记录详细错误
                import traceback
                error_details = traceback.format_exc()
                print(f"DOC转换为DOCX详细错误:\n{error_details}")
                
                # 尝试使用备用方法
                return self.handle_doc_file_alternative(doc_file, docx_file)  # 2026-12-18 20:46 修改：B1——沿用同一临时目标路径，避免备用方法写源目录
            finally:
                # 确保关闭文档和应用，防止进程残留
                try:
                    if doc:
                        doc.Close(SaveChanges=False)
                except:
                    pass
                try:
                    if word:
                        word.Quit()
                except:
                    pass
                # 释放COM资源
                pythoncom.CoUninitialize()
        
        except Exception as e:
            print(f'DOC转换为DOCX失败: {str(e)}')
            return doc_file  # 如果转换失败，返回原始文件

    def handle_doc_file_alternative(self, doc_file, docx_file=None):  # 2026-12-18 20:46 修改：B1——支持传入临时目标路径，缺省时自建临时文件（不写源目录）
        """DOC转DOCX的备用方法，使用python-docx"""
        try:
            self._update_ui(status='尝试备用DOC转换方法...')
            
            # 使用python-docx库
            try:
                import docx
                # 生成输出路径
                if not docx_file:  # 2026-12-18 20:46 修改：B1——未传入时也写到 %TEMP% 临时文件并登记清理
                    temp_docx = tempfile.NamedTemporaryFile(prefix='anytomd_doc_', suffix='.docx', delete=False)
                    temp_docx.close()
                    docx_file = temp_docx.name
                    self._register_temp_file(docx_file)
                
                # 读取原始文件内容（使用antiword或其他工具）
                try:
                    # 尝试使用antiword提取文本内容
                    content = self.extract_text_from_doc(doc_file)
                    if not content or not str(content).strip():  # 2026-12-18 20:46 修改：B2——提取失败（返回None/空串）不再把提示语当正文写入docx，回退直接转换原DOC
                        self._update_ui(status='无法使用备用方法，将尝试直接转换DOC')
                        return doc_file
                    
                    # 创建新文档
                    doc = docx.Document()
                    # 添加文本
                    doc.add_paragraph(str(content))
                    # 保存文档
                    doc.save(docx_file)
                    
                    self._update_ui(status='使用备用方法转换DOC成功')
                    return docx_file
                except:
                    # 如果提取内容失败，则直接使用原始DOC文件
                    self._update_ui(status='无法使用备用方法，将尝试直接转换DOC')
                    return doc_file
            except ImportError:
                # 如果python-docx不可用
                self._update_ui(status='备用转换库不可用，将尝试直接转换DOC')
                return doc_file
                
        except Exception as e:
            print(f"备用DOC转换失败: {str(e)}")
            return doc_file  # 返回原始文件

    def extract_text_from_doc(self, doc_file):
        """从DOC文件中提取文本，可能需要安装额外工具"""
        # 方法1：尝试使用subprocess调用antiword（如果安装）
        try:
            import subprocess
            kwargs = {"capture_output": True, "text": True}
            if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            result = subprocess.run(["antiword", doc_file], timeout=20, **kwargs)
            if result.returncode == 0:
                return result.stdout
        except:
            pass
        
        # 方法2：尝试使用textract（如果安装）
        try:
            import textract
            return textract.process(doc_file).decode('utf-8')
        except:
            pass
        
        # 2026-12-18 20:50 修改：B2——全部提取方法失败时返回 None（此前返回提示语会被上层当正文写入并误报成功），由调用方判失败并进入兜底
        return None

    def _parse_mhtml_to_html(self, input_file, images_dir, embed_images=True, mode='layout'):
        """解析MHTML文件，提取HTML、CSS并处理内嵌图片，支持图片内嵌（base64编码）"""
        import base64
        import email
        from email import policy
        from bs4 import BeautifulSoup
        import urllib.parse
        
        try:
            with open(input_file, 'rb') as f:
                msg = email.message_from_binary_file(f, policy=policy.default)
                
            html_content = ""
            css_contents = []
            images = {}
            images_by_location = {}
            images_by_basename = {}
            
            # 遍历MHTML各部分
            for part in msg.walk():
                content_type = part.get_content_type()
                
                if content_type == 'text/html':
                    if html_content:
                        continue  # 只保留第一个（通常是主文档）的 HTML 内容
                    html_bytes = part.get_payload(decode=True)
                    if html_bytes is None:
                        html_content = part.get_content()
                    else:
                        charset = part.get_content_charset()
                        if not charset:
                            head = html_bytes[:4096].decode('latin1', errors='ignore')
                            m = re.search(r'charset\s*=\s*["\']?([A-Za-z0-9_\-]+)', head, flags=re.I)
                            if m:
                                charset = m.group(1)
                        tried = []
                        for enc in [charset, 'utf-8', 'utf-8-sig', 'gb18030', 'gbk', 'big5', 'shift_jis', 'euc-kr', 'iso-8859-1']:
                            if not enc or enc in tried:
                                continue
                            tried.append(enc)
                            try:
                                html_content = html_bytes.decode(enc, errors='replace')
                                break
                            except Exception:
                                continue
                        if not html_content:
                            html_content = html_bytes.decode('utf-8', errors='replace')
                
                elif content_type == 'text/css' and mode == 'layout':
                    # 提取 CSS 样式用于版式保持
                    css_bytes = part.get_payload(decode=True)
                    if css_bytes:
                        try:
                            css_contents.append(css_bytes.decode('utf-8', errors='replace'))
                        except:
                            pass
                            
                elif content_type.startswith('image/'):
                    cid = part.get('Content-ID')
                    content_location = part.get('Content-Location')
                    
                    if cid or content_location:
                        if cid:
                            cid = cid.strip('<>')
                        else:
                            import hashlib
                            cid = hashlib.md5(content_location.encode('utf-8')).hexdigest()[:8]
                            
                        # 尝试获取文件名，如果没有则生成一个
                        filename = part.get_filename()
                        if not filename:
                            if content_location:
                                parsed_url = urllib.parse.urlparse(content_location)
                                filename = os.path.basename(parsed_url.path)
                            if not filename or '.' not in filename:
                                ext = content_type.split('/')[-1]
                                filename = f"image_{cid}.{ext}"
                                
                        # 清理文件名中可能导致路径问题的字符
                        filename = "".join(c for c in filename if c.isalnum() or c in (' ', '.', '_', '-'))
                        if not filename:
                            filename = f"image_{cid}.bin"
                        filepath = os.path.join(images_dir, filename)
                        
                        # 获取图片数据
                        img_data = part.get_payload(decode=True)
                        if not img_data:
                            continue

                        if embed_images:
                            # 直接使用base64编码
                            b64_data = base64.b64encode(img_data).decode('ascii')
                            data_uri = f"data:{content_type};base64,{b64_data}"
                            images[cid] = data_uri
                            if content_location:
                                loc = urllib.parse.unquote(content_location)
                                images_by_location[loc] = data_uri
                                images_by_location[content_location] = data_uri
                                images_by_basename[os.path.basename(loc)] = data_uri
                            images_by_basename[os.path.basename(filename)] = data_uri
                        else:
                            # 保存图片到文件
                            with open(filepath, 'wb') as img_f:
                                img_f.write(img_data)
                                
                            images[cid] = filename
                            if content_location:
                                loc = urllib.parse.unquote(content_location)
                                images_by_location[loc] = filename
                                images_by_location[content_location] = filename
                                images_by_basename[os.path.basename(loc)] = filename
                            images_by_basename[os.path.basename(filename)] = filename
                        
            # 如果没有提取到HTML，返回失败
            if not html_content:
                return None
                
            # 处理 HTML
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # 注入 CSS
            head_tag = soup.find('head')
            if not head_tag:
                head_tag = soup.new_tag('head')
                if soup.html:
                    soup.html.insert(0, head_tag)
                else:
                    soup.insert(0, head_tag)

            # 确保字符集
            meta = head_tag.find('meta', attrs={'charset': True})
            if not meta:
                meta = soup.new_tag('meta', charset='utf-8')
                head_tag.insert(0, meta)

            # 注入提取到的 CSS
            if css_contents and mode == 'layout':
                style_tag = soup.new_tag('style', type='text/css')
                style_tag.string = "\n".join(css_contents)
                head_tag.append(style_tag)
            
            # 如果是文本模式，移除脚本和样式标签（除了我们刚刚注入的）
            if mode == 'text':
                for script_or_style in soup(["script", "style"]):
                    script_or_style.decompose()

            # 替换图片引用
            for img in soup.find_all('img'):
                src = img.get('src', '')
                if src.startswith('cid:'):
                    cid = src[4:]
                    if cid in images:
                        img['src'] = images[cid] if embed_images else f"images/{images[cid]}"
                else:
                    import html as html_lib
                    src_unescaped = html_lib.unescape(src)
                    src_u = urllib.parse.unquote(src)
                    src_u_unescaped = urllib.parse.unquote(src_unescaped)
                    
                    found = False
                    for key in [src, src_unescaped, src_u, src_u_unescaped]:
                        if key in images_by_location:
                            img['src'] = images_by_location[key] if embed_images else f"images/{images_by_location[key]}"
                            found = True
                            break
                    
                    if not found:
                        base = os.path.basename(src_u)
                        if base in images_by_basename:
                            img['src'] = images_by_basename[base] if embed_images else f"images/{images_by_basename[base]}"
                        
            # 将处理后的HTML保存为临时文件
            temp_html_path = tempfile.NamedTemporaryFile(prefix="anytomd_", suffix=".html", delete=False).name
            with open(temp_html_path, 'w', encoding='utf-8') as f:
                f.write(str(soup))
                
            # 添加到临时文件列表以便后续清理
            if not hasattr(self, 'temp_files'):
                self.temp_files = []
            self.temp_files.append(temp_html_path)
                
            return temp_html_path
            
        except Exception as e:
            print(f"解析MHTML失败: {str(e)}")
            return None

    def _set_widget_enabled(self, widget, enabled):
        state = "normal" if enabled else "disabled"
        try:
            widget.configure(state=state)
            return
        except Exception:
            pass
        try:
            widget.config(state=tk.NORMAL if enabled else tk.DISABLED)
        except Exception:
            pass

    def _set_progress_percent(self, widget, progress):
        if widget is None:
            return
        try:
            if hasattr(widget, "set"):
                v = progress / 100.0
                if v < 0:
                    v = 0
                if v > 1:
                    v = 1
                widget.set(v)
            else:
                widget['value'] = progress
        except Exception:
            try:
                widget['value'] = progress
            except Exception:
                pass

    def _update_ui(self, status=None, progress=None, is_batch=False):
        """线程安全地更新 UI"""
        def task():
            if status is not None:
                if is_batch:
                    self.batch_status_var.set(status)
                    if self.use_ctk and hasattr(self, 'batch_status_label'):
                        self.batch_status_label.configure(text=status)
                self.status_var.set(status)
                if self.use_ctk and hasattr(self, 'status_label'):
                    self.status_label.configure(text=status)
            if progress is not None:
                if is_batch:
                    self._set_progress_percent(self.batch_progress, progress)
                else:
                    self._set_progress_percent(self.progress, progress)
        try:
            self.root.after(0, task)
        except Exception:
            # 2026-12-19 17:10 修改：R52第二批P0-2——窗口已销毁时忽略工作线程的UI调度（作用：避免退出时Tk异常；目的：安全关窗）
            pass

    def _set_document_output_mode_label(self, mode):
        if hasattr(self, 'document_output_mode_var'):
            self.document_output_mode_var.set(DOCUMENT_OUTPUT_MODE_LABELS.get(mode, DOCUMENT_OUTPUT_MODE_LABELS['smart']))

    def _map_legacy_output_mode(self, settings=None):
        settings = settings or {}
        pdf_mode = settings.get('pdf_mode')
        mhtml_mode = settings.get('mhtml_mode')
        if pdf_mode == 'layout':
            return 'layout'
        if pdf_mode == 'auto_scanned':
            return 'text_ocr'
        if pdf_mode == 'normal':
            return 'smart'
        if mhtml_mode == 'image':
            return 'image'
        if mhtml_mode == 'text':
            return 'text'
        if settings.get('pdf_scanned_no_ocr') is True:
            return 'text_ocr'
        return 'smart'

    def _get_document_output_mode(self):
        v = self.document_output_mode_var.get().strip() if hasattr(self, 'document_output_mode_var') else ''
        if v in DOCUMENT_OUTPUT_MODE_LABELS:
            return v
        if v in DOCUMENT_OUTPUT_MODE_KEYS:
            return DOCUMENT_OUTPUT_MODE_KEYS[v]
        if v.startswith('保持版式'):
            return 'layout'
        if v.startswith('保留图像'):
            return 'image'
        if v.startswith('保留文字（仅'):
            return 'text'
        if v.startswith('保留文字（含'):
            return 'text_ocr'
        if v.startswith('智能转换'):
            return 'smart'
        return 'smart'

    def _get_pdf_mode(self):
        mode = self._get_document_output_mode()
        if mode == 'layout':
            return 'layout'
        if mode == 'text_ocr':
            return 'auto_scanned'
        return 'normal'

    def _get_pdf_engine_strategy(self):
        """获取 PDF 引擎策略：自动 / 图文混排优先 / pdf-inspector优先"""
        v = self.pdf_engine_strategy_var.get().strip() if hasattr(self, 'pdf_engine_strategy_var') else PDF_ENGINE_STRATEGY_DEFAULT
        if v.startswith('图文混排'):
            return 'layout_first'
        if v.startswith('pdf-inspector'):
            return 'inspector_first'
        return 'auto'

    def _get_bookmark_inline_mode(self):  # 2026-12-18 21:52 新增：B-书签内嵌兜底模式解析（白名单清洗/纯链接列表，非法值回落白名单清洗）
        """获取书签内嵌兜底模式：whitelist（白名单清洗）/ link_list（纯链接列表）"""
        label = self.bookmark_inline_mode_var.get().strip() if hasattr(self, 'bookmark_inline_mode_var') else ''
        for key, value in BOOKMARK_INLINE_MODE_LABELS.items():
            if label == value:
                return key
        return BOOKMARK_INLINE_MODE_DEFAULT

    def _get_mixed_image_content_mode(self):  # 2026-12-19 10:50 新增：R45需求1——图片内容识别三档策略解析（作用：兼容键值/标签/前缀三种存法；目的：非法或缺失值回落默认“保留原图”）
        """获取图文混排图片内容识别策略：origin / origin_ocr / ocr_only"""
        label = self.mixed_image_content_mode_var.get().strip() if hasattr(self, 'mixed_image_content_mode_var') else ''
        if label in MIXED_IMAGE_CONTENT_MODE_LABELS:
            return label
        for key, value in MIXED_IMAGE_CONTENT_MODE_LABELS.items():
            if label == value:
                return key
        if label.startswith('原图+识别'):
            return 'origin_ocr'
        if label.startswith('仅结构化替代'):
            return 'ocr_only'
        if label.startswith('保留原图'):
            return 'origin'
        return MIXED_IMAGE_CONTENT_MODE_DEFAULT

    def _get_layout_fidelity(self):  # 2026-12-19 10:50 新增：R45需求2——版式保真目标优先级解析（作用：兼容键值/标签/前缀三种存法；目的：非法或缺失值回落默认“语义保真优先”）
        """获取版式保真目标优先级：semantic / hybrid / visual"""
        label = self.layout_fidelity_var.get().strip() if hasattr(self, 'layout_fidelity_var') else ''
        if label in LAYOUT_FIDELITY_LABELS:
            return label
        for key, value in LAYOUT_FIDELITY_LABELS.items():
            if label == value:
                return key
        if label.startswith('混合保真'):
            return 'hybrid'
        if label.startswith('视觉外观'):
            return 'visual'
        if label.startswith('语义保真'):
            return 'semantic'
        return LAYOUT_FIDELITY_DEFAULT

    def _refresh_output_option_states(self):  # 2026-12-19 11:30 新增：R46方案A——按文档输出模式联动启用/置灰仅智能转换生效的输出选项（作用：非智能转换时禁用文末附图方式/PDF引擎/图片内容识别/版式保真4个子项；目的：避免无效组合产生误解，切换回智能转换自动恢复）
        """按当前文档输出模式及二级依赖启用/置灰输出选项，并刷新提示文字（控件不存在或测试环境下安全跳过）"""
        # 2026-12-19 15:40 修改：R51第一批P1-8——增加二级依赖置灰与说明提示（作用：混合/视觉保真时PDF引擎策略置灰；未勾选提取图片时文末附图方式置灰；目的：避免用户误改无效项，同时不改变取值保存与回显）
        if not hasattr(self, 'document_output_mode_var'):
            return
        is_smart = self._get_document_output_mode() == 'smart'
        layout_fidelity = self._get_layout_fidelity()
        # PDF引擎策略仅在智能转换且版式保真=语义保真时参与路由
        pdf_engine_active = is_smart and layout_fidelity == 'semantic'
        # 文末附图方式仅在智能转换且至少有一个“提取并保存图片至images文件夹”勾选时生效（单文件/批量共用该设置项）
        extract_flags = []
        for var_name in ('extract_images_var', 'batch_extract_images_var'):
            var = getattr(self, var_name, None)
            if var is not None:
                try:
                    extract_flags.append(bool(var.get()))
                except Exception:
                    pass
        image_policy_active = is_smart and (any(extract_flags) if extract_flags else True)
        active_map = {
            'image_policy': is_smart and image_policy_active,
            'pdf_engine': pdf_engine_active,
            'mixed_image_content': is_smart,
            'layout_fidelity': is_smart,
        }
        # CustomTkinter 下拉控件：normal / disabled
        for key, name in (('image_policy', 'image_policy_menu'), ('pdf_engine', 'pdf_engine_menu'), ('mixed_image_content', 'mixed_image_content_menu'), ('layout_fidelity', 'layout_fidelity_menu')):
            widget = getattr(self, name, None)
            if widget is not None:
                try:
                    widget.configure(state='normal' if active_map[key] else 'disabled')
                except Exception:
                    pass
        # ttk 下拉控件：readonly / disabled
        for key, name in (('image_policy', 'image_policy_cb'), ('pdf_engine', 'pdf_engine_cb'), ('mixed_image_content', 'mixed_image_content_cb'), ('layout_fidelity', 'layout_fidelity_cb')):
            widget = getattr(self, name, None)
            if widget is not None:
                try:
                    widget.configure(state='readonly' if active_map[key] else 'disabled')
                except Exception:
                    pass
        # 2026-12-19 15:40 修改：R51第一批P1-8/P2-14——刷新说明标签文字（作用：说明置灰原因与图片三控件语义；目的：不合并控件、保留全部组合能力的前提下消除误解）
        hint_var = getattr(self, 'output_option_hint_var', None)
        if hint_var is not None:
            if not is_smart:
                hint_text = '提示：以上智能转换相关选项仅在文档输出模式=智能转换时生效（当前已置灰）。'
            elif layout_fidelity in ('hybrid', 'visual'):
                hint_text = '提示：当前版式保真为混合/视觉外观，PDF整页快照路由优先，PDF引擎策略不参与（已置灰）；图片内容识别作用于整页快照（混合保真自动跳过含结构化文字的页）。'
            elif not image_policy_active:
                hint_text = '提示：未勾选“提取并保存图片至images文件夹”，文末附图方式不生效（已置灰）。图片三控件：提取=保存图片文件到images；内嵌=Markdown中直接显示Base64；文末附图方式=仅提取时图片放置策略（提取与内嵌可同时勾选并存）。'
            else:
                hint_text = '提示：图片三控件：提取=保存图片文件到images；内嵌=Markdown中直接显示Base64；文末附图方式=仅提取时图片放置策略（提取与内嵌可同时勾选并存）。'
            try:
                hint_var.set(hint_text)
            except Exception:
                pass

    def _get_mhtml_mode(self):
        mode = self._get_document_output_mode()
        if mode == 'image':
            return 'image'
        if mode in ('text', 'text_ocr'):
            return 'text'
        return 'layout'

    def _get_image_output_policy(self):  # 2026-03-29 13:41:12 修改：图片输出策略解析（仅原位/仅补缺/全量附录）
        v = self.image_output_policy_var.get().strip() if hasattr(self, 'image_output_policy_var') else ''
        if v in ('inplace', 'supplement', 'appendix'):
            return v
        if v.startswith('仅原位'):
            return 'inplace'
        if v.startswith('仅补缺'):
            return 'supplement'
        if v.startswith('全量附录'):
            return 'appendix'
        return 'inplace'

    def _get_batch_overwrite_policy(self):  # 2026-03-29 13:41:12 修改：批量同名输出策略解析（跳过/覆盖/自动重命名）
        v = self.batch_overwrite_policy_var.get().strip() if hasattr(self, 'batch_overwrite_policy_var') else ''
        if v in ('skip', 'overwrite', 'rename'):
            return v
        if v.startswith('跳过'):
            return 'skip'
        if v.startswith('覆盖'):
            return 'overwrite'
        if v.startswith('自动重命名'):
            return 'rename'
        return 'skip'

    def _batch_images_conflict_for_stem(self, output_folder, stem):  # 2026-12-19 17:50 新增：R52第二批P1-9阶段一——检查images下是否已存在以“输出名_”开头的图片资源（作用：作为批量同名冲突判定的一部分；目的：避免仅检查.md导致旧图片被新结果静默覆盖）
        try:
            if not stem:
                return False
            images_dir = os.path.join(output_folder, 'images')
            if not os.path.isdir(images_dir):
                return False
            prefix = f"{stem}_".lower()
            for name in os.listdir(images_dir):
                if str(name).lower().startswith(prefix):
                    return True
        except Exception:
            return False
        return False

    def _resolve_output_path_for_batch(self, output_folder, base_name):  # 2026-03-29 13:41:12 修改：批量输出路径按策略分配，避免误覆盖
        # 2026-12-19 17:50 修改：R52第二批P1-9阶段一——冲突判定同时检查.md与images同名图片资源，并按skip/overwrite/自动重命名策略处理（作用：重命名候选名也避开图片冲突；目的：保持旧图片资源不被静默覆盖）
        output_path = os.path.join(output_folder, base_name)
        stem, ext = os.path.splitext(base_name)
        md_exists = os.path.exists(output_path)
        images_conflict = self._batch_images_conflict_for_stem(output_folder, stem)
        if not md_exists and not images_conflict:
            return output_path, None
        policy = self._get_batch_overwrite_policy()
        if policy == 'overwrite':
            return output_path, None
        if policy == 'skip':
            if md_exists:
                return None, '同名输出已存在，已跳过'
            return None, '同名图片资源已存在，已跳过'
        for i in range(1, 10000):
            candidate_stem = f"{stem} ({i})"
            candidate = os.path.join(output_folder, f"{candidate_stem}{ext}")
            if not os.path.exists(candidate) and not self._batch_images_conflict_for_stem(output_folder, candidate_stem):
                return candidate, None
        return None, '自动重命名失败'

    # 2026-12-18 21:05 删除：B16——未引用的死方法 _md_has_any_image_link（避免误用与歧义）

    def _get_existing_image_hashes(self, md_path):  # 2026-03-29 14:30:53 修改：为“仅补缺”提供hash去重依据，避免文末重复图片
        import base64
        import hashlib
        import mimetypes
        import re
        import urllib.parse

        hashes = set()
        try:
            with open(md_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
        except Exception:
            return hashes

        md_dir = os.path.dirname(md_path)
        for m in re.finditer(r'!\[[^\]]*\]\(([^)]+)\)', content):
            target = (m.group(1) or '').strip()
            if not target:
                continue
            if target.startswith('<') and target.endswith('>'):
                target = target[1:-1].strip()
            target = urllib.parse.unquote(target)
            target = target.split('#', 1)[0].split('?', 1)[0]

            if target.startswith('data:'):
                dm = re.match(r'^data:([^;]+);base64,(.+)$', target, flags=re.IGNORECASE | re.DOTALL)
                if not dm:
                    continue
                try:
                    data = base64.b64decode(dm.group(2).strip(), validate=False)
                    hashes.add(hashlib.sha256(data).hexdigest())
                except Exception:
                    continue
                continue

            if re.match(r'^[a-zA-Z]+://', target):
                continue

            if os.path.isabs(target):
                img_path = os.path.abspath(target)
            else:
                img_path = os.path.abspath(os.path.join(md_dir, target))

            if not os.path.exists(img_path):
                continue

            mime_type = mimetypes.guess_type(img_path)[0] or ''
            if not mime_type.startswith('image/'):
                continue
            try:
                with open(img_path, 'rb') as img_f:
                    data = img_f.read()
                hashes.add(hashlib.sha256(data).hexdigest())
            except Exception:
                continue

        return hashes

    # 2026-12-18 23:22 新增：B升级——读取当前归档/PDF限制设置(MB)，非法或未初始化时回落默认值（作用：支持设置项动态调整；目的：兼容不同大小文档）
    def _get_archive_limit_settings(self):
        member_mb = _ARCHIVE_MEMBER_LIMIT_MB_DEFAULT
        total_mb = _ARCHIVE_TOTAL_LIMIT_MB_DEFAULT
        try:
            if hasattr(self, 'archive_member_limit_mb_var'):
                value = int(str(self.archive_member_limit_mb_var.get()).strip())
                if _ARCHIVE_MEMBER_LIMIT_MB_MIN <= value <= _ARCHIVE_MEMBER_LIMIT_MB_MAX:
                    member_mb = value
        except Exception:
            pass
        try:
            if hasattr(self, 'archive_total_limit_mb_var'):
                value = int(str(self.archive_total_limit_mb_var.get()).strip())
                if _ARCHIVE_TOTAL_LIMIT_MB_MIN <= value <= _ARCHIVE_TOTAL_LIMIT_MB_MAX:
                    total_mb = value
        except Exception:
            pass
        return member_mb, total_mb

    # 2026-12-18 23:22 新增：B升级——构造 MarkItDown 实例时显式放宽 ArchiveLimits/PdfLimits（作用：兼容0.1.7无限制行为；目的：旧版0.1.7或不支持该参数时自动回退无参构造）
    def _create_markitdown_converter(self, module):
        member_mb, total_mb = self._get_archive_limit_settings()
        kwargs = {}
        archive_limits_cls = getattr(module, 'ArchiveLimits', None)
        if archive_limits_cls is not None:
            try:
                kwargs['archive_limits'] = archive_limits_cls(
                    max_member_bytes=member_mb * 1024 * 1024,
                    max_total_bytes=total_mb * 1024 * 1024,
                    max_entries=_ARCHIVE_LIMITS_FIXED['max_entries'],
                    max_depth=_ARCHIVE_LIMITS_FIXED['max_depth'],
                    max_compression_ratio=_ARCHIVE_LIMITS_FIXED['max_compression_ratio'],
                )
            except Exception:
                kwargs.pop('archive_limits', None)
        pdf_limits_cls = getattr(module, 'PdfLimits', None)
        if pdf_limits_cls is not None:
            try:
                kwargs['pdf_limits'] = pdf_limits_cls(
                    max_input_bytes=member_mb * 1024 * 1024,
                    max_chars_per_page=_PDF_LIMITS_RELAXED['max_chars_per_page'],
                    max_total_chars=_PDF_LIMITS_RELAXED['max_total_chars'],
                    max_output_chars=_PDF_LIMITS_RELAXED['max_output_chars'],
                )
            except Exception:
                kwargs.pop('pdf_limits', None)
        try:
            return module.MarkItDown(**kwargs)
        except TypeError:
            return module.MarkItDown()

    def _fallback_image_ocr_markdown(self, input_file, output_path):
        # 2026-12-19 00:25 新增：smart模式图片空结果OCR回退（作用：MarkItDown对无文本/无EXIF图片返回空时调用_ocr_image_bytes，自动复用RapidOCR/Tesseract；目的：修复smart图片转换返回空输出且不影响非图片流程）
        if os.path.splitext(str(input_file))[1].lower() not in _IMAGE_FILE_EXTENSIONS:
            return False
        try:
            with open(input_file, 'rb') as image_file:
                image_bytes = image_file.read()
            text = self._ocr_image_bytes(image_bytes) if image_bytes else ''
            if not text or not text.strip():
                return False
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(text.strip())
            return True
        except Exception:
            return False

    def _convert_with_markitdown_api(self, input_file, output_path):  # 2026-03-29 13:41:12 修改：markitdown命令缺失时用API回退
        # 2026-12-18 20:35 修改：N1方案B硬闸门——未经确认禁止把音频交给 MarkItDown（其音频转换器会调用 Google 语音识别上传音频）
        if os.path.splitext(str(input_file))[1].lower() in _AUDIO_FILE_EXTENSIONS and not getattr(self, '_audio_upload_confirmed', False):
            return False
        module = _get_markitdown()
        if module is None:
            return False
        try:
            converter = self._create_markitdown_converter(module)  # 2026-12-18 23:22 修改：B升级——显式传入放宽的归档/PDF限制，兼容0.1.7行为
            # 2026-12-19 01:16 修改：R32修复DOC原位图片——API回退对Office显式传keep_data_uris=True（作用：避免MarkItDown将图片数据替换为不可见占位符；目的：保证API回退时DOC/DOCX/PPTX图片仍以Base64内嵌原位，PDF等格式不受影响）
            api_convert_kwargs = {}
            if os.path.splitext(str(input_file))[1].lower() in ['.docx', '.doc', '.pptx']:
                api_convert_kwargs['keep_data_uris'] = True
            result = converter.convert(input_file, **api_convert_kwargs)
            text = getattr(result, 'text_content', None)
            if not text:
                return self._fallback_image_ocr_markdown(input_file, output_path)  # 2026-12-19 00:25 修改：MarkItDown图片返回空时回退_ocr_image_bytes（作用：识别图片文字并写入Markdown；目的：补齐smart模式图片空结果）
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(text)
            return True
        except Exception:
            return False

    def _apply_office_image_output_policy(self, original_file_ext, input_file, output_path, images_dir):  # 2026-03-29 13:41:12 修改：Office文末附录图片按策略控制
        # 2026-12-18 21:00 修改：B8——内嵌图片模式下跳过Office文末附图落盘（作用：避免默认内嵌模式生成冗余images文件；目的：与“内嵌不依赖images文件夹”说明一致）
        if hasattr(self, 'embed_images_var') and self.embed_images_var.get():
            return
        policy = self._get_image_output_policy()
        if policy == 'inplace':  # 2026-03-29 14:30:53 修改：仅原位不做文末追加
            return
        try:
            if original_file_ext in ['.docx', '.doc']:
                self.extract_images_from_word(input_file, output_path, images_dir)
            elif original_file_ext == '.pptx':
                self.extract_images_from_pptx(input_file, output_path, images_dir)
        except Exception:
            pass

    # ==================================================================
    # PDF 处理模块【逻辑锁定】（2026-09-02 补全；冻结声明此前仅见诸
    # README / CONTRIBUTING / docs/审核报告与注意事项，现补代码级注释）
    # 未经专门批准，禁止修改下述 PDF 核心解析/渲染成员及其实现。
    # ------------------------------------------------------------------
    # 锁定成员清单（按代码分布分簇，不标注绝对行号以免代码变动后误导）：
    #  A 簇（图片策略 + 文本抽取/目录页/正文重排/代码保护：从
    #    _apply_pdf_image_output_policy 起，至 _convert_html_like_to_pdf 之前的一段连续区）：
    #    _apply_pdf_image_output_policy、_find_pdftotext_exe、
    #    _extract_pdf_page_texts_by_pdftotext / _by_pdfplumber / _by_pypdf2、
    #    _extract_pdf_page_texts、_is_pdf_page_number_line、_is_pdf_dot_leader_line、
    #    _normalize_pdf_page_text、_is_pdf_toc_heading_line、_is_pdf_toc_running_header_line、
    #    _parse_pdf_toc_entry_segment、_extract_pdf_toc_entries_from_line、
    #    _is_pdf_toc_entry_line、_is_probable_pdf_toc_page、_format_pdf_toc_page_text、
    #    _is_pdf_list_like_line、_is_pdf_heading_like_line、_is_pdf_reflow_excluded_line、
    #    _join_pdf_reflow_lines、_is_pdf_output_heading_line、_is_pdf_output_line、
    #    _protect_pdf_output_blocks、_reflow_pdf_paragraph_lines、_merge_pdf_toc_lines、
    #    _is_pdf_example_header_line、_is_pdf_code_line、_protect_pdf_code_blocks、
    #    _escape_pdf_markdown_syntax、_postprocess_pdf_page_text
    #  B 簇（图块渲染与图文混排/OCR 分段）：_render_pdf_image_block、
    #    _extract_pdf_text_sections、_convert_pdf_to_mixed_markdown、
    #    _extract_pdf_text_sections_with_ocr
    #  C 簇（扫描判定与整页转图）：_is_scanned_pdf、_convert_pdf_pages_to_markdown
    #  D 簇（pdf-inspector 引擎转换）：_convert_pdf_with_pdfinspector
    # 另外：_collect_pdf_image_assets（图片收集）同属锁定范围。
    # ------------------------------------------------------------------
    # 不属锁定（外围可改，改后不影响冻结目标）：
    #   参数读取小工具 _get_pdf_mode / _get_pdf_engine_strategy、
    #   “转为 PDF”的辅助 _convert_html_like_to_pdf（HTML→PDF 无头打印）与
    #   _convert_office_document_to_pdf（Office→PDF）、UI/功能检查/引擎检测、
    #   单文件与批量的“调度分支”（仅调用上述成员，不改其内部）。
    # ------------------------------------------------------------------
    # 冻结原因与思路：PDF 图文混排/目录/扫描件等核心效果历经多轮调优
    # （注释日期多集中于 2026-03~04），属已稳定基线；对其改动须逐项
    # 真实样本验证与单独回归（见开发工作记录与《审核报告与注意事项》）。
    # ==================================================================

    def _apply_pdf_image_output_policy(self, input_file, output_path, images_dir, image_prefix=None):  # 2026-03-29 13:41:12 修改：PDF文末附录图片按策略控制  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——新增可选参数image_prefix并透传（默认None保持原逻辑）
        policy = self._get_image_output_policy()
        if policy == 'inplace':  # 2026-03-29 14:30:53 修改：仅原位不做文末追加
            return
        self.extract_images_from_pdf(input_file, output_path, images_dir, image_prefix=image_prefix)  # 2026-03-29 14:30:53 修改：由提取函数内部按“仅补缺/全量附录”与hash去重控制追加  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——透传最终输出前缀

    def _register_temp_file(self, file_path):
        if not file_path:
            return
        # 2026-12-19 17:10 修改：R52第二批P0-2——临时文件登记加锁（作用：工作线程与主线程并发登记/清理不丢记录；目的：避免列表竞态）
        self._ensure_conversion_state()
        with self._temp_resources_lock:
            if not hasattr(self, 'temp_files'):
                self.temp_files = []
            if file_path not in self.temp_files:
                self.temp_files.append(file_path)

    def _register_temp_dir(self, dir_path):
        """登记临时目录，供统一清理（B17/B13）"""
        # 2026-12-18 21:09 新增：B17/B13——统一登记临时目录（作用：独立浏览器配置目录可被可靠清理；目的：避免%TEMP%残留）
        if not dir_path:
            return
        # 2026-12-19 17:10 修改：R52第二批P0-2——临时目录登记加锁（作用/目的：同临时文件登记）
        self._ensure_conversion_state()
        with self._temp_resources_lock:
            if not hasattr(self, 'temp_dirs'):
                self.temp_dirs = []
            if dir_path not in self.temp_dirs:
                self.temp_dirs.append(dir_path)

    def _cleanup_temp_resources(self, force=False):
        """统一清理已登记的临时文件与临时目录（B17/B18）"""
        # 2026-12-18 21:09 新增：B17/B18——统一清理入口（作用：正常退出、关闭窗口、转换结束均复用；目的：减少临时残留）
        # 2026-12-19 17:10 修改：R52第二批P0-2——清理加锁并保护正在进行的转换任务（作用：活动任务运行期间不清理其临时资源；目的：避免误删导致转换失败）
        self._ensure_conversion_state()
        if not force:
            try:
                active_thread = getattr(self, '_active_conversion_thread', None)
                if getattr(self, 'conversion_in_progress', False) and active_thread is not None and active_thread.is_alive():
                    return
            except Exception:
                pass
        with self._temp_resources_lock:
            if hasattr(self, 'temp_files'):
                remaining_files = []
                for temp_file in list(self.temp_files):
                    try:
                        if temp_file and os.path.exists(temp_file):
                            os.remove(temp_file)
                    except Exception as e:
                        print(f"清理临时文件 {temp_file} 失败: {e}")
                    try:
                        if temp_file and os.path.exists(temp_file):
                            remaining_files.append(temp_file)
                    except Exception:
                        pass
                self.temp_files = remaining_files
            if hasattr(self, 'temp_dirs'):
                remaining_dirs = []
                for temp_dir in list(self.temp_dirs):
                    try:
                        if temp_dir and os.path.exists(temp_dir):
                            shutil.rmtree(temp_dir, ignore_errors=True)
                    except Exception as e:
                        print(f"清理临时目录 {temp_dir} 失败: {e}")
                    try:
                        if temp_dir and os.path.exists(temp_dir):
                            remaining_dirs.append(temp_dir)
                    except Exception:
                        pass
                self.temp_dirs = remaining_dirs

    def _cleanup_stale_temp_resources(self, max_age_seconds=3600):
        """启动时清理本程序已知命名且超过保留时限的遗留临时资源（B17）"""
        # 2026-12-18 21:09 新增：B17——清理崩溃/强杀遗留的临时资源（作用：按已知前缀与时长过滤，避免误删其他运行实例正在使用的文件；目的：减少%TEMP%垃圾）
        try:
            import time
            temp_root = tempfile.gettempdir()
            now = time.time()
            file_patterns = (
                'anytomd_layout_*.pdf',
                'anytomd_*.html',
                'anytomd_doc_*.docx',
                'anytomd_pdftotext_*.txt',
                'anytomd_ocr_*.png',
            )
            dir_patterns = ('anytomd_browser_*',)
            for pattern in file_patterns:
                for path in glob.glob(os.path.join(temp_root, pattern)):
                    try:
                        if not os.path.isfile(path):
                            continue
                        if max_age_seconds and (now - os.path.getmtime(path)) < max_age_seconds:
                            continue
                        os.remove(path)
                    except Exception:
                        pass
            for pattern in dir_patterns:
                for path in glob.glob(os.path.join(temp_root, pattern)):
                    try:
                        if not os.path.isdir(path):
                            continue
                        if max_age_seconds and (now - os.path.getmtime(path)) < max_age_seconds:
                            continue
                        shutil.rmtree(path, ignore_errors=True)
                    except Exception:
                        pass
        except Exception:
            pass

    def _on_close_window(self):
        """关闭窗口前确认转换状态并清理临时资源（B18）"""
        # 2026-12-18 21:09 新增：B18——关闭窗口行为可控（作用：转换中提示确认，退出前清理临时资源；目的：避免静默中断与残留）
        # 2026-12-19 17:10 修改：R52第二批P0-2——转换中关闭改为先请求取消并有限等待线程，线程仍存活时不清理仍被使用的临时资源（作用：安全退出；目的：避免Tk异常与临时文件误删）
        self._ensure_conversion_state()
        active_thread = getattr(self, '_active_conversion_thread', None)
        if getattr(self, 'conversion_in_progress', False):
            if not messagebox.askyesno('转换进行中', '转换正在进行中，立即退出将中断当前转换。\n是否确定退出？'):
                return
            try:
                self._conversion_cancel_event.set()
            except Exception:
                pass
            try:
                self.root.update_idletasks()
            except Exception:
                pass
            if active_thread is not None:
                try:
                    active_thread.join(timeout=3)
                except Exception:
                    pass
        still_running = False
        try:
            still_running = bool(active_thread is not None and active_thread.is_alive())
        except Exception:
            still_running = False
        # 2026-12-18 21:10 修改：B18——将取消确认的return移出try/finally，避免取消退出仍执行destroy（作用：修复关闭确认无效；目的：取消后保留转换）
        try:
            if not still_running:
                self._cleanup_temp_resources()
        finally:
            try:
                self.root.destroy()
            except Exception:
                pass

    def _write_markdown_content(self, output_path, content):
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(content if not content or content.endswith('\n') else content + '\n')

    def _write_markdown_sections(self, output_path, sections):
        parts = []
        for title, text in sections:
            text = (text or '').strip()
            if not text:
                continue
            if title:
                parts.append(f"## {title}\n\n{text}")
            else:
                parts.append(text)
        self._write_markdown_content(output_path, "\n\n".join(parts))
        return True

    def _normalize_image_extension(self, ext, default='.png'):
        ext = (ext or '').strip().lower()
        if not ext:
            return default
        if not ext.startswith('.'):
            ext = '.' + ext
        if len(ext) > 10:
            return default
        return ext

    def _normalize_compare_text(self, text):
        return re.sub(r'\s+', '', text or '')

    def _count_pdf_page_effective_chars(self, text):
        # 2026-12-19 10:29 新增：R43第2项——统计页面文本有效字符数（作用：剔除Markdown图片占位token、标记符号、空白与控制符后只统计字母/数字/汉字；目的：用于判断页面是否真的“无文本/少文本”，避免页眉页脚或符号干扰OCR回退判定）
        if not text:
            return 0
        cleaned = re.sub(r'<!--.*?-->', '', str(text), flags=re.S)
        return len(re.findall(r'[0-9A-Za-z\u4e00-\u9fff]', cleaned))

    def _filter_ocr_sections(self, base_sections, ocr_sections):
        merged = list(base_sections)
        seen = {self._normalize_compare_text(text) for _, text in base_sections if text}
        base_joined = ''.join(seen)
        for title, text in ocr_sections:
            norm = self._normalize_compare_text(text)
            if not norm:
                continue
            if norm in seen:
                continue
            if norm and norm in base_joined:
                continue
            seen.add(norm)
            merged.append((title, text))
        return merged

    def _find_pdftotext_exe(self):
        candidates = []
        poppler_bin = self.find_poppler_bin()
        if poppler_bin:
            candidates.append(os.path.join(poppler_bin, 'pdftotext.exe'))
            candidates.append(os.path.join(poppler_bin, 'pdftotext'))
        which_candidate = shutil.which('pdftotext')
        if which_candidate:
            candidates.append(which_candidate)
        seen = set()
        for candidate in candidates:
            if not candidate:
                continue
            candidate_norm = os.path.normcase(os.path.abspath(candidate))
            if candidate_norm in seen:
                continue
            seen.add(candidate_norm)
            if os.path.exists(candidate):
                return candidate
        return None

    def _extract_pdf_page_texts_by_pdftotext(self, input_file):
        pdftotext_exe = self._find_pdftotext_exe()
        if not pdftotext_exe:
            return None
        temp_txt = tempfile.NamedTemporaryFile(prefix='anytomd_pdftotext_', suffix='.txt', delete=False).name
        self._register_temp_file(temp_txt)
        cmd = [pdftotext_exe, '-layout', '-enc', 'UTF-8', input_file, temp_txt]
        kwargs = {
            'capture_output': True,
            'text': True,
            'timeout': 120
        }
        if os.name == 'nt' and hasattr(subprocess, 'CREATE_NO_WINDOW'):
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
        try:
            process = subprocess.run(cmd, **kwargs)
        except Exception:
            return None
        if process.returncode != 0 or not os.path.exists(temp_txt):
            return None
        try:
            with open(temp_txt, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
        except Exception:
            return None
        content = content.replace('\r\n', '\n').replace('\r', '\n')
        pages = content.split('\f')
        while pages and not pages[-1].strip():
            pages.pop()
        return [page.strip('\n') for page in pages]

    def _extract_pdf_page_texts_by_pdfplumber(self, input_file):
        try:
            import pdfplumber
        except Exception:
            return None
        try:
            page_texts = []
            with pdfplumber.open(input_file) as pdf:
                for page in pdf.pages:
                    text = (page.extract_text() or '').replace('\r\n', '\n').replace('\r', '\n').strip('\n')
                    page_texts.append(text)
            return page_texts
        except Exception:
            return None

    def _extract_pdf_page_texts_by_pypdf2(self, input_file):
        try:
            import PyPDF2
        except Exception:
            return None
        try:
            page_texts = []
            with open(input_file, 'rb') as file:
                reader = PyPDF2.PdfReader(file)
                for page in reader.pages:
                    text = (page.extract_text() or '').replace('\r\n', '\n').replace('\r', '\n').strip('\n')
                    page_texts.append(text)
            return page_texts
        except Exception:
            return None

    def _extract_pdf_page_texts(self, input_file):
        for extractor in (
            self._extract_pdf_page_texts_by_pdftotext,
            self._extract_pdf_page_texts_by_pdfplumber,
            self._extract_pdf_page_texts_by_pypdf2
        ):
            page_texts = extractor(input_file)
            if page_texts is not None:
                return page_texts
        return []

    def _is_pdf_page_number_line(self, line):
        stripped = (line or '').strip()
        if not stripped:
            return False
        return bool(re.fullmatch(r'(?:\d+|[ivxlcdm]+)(?:\s*[-–]\s*(?:\d+|[ivxlcdm]+))?', stripped, flags=re.IGNORECASE))

    def _is_pdf_dot_leader_line(self, line):
        stripped = (line or '').strip()
        if not stripped:
            return False
        return bool(re.fullmatch(r'[.·•∙\s]{4,}', stripped))

    def _is_pdf_production_footer_line(self, line):  # 2026-12-19 09:41 新增：R40方案一——识别排版软件生成的生产页脚（作用：过滤.indd文件名、页码与导出时间；目的：避免生产信息混入正文）
        stripped = (line or '').strip()
        if not stripped:
            return False
        if '.indd' in stripped.lower() and re.search(r'\d{4}/\d{1,2}/\d{1,2}\s+\d{1,2}:\d{2}:\d{2}', stripped):
            return True
        return False

    def _is_pdf_copyright_metadata_line(self, line):  # 2026-12-19 09:41 新增：R40方案一——识别版权/出版元数据（作用：避免版权页信息被误判为代码或被正文合并；目的：保持版权页信息逐行清楚输出）
        stripped = (line or '').strip()
        if not stripped:
            return False
        lowered = stripped.lower()
        strong_keywords = (
            'isbn', '版权所有', '图书在版编目', 'cip数据', '责任编辑', '责任印制', '出版发行',
            '读者服务热线', '印装质量热线', '反盗版热线', '广告经营许可证', 'ptpress.com.cn',
            '著作权合同登记号', 'all rights reserved', 'copyright ©', 'printed in'
        )
        if any(keyword in lowered for keyword in strong_keywords):
            return True
        field_hits = sum(1 for keyword in ('开本', '印张', '字数', '版次', '印次', '定价', '印刷', '出版', '发行', '邮编', '电子邮件', '网址') if keyword in stripped)
        return field_hits >= 2

    def _normalize_pdf_page_text(self, text):
        text = (text or '').replace('\r\n', '\n').replace('\r', '\n').replace('\xa0', ' ')
        # 2026-12-19 09:41 修改：R40方案一——规范Wingdings控制字符并清理残留控制符（作用：\x89等项目符号转为Markdown列表符号，其余控制字符移除；目的：消除乱码与误判代码块）
        text = text.replace('\uf086', ' → ')
        text = re.sub(r'(?m)^(\s*)[\x89\uf0a7\uf0b7]\s*', r'\1- ', text)
        text = text.replace('\x89', '').replace('\uf0a7', '').replace('\uf0b7', '')
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\uf000-\uf0ff]', '', text)
        lines = [line.rstrip() for line in text.split('\n')]
        normalized_lines = []
        blank_count = 0
        for line in lines:
            # 2026-12-19 09:41 新增：R40方案一——过滤.indd生产页脚（作用：丢弃排版导出信息行；目的：避免页脚污染正文）
            if self._is_pdf_production_footer_line(line):
                continue
            if line.strip():
                blank_count = 0
                normalized_lines.append(line)
                continue
            blank_count += 1
            if blank_count <= 1:
                normalized_lines.append('')
        return '\n'.join(normalized_lines).strip()

    def _is_pdf_toc_heading_line(self, line):  # 2026-04-03 19:10:00 修改：新增PDF目录页识别，避免目录被误判为代码
        stripped = (line or '').strip()
        if not stripped:
            return False
        # 2026-12-19 09:41 修改：R40方案一——增加中文“目录”标题识别（作用：中文目录页走专用格式化；目的：修复中文目录被当正文/代码处理）
        return bool(re.fullmatch(r'(?:table\s+of\s+contents|contents|目\s*录)', stripped, flags=re.IGNORECASE))

    def _is_pdf_toc_running_header_line(self, line):  # 2026-04-03 19:10:00 修改：新增PDF目录页眉识别，减少目录正文混入页眉页码
        stripped = re.sub(r'\s+', ' ', (line or '').strip())
        if not stripped:
            return False
        # 2026-12-19 09:41 修改：R40方案一——增加中文目录页眉识别（作用：“目录 xix”“xx 目录”等页眉被过滤；目的：避免页眉被解析成目录项）
        return bool(re.fullmatch(
            r'(?:(?:contents|目\s*录)\s*(?:[ivxlcdm]+|\d+)|(?:[ivxlcdm]+|\d+)\s*(?:contents|目\s*录)|contents|目\s*录)',
            stripped,
            flags=re.IGNORECASE
        ))

    def _parse_pdf_toc_entry_segment(self, segment):  # 2026-04-03 19:10:00 修改：新增PDF目录项解析，支持目录页专用文本输出
        raw_segment = (segment or '').rstrip()
        stripped = raw_segment.strip()
        if not stripped or self._is_pdf_toc_heading_line(stripped) or self._is_pdf_toc_running_header_line(stripped):
            return None
        match = re.fullmatch(
            r'(?P<title>.+?)(?:\s*(?:[.·•∙…]\s*){2,}|\s{2,})(?P<page>(?:\d+|[ivxlcdm]+)(?:\s*[-–]\s*(?:\d+|[ivxlcdm]+))?)',
            stripped,
            flags=re.IGNORECASE
        )
        if not match:
            return None
        title = re.sub(r'\s+', ' ', match.group('title')).strip(' .·•∙…')
        page = match.group('page').strip()
        if not title or not page:
            return None
        indent = len(raw_segment) - len(raw_segment.lstrip(' '))
        return indent, title, page

    def _extract_pdf_toc_entries_from_line(self, line):  # 2026-04-03 19:10:00 修改：新增PDF目录行拆分，处理双栏目录与超宽目录行
        raw_line = (line or '').rstrip()
        if not raw_line.strip():
            return []
        # 2026-12-19 09:41 修改：R40方案一——双栏目录先按大间距拆栏再逐项解析（作用：左右栏分别解析并保留页码；目的：修复双栏目录被单条正则吞并、层级与页码错乱）
        if re.search(r'\s{4,}\S', raw_line.strip()):
            segments = []
            cursor = 0
            for part in re.split(r'(\s{4,})', raw_line):
                if re.fullmatch(r'\s{4,}', part):
                    cursor += len(part)
                    continue
                if part.strip():
                    segments.append((cursor, part))
                cursor += len(part)
            if len(segments) >= 2:
                entries = []
                parsed_count = 0
                for start_pos, segment_text in segments:
                    entry = self._parse_pdf_toc_entry_segment(segment_text)
                    if entry:
                        _, title, page = entry
                        # 2026-12-19 09:41 修改：R40方案一——多栏目录项记录段起始列位置（作用：供后续按列分组排序；目的：避免左右栏目录逐行交错）
                        entries.append((start_pos, title, page))
                        parsed_count += 1
                if parsed_count >= 2:
                    return entries
        direct_entry = self._parse_pdf_toc_entry_segment(raw_line)
        if direct_entry:
            return [direct_entry]
        if not re.search(r'\s{8,}', raw_line):
            return []
        entries = []
        for segment in re.split(r'\s{8,}', raw_line):
            entry = self._parse_pdf_toc_entry_segment(segment)
            if entry:
                entries.append(entry)
        return entries

    def _is_pdf_toc_entry_line(self, line):  # 2026-04-03 19:10:00 修改：新增PDF目录项判断，避免目录子项进入代码块
        return bool(self._extract_pdf_toc_entries_from_line(line))

    def _is_probable_pdf_toc_page(self, text):  # 2026-04-03 19:10:00 修改：新增PDF目录页探测，仅对目录页应用专用输出逻辑
        lines = [line for line in (text or '').split('\n') if line.strip()]
        if not lines:
            return False
        heading_hits = sum(1 for line in lines if self._is_pdf_toc_heading_line(line))
        entry_hits = sum(len(self._extract_pdf_toc_entries_from_line(line)) for line in lines)
        leader_hits = sum(1 for line in lines if re.search(r'(?:[.·•∙]\s*){4,}', line))
        return bool((heading_hits >= 1 and entry_hits >= 3) or entry_hits >= 8 or (heading_hits >= 1 and leader_hits >= 4))

    def _format_pdf_toc_page_text(self, text):  # 2026-04-03 19:10:00 修改：新增PDF目录页专用格式化，避免横向滚动并保留文字输出
        lines = (text or '').split('\n')
        formatted_lines = []
        seen_heading = False
        entry_count = 0
        # 2026-12-19 09:41 修改：R40方案一——目录项先按列坐标聚类再按列输出（作用：分离左右双栏并保留列内上下顺序；目的：修复双栏目录逐行交错）
        collected_entries = []
        plain_lines = []
        for line_index, line in enumerate(lines):
            stripped = (line or '').strip()
            if not stripped:
                continue
            if self._is_pdf_toc_heading_line(stripped):
                if not seen_heading:
                    # 2026-12-19 09:41 修改：R40方案一——中文目录标题去除疏排空格（作用：输出规范“目录”；目的：保持标题整洁）
                    heading_text = re.sub(r'\s+', '', stripped) if re.search(r'[\u4e00-\u9fff]', stripped) else stripped.title()
                    formatted_lines.append(heading_text)
                    formatted_lines.append('')
                    seen_heading = True
                continue
            if self._is_pdf_toc_running_header_line(stripped) or self._is_pdf_page_number_line(stripped) or self._is_pdf_dot_leader_line(stripped):
                continue
            entries = self._extract_pdf_toc_entries_from_line(line)
            if entries:
                for indent, title, page in entries:
                    collected_entries.append((indent, line_index, title, page))
                continue
            plain_lines.append((line_index, re.sub(r'\s+', ' ', stripped)))
        if collected_entries:
            positions = sorted({entry[0] for entry in collected_entries})
            column_groups = []
            current_group = [positions[0]]
            for position in positions[1:]:
                if position - current_group[-1] > 12:
                    column_groups.append(current_group)
                    current_group = [position]
                else:
                    current_group.append(position)
            column_groups.append(current_group)
            def group_index(position):
                for idx, group in enumerate(column_groups):
                    if position in group:
                        return idx
                return 0
            column_min = {idx: min(group) for idx, group in enumerate(column_groups)}
            sorted_entries = sorted(collected_entries, key=lambda item: (group_index(item[0]), item[1]))
            for indent, _, title, page in sorted_entries:
                col_idx = group_index(indent)
                relative_indent = max(0, indent - column_min.get(col_idx, 0))
                level = max(0, min(relative_indent // 4, 4))
                formatted_lines.append(f"{'  ' * level}- {title} — {page}")
                entry_count += 1
        for _, plain in sorted(plain_lines, key=lambda item: item[0]):
            formatted_lines.append(plain)
        while formatted_lines and not formatted_lines[-1]:
            formatted_lines.pop()
        if entry_count < 3:
            return text
        return '\n'.join(formatted_lines)

    def _is_pdf_list_like_line(self, line):  # 2026-04-03 20:05:00 修改：新增PDF列表识别，避免正文重组时误并列表项
        stripped = (line or '').strip()
        if not stripped:
            return False
        return bool(re.match(r'^(?:[-*+•]\s+|\d+[.)]\s+|[A-Za-z][.)]\s+)', stripped))

    def _is_pdf_heading_like_line(self, line):  # 2026-04-03 20:05:00 修改：新增PDF标题识别，避免正文重组时误并标题行
        stripped = re.sub(r'\s+', ' ', (line or '').strip())
        if not stripped:
            return False
        if len(stripped) <= 80 and re.fullmatch(r'[A-Z0-9\s:,\-–\'"&]+', stripped):
            return True
        if re.match(r'^(?:Exercise|Chapter|Module|Part|Listing)\b', stripped, flags=re.IGNORECASE):
            return True
        # 2026-12-19 09:41 修改：R40方案一——识别中文疏排标题（如“内 容 提 要”）（作用：避免标题被正文重组并入段落；目的：保持版权页/提要页标题独立）
        if len(stripped) <= 20 and re.search(r'\s', stripped) and re.fullmatch(r'(?:[\u4e00-\u9fff]\s*){2,12}', stripped):
            return True
        return False

    def _is_pdf_reflow_excluded_line(self, line):  # 2026-04-03 20:05:00 修改：新增PDF正文重组排除规则，降低误合并与误判代码风险
        stripped = (line or '').strip()
        if not stripped:
            return True
        if self._is_pdf_toc_entry_line(line) or self._is_pdf_toc_heading_line(line) or self._is_pdf_toc_running_header_line(line):
            return True
        # 2026-12-19 09:41 修改：R40方案一——版权/出版元数据与生产页脚不参与正文重组（作用：保持版权信息逐行独立；目的：避免版权页信息被合并或误当正文）
        if self._is_pdf_copyright_metadata_line(line) or self._is_pdf_production_footer_line(line):
            return True
        if self._is_pdf_output_heading_line(line) or self._is_pdf_output_line(line):  # 2026-04-03 20:35:00 修改：输出标题与逐行输出禁止参与正文重组，避免被提前并成一段
            return True
        if self._is_pdf_code_line(line) or self._is_pdf_example_header_line(line):
            return True
        if self._is_pdf_page_number_line(stripped) or self._is_pdf_dot_leader_line(stripped):
            return True
        if self._is_pdf_list_like_line(line) or self._is_pdf_heading_like_line(line):
            return True
        return False

    def _join_pdf_reflow_lines(self, current_line, next_line):  # 2026-04-03 20:05:00 修改：新增PDF断行拼接，修复单词尾部被拆到下一行
        current = current_line.rstrip()
        next_text = next_line.lstrip()
        if not current:
            return next_text
        if not next_text:
            return current
        current_word_match = re.search(r'([A-Za-z]+)$', current)
        next_word_match = re.match(r'([a-z]+)', next_text)
        current_word = current_word_match.group(1) if current_word_match else ''
        next_word = next_word_match.group(1) if next_word_match else ''
        if current.endswith('-'):
            return current[:-1] + next_text
        if current_word and next_word and len(next_word) <= 2 and current_word.lower() not in {
            'a', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'do', 'go', 'he', 'i', 'if', 'in', 'is', 'it', 'me',
            'my', 'no', 'of', 'on', 'or', 'so', 'to', 'up', 'us', 'we', 'you'
        }:
            return current + next_text
        return f"{current} {next_text}"

    def _is_pdf_output_heading_line(self, line):  # 2026-04-03 20:20:00 修改：新增PDF输出标题识别，保护控制台输出块的逐行显示
        stripped = re.sub(r'\s+', ' ', (line or '').strip())
        if not stripped:
            return False
        return stripped.lower() in {
            'what you should see',
            'output',
            'expected output'
        }

    def _is_pdf_output_line(self, line):  # 2026-04-03 20:20:00 修改：新增PDF输出行识别，避免示例输出被Markdown合并成同一段
        stripped = (line or '').rstrip()
        if not stripped:
            return False
        return bool(re.match(r'^\s*\d+\s{2,}\S+', stripped))

    def _protect_pdf_output_blocks(self, text):  # 2026-04-03 20:20:00 修改：新增PDF输出块保护，保持“所见输出”逐行排版
        lines = (text or '').split('\n')
        result = []
        index = 0
        while index < len(lines):
            line = lines[index]
            result.append(line)
            if not self._is_pdf_output_heading_line(line):
                index += 1
                continue
            index += 1
            while index < len(lines) and not lines[index].strip():
                result.append(lines[index])
                index += 1
            block_lines = []
            while index < len(lines):
                candidate = lines[index]
                if not candidate.strip():
                    break
                if self._is_pdf_output_line(candidate):
                    block_lines.append(candidate.rstrip())
                    index += 1
                    continue
                break
            if block_lines:
                result.append('```text')
                result.extend(block_lines)
                result.append('```')
                continue
        return '\n'.join(result)

    def _reflow_pdf_paragraph_lines(self, text):  # 2026-04-03 20:05:00 修改：新增PDF正文段落重组，减少一行被拆成两行的问题
        lines = (text or '').split('\n')
        reflowed_lines = []
        index = 0
        while index < len(lines):
            line = lines[index]
            stripped = line.strip()
            if not stripped:
                if reflowed_lines and reflowed_lines[-1]:
                    reflowed_lines.append('')
                index += 1
                continue
            if self._is_pdf_reflow_excluded_line(line):
                reflowed_lines.append(stripped if not self._is_pdf_code_line(line) else line.rstrip())
                index += 1
                continue
            current = stripped
            index += 1
            while index < len(lines):
                candidate = lines[index]
                candidate_stripped = candidate.strip()
                if not candidate_stripped:
                    break
                if self._is_pdf_reflow_excluded_line(candidate):
                    break
                if re.search(r'[.!?。！？:：]$', current):
                    break
                current = self._join_pdf_reflow_lines(current, candidate_stripped)
                index += 1
            reflowed_lines.append(current)
        return '\n'.join(reflowed_lines)

    def _merge_pdf_toc_lines(self, text):
        lines = text.split('\n')
        merged_lines = []
        index = 0
        while index < len(lines):
            line = lines[index]
            next_line = lines[index + 1] if index + 1 < len(lines) else None
            next_next_line = lines[index + 2] if index + 2 < len(lines) else None
            stripped = line.strip()
            next_stripped = (next_line or '').strip()
            next_next_stripped = (next_next_line or '').strip()
            if (
                stripped and not self._is_pdf_page_number_line(stripped) and not self._is_pdf_dot_leader_line(stripped)
                and self._is_pdf_dot_leader_line(next_stripped) and self._is_pdf_page_number_line(next_next_stripped)
            ):
                merged_lines.append(f"{line.rstrip()} {next_stripped} {next_next_stripped}")
                index += 3
                continue
            if (
                self._is_pdf_dot_leader_line(stripped) and self._is_pdf_page_number_line(next_stripped)
                and merged_lines and merged_lines[-1].strip()
            ):
                merged_lines[-1] = f"{merged_lines[-1].rstrip()} {stripped} {next_stripped}"
                index += 2
                continue
            if (
                stripped and next_stripped and self._is_pdf_page_number_line(next_stripped)
                and (
                    re.search(r'(?:[.·•∙]\s*){4,}$', stripped)
                    or (len(stripped) <= 120 and not re.search(r'[。！？!?：:；;]$', stripped))
                )
            ):
                merged_lines.append(f"{line.rstrip()} {next_stripped}")
                index += 2
                continue
            merged_lines.append(line)
            index += 1
        return '\n'.join(merged_lines)

    def _is_pdf_example_header_line(self, line):
        stripped = (line or '').strip().lower()
        if not stripped:
            return False
        return stripped in {
            'markdown',
            'html',
            'output',
            'result'
        } or bool(re.fullmatch(r'(?:markdown|html)\s{2,}(?:markdown|html)', stripped))

    def _is_pdf_code_line(self, line):
        stripped = (line or '').strip()
        if not stripped:
            return False
        if self._is_pdf_toc_entry_line(line):
            return False
        # 2026-12-19 09:41 修改：R40方案一——版权/出版元数据行不判为代码（作用：避免ISBN、热线、开本等被包进代码块；目的：修复版权页误判代码）
        if self._is_pdf_copyright_metadata_line(line):
            return False
        indent = len(line) - len(line.lstrip(' '))
        if '\t' in line:
            return True
        # 2026-12-19 09:41 修改：R40方案一——缩进判代码增加“不含中文且含明确代码符号”约束（作用：排除中文元数据/装饰文字误判；目的：降低缩进启发式误伤）
        if indent >= 4 and not re.search(r'[\u4e00-\u9fff]', stripped) and re.search(r'(?:print\s*\(|return\b|import\b|from\b|class\b|def\b|for\b|while\b|if\b|elif\b|else:|try:|except\b|with\b|==|!=|>=|<=|=[^=]|[;{}])', stripped):
            return True
        patterns = [
            r'^#{1,6}\s+\S+',
            r'^(?:\d+\s+)?(?:from\s+\w+\s+import\s+.+|import\s+\w+.*|def\s+\w+\s*\(|class\s+\w+|for\s+.+:|while\s+.+:|if\s+.+:|elif\s+.+:|else:|try:|except\b.*:|with\s+.+:|return\b|print\s*\(|[A-Za-z_][\w\.]*\s*=)',
            r'^(?:\d+\s+)?["\'].*["\'](?:\s{2,}#.*)?$',
            r'^(?:\d+\s+)?</?[A-Za-z][^>]*>.*$',
            r'^[=-]{3,}$'
        ]
        if any(re.match(pattern, stripped) for pattern in patterns):
            return True
        if '#' in stripped and ('=' in stripped or '\\' in stripped or '"' in stripped or "'" in stripped):
            return True
        if re.search(r'</?[A-Za-z][^>]*>', stripped):
            return True
        return False

    def _protect_pdf_code_blocks(self, text):
        lines = text.split('\n')
        result = []
        index = 0
        while index < len(lines):
            line = lines[index]
            next_line = lines[index + 1] if index + 1 < len(lines) else ''
            if self._is_pdf_code_line(line) or (
                self._is_pdf_example_header_line(line)
                and (self._is_pdf_code_line(next_line) or self._is_pdf_example_header_line(next_line))
            ):
                block_lines = [line]
                index += 1
                while index < len(lines):
                    candidate = lines[index]
                    next_candidate = lines[index + 1] if index + 1 < len(lines) else ''
                    if not candidate.strip():
                        if self._is_pdf_code_line(next_candidate) or self._is_pdf_example_header_line(next_candidate):
                            block_lines.append(candidate)
                            index += 1
                            continue
                        break
                    if self._is_pdf_code_line(candidate) or self._is_pdf_example_header_line(candidate):
                        block_lines.append(candidate)
                        index += 1
                        continue
                    break
                result.append('```text')
                result.extend(block_lines)
                result.append('```')
                continue
            result.append(line)
            index += 1
        return '\n'.join(result)

    def _escape_pdf_markdown_syntax(self, text):
        escaped_lines = []
        in_code_block = False
        for line in text.split('\n'):
            stripped = line.lstrip()
            if stripped.startswith('```'):
                in_code_block = not in_code_block
                escaped_lines.append(line)
                continue
            if in_code_block or not stripped:
                escaped_lines.append(line)
                continue
            leading = line[:len(line) - len(stripped)]
            if re.match(r'^#{1,6}\s', stripped):
                escaped_lines.append(f"{leading}\\{stripped}")
                continue
            if re.match(r'^>\s', stripped):
                escaped_lines.append(f"{leading}\\{stripped}")
                continue
            if re.match(r'^---+$', stripped):
                escaped_lines.append(f"{leading}\\{stripped}")
                continue
            if re.match(r'^\d+\.\s+.+[.·]{4,}\s+(?:\d+|[ivxlcdm]+)$', stripped, flags=re.IGNORECASE):
                escaped_lines.append(f"{leading}{re.sub(r'^(\\d+)\\.', r'\\1\\.', stripped, count=1)}")
                continue
            if re.search(r'</?[A-Za-z][^>]*>', stripped):
                escaped_lines.append(f"{leading}{stripped.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')}")
                continue
            escaped_lines.append(line)
        return '\n'.join(escaped_lines)

    def _postprocess_pdf_page_text(self, text):
        text = self._normalize_pdf_page_text(text)
        if not text:
            return ''
        # 2026-12-19 09:41 修改：R40方案一——目录页在目录续行合并前直接格式化（作用：避免双栏目录被续行合并规则错误拼接；目的：保持双栏目录结构与页码准确）
        if self._is_probable_pdf_toc_page(text):
            text = self._format_pdf_toc_page_text(text)
            text = self._escape_pdf_markdown_syntax(text)
            return self._normalize_pdf_page_text(text)
        text = self._merge_pdf_toc_lines(text)
        if self._is_probable_pdf_toc_page(text):  # 2026-04-03 19:10:00 修改：目录页走专用文本输出，避免被包成代码块
            text = self._format_pdf_toc_page_text(text)
            text = self._escape_pdf_markdown_syntax(text)
            return self._normalize_pdf_page_text(text)
        text = self._reflow_pdf_paragraph_lines(text)  # 2026-04-03 20:05:00 修改：先做正文重组，再做代码保护，降低断行与误入代码块问题
        text = self._protect_pdf_output_blocks(text)  # 2026-04-03 20:20:00 修改：保护编号输出块，避免“所见输出”逐行内容被合并渲染
        text = self._protect_pdf_code_blocks(text)
        text = self._escape_pdf_markdown_syntax(text)
        return self._normalize_pdf_page_text(text)

    # ===== 2026-12-19 10:20 新增：R40方案二——PyMuPDF几何感知文本抽取（作用：按block/span/bbox/font/color恢复阅读顺序；目的：根治混排PDF目录/代码/旁注/页眉页脚混乱；异常时回退旧pdftotext链路） =====
    def _get_pymupdf_module(self):
        for module_name in ('fitz', 'pymupdf'):  # 2026-12-19 10:20 新增：R40方案二——兼容新旧PyMuPDF导入名（作用：避免依赖单一模块名；目的：兼容Win7_32bit打包环境）
            try:
                return __import__(module_name)
            except Exception:
                continue
        return None

    def _sanitize_pdf_geom_line(self, text, preserve_spaces=False):
        text = (text or '').replace('\r', ' ').replace('\n', ' ').replace('\xa0', ' ')
        text = text.replace('\uf086', ' → ')
        text = re.sub(r'^(\s*)[\x89\uf0a7\uf0b7]\s*', r'\1- ', text)
        text = text.replace('\x89', '').replace('\uf0a7', '').replace('\uf0b7', '')
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\uf000-\uf0ff]', '', text)
        if preserve_spaces:
            return text.rstrip()
        return re.sub(r'[ \t]{2,}', ' ', text).strip()

    def _join_pdf_geom_texts(self, left, right):
        left = (left or '').rstrip()
        right = (right or '').lstrip()
        if not left:
            return right
        if not right:
            return left
        if left.endswith('-') and len(left) >= 2 and left[-2].isalpha() and right[:1].islower():
            return left + right
        # 2026-12-19 10:40 修改：R40方案二——连接标点类补充破折号/省略号（作用：避免“—— Hangman”等标题在拼接处出现多余空格；目的：题名与正文拼接自然）
        if re.search(r'[\u4e00-\u9fff，。、；：？！“”‘’（）《》—…]$', left) or re.match(r'^[\u4e00-\u9fff，。、；：？！“”‘’（）《》—…]', right):
            return left + right
        return left + ' ' + right

    def _normalize_pdf_geom_title(self, text):
        # 2026-12-19 10:40 修改：R40方案二——标题规范化保留编号小数点（如1.1/8.8/25.2），仅清理引导点、CJK间空格与标点空格，并为章/节/附录编号后补空格（作用：避免目录编号被破坏、层级标题难读；目的：目录标题准确清晰）
        text = text or ''
        text = re.sub(r'[.·•∙…]{2,}', ' ', text)
        text = text.replace('\t', ' ')
        text = re.sub(r'\s+', ' ', text).strip()
        text = re.sub(r'\s*(—+)\s*', r'\1', text)
        text = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', text)
        text = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[，。、；：？！])', '', text)
        text = re.sub(r'\s+(?=[，。、；：？！（【《”’])', '', text)
        text = re.sub(r'^(第\s*\d+\s*章)\s*', lambda m: re.sub(r'\s+', '', m.group(1)) + ' ', text)
        text = re.sub(r'^(\d+(?:\.\d+)+)\s*', r'\1 ', text)
        text = re.sub(r'^(附录\s*[A-Za-z])\s*', lambda m: re.sub(r'\s+', '', m.group(1)) + ' ', text)
        return text.strip()

    def _is_pdf_geom_monospace_font(self, font_name):
        lowered = (font_name or '').lower()
        return any(token in lowered for token in ('courier', 'consolas', 'menlo', 'monaco', 'lucidaconsole', 'typewriter', 'mono', 'sourcecode', 'firacode', 'inconsolata'))

    def _is_pdf_geom_aside_font(self, font_name):
        lowered = (font_name or '').lower()
        return any(token in lowered for token in ('fzktjw', 'fzkatjw', 'kaiti', 'simkai', 'stkaiti', 'kaiu'))

    def _is_pdf_geom_heading_font(self, font_name):
        lowered = (font_name or '').lower()
        return any(token in lowered for token in ('fzhtjw', 'fzchjw', 'fzchyw', 'fzltzh', 'fzdht', 'heiti', 'simhei', 'yahei'))

    def _is_pdf_geom_short_kaiti_line(self, raw_line):
        # 2026-12-20 12:50 新增：R63方案A——判断原始行是否为“1~2字纯楷体”短拟声字（作用：仅对这类倾斜短字放行，避免丢字如第9页“嗒”；目的：不误伤长旋转文字/其他字体装饰）
        parts_chars = 0
        kaiti_chars = 0
        for span in raw_line.get('spans') or []:
            font_name = str(span.get('font') or '')
            if 'armorpiercing' in font_name.lower():  # 与主循环一致：过滤装饰字体碎片
                continue
            span_text = str(span.get('text') or '')
            if not span_text:
                continue
            plain_len = len(re.sub(r'\s+', '', span_text))
            if plain_len:
                parts_chars += plain_len
                if self._is_pdf_geom_aside_font(font_name):
                    kaiti_chars += plain_len
        if parts_chars < 1 or parts_chars > 2:
            return False
        return kaiti_chars == parts_chars

    def _build_pdf_geom_block(self, raw_block):
        raw_lines = raw_block.get('lines') or []
        lines = []
        font_chars = {}
        letter_chars = 0
        cjk_chars = 0
        mono_chars = 0
        white_chars = 0
        aside_chars = 0  # 2026-12-19 10:40 新增：R40方案二——统计旁注楷体字符数（作用：识别含楷体片段的混排块；目的：避免气泡说明被误判为代码）
        max_size = 0.0
        for raw_line in raw_lines:
            direction = raw_line.get('dir') or (1, 0)
            try:
                dir_x = float(direction[0])
                dir_y = float(direction[1])
            except Exception:
                dir_x, dir_y = 1.0, 0.0
            if dir_x < 0.85 or abs(dir_y) > 0.35:  # 过滤角度较大的旋转/竖排装饰文字
                # 2026-12-20 12:50 修改：R63方案A——倾斜的短小楷体拟声字（1~2字，如第9/98页漫画上方“嗒”）不再丢弃（作用：恢复因方向过滤被丢的汉字；目的：旁注引用块内容完整且不误伤其他旋转装饰文字）
                if not (dir_x >= 0.6 and abs(dir_y) <= 0.8 and self._is_pdf_geom_short_kaiti_line(raw_line)):
                    continue
            parts = []
            for span in raw_line.get('spans') or []:
                font_name = str(span.get('font') or '')
                lowered = font_name.lower()
                if 'armorpiercing' in lowered:  # 过滤装饰字体碎片
                    continue
                span_text = str(span.get('text') or '')
                if not span_text:
                    continue
                parts.append(span_text)
                try:
                    span_size = float(span.get('size') or 0)
                except Exception:
                    span_size = 0.0
                if span_size > max_size:
                    max_size = span_size
                plain_len = len(re.sub(r'\s+', '', span_text))
                if plain_len:
                    font_chars[font_name] = font_chars.get(font_name, 0) + plain_len
                    letter_chars += plain_len
                    cjk_chars += len(re.findall(r'[\u4e00-\u9fff]', span_text))
                    if self._is_pdf_geom_monospace_font(font_name):
                        mono_chars += plain_len
                    if self._is_pdf_geom_aside_font(font_name):  # 2026-12-19 10:40 新增：R40方案二——记录楷体旁注字符
                        aside_chars += plain_len
                color = span.get('color')
                if color is not None:
                    try:
                        if int(color) == 16777215:
                            white_chars += len(span_text.strip())
                    except Exception:
                        pass
            line_text = self._sanitize_pdf_geom_line(''.join(parts))
            if line_text:
                lines.append(line_text)
        if not lines:
            return None
        bbox = raw_block.get('bbox') or (0, 0, 0, 0)
        flat_text = ''
        for line_text in lines:
            flat_text = self._join_pdf_geom_texts(flat_text, line_text)
        dominant_font = max(font_chars.items(), key=lambda kv: kv[1])[0] if font_chars else ''
        return {
            'lines': lines,
            'text': '\n'.join(lines),
            'flat_text': flat_text.strip(),
            'bbox': tuple(float(v) for v in bbox),
            'x0': float(bbox[0]), 'y0': float(bbox[1]), 'x1': float(bbox[2]), 'y1': float(bbox[3]),
            'max_size': max_size,
            'dominant_font': dominant_font,
            'line_count': len(lines),
            'mono_ratio': (mono_chars / letter_chars) if letter_chars else 0.0,
            'cjk_ratio': (cjk_chars / letter_chars) if letter_chars else 0.0,
            'white_ratio': (white_chars / letter_chars) if letter_chars and white_chars else 0.0,
            'aside_ratio': (aside_chars / letter_chars) if letter_chars and aside_chars else 0.0,  # 2026-12-19 10:40 新增：R40方案二——楷体占比
            'has_aside_font': aside_chars > 0,  # 2026-12-19 10:40 新增：R40方案二——是否含楷体旁注字体
        }

    def _is_pdf_geom_running_header_footer(self, block, page_height):
        text = block['text']
        if self._is_pdf_production_footer_line(text):
            return True
        compact = re.sub(r'\s+', ' ', text.strip())
        if block['y1'] <= 68:
            if self._is_pdf_toc_running_header_line(compact):
                return True
            if re.fullmatch(r'(?:\d+|[ivxlcdm]+)', compact, flags=re.IGNORECASE):
                return True
            if re.match(r'^(?:\d+|[ivxlcdm]+)\s+\S', compact, flags=re.IGNORECASE) or re.search(r'\s(?:\d+|[ivxlcdm]+)$', compact, flags=re.IGNORECASE):
                return True
        if block['y0'] >= page_height - 42:
            if re.fullmatch(r'(?:\d+|[ivxlcdm]+|[-—–]\s*\d+\s*[-—–])', compact, flags=re.IGNORECASE):
                return True
        return False

    def _is_pdf_geom_metadata_line(self, line):
        if self._is_pdf_copyright_metadata_line(line):
            return True
        if re.search(r'(定价|读者服务热线|印装质量热线|反盗版热线|广告经营许可证|书号|印数|印次)', line or ''):
            return True
        if re.fullmatch(r'[\u4e00-\u9fff]{2,8}\s*印刷', (line or '').strip()):
            return True
        return False

    def _is_pdf_geom_metadata_block(self, block):
        if block['max_size'] > 10.0:
            return False
        if self._is_pdf_geom_metadata_line(block['text'].replace('\n', ' ')):
            return True
        return any(self._is_pdf_geom_metadata_line(line) for line in block['lines'])

    def _match_pdf_geom_toc_entry(self, text):
        cleaned = re.sub(r'\s+', ' ', (text or '').replace('\t', ' ')).strip()
        if not cleaned:
            return None
        entry_match = re.fullmatch(
            r'(?P<title>.+?)(?:\s*(?:[.·•∙…]\s*){2,}|\s*…+\s*)(?P<page>\d{1,4}(?:\s*[-–—]\s*\d{1,4})?)',
            cleaned
        )
        if not entry_match:
            return None
        title = self._normalize_pdf_geom_title(entry_match.group('title'))
        page = entry_match.group('page').strip()
        if not title:
            return None
        return title, page

    def _is_pdf_geom_toc_heading_text(self, text):
        return bool(re.fullmatch(r'(?:目\s*录|contents|table of contents)', re.sub(r'\s+', ' ', text or '').strip(), flags=re.IGNORECASE))

    def _format_pdf_geom_toc_page(self, blocks, page_width, has_heading):
        heading_text = '目录'
        rows = []
        for block in blocks:
            compact_text = block['text'].replace('\n', ' ').strip()
            if self._is_pdf_geom_toc_heading_text(compact_text):
                if re.search(r'contents', compact_text, flags=re.IGNORECASE):
                    heading_text = 'Contents'
                continue
            parsed = self._match_pdf_geom_toc_entry(compact_text)
            rows.append({
                'x0': block['x0'],
                'y0': block['y0'],
                'raw': re.sub(r'\s+', ' ', compact_text).strip(),
                'parsed': parsed,
            })
        left_rows = sorted([r for r in rows if r['x0'] < page_width / 2.0], key=lambda r: (r['y0'], r['x0']))
        right_rows = sorted([r for r in rows if r['x0'] >= page_width / 2.0], key=lambda r: (r['y0'], r['x0']))
        output_lines = [f'### {heading_text}'] if has_heading else []
        for column_rows in (left_rows, right_rows):
            if not column_rows:
                continue
            base_x0 = min(r['x0'] for r in column_rows)
            pending = None
            entries = []
            for row in column_rows:
                parsed = row['parsed']
                if parsed:
                    title, page = parsed
                    row_x0 = row['x0']  # 2026-12-19 10:40 修改：R40方案二——合并续行后条目x0取起始行与续行的较小值（作用：避免续行缩进导致章/节层级被误判加深；目的：目录层级正确）
                    if pending is not None:
                        pending_x0, pending_title = pending
                        is_numbered = bool(re.match(r'^(?:第\s*\d+\s*章|附录\s*[A-Za-z]|\d+\.\d+)', title))
                        if (not is_numbered) or row['x0'] > pending_x0 + 5:  # 目录续行与当前条目合并
                            title = self._join_pdf_geom_texts(pending_title, title)
                            row_x0 = min(pending_x0, row['x0'])
                        else:
                            entries.append((pending_x0, pending_title, ''))
                        pending = None
                    entries.append((row_x0, title, page))
                else:
                    plain_title = self._normalize_pdf_geom_title(row['raw'])
                    if not plain_title:
                        continue
                    if pending is not None:
                        entries.append((pending[0], pending[1], ''))
                    pending = (row['x0'], plain_title)
            if pending is not None:
                entries.append((pending[0], pending[1], ''))
            for x0, title, page in entries:
                level = max(0, min(3, int(round((x0 - base_x0) / 20.0))))
                indent = '  ' * level
                if page:
                    output_lines.append(f'{indent}- {title} — {page}')
                else:
                    output_lines.append(f'{indent}- {title}')
        return '\n'.join(output_lines)

    def _is_pdf_geom_code_block(self, block):
        if self._is_pdf_geom_metadata_block(block):
            return False
        # 2026-12-19 10:40 修改：R40方案二——含楷体片段的短块（气泡内print示例等）不判为代码（作用：避免气泡说明被拆成代码围栏；目的：旁注完整进入引用块）
        if block.get('has_aside_font') and block.get('line_count', 0) <= 2:
            return False
        if self._is_pdf_geom_aside_font(block.get('dominant_font', '')):
            return False
        if block['mono_ratio'] >= 0.75 and block['cjk_ratio'] <= 0.35 and block['max_size'] <= 10.5:
            if block['line_count'] >= 2:
                return True
            if re.search(r'(?:[=(){}\[\];]|>>>|import\s|print\s*\(|def\s|class\s)', block['text']):
                return True
        return False

    def _is_pdf_geom_heading_block(self, block):
        compact = re.sub(r'\s+', '', block['text'])
        if not compact or len(compact) > 24:
            return False
        if re.match(r'^(?:图|表)\s*\d', block['text'].strip()):
            return False
        if re.search(r'[。；，、：,.!?！？]$', compact):
            return False
        if self._is_pdf_geom_heading_font(block['dominant_font']) and block['max_size'] >= 9.0:
            return True
        if block['max_size'] >= 11.5:
            return True
        return False

    def _is_pdf_geom_aside_candidate(self, block, page_width):
        # 2026-12-19 10:40 修改：R40方案二——旁注只按块内是否含楷体旁注字体判断，移除“右侧窄栏”误判规则（作用：避免正文绕排插图形成的右侧窄行被误判为旁注，同时覆盖含楷体片段的混排气泡块；目的：第33页正文整段连续、气泡完整）
        if self._is_pdf_geom_metadata_block(block):
            return False
        if re.match(r'^(?:图|表)\s*\d', block['text'].strip()):
            return False
        return bool(block.get('has_aside_font'))

    def _merge_pdf_geom_code_blocks(self, code_blocks):
        code_blocks = sorted(code_blocks, key=lambda b: (b['y0'], b['x0']))
        merged = []
        for block in code_blocks:
            if merged:
                last = merged[-1]
                if abs(block['x0'] - last['x0']) <= 18 and -2 <= (block['y0'] - last['y1']) <= 16:
                    last['lines'].extend(block['lines'])
                    last['text'] = '\n'.join(last['lines'])
                    last['x0'] = min(last['x0'], block['x0'])
                    last['y0'] = min(last['y0'], block['y0'])
                    last['x1'] = max(last['x1'], block['x1'])
                    last['y1'] = max(last['y1'], block['y1'])
                    last['line_count'] = len(last['lines'])
                    continue
            merged.append({
                'lines': list(block['lines']),
                'text': block['text'],
                'x0': block['x0'], 'y0': block['y0'], 'x1': block['x1'], 'y1': block['y1'],
                'line_count': block['line_count'],
            })
        return merged

    def _build_pdf_geom_aside_groups(self, blocks, page_width):
        candidates = [b for b in blocks if self._is_pdf_geom_aside_candidate(b, page_width)]
        candidate_ids = set(id(b) for b in candidates)
        groups = []
        for block in sorted(candidates, key=lambda b: (b['y0'], b['x0'])):
            placed = False
            for group in groups:
                horizontal_overlap = min(block['x1'], group['x1']) - max(block['x0'], group['x0']) > 0
                same_band = abs(block['x0'] - group['x0']) <= 20
                gap = block['y0'] - group['y1']
                # 2026-12-19 10:40 修改：R40方案二——气泡分组纵向下界放宽到-16（作用：兼容轻微倾斜气泡逐行bbox纵向重叠；目的：第30页倾斜气泡合并为一个引用块）
                if (horizontal_overlap or same_band) and -16 <= gap <= 26:
                    group['blocks'].append(block)
                    group['x0'] = min(group['x0'], block['x0'])
                    group['y0'] = min(group['y0'], block['y0'])
                    group['x1'] = max(group['x1'], block['x1'])
                    group['y1'] = max(group['y1'], block['y1'])
                    placed = True
                    break
            if not placed:
                groups.append({'blocks': [block], 'x0': block['x0'], 'y0': block['y0'], 'x1': block['x1'], 'y1': block['y1']})
        excluded_ids = set(candidate_ids)
        for group in groups:
            best = None
            for block in blocks:
                if id(block) in excluded_ids or block['y0'] >= group['y0'] or block['y1'] < group['y0'] - 16:
                    continue
                if not self._is_pdf_geom_heading_block(block):
                    continue
                if min(block['x1'], group['x1']) - max(block['x0'], group['x0']) <= 0:
                    continue
                if best is None or block['y1'] > best['y1']:
                    best = block
            if best is not None:
                group['blocks'].append(best)
                group['x0'] = min(group['x0'], best['x0'])
                group['y0'] = min(group['y0'], best['y0'])
                group['x1'] = max(group['x1'], best['x1'])
                group['y1'] = max(group['y1'], best['y1'])
                excluded_ids.add(id(best))
        for group in groups:
            group['blocks'].sort(key=lambda b: (b['y0'], b['x0']))
        groups.sort(key=lambda g: (g['y0'], g['x0']))
        # 2026-12-20 12:50 新增：R63方案A——合并同页相邻且相同的单字楷体旁注组（作用：第9/98页分散的“嗒”不再各自成引用块；目的：输出一行紧凑引用）
        groups = self._merge_pdf_geom_single_char_aside_groups(groups)
        return groups, excluded_ids

    def _is_pdf_geom_single_char_kaiti_block(self, block):
        # 2026-12-20 12:50 新增：R63方案A——判断块是否为“单个汉字且全部为楷体”的短拟声字块（如“嗒”）
        compact = re.sub(r'\s+', '', block.get('flat_text') or '')
        if len(compact) != 1 or not re.fullmatch(r'[\u4e00-\u9fff]', compact):
            return False
        return block.get('aside_ratio', 0.0) >= 0.99

    def _merge_pdf_geom_single_char_aside_groups(self, groups):
        # 2026-12-20 12:50 新增：R63方案A——合并同页纵向相邻（<=24pt）且文本相同的单字楷体旁注组（作用：避免分散单字被拆成多个引用块；目的：保持原阅读顺序且仅作用于纯单字楷体组，不影响其他旁注）
        merged = []
        for group in groups:
            single_text = None
            blocks = group.get('blocks') or []
            if blocks and all(self._is_pdf_geom_single_char_kaiti_block(b) for b in blocks):
                texts = set(re.sub(r'\s+', '', b.get('flat_text') or '') for b in blocks)
                if len(texts) == 1:
                    single_text = next(iter(texts))
            if single_text is not None:
                target = None
                for existing in merged:
                    if existing.get('_single_char_kaiti') != single_text:
                        continue
                    if abs(group['y0'] - existing['y0']) <= 24:
                        target = existing
                        break
                if target is not None:
                    target['blocks'].extend(blocks)
                    target['blocks'].sort(key=lambda b: (b['y0'], b['x0']))
                    target['x0'] = min(target['x0'], group['x0'])
                    target['y0'] = min(target['y0'], group['y0'])
                    target['x1'] = max(target['x1'], group['x1'])
                    target['y1'] = max(target['y1'], group['y1'])
                    continue
                group['_single_char_kaiti'] = single_text
            merged.append(group)
        return merged

    def _is_pdf_geom_aside_title_font(self, font_name):
        # 2026-12-19 10:40 新增：R40方案二——判断气泡标题字体（作用：仅粗楷体或标题字体才视为气泡标题；目的：避免第30页气泡普通首行被误当标题）
        lowered = (font_name or '').lower()
        if 'fzkatjw' in lowered:
            return True
        return self._is_pdf_geom_heading_font(font_name)

    def _build_pdf_geom_aside_rows(self, group_blocks):
        # 2026-12-19 10:40 新增：R40方案二——将气泡块按视觉行组装（作用：支持同一行左右分栏碎片横向配对，同时保持倾斜逐行块为独立行；目的：双栏/倾斜旁注阅读顺序正确）
        rows = []
        for block in sorted(group_blocks, key=lambda b: (b['y0'], b['x0'])):
            if not block['flat_text'].strip():
                continue
            placed = False
            for row in rows:
                overlap = min(block['y1'], row['y1']) - max(block['y0'], row['y0'])
                min_height = max(1.0, min(block['y1'] - block['y0'], row['y1'] - row['y0']))
                side_by_side = min(block['x1'], row['x1']) - max(block['x0'], row['x0']) <= 2
                if side_by_side and overlap >= min_height * 0.6:
                    row['items'].append(block)
                    row['x0'] = min(row['x0'], block['x0'])
                    row['x1'] = max(row['x1'], block['x1'])
                    row['y0'] = min(row['y0'], block['y0'])
                    row['y1'] = max(row['y1'], block['y1'])
                    row['max_size'] = max(row['max_size'], block['max_size'])
                    placed = True
                    break
            if not placed:
                rows.append({
                    'items': [block],
                    'x0': block['x0'], 'y0': block['y0'], 'x1': block['x1'], 'y1': block['y1'],
                    'max_size': block['max_size'],
                    'dominant_font': block['dominant_font'],
                })
        result = []
        for row in rows:
            row['items'].sort(key=lambda b: b['x0'])
            flat = ''
            for item in row['items']:
                flat = self._join_pdf_geom_texts(flat, item['flat_text'].strip())
            row['text'] = flat.strip()
            row['first_block'] = row['items'][0]
            result.append(row)
        result.sort(key=lambda r: (r['y0'], r['x0']))
        return result

    def _format_pdf_geom_aside_group(self, group):
        # 2026-12-19 10:40 修改：R40方案二——旁注先按视觉行组装并横向配对，再按行合并段落，标题需为气泡标题字体（作用：修复倾斜/双栏气泡错位与标题误判；目的：旁注引用块完整连贯）
        # 2026-12-20 12:50 新增：R63方案A——由多个相同单字楷体（如“嗒”）组成的组直接输出为一行紧凑引用（作用：避免“嗒嗒”粘连或多个分行引用块；目的：与版本二单行“> 嗒 嗒 …”样式一致）
        group_blocks = group.get('blocks') or []
        if len(group_blocks) >= 2 and all(self._is_pdf_geom_single_char_kaiti_block(b) for b in group_blocks):
            single_chars = [re.sub(r'\s+', '', b.get('flat_text') or '') for b in sorted(group_blocks, key=lambda b: (b['y0'], b['x0']))]
            if len(set(single_chars)) == 1:
                return '> ' + ' '.join(single_chars)
        rows = self._build_pdf_geom_aside_rows(group['blocks'])
        if not rows:
            return ''
        has_title = False
        first_row = rows[0]
        first_block = first_row['first_block']
        if len(rows) > 1 and len(first_row['items']) == 1:
            first_compact = re.sub(r'\s+', '', first_row['text'])
            gap_to_next = rows[1]['y0'] - first_row['y1']
            if (len(first_compact) <= 16 and gap_to_next <= 12
                    and not re.search(r'[。；，、：,.!?！？]$', first_compact)
                    and self._is_pdf_geom_aside_title_font(first_block['dominant_font'])):
                has_title = True
        body_rows = rows[1:] if has_title else rows
        min_x0 = min(r['x0'] for r in body_rows) if body_rows else group['x0']
        paragraphs = []
        current = ''
        previous_row = None
        for row in body_rows:
            text = row['text'].strip()
            if not text:
                continue
            if previous_row is None:
                current = text
            else:
                gap = row['y0'] - previous_row['y1']
                indented = row['x0'] > min_x0 + 8
                prev_ends = bool(re.search(r'[。！？：；.!?]$', current))
                same_para = gap <= 8 and not (indented and prev_ends) and abs(row['max_size'] - previous_row['max_size']) <= 1.5
                if same_para:
                    current = self._join_pdf_geom_texts(current, text)
                else:
                    paragraphs.append(current)
                    current = text
            previous_row = row
        if current:
            paragraphs.append(current)
        if not paragraphs:
            return ''
        lines = []
        if has_title:
            lines.append(f"> **{first_row['text'].strip()}**")
            lines.append('>')
        lines.append(f'> {paragraphs[0]}')
        for paragraph in paragraphs[1:]:
            lines.append('>')
            lines.append(f'> {paragraph}')
        return '\n'.join(lines)

    def _is_pdf_geom_list_marker(self, text):
        stripped = (text or '').strip()
        if stripped.startswith('- '):
            return True
        if re.match(r'^\d+[.)]\s+\S', stripped):
            return True
        if re.match(r'^[（(]\d+[)）]\s*\S', stripped):
            return True
        if re.match(r'^\([a-zA-Z]\)\s+\S', stripped):
            return True
        return False

    def _can_append_to_pdf_geom_item(self, item, block):
        gap = block['y0'] - item['y1']
        if gap > 8.0:
            return False
        last_size = item.get('last_size', block['max_size'])
        if abs(block['max_size'] - last_size) > 1.0:
            return False
        return block['x0'] - item.get('last_x0', item['x0']) <= 16

    def _classify_pdf_geom_block(self, block):
        flat_text = block['flat_text'].strip()
        if not flat_text:
            return 'skip', ''
        if block['white_ratio'] >= 0.6 and len(re.sub(r'\s+', '', flat_text)) <= 40:
            return 'bold_title', flat_text
        if self._is_pdf_geom_metadata_block(block):
            return 'metadata', block['lines']
        if re.match(r'^(?:图|表)\s*\d+[-–—]\d+', flat_text):
            return 'caption', flat_text
        if self._is_pdf_geom_list_marker(flat_text):
            return 'list', flat_text
        if self._is_pdf_geom_heading_block(block):
            heading_text = re.sub(r'(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])', '', flat_text)
            return 'heading', heading_text
        return 'body', flat_text

    def _format_pdf_geom_body_page(self, blocks, page_width, page_height, image_items=None, table_items=None):  # 2026-12-19 10:50 修改：R45需求2——新增table_items参数（作用：接收PDF表格GFM结构化项并参与版面坐标排序；目的：恢复PDF表格结构化输出）
        # 2026-12-19 10:27 修改：R43第1项——支持图片占位项参数image_items（作用：让图片按版面y/x坐标参与阅读顺序排序；目的：图片在图文混排中可原位锚定而非只能堆在页尾）
        raw_code_blocks = [b for b in blocks if self._is_pdf_geom_code_block(b)]
        code_blocks = self._merge_pdf_geom_code_blocks(raw_code_blocks)
        code_ids = set(id(b) for b in raw_code_blocks)
        others = []
        for block in blocks:
            if id(block) in code_ids:
                continue
            center_x = (block['x0'] + block['x1']) / 2.0
            center_y = (block['y0'] + block['y1']) / 2.0
            inside_code = False
            for code in code_blocks:
                if code['x0'] - 2 <= center_x <= code['x1'] + 2 and code['y0'] - 2 <= center_y <= code['y1'] + 2:
                    inside_code = True  # 代码块内部的小字号中文注释碎片暂时跳过，避免混入代码围栏
                    break
            if not inside_code:
                others.append(block)
        aside_groups, aside_ids = self._build_pdf_geom_aside_groups(others, page_width)
        main_blocks = [b for b in others if id(b) not in aside_ids]
        body_candidates = []
        for block in main_blocks:
            if self._is_pdf_geom_code_block(block) or self._is_pdf_geom_heading_block(block):
                continue
            if self._is_pdf_geom_metadata_block(block):
                continue
            if re.match(r'^(?:图|表)\s*\d', block['text'].strip()):
                continue
            if self._is_pdf_geom_list_marker(block['flat_text']) and block['flat_text'].strip().startswith('- '):
                continue
            body_candidates.append(block)
        body_left = min([b['x0'] for b in body_candidates]) if body_candidates else 0.0
        flow_blocks = main_blocks + code_blocks
        items = []
        for block in sorted(flow_blocks, key=lambda b: (round(b['y0'], 1), b['x0'])):
            if 'dominant_font' not in block:  # 合并后的代码块直接作为代码项
                items.append({'kind': 'code', 'y0': block['y0'], 'x0': block['x0'], 'text': block['text']})
                continue
            kind, text = self._classify_pdf_geom_block(block)
            if kind in ('skip', ''):
                continue
            if kind == 'code':
                items.append({'kind': 'code', 'y0': block['y0'], 'x0': block['x0'], 'text': block['text']})
                continue
            if kind == 'body':
                if items and items[-1]['kind'] == 'list' and self._can_append_to_pdf_geom_item(items[-1], block):
                    items[-1]['text'] = self._join_pdf_geom_texts(items[-1]['text'], text)
                    items[-1]['y1'] = block['y1']
                    items[-1]['last_size'] = block['max_size']
                    continue
                if items and items[-1]['kind'] == 'body':
                    last_item = items[-1]
                    gap = block['y0'] - last_item['y1']
                    indent_delta = block['x0'] - body_left
                    size_diff = abs(block['max_size'] - last_item['last_size'])
                    # 2026-12-19 10:40 修改：R40方案二——新段首行需同时相对上一行右移且相对版心缩进（作用：避免段首缩进与续行交替时把同一段误拆；目的：正文段落完整）
                    indented_new_para = (block['x0'] > last_item.get('last_x0', last_item['x0']) + 6) and (8 <= indent_delta <= 34)
                    if gap <= 8.5 and not indented_new_para and size_diff <= 1.2:
                        last_item['text'] = self._join_pdf_geom_texts(last_item['text'], text)
                        last_item['y1'] = block['y1']
                        last_item['last_size'] = block['max_size']
                        last_item['last_x0'] = block['x0']
                        continue
                items.append({'kind': 'body', 'y0': block['y0'], 'y1': block['y1'], 'x0': block['x0'], 'text': text, 'last_size': block['max_size'], 'last_x0': block['x0']})
                continue
            if kind == 'list':
                items.append({'kind': 'list', 'y0': block['y0'], 'y1': block['y1'], 'x0': block['x0'], 'text': text, 'last_size': block['max_size'], 'last_x0': block['x0']})
                continue
            items.append({'kind': kind, 'y0': block['y0'], 'y1': block['y1'], 'x0': block['x0'], 'text': text})
        for group in aside_groups:
            aside_text = self._format_pdf_geom_aside_group(group)
            if aside_text:
                items.append({'kind': 'aside', 'y0': group['y0'], 'x0': group['x0'], 'text': aside_text})
        # 2026-12-19 10:27 新增：R43第1项——把图片占位项加入items统一按坐标排序（作用：图片token进入正常阅读流；目的：后续由混排引擎按raw block序号原位替换为真实图片链接）
        for image_item in (image_items or []):
            items.append({'kind': 'image', 'y0': image_item['y0'], 'x0': image_item['x0'], 'text': image_item['text']})
        # 2026-12-19 10:50 新增：R45需求2——把表格GFM项加入items按y/x坐标排序（作用：表格出现在原版面位置；目的：保持阅读顺序且输出结构化表格）
        for table_item in (table_items or []):
            items.append({'kind': 'table', 'y0': table_item['y0'], 'x0': table_item.get('x0', 0.0), 'text': table_item['text']})
        rendered = []
        for item in sorted(items, key=lambda it: (round(it['y0'], 1), it['x0'])):
            kind = item['kind']
            if kind in ('body', 'list'):
                escaped_text = self._escape_pdf_markdown_syntax(item['text'])
                if escaped_text:
                    rendered.append(escaped_text)
            elif kind == 'heading':
                rendered.append(f'### {item["text"]}')
            elif kind == 'bold_title':
                rendered.append(f'**{item["text"]}**')
            elif kind == 'caption':
                rendered.append(f'*{self._escape_pdf_markdown_syntax(item["text"])}*')
            elif kind == 'metadata':
                metadata_lines = [self._escape_pdf_markdown_syntax(line) for line in item['text'] if str(line).strip()]
                if metadata_lines:
                    rendered.append('  \n'.join(metadata_lines))
            elif kind == 'code':
                rendered.append('```text\n' + item['text'] + '\n```')
            elif kind == 'aside':
                rendered.append(item['text'])
            elif kind == 'image':
                # 2026-12-19 10:27 新增：R43第1项——原样输出内部图片占位token（作用：不被Markdown转义破坏；目的：供混排引擎精确替换）
                rendered.append(item['text'])
            elif kind == 'table':
                # 2026-12-19 10:50 新增：R45需求2——原样输出GFM表格文本（作用：避免被Markdown语法转义破坏表格结构；目的：PDF表格以结构化表格呈现）
                rendered.append(item['text'])
        return '\n\n'.join([part for part in rendered if part])

    def _extract_pdf_page_tables_gfm(self, page):
        """2026-12-19 10:50 新增：R45需求2/原第4项——抽取PDF页面表格并转为GFM结构化表格（作用：供几何抽取按坐标输出表格；目的：恢复PDF表格GFM结构化，PyMuPDF不支持或异常时返回空列表保持旧行为）"""
        tables = []
        try:
            finder = getattr(page, 'find_tables', None)
            if not callable(finder):
                return tables
            found = finder()
            table_list = getattr(found, 'tables', None) or []
            for table in table_list:
                try:
                    rows_data = table.extract() or []
                    bbox = getattr(table, 'bbox', None)
                    if not bbox or len(bbox) != 4:
                        continue
                    norm_rows = []
                    for row in rows_data:
                        cells = []
                        for cell in (row or []):
                            text = re.sub(r'\s+', ' ', str(cell or '')).strip().replace('|', '\\|')
                            cells.append(text)
                        while cells and not cells[-1]:
                            cells.pop()
                        if any(cells):
                            norm_rows.append(cells)
                    if len(norm_rows) < 2:
                        continue
                    max_cols = max(len(row) for row in norm_rows)
                    if max_cols < 2:
                        continue
                    norm_rows = [row + [''] * (max_cols - len(row)) for row in norm_rows]
                    header = norm_rows[0]
                    lines = ['| ' + ' | '.join(header) + ' |', '| ' + ' | '.join(['---'] * max_cols) + ' |']
                    for row in norm_rows[1:]:
                        lines.append('| ' + ' | '.join(row) + ' |')
                    tables.append({
                        'bbox': (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])),
                        'y0': float(bbox[1]),
                        'x0': float(bbox[0]),
                        'text': '\n'.join(lines),
                    })
                except Exception:
                    continue
        except Exception:
            return tables
        return tables

    def _extract_pdf_geometric_page_markdown(self, page, include_image_placeholders=False):
        # 2026-12-19 10:27 修改：R43第1项——增加include_image_placeholders参数（作用：仅图文混排模式生成图片占位token；目的：纯文本/OCR模式默认不引入占位符，保持旧输出不变）
        raw_blocks = (page.get_text('dict') or {}).get('blocks') or []
        page_rect = page.rect
        page_width = float(getattr(page_rect, 'width', 0) or 0)
        page_height = float(getattr(page_rect, 'height', 0) or 0)
        if page_width <= 0 or page_height <= 0:
            return ''
        # 2026-12-19 10:50 新增：R45需求2——抽取页面表格并转为GFM（作用：“视觉外观优先”档不抽取，其余档启用；目的：恢复PDF表格GFM结构化，异常时返回空列表保持旧行为）
        page_tables = [] if self._get_layout_fidelity() == 'visual' else self._extract_pdf_page_tables_gfm(page)
        blocks = []
        image_items = []
        for raw_index, raw_block in enumerate(raw_blocks):
            if raw_block.get('type') == 1:
                # 2026-12-19 10:27 新增：R43第1项——记录显著栅格图片在raw blocks中的序号与坐标（作用：生成与混排引擎一致的占位token；目的：图片可按版面位置原位插入）
                if include_image_placeholders:
                    bbox = raw_block.get('bbox') or [0, 0, 0, 0]
                    img_width = max(0, (bbox[2] or 0) - (bbox[0] or 0))
                    img_height = max(0, (bbox[3] or 0) - (bbox[1] or 0))
                    if img_width >= 48 and img_height >= 48:
                        image_items.append({
                            'y0': float(bbox[1] or 0),
                            'x0': float(bbox[0] or 0),
                            'text': f'<!--ANYTOMD_IMAGE_BLOCK:{raw_index}-->',
                        })
                continue
            if raw_block.get('type') != 0:
                continue
            block = self._build_pdf_geom_block(raw_block)
            if not block:
                continue
            compact = re.sub(r'\s+', '', block['text'])
            if block['max_size'] <= 7.5 and len(compact) <= 2:  # 过滤“◆”等单字装饰
                continue
            if block['max_size'] <= 8.0 and ('扫码' in compact or '扫一扫' in compact):  # 过滤二维码说明
                continue
            # 2026-12-19 10:50 新增：R45需求2——剔除中心落在表格区域内的文本块（作用：避免表格文字再以普通正文重复输出；目的：表格仅以GFM形式出现一次）
            if page_tables:
                center_x = (block['x0'] + block['x1']) / 2.0
                center_y = (block['y0'] + block['y1']) / 2.0
                inside_table = False
                for table in page_tables:
                    table_x0, table_y0, table_x1, table_y1 = table['bbox']
                    if table_x0 - 2 <= center_x <= table_x1 + 2 and table_y0 - 2 <= center_y <= table_y1 + 2:
                        inside_table = True
                        break
                if inside_table:
                    continue
            blocks.append(block)
        has_toc_running_header = False
        filtered_blocks = []
        for block in blocks:
            if self._is_pdf_geom_running_header_footer(block, page_height):
                compact_header = re.sub(r'\s+', '', block['text'])
                if '目录' in compact_header or 'contents' in compact_header.lower():
                    has_toc_running_header = True
                continue
            filtered_blocks.append(block)
        blocks = filtered_blocks
        image_tokens = '\n\n'.join(item['text'] for item in image_items)  # 2026-12-19 10:27 新增：R43第1项——纯图片页/无正文页的占位token输出
        # 2026-12-19 10:50 新增：R45需求2——表格GFM文本拼接（作用：无文本块页/TOC页保留表格；目的：表格内容不丢失）
        table_tokens = '\n\n'.join(item['text'] for item in page_tables)
        if not blocks:
            return '\n\n'.join([part for part in (image_tokens, table_tokens) if part])
        toc_heading = False
        toc_entry_count = 0
        for block in blocks:
            compact_text = block['text'].replace('\n', ' ').strip()
            if self._is_pdf_geom_toc_heading_text(compact_text):
                toc_heading = True
                continue
            if self._match_pdf_geom_toc_entry(compact_text):
                toc_entry_count += 1
        if (toc_heading and toc_entry_count >= 3) or toc_entry_count >= 8 or (has_toc_running_header and toc_entry_count >= 3):
            toc_text = self._format_pdf_geom_toc_page(blocks, page_width, toc_heading)
            # 2026-12-19 10:50 修改：R45需求2——目录页同时保留图片占位token与表格GFM（作用：避免表格/图片在目录页丢失）
            extra_tokens = '\n\n'.join([part for part in (image_tokens, table_tokens) if part])
            if toc_text and extra_tokens:
                return toc_text + '\n\n' + extra_tokens
            return toc_text or extra_tokens
        # 2026-12-19 10:50 修改：R45需求2——正文页传入表格GFM项参与坐标排序输出
        return self._format_pdf_geom_body_page(blocks, page_width, page_height, image_items=image_items, table_items=page_tables)

    def _extract_pdf_geom_pages_markdown(self, input_file, include_image_placeholders=False):
        """2026-12-19 10:20 新增：R40方案二——逐页几何抽取并返回每页Markdown（作用：供B簇三个入口优先使用；目的：异常/模块缺失返回None由调用方回退旧pdftotext链路）"""
        # 2026-12-19 10:27 修改：R43第1项——增加include_image_placeholders参数并逐页透传（作用：仅需要图片原位锚定的调用方开启；目的：默认关闭不影响text/text_ocr等其他入口）
        pymupdf_module = self._get_pymupdf_module()
        if pymupdf_module is None:
            return None
        doc = None
        try:
            doc = pymupdf_module.open(input_file)
            pages_markdown = []
            for page in doc:
                pages_markdown.append(self._extract_pdf_geometric_page_markdown(page, include_image_placeholders=include_image_placeholders))
            return pages_markdown
        except Exception:
            return None
        finally:
            if doc is not None:
                try:
                    doc.close()
                except Exception:
                    pass

    def _is_offline_browser_render_enabled(self):
        # 2026-12-19 15:48 新增：R53第三批P0-6——读取“保版式渲染时禁止外部网络资源（离线渲染）”开关（作用：默认关闭保持版式还原能力；目的：供无头浏览器渲染路径统一读取）
        try:
            if hasattr(self, 'offline_render_var'):
                return bool(self.offline_render_var.get())
        except Exception:
            pass
        return _OFFLINE_BROWSER_RENDER_DEFAULT

    def _is_remote_image_block_private_enabled(self):
        # 2026-12-19 15:48 新增：R53第三批P0-7——读取“禁止下载内网/私有地址远程图片”开关（作用：默认关闭保留内网图片下载能力；目的：供远程图片下载校验统一读取）
        try:
            if hasattr(self, 'remote_image_block_private_var'):
                return bool(self.remote_image_block_private_var.get())
        except Exception:
            pass
        return _REMOTE_IMAGE_BLOCK_PRIVATE_DEFAULT

    def _apply_office_automation_security(self, app, is_word=False):
        # 2026-12-19 15:48 新增：R53第三批P0-6——容错设置Office COM安全参数（作用：强制禁用宏、Word不更新打开时外部链接；目的：降低恶意文档执行宏/外链联网风险，失败不影响转换）
        if app is None:
            return
        try:
            app.AutomationSecurity = 3  # msoAutomationSecurityForceDisable：强制禁用宏
        except Exception:
            pass
        if is_word:
            try:
                app.Options.UpdateLinksAtOpen = False  # Word选项：打开时不自动更新外部链接
            except Exception:
                pass

    def _open_word_com_document(self, word_app, abs_path):
        # 2026-12-19 15:48 新增：R53第三批P0-6——容错打开Word文档（作用：只读、不弹转换确认、不加入最近文件、不显示窗口；目的：避免最近文件泄露与交互阻塞，参数不支持时回退原方式）
        try:
            return word_app.Documents.Open(
                abs_path,
                ReadOnly=True,
                ConfirmConversions=False,
                AddToRecentFiles=False,
                Visible=False
            )
        except Exception:
            return word_app.Documents.Open(abs_path, ReadOnly=True)

    def _open_powerpoint_com_document(self, ppt_app, abs_path):
        # 2026-12-19 15:48 新增：R53第三批P0-6——容错打开PowerPoint文档（作用：只读、无窗口、非未命名副本；目的：安全打开且参数不支持时回退原方式）
        try:
            return ppt_app.Presentations.Open(abs_path, WithWindow=False, ReadOnly=True, Untitled=False)
        except Exception:
            return ppt_app.Presentations.Open(abs_path, WithWindow=False, ReadOnly=True)

    def _find_headless_browser(self):
        candidates = []
        for name in ('msedge', 'chrome', 'chromium'):
            path = shutil.which(name)
            if path:
                candidates.append(path)
        for env_name in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
            base = os.environ.get(env_name)
            if not base:
                continue
            candidates.extend([
                os.path.join(base, 'Microsoft', 'Edge', 'Application', 'msedge.exe'),
                os.path.join(base, 'Google', 'Chrome', 'Application', 'chrome.exe'),
                os.path.join(base, 'Chromium', 'Application', 'chromium.exe')
            ])
        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                return candidate
        return None

    def _convert_html_like_to_pdf(self, input_file):
        browser = self._find_headless_browser()
        if not browser:
            return None
        temp_pdf = tempfile.NamedTemporaryFile(prefix='anytomd_layout_', suffix='.pdf', delete=False).name
        self._register_temp_file(temp_pdf)
        # 2026-12-18 21:09 修改：B13——为headless浏览器指定独立临时用户数据目录（作用：避免复用/影响用户正在运行的浏览器会话；目的：提高导出稳定性并保护用户会话）
        browser_profile_dir = tempfile.mkdtemp(prefix='anytomd_browser_')
        self._register_temp_dir(browser_profile_dir)
        file_uri = Path(input_file).resolve().as_uri()
        kwargs = {
            'capture_output': True,
            'text': True,
            'timeout': 120
        }
        if os.name == 'nt' and hasattr(subprocess, 'CREATE_NO_WINDOW'):
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
        base_cmd = [
            browser,
            '--headless',
            '--disable-gpu',
            # 2026-12-19 15:48 修改：R53第三批P0-6——追加不伤渲染的后台抑制参数（作用：抑制后台联网/组件更新/同步/扩展/首次运行提示；目的：减少非渲染网络行为，旧版浏览器忽略未知参数）
        ] + list(_REMOTE_IMAGE_BROWSER_FLAGS) + [
            f'--user-data-dir={browser_profile_dir}',
            f'--print-to-pdf={temp_pdf}'
        ]
        # 2026-12-19 15:48 新增：R53第三批P0-6——离线渲染高级开关默认关闭；开启时阻断外部域名解析（保留localhost），保证HTML本地资源与内联资源正常渲染
        if self._is_offline_browser_render_enabled():
            base_cmd.append(_REMOTE_IMAGE_OFFLINE_HOST_RULES)
        # 2026-12-18 21:09 修改：B13——优先保留原参数，失败时回退去掉旧版Chrome可能不支持的--no-pdf-header-footer（作用：兼容旧浏览器；目的：提高HTML保持版式成功率）
        commands = [
            base_cmd + ['--no-pdf-header-footer', file_uri],
            base_cmd + [file_uri]
        ]
        try:
            for cmd in commands:
                try:
                    process = subprocess.run(cmd, **kwargs)
                except subprocess.TimeoutExpired:
                    break
                except Exception:
                    process = None
                if process is not None and process.returncode == 0 and os.path.exists(temp_pdf) and os.path.getsize(temp_pdf) > 0:
                    return temp_pdf
                try:
                    if os.path.exists(temp_pdf):
                        os.remove(temp_pdf)
                except Exception:
                    pass
            return None
        finally:
            try:
                shutil.rmtree(browser_profile_dir, ignore_errors=True)
            except Exception:
                pass
            if not os.path.exists(browser_profile_dir) and hasattr(self, 'temp_dirs') and browser_profile_dir in self.temp_dirs:
                self.temp_dirs.remove(browser_profile_dir)
            if not os.path.exists(temp_pdf) and hasattr(self, 'temp_files') and temp_pdf in self.temp_files:
                self.temp_files.remove(temp_pdf)

    def _find_office_executable(self, original_file_ext):
        names = []
        if original_file_ext in ['.doc', '.docx']:
            names = ['WINWORD.EXE', 'winword.exe']
        elif original_file_ext in ['.ppt', '.pptx']:  # 2026-09-02 修改：旧版 .ppt 与 .pptx 均由 PowerPoint 处理（保持版式）
            names = ['POWERPNT.EXE', 'powerpnt.exe']
        if not names:
            return None
        candidates = []
        for env_name in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
            base = os.environ.get(env_name)
            if not base:
                continue
            candidates.extend([
                os.path.join(base, 'Microsoft Office'),
                os.path.join(base, 'Microsoft Office', 'root', 'Office16'),
                os.path.join(base, 'Microsoft Office', 'root', 'Office15'),
                os.path.join(base, 'Microsoft Office', 'Office16'),
                os.path.join(base, 'Microsoft Office', 'Office15')
            ])
        for candidate in candidates:
            if not os.path.exists(candidate):
                continue
            if os.path.isfile(candidate):
                if os.path.basename(candidate) in names:
                    return candidate
                continue
            for root, _, files in os.walk(candidate):
                for name in names:
                    if name in files:
                        return os.path.join(root, name)
        return None

    def _convert_office_document_to_pdf(self, input_file, original_file_ext):
        if not self._find_office_executable(original_file_ext):
            return None
        temp_pdf = tempfile.NamedTemporaryFile(prefix='anytomd_layout_', suffix='.pdf', delete=False).name
        self._register_temp_file(temp_pdf)
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            app = None
            doc = None
            try:
                if original_file_ext in ['.doc', '.docx']:
                    app = win32com.client.DispatchEx("Word.Application")
                    app.Visible = False
                    app.DisplayAlerts = 0  # 2026-12-18 20:42 修改：B12——关闭Word交互弹窗，避免转换被提示框阻塞
                    self._apply_office_automation_security(app, is_word=True)  # 2026-12-19 15:48 新增：R53第三批P0-6——禁用宏、不更新打开时外部链接（作用/目的：降低恶意文档风险，容错不阻断转换）
                    doc = self._open_word_com_document(app, os.path.abspath(input_file))  # 2026-12-19 15:48 修改：R53第三批P0-6——只读且不加入最近文件/不弹转换确认（作用：避免最近文件泄露，参数不支持时回退原方式）
                    doc.SaveAs2(os.path.abspath(temp_pdf), FileFormat=17)
                elif original_file_ext in ['.ppt', '.pptx']:  # 2026-09-02 修改：旧版 .ppt 与 .pptx 统一走 PowerPoint COM 另存 PDF（保持版式）
                    app = win32com.client.DispatchEx("PowerPoint.Application")
                    self._apply_office_automation_security(app, is_word=False)  # 2026-12-19 15:48 新增：R53第三批P0-6——禁用宏（作用/目的：降低恶意文档执行宏风险，容错不阻断转换）
                    doc = self._open_powerpoint_com_document(app, os.path.abspath(input_file))  # 2026-12-19 15:48 修改：R53第三批P0-6——无窗口只读打开并容错回退
                    doc.SaveAs(os.path.abspath(temp_pdf), 32)
                else:
                    return None
            finally:
                try:
                    if doc:
                        if original_file_ext in ['.doc', '.docx']:
                            doc.Close(SaveChanges=False)  # 2026-12-18 20:42 修改：B12——Word关闭时明确不保存，防止写回/弹保存提示
                        else:
                            doc.Close()
                except Exception:
                    pass
                try:
                    if app:
                        app.Quit()
                except Exception:
                    pass
                pythoncom.CoUninitialize()
        except Exception:
            return None
        if os.path.exists(temp_pdf) and os.path.getsize(temp_pdf) > 0:
            return temp_pdf
        return None

    # 【逻辑锁定】PDF 处理模块·图片收集成员，未经专门批准禁止修改（见 A 簇头部锁定说明）。
    def _collect_pdf_image_assets(self, input_file):
        try:
            import fitz
            import hashlib
        except Exception:
            return []
        assets = []
        seen = set()
        doc = None  # 2026-12-19 14:52 修改：R51第一批P0-5（锁定区经批准最小修改）——预先初始化doc（作用：供finally安全关闭；目的：不改变任何转换逻辑，仅防止异常路径句柄泄漏）
        try:
            doc = fitz.open(input_file)
            index = 0
            for page_no in range(len(doc)):
                page = doc.load_page(page_no)
                for image_info in page.get_images(full=True):
                    xref = image_info[0]
                    base = doc.extract_image(xref)
                    data = base.get('image')
                    if not data:
                        continue
                    digest = hashlib.sha256(data).hexdigest()
                    if digest in seen:
                        continue
                    seen.add(digest)
                    index += 1
                    assets.append((f'PDF图片 {index}', data, self._normalize_image_extension(base.get('ext'), '.png')))
        except Exception:
            return []
        finally:
            # 2026-12-19 14:52 修改：R51第一批P0-5——无论成功失败统一安全关闭doc（作用：释放PDF文件句柄；目的：避免异常路径未关闭导致临时文件无法清理/文件被占用）
            if doc is not None:
                try:
                    doc.close()
                except Exception:
                    pass
        return assets

    def _collect_word_image_assets(self, input_file):
        try:
            import docx
            import hashlib
        except Exception:
            return []
        assets = []
        seen = set()
        try:
            doc = docx.Document(input_file)
            index = 0
            for rel in doc.part.rels.values():
                if "image" not in rel.reltype:
                    continue
                data = rel.target_part.blob
                digest = hashlib.sha256(data).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest)
                index += 1
                ext = os.path.splitext(rel.target_ref)[1] if '.' in rel.target_ref else '.png'
                assets.append((f'Word图片 {index}', data, self._normalize_image_extension(ext)))
        except Exception:
            return []
        return assets

    def _collect_pptx_image_assets(self, input_file):
        try:
            from pptx import Presentation
            import hashlib
        except Exception:
            return []
        assets = []
        seen = set()
        index = 0
        try:
            prs = Presentation(input_file)
            for slide in prs.slides:
                for shape in slide.shapes:
                    image = getattr(shape, 'image', None)
                    if image is None:
                        continue
                    data = image.blob
                    digest = hashlib.sha256(data).hexdigest()
                    if digest in seen:
                        continue
                    seen.add(digest)
                    index += 1
                    ext = self._normalize_image_extension(getattr(image, 'ext', '.png'))
                    assets.append((f'幻灯片图片 {index}', data, ext))
        except Exception:
            return []
        return assets

    def _get_remote_image_max_mb(self):
        """读取远程图片单张下载上限(MB)，无效时回落默认值"""
        # 2026-12-18 20:54 新增：为远程图片下载上限设置项提供读取与合法性兜底（作用：设置值无效时不影响转换；目的：动态调整上限）
        try:
            if hasattr(self, 'remote_image_max_mb_var'):
                value = int(str(self.remote_image_max_mb_var.get()).strip())
                if _REMOTE_IMAGE_MAX_MB_MIN <= value <= _REMOTE_IMAGE_MAX_MB_MAX:
                    return value
        except Exception:
            pass
        return _REMOTE_IMAGE_MAX_MB_DEFAULT

    def _get_remote_image_max_bytes(self):
        """返回远程图片单张下载上限字节数"""
        # 2026-12-18 20:54 新增：将设置项(MB)换算为字节，供远程图片下载校验使用
        return self._get_remote_image_max_mb() * 1024 * 1024

    def _get_remote_image_timeout_sec(self):
        """读取远程图片下载超时(秒)，无效时回落默认值"""
        # 2026-12-18 21:08 新增：为远程图片下载超时设置项提供读取与合法性兜底（作用：动态调整下载超时；目的：避免网络慢时固定10秒过短）
        try:
            if hasattr(self, 'remote_image_timeout_var'):
                value = int(str(self.remote_image_timeout_var.get()).strip())
                if _REMOTE_IMAGE_TIMEOUT_SEC_MIN <= value <= _REMOTE_IMAGE_TIMEOUT_SEC_MAX:
                    return value
        except Exception:
            pass
        return _REMOTE_IMAGE_TIMEOUT_SEC_DEFAULT

    def _get_preview_display_max_mb(self):
        """读取预览窗口直接显示大小阈值(MB)，无效时回落默认值"""
        # 2026-12-18 21:08 新增：为预览大小阈值设置项提供读取与合法性兜底（作用：动态调整预览阈值；目的：避免固定1MB限制过严）
        try:
            if hasattr(self, 'preview_display_max_mb_var'):
                value = int(str(self.preview_display_max_mb_var.get()).strip())
                if _PREVIEW_DISPLAY_MAX_MB_MIN <= value <= _PREVIEW_DISPLAY_MAX_MB_MAX:
                    return value
        except Exception:
            pass
        return _PREVIEW_DISPLAY_MAX_MB_DEFAULT

    def _is_remote_image_download_enabled(self):
        """B9完整版：读取远程图片下载总开关（默认开启）"""
        # 2026-12-18 21:42 新增：总开关读取（作用：关闭时禁止一切远程图片下载；目的：让用户完全控制远程图片网络访问）
        try:
            if hasattr(self, 'remote_image_download_enabled_var'):
                return bool(self.remote_image_download_enabled_var.get())
        except Exception:
            pass
        return _REMOTE_IMAGE_DOWNLOAD_ENABLED_DEFAULT

    def _is_remote_image_permitted_now(self):
        """B9完整版：不弹窗判断当前是否允许下载远程图片（总开关开启且本次会话已确认允许）"""
        # 2026-12-18 21:42 新增：供HTML图文混排渲染判断是否保留原始远程链接（作用：避免已拒绝/关闭时再次弹窗；目的：输出保留原始链接）
        return self._is_remote_image_download_enabled() and getattr(self, '_remote_image_session_permission', None) is True

    def _ask_remote_image_download_permission(self, url):
        """B9完整版：首次遇到远程图片时弹窗确认（会话级记忆、线程安全）"""
        # 2026-12-18 21:42 新增：工作线程经 root.after 回到主线程弹窗并等待结果；无界面/异常/超时按拒绝处理（作用：防止工作线程直接操作Tk；目的：安全确认）
        message = (
            '文档中包含远程图片，需要从网络下载后才能写入转换结果。\n\n'
            # 2026-12-19 15:48 修改：R53第三批P0-7——示例地址脱敏并补充安全说明（作用：不展示查询串/用户信息；目的：告知用户下载安全限制）
            f'示例地址：{_sanitize_url_for_display(url)}\n\n'
            '安全说明：仅允许 http/https 地址；重定向逐跳校验；始终阻断指向本机回环/链路本地的地址；'
            '可在“设置→常规设置”中开启“禁止下载内网/私有地址远程图片”；非图片响应会被拒绝，日志地址已脱敏。\n\n'
            '是否允许本次会话下载远程图片？\n'
            '选择“是”：本次会话内不再询问，允许下载远程图片；\n'
            '选择“否”：本次会话内不再询问，不下载远程图片（保留原链接或跳过远程图片，不发起网络请求）。\n'
            '也可在“设置→常规设置”中关闭“允许下载文档中的远程图片”总开关，关闭后不再询问也不下载。'
        )
        root = getattr(self, 'root', None)
        if root is None:
            return False
        if threading.current_thread() is threading.main_thread():
            try:
                return bool(messagebox.askyesno('远程图片下载确认', message))
            except Exception:
                return False
        result = {'allowed': False}
        done = threading.Event()

        def _show_dialog():
            try:
                result['allowed'] = bool(messagebox.askyesno('远程图片下载确认', message))
            except Exception:
                result['allowed'] = False
            finally:
                done.set()

        try:
            root.after(0, _show_dialog)
        except Exception:
            return False
        if not done.wait(timeout=300):
            return False
        return bool(result['allowed'])

    def _should_download_remote_image(self, url):
        """B9完整版：总开关 + 首次弹窗确认（结果按会话缓存）"""
        # 2026-12-18 21:42 新增：总开关关闭直接拒绝；首次询问后缓存结果供同会话后续远程图片复用（作用：避免重复弹窗；目的：统一控制下载许可）
        if not self._is_remote_image_download_enabled():
            return False
        permission = getattr(self, '_remote_image_session_permission', None)
        if permission is None:
            with _REMOTE_IMAGE_CONFIRM_LOCK:
                permission = getattr(self, '_remote_image_session_permission', None)
                if permission is None:
                    permission = self._ask_remote_image_download_permission(url)
                    self._remote_image_session_permission = permission
        return permission is True

    def _fetch_remote_image_bytes(self, url):
        """B9：统一远程图片下载校验（仅http/https、逐跳重定向校验、有效图片内容校验、流式读取并限制可配置大小上限）"""
        # 2026-12-18 20:58 新增：供HTML图片资产收集/引用解析/正文图片处理复用，补齐状态码校验与大小上限
        if not url or not re.match(r'^https?://', str(url).strip(), flags=re.IGNORECASE):
            return None
        # 2026-12-19 15:48 修改：R53第三批P0-7——先做地址安全校验再弹窗确认（作用：地址被阻断时直接拒绝且不弹窗；目的：始终阻断回环/链路本地，可选阻断内网/私有地址，防止SSRF）
        block_private = self._is_remote_image_block_private_enabled()
        current_url = str(url).strip()
        validated = _validate_remote_image_url(current_url, block_private=block_private)
        if not validated:
            print(f'远程图片下载已拒绝（地址不受允许，可能指向本机/链路本地/内网或非http/https）：{_sanitize_url_for_display(current_url)}')
            return None
        current_url = validated
        # 2026-12-18 21:42 新增：B9完整版——总开关关闭或用户拒绝时不发起任何网络请求（作用：受控访问远程图片；目的：保障数据安全）
        if not self._should_download_remote_image(current_url):
            return None
        try:
            import requests
        except Exception:
            return None
        try:
            from urllib.parse import urljoin
        except Exception:
            return None
        response = None
        session = None
        # 2026-12-18 20:54 修改：远程图片大小上限改为读取设置项（作用：不再硬编码10MB；目的：允许用户按需调整上限）
        max_bytes = self._get_remote_image_max_bytes()
        # 2026-12-18 21:08 修改：远程图片下载超时改为读取设置项（作用：不再硬编码10秒；目的：慢速网络可按需调整）
        timeout_sec = self._get_remote_image_timeout_sec()
        try:
            # 2026-12-19 15:48 修改：R53第三批P0-7——使用独立会话并关闭自动重定向，改为手动逐跳校验（作用/目的：防止重定向跳转到本机/私网地址绕过初始校验）
            session = requests.Session()
            for _ in range(_REMOTE_IMAGE_MAX_REDIRECTS + 1):
                response = session.get(current_url, timeout=timeout_sec, stream=True, allow_redirects=False)
                status_code = response.status_code
                if status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get('Location')
                    try:
                        response.close()
                    except Exception:
                        pass
                    response = None
                    if not location:
                        print(f'远程图片下载失败（重定向缺少Location）：{_sanitize_url_for_display(current_url)}')
                        return None
                    next_url = urljoin(current_url, location)
                    # 2026-12-19 15:48 新增：R53第三批P0-7——重定向目标逐跳重新校验（作用/目的：阻断跳转到回环/链路本地/内网或非http(s)协议）
                    next_validated = _validate_remote_image_url(next_url, block_private=block_private)
                    if not next_validated:
                        print(f'远程图片下载已拒绝（重定向目标不受允许）：{_sanitize_url_for_display(next_url)}')
                        return None
                    current_url = next_validated
                    continue
                break
            else:
                print(f'远程图片下载失败（重定向次数超过上限）：{_sanitize_url_for_display(current_url)}')
                return None
            if response is None or response.status_code != 200:
                return None
            content_type = response.headers.get('Content-Type', '') or ''
            chunks = []
            total = 0
            for chunk in response.iter_content(64 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    return None
                chunks.append(chunk)
            data = b''.join(chunks)
            if not data:
                return None
            # 2026-12-19 15:48 新增：R53第三批P0-7——图片内容校验（作用：拒绝HTML/脚本/空内容等非图片响应写入转换结果；目的：降低远程内容注入风险）
            if not _is_valid_remote_image_content(data, content_type):
                print(f'远程图片下载已拒绝（响应内容不是可识别图片）：{_sanitize_url_for_display(current_url)}')
                return None
            return data
        except Exception as exc:
            # 2026-12-19 15:48 新增：R53第三批P0-7——失败日志脱敏（作用：仅记录异常类型与脱敏地址，不记录查询串/用户信息；目的：避免敏感参数泄露到日志）
            print(f'远程图片下载失败（{type(exc).__name__}）：{_sanitize_url_for_display(current_url)}')
            return None
        finally:
            try:
                if response is not None:
                    response.close()
            except Exception:
                pass
            try:
                if session is not None:
                    session.close()
            except Exception:
                pass

    def _collect_html_image_assets(self, input_file):
        try:
            import base64
            import hashlib
            import mimetypes
            import urllib.parse
            import requests
            from bs4 import BeautifulSoup
        except Exception:
            return []
        assets = []
        seen = set()
        try:
            with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
                html_content = f.read()
            soup = BeautifulSoup(html_content, 'html.parser')
            index = 0
            for img in soup.find_all('img'):
                src = (img.get('src') or '').strip()
                if not src:
                    continue
                data = None
                ext = '.png'
                if src.startswith('data:image'):
                    m = re.match(r'^data:([^;]+);base64,(.+)$', src, flags=re.IGNORECASE | re.DOTALL)
                    if not m:
                        continue
                    try:
                        data = base64.b64decode(m.group(2).strip(), validate=False)
                    except Exception:
                        continue
                    ext = mimetypes.guess_extension(m.group(1).strip()) or '.png'
                elif src.startswith('http://') or src.startswith('https://'):
                    # 2026-12-18 20:58 修改：B9——远程图片统一走 _fetch_remote_image_bytes（状态码200/10MB上限/仅http(s)）
                    data = self._fetch_remote_image_bytes(src)
                    if not data:
                        continue
                    ext = os.path.splitext(urllib.parse.urlparse(src).path)[1] or '.png'
                else:
                    src_path = src
                    if not os.path.isabs(src_path):
                        src_path = os.path.join(os.path.dirname(input_file), src_path)
                    src_path = os.path.abspath(src_path)
                    # 2026-12-18 20:58 修改：B9——本地图片补齐路径边界校验，与其余HTML图片链路保持一致
                    if hasattr(self, 'enable_path_boundary_var') and self.enable_path_boundary_var.get():
                        if not self._is_path_within_dir(src_path, os.path.dirname(input_file)):
                            continue
                    try:
                        with open(src_path, 'rb') as img_file:
                            data = img_file.read()
                        ext = os.path.splitext(src)[1] or '.png'
                    except Exception:
                        continue
                if not data:
                    continue
                digest = hashlib.sha256(data).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest)
                index += 1
                title = (img.get('alt') or '').strip() or f'HTML图片 {index}'
                assets.append((title, data, self._normalize_image_extension(ext)))
        except Exception:
            return []
        return assets

    def _select_html_primary_content(self, soup):
        try:
            body = soup.body or soup
            preferred_selectors = [
                'main',
                'article',
                '[role="main"]',
                '#main',
                '#content',
                '#article',
                '#post',
                '.main',
                '.content',
                '.article',
                '.post',
                '.post-content',
                '.entry-content',
                '.article-content',
                '.markdown-body'
            ]
            for selector in preferred_selectors:
                node = body.select_one(selector)
                if node:
                    text_len = len(node.get_text(" ", strip=True))
                    image_count = len(node.find_all('img'))
                    if text_len >= 200 or image_count >= 1:
                        return node

            candidates = []
            for node in body.find_all(['div', 'section', 'article', 'main'], recursive=True):
                text_len = len(node.get_text(" ", strip=True))
                image_count = len(node.find_all('img'))
                score = text_len + image_count * 500
                if score > 0:
                    candidates.append((score, text_len, image_count, node))
            if not candidates:
                return body
            candidates.sort(key=lambda item: item[0], reverse=True)
            best_score, best_text_len, best_image_count, best_node = candidates[0]
            second_score = candidates[1][0] if len(candidates) > 1 else 0
            if best_text_len >= 300 and best_score >= max(600, second_score * 1.6):
                return best_node
            if best_image_count >= 2 and best_score >= max(800, second_score * 1.5):
                return best_node
            return body
        except Exception:
            return soup.body or soup

    def _resolve_html_image_reference(self, img_src, html_path, output_path, images_dir, file_prefix, image_index):
        try:
            import base64
            import mimetypes
            import urllib.parse
            import requests
        except Exception:
            return None
        if not img_src:
            return None
        img_data = None
        img_ext = '.png'
        try:
            if img_src.startswith('data:'):
                m = re.match(r'^data:([^;]+);base64,(.+)$', img_src, flags=re.IGNORECASE | re.DOTALL)
                if not m:
                    return None
                mime_type = m.group(1).strip()
                img_data = base64.b64decode(m.group(2).strip(), validate=False)
                img_ext = mimetypes.guess_extension(mime_type) or '.png'
            elif img_src.startswith('http://') or img_src.startswith('https://'):
                # 2026-12-18 20:58 修改：B9——远程图片统一走 _fetch_remote_image_bytes（状态码200/10MB上限/仅http(s)）
                img_data = self._fetch_remote_image_bytes(img_src)
                if not img_data:
                    return None
                img_ext = os.path.splitext(urllib.parse.urlparse(img_src).path)[1] or '.png'
            else:
                img_path_abs = img_src
                base_dir = os.path.dirname(html_path)
                if not os.path.isabs(img_src):
                    img_path_abs = os.path.join(base_dir, img_src)
                img_path_abs = os.path.abspath(img_path_abs)
                if hasattr(self, 'enable_path_boundary_var') and self.enable_path_boundary_var.get():
                    if not self._is_path_within_dir(img_path_abs, base_dir):
                        return None
                if not os.path.exists(img_path_abs):
                    return None
                with open(img_path_abs, 'rb') as img_file:
                    img_data = img_file.read()
                img_ext = os.path.splitext(img_path_abs)[1] or '.png'
            if not img_data:
                return None
            img_ext = self._normalize_image_extension(img_ext)
            # 2026-12-18 21:00 修改：B8——内嵌模式直接返回data URI，不创建目录、不落盘（作用：避免冗余images文件；目的：默认内嵌保持Markdown自包含）
            if hasattr(self, 'embed_images_var') and self.embed_images_var.get():
                mime_type = mimetypes.guess_type('image' + img_ext)[0] or "image/png"
                b64 = base64.b64encode(img_data).decode('ascii')
                return f"data:{mime_type};base64,{b64}"
            os.makedirs(images_dir, exist_ok=True)
            img_name = f"{file_prefix}_image_{image_index}{img_ext}"
            img_path = os.path.join(images_dir, img_name)
            with open(img_path, 'wb') as img_file:
                img_file.write(img_data)
            return os.path.relpath(img_path, os.path.dirname(output_path)).replace("\\", "/")
        except Exception:
            return None

    def _convert_html_like_to_mixed_markdown(self, input_file, output_path, images_dir):
        try:
            from bs4 import BeautifulSoup, NavigableString, Tag
        except Exception:
            return False
        try:
            with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
                html_content = f.read()
            # 【书签处理模块·逻辑锁定】以下“书签判定/分派/兜底”一段属锁定区，未经专门批准禁止修改（见本组头部锁定说明）。
            # 2026-09-02 修改（主方案：事件流 + DL 栈）：标准书签文件含 NETSCAPE-Bookmark-file-1 标记，
            # 直接用 HTMLParser 事件流解析，不依赖 BeautifulSoup 树（树容错对真实书签大文件会造成结构丢失，
            # 实测 html.parser 折叠、lxml 亦仅还原 81/4558 条链接）。解析成功即返回；失败走 HTML 内嵌兜底。
            if 'netscape-bookmark-file-1' in (html_content or '').lower():
                if self._convert_bookmark_html_to_markdown(html_content, output_path):
                    return True
                return self._convert_bookmark_html_to_inline_html(html_content, output_path)
            # 非标准/无 NETSCAPE 标记的书签变体：用树结构判定作为兼容入口（仍走事件流解析输出）
            soup = BeautifulSoup(html_content, 'html.parser')
            if self._is_bookmark_html(soup, html_content):
                if self._convert_bookmark_html_to_markdown(html_content, output_path):
                    return True
                return self._convert_bookmark_html_to_inline_html(html_content, output_path)
            for tag in soup(['script', 'style', 'noscript']):
                tag.decompose()
            root = self._select_html_primary_content(soup)
            file_prefix = os.path.splitext(os.path.basename(output_path))[0]
            image_index = 0
            rendered = []

            def inline_markdown(node):
                nonlocal image_index
                parts = []
                for child in node.children:
                    if isinstance(child, NavigableString):
                        text = str(child)
                        if text:
                            parts.append(text)
                        continue
                    if not isinstance(child, Tag):
                        continue
                    name = child.name.lower()
                    if name == 'br':
                        parts.append('\n')
                    elif name == 'img':
                        src = (child.get('src') or '').strip()
                        if src:
                            image_index += 1
                            image_ref = self._resolve_html_image_reference(src, input_file, output_path, images_dir, file_prefix, image_index)
                            if image_ref:
                                alt_text = (child.get('alt') or f'图片 {image_index}').strip()
                                parts.append(f" ![{alt_text}]({image_ref}) ")
                            elif re.match(r'^https?://', src, flags=re.IGNORECASE) and not self._is_remote_image_permitted_now():
                                # 2026-12-18 21:42 新增：B9完整版——总开关关闭或用户拒绝下载时保留原始远程链接（不发起网络请求；下载失败仍维持原跳过行为）
                                alt_text = (child.get('alt') or f'图片 {image_index}').strip()
                                parts.append(f" ![{alt_text}]({src}) ")
                    elif name in ('strong', 'b'):
                        text = inline_markdown(child).strip()
                        if text:
                            parts.append(f"**{text}**")
                    elif name in ('em', 'i'):
                        text = inline_markdown(child).strip()
                        if text:
                            parts.append(f"*{text}*")
                    elif name == 'a':
                        # Extract visible text of the link without recursion
                        text = child.get_text(' ', strip=True) or (child.get('href') or '')
                        href = (child.get('href') or '').strip()
                        if href:
                            parts.append(f"[{text}]({href})")
                        elif text:
                            parts.append(text)
                    else:
                        parts.append(inline_markdown(child))
                text = ''.join(parts)
                text = re.sub(r'[ \t]+\n', '\n', text)
                text = re.sub(r'\n{3,}', '\n\n', text)
                text = re.sub(r'[ \t]{2,}', ' ', text)
                return text.strip()

            def render_block(node):
                nonlocal image_index
                if not isinstance(node, Tag):
                    return
                name = node.name.lower()
                if name in ('script', 'style', 'noscript'):
                    return
                if name in ('header', 'footer', 'nav', 'form'):
                    return
                if name in ('main', 'article', 'section', 'div', 'aside'):
                    block_children = [child for child in node.children if isinstance(child, Tag) and child.name.lower() in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'ul', 'ol', 'table', 'blockquote', 'pre', 'figure', 'img', 'section', 'article', 'div')]
                    if block_children:
                        for child in node.children:
                            if isinstance(child, Tag):
                                render_block(child)
                    else:
                        text = inline_markdown(node)
                        if text:
                            rendered.append(text)
                    return
                if name in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
                    level = int(name[1])
                    text = inline_markdown(node)
                    if text:
                        rendered.append(f"{'#' * level} {text}")
                    return
                if name == 'p':
                    text = inline_markdown(node)
                    if text:
                        rendered.append(text)
                    return
                if name in ('ul', 'ol'):
                    items = []
                    for index, li in enumerate(node.find_all('li', recursive=False), 1):
                        text = inline_markdown(li)
                        if text:
                            prefix = f"{index}. " if name == 'ol' else "- "
                            items.append(prefix + text)
                    if items:
                        rendered.append("\n".join(items))
                    return
                if name == 'blockquote':
                    text = inline_markdown(node)
                    if text:
                        rendered.append("\n".join(f"> {line}" for line in text.splitlines() if line.strip()))
                    return
                if name == 'pre':
                    text = node.get_text("\n", strip=False).rstrip()
                    if text:
                        rendered.append(f"```\n{text}\n```")
                    return
                if name == 'table':
                    table_html = str(node).strip()
                    if table_html:
                        rendered.append(table_html)
                    return
                if name == 'figure':
                    for child in node.children:
                        if isinstance(child, Tag):
                            render_block(child)
                    return
                if name == 'img':
                    src = (node.get('src') or '').strip()
                    if src:
                        image_index += 1
                        image_ref = self._resolve_html_image_reference(src, input_file, output_path, images_dir, file_prefix, image_index)
                        if image_ref:
                            alt_text = (node.get('alt') or f'图片 {image_index}').strip()
                            rendered.append(f"![{alt_text}]({image_ref})")
                        elif re.match(r'^https?://', src, flags=re.IGNORECASE) and not self._is_remote_image_permitted_now():
                            # 2026-12-18 21:42 新增：B9完整版——总开关关闭或用户拒绝下载时保留原始远程链接（不发起网络请求；下载失败仍维持原跳过行为）
                            alt_text = (node.get('alt') or f'图片 {image_index}').strip()
                            rendered.append(f"![{alt_text}]({src})")
                    return

            start_nodes = [child for child in root.children if isinstance(child, Tag)] if hasattr(root, 'children') else []
            if not start_nodes:
                start_nodes = [root] if isinstance(root, Tag) else []
            for child in start_nodes:
                render_block(child)
            if not rendered and isinstance(root, Tag):
                text = inline_markdown(root)
                if text:
                    rendered.append(text)
            rendered = [item.strip() for item in rendered if item and item.strip()]
            if not rendered:
                return False
            self._write_markdown_content(output_path, "\n\n".join(rendered))
            return True
        except Exception as e:
            print(f"HTML图文混排转换失败: {str(e)}")
            return False

        # ==================================================================
        # 书签处理模块【逻辑锁定】（2026-09-02 冻结，与 PDF 冻结区同等待遇）
        # 未经专门批准，禁止修改本模块（含 _is_bookmark_html /
        # _convert_bookmark_html_to_markdown / _convert_bookmark_html_to_inline_html，
        # 以及 _convert_html_like_to_mixed_markdown 中“书签判定与分派”一段）。
        # ------------------------------------------------------------------
        # 问题根因与解决思路摘要（详见开发工作记录第十三~十七轮及
        # 《20260902_AnyToMD书签与PPT转换问题分析与解决方案报告.md》）：
        #  1) Chrome/Netscape 书签是“非规范但被浏览器容错”的 HTML
        #     （<p>/<dt>/<dd> 大量不闭合）。历史上三处踩坑：
        #     a. BeautifulSoup 树容错会折叠/错乱结构：html.parser 把 <dl> 内容折叠进 <p>，
        #        lxml 对真实大文件也只还原 81/4558 条链接 → 大量书签丢失；
        #     b. markitdown 0.1.7 对深层嵌套 HTML 触发 RecursionError 并回退“纯文本提取”，
        #        链接全变文字（早期版本无此限制，故“以前正常、现在回不去”）；
        #     c. 渲染若按 DL 深度缩进 + 空行分隔，深层(≥3 层)条目会以“空行后 ≥4 空格”
        #        被 Markdown 判为缩进代码块，显示成“原始代码”（真实文件 4522/4558 行中招）。
        #  2) 主方案：HTMLParser 事件流 + DL 栈结构化解析 —— 忠实原始标签顺序、
        #     不重构树；<DD> 从不闭合，需在下一 <dt>/<dd> 或 </dl> 到达时自动结束提交备注。
        #  3) 渲染：层级只用标题 # 数表达；书签一律 0 缩进 bullet（组内连续无空行）；
        #     链接文本内 [ ] 转义为 \[ \]；URL 用尖括号包裹 [t](<url>) 容忍括号/空格；
        #     javascript:/data:/vbscript: 等危险协议降级为“标题 + 行内代码”展示。
        #  4) 兜底：主方案异常时输出 HTML 内嵌视图（剔除 base64 ICON、注释、meta/script/style）。
        # ==================================================================

    def _is_bookmark_html(self, soup, html_content):
        try:
            marker = 'NETSCAPE-Bookmark-file-1'
            if marker.lower() in (html_content or '').lower():
                return True
            h1 = soup.find('h1')
            body = soup.body or soup
            has_dl = body.find('dl') is not None
            has_bookmark_nodes = body.find('a') is not None and body.find(['h3', 'dt']) is not None
            if h1 and 'bookmark' in h1.get_text(' ', strip=True).lower() and has_dl and has_bookmark_nodes:
                return True
        except Exception:
            return False
        return False

    def _convert_bookmark_html_to_markdown(self, html_content, output_path):
        """书签 HTML -> Markdown（2026-09-02 重写：HTMLParser 事件流 + DL 栈结构化解析）。

        背景：Chrome/Netscape 书签属非规范 HTML（<p>/<dt>/<dd> 大量不闭合），BeautifulSoup 树容错
        （html.parser 折叠、lxml 亦仅部分还原）都会造成结构丢失（真实文件实测仅还原 81/4558 条链接），
        且 markitdown 0.1.7 对深层嵌套 HTML 会 RecursionError 回退纯文本。
        事件流忠实原始标签顺序，可完整还原全部文件夹与链接。
        签名由 (soup, output_path) 改为 (html_content, output_path)，调用点已同步。
        """
        try:
            from html.parser import HTMLParser
        except Exception:
            return False

        class _BmParser(HTMLParser):  # 2026-09-02 新增：书签事件流解析器（忠实原始标签顺序，不重构树）
            def __init__(self):
                super().__init__(convert_charrefs=True)
                self.dl_depth = 0   # 当前 <dl> 嵌套深度（文件夹层级）
                self.items = []     # (kind, depth, title, href)，kind ∈ {'H3','A','DD'}
                self._in_h3 = False
                self._in_a = False
                self._in_dd = False
                self._buf_h3 = []
                self._buf_a = []
                self._buf_dd = []
                self._href = ''

            def _finish_dd(self):  # 2026-09-02 新增：<DD> 在 Chrome 导出中从不闭合，需在下一 <dt>/<dd> 或 </dl> 到达时自动结束并提交备注
                if self._in_dd:
                    self._in_dd = False
                    note = re.sub(r'\s+', ' ', ''.join(self._buf_dd)).strip()
                    if note:
                        self.items.append(('DD', self.dl_depth, note, ''))

            def handle_starttag(self, tag, attrs):
                t = tag.lower()
                if t == 'dl':
                    self.dl_depth += 1
                    return
                if t in ('dt', 'h3', 'a', 'dd'):
                    self._finish_dd()
                if t == 'h3':
                    self._in_h3 = True
                    self._buf_h3 = []
                elif t == 'a':
                    self._in_a = True
                    self._buf_a = []
                    self._href = dict(attrs).get('href', '')
                elif t == 'dd':
                    self._in_dd = True
                    self._buf_dd = []

            def handle_data(self, data):
                if self._in_h3:
                    self._buf_h3.append(data)
                if self._in_a:
                    self._buf_a.append(data)
                if self._in_dd:
                    self._buf_dd.append(data)

            def handle_endtag(self, tag):
                t = tag.lower()
                if t == 'dl':
                    self._finish_dd()  # 2026-09-02 修改：<dl> 结束前先提交其中未闭合的 <dd> 备注
                    self.dl_depth = max(0, self.dl_depth - 1)
                    return
                if t == 'h3' and self._in_h3:
                    self._in_h3 = False
                    title = re.sub(r'\s+', ' ', ''.join(self._buf_h3)).strip()
                    if title:
                        self.items.append(('H3', self.dl_depth, title, ''))
                elif t == 'a' and self._in_a:
                    self._in_a = False
                    title = re.sub(r'\s+', ' ', ''.join(self._buf_a)).strip()
                    href = (self._href or '').strip()
                    self.items.append(('A', self.dl_depth, title or href, href))
                elif t == 'dd' and self._in_dd:
                    self._in_dd = False
                    note = re.sub(r'\s+', ' ', ''.join(self._buf_dd)).strip()
                    if note:
                        self.items.append(('DD', self.dl_depth, note, ''))

        try:
            parser = _BmParser()
            parser.feed(html_content or '')
            parser.close()
            items = parser.items
            if not items:
                return False

            # 2026-09-02 修改（渲染结构性修复）：层级只由标题 # 表达；书签一律 0 缩进 bullet，
            # 组内链接行之间不加空行。此前按 DL 深度缩进 + 空行分隔，深层(≥3)条目会以
            # “空行后 ≥4 空格”被 Markdown 判为缩进代码块而显示成原始代码（真实文件 4522/4558 行中招）。
            def _esc_title(text):  # 转义链接文本内的方括号，避免破坏内联链接语法
                return (text or '').replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')

            def _code_span(text):  # 行内代码（兼容内容中含单反引号）
                return ('``' + text + '``') if '`' in text else ('`' + text + '`')

            _SAFE_SCHEMES = ('http', 'https', 'ftp', 'ftps', 'mailto', 'tel')
            out_lines = ['# Bookmarks']
            for kind, depth, title, href in items:
                depth = max(0, int(depth))
                if kind == 'H3':
                    if out_lines and out_lines[-1]:
                        out_lines.append('')
                    level = max(2, min(depth + 1, 6))
                    out_lines.append(f"{'#' * level} {title}")
                    continue
                if kind == 'A':
                    if out_lines and out_lines[-1]:
                        prev = out_lines[-1]
                        if prev.startswith('- ') or prev.startswith('#'):
                            pass  # 列表内部连续行：不加空行
                        else:
                            out_lines.append('')
                    href = (href or '').strip().replace('\r', ' ').replace('\n', ' ')
                    if not href:
                        out_lines.append(f"- {_esc_title(title)}")
                        continue
                    scheme = re.match(r'^([a-zA-Z][a-zA-Z0-9+.\-]*):', href)
                    safe = bool(scheme and scheme.group(1).lower() in _SAFE_SCHEMES)
                    if safe:
                        # URL 用尖括号包裹，容忍 URL 内含括号/空格等情况
                        out_lines.append(f"- [{_esc_title(title)}](<{href}>)")
                    else:
                        # 危险/非常规协议降级：标题 + 行内代码展示地址（可复制且不破坏渲染）
                        out_lines.append(f"- {_esc_title(title)}：{_code_span(href)}")
                    continue
                if kind == 'DD':
                    if out_lines and out_lines[-1]:
                        if not out_lines[-1].startswith('- ') and not out_lines[-1].startswith('#'):
                            out_lines.append('')
                    if title:
                        out_lines.append(f"> {title}")
            # 合并连续空行、去首尾空行
            merged = []
            prev_blank = False
            for ln in out_lines:
                if not ln.strip():
                    if not prev_blank:
                        merged.append('')
                    prev_blank = True
                else:
                    merged.append(ln)
                    prev_blank = False
            while merged and not merged[0].strip():
                merged.pop(0)
            while merged and not merged[-1].strip():
                merged.pop()
            if len(merged) <= 1:
                return False
            self._write_markdown_content(output_path, "\n".join(merged))
            return True
        except Exception as e:
            print(f"书签HTML转换失败: {str(e)}")
            return False

    # 【逻辑锁定】书签处理模块成员（HTML 内嵌兜底），2026-12-18 21:52 经用户批准修改：B-书签内嵌 A白名单清洗（默认）+ C纯链接列表（可选）。
    def _convert_bookmark_html_to_inline_html(self, html_content, output_path):
        """补充兜底（2026-09-02 新增；2026-12-18 21:52 修改：A白名单清洗+C纯链接列表两种模式）。

        事件流主方案失败时，将书签以安全 HTML 内嵌进 MD（默认白名单清洗：仅保留安全标签与安全协议链接，
        移除脚本/样式/iframe/on* 等危险内容）；或按设置为纯链接列表（仅输出链接文本与地址，最安全）。"""
        try:
            content = html_content or ''
            # 2026-12-18 21:52 新增：B-书签内嵌——按设置选择兜底模式（默认白名单清洗，可选纯链接列表）
            if self._get_bookmark_inline_mode() == 'link_list':
                return self._convert_bookmark_html_to_link_list(content, output_path)
            cleaned = self._sanitize_bookmark_inline_html(content)
            header = ('# Bookmarks（HTML 视图）\n\n'
                      '> 以下为书签的 HTML 内嵌视图（已按白名单清洗）。请在使用支持 HTML 渲染的 Markdown 编辑器中查看，链接可直接点击。\n\n')
            self._write_markdown_content(output_path, header + cleaned.strip())
            return True
        except Exception as e:
            print(f"书签HTML内嵌兜底失败: {str(e)}")
            return False

    # 2026-12-18 21:52 新增：B-书签内嵌 A方案——白名单清洗书签 HTML（作用：仅保留安全结构，过滤危险标签/属性/协议；目的：安全内嵌同时保留书签层级与链接）
    def _sanitize_bookmark_inline_html(self, html_content):
        from bs4 import BeautifulSoup
        from bs4.element import Tag, Doctype, Comment
        allowed_tags = {'dl', 'dt', 'dd', 'h1', 'h2', 'h3', 'p', 'br', 'hr', 'a'}
        drop_tags = {
            'script', 'style', 'iframe', 'frame', 'frameset', 'object', 'embed', 'applet',
            'svg', 'math', 'form', 'input', 'button', 'textarea', 'select', 'option',
            'link', 'meta', 'title', 'head', 'template', 'noscript'
        }
        safe_schemes = ('http', 'https', 'ftp', 'ftps', 'mailto', 'tel')
        soup = BeautifulSoup(html_content or '', 'html.parser')

        def clean(node):
            for child in list(node.children):
                if isinstance(child, (Doctype, Comment)):
                    child.extract()
                    continue
                if isinstance(child, Tag):
                    name = (child.name or '').lower()
                    if name in drop_tags:
                        child.decompose()
                        continue
                    if name not in allowed_tags:
                        clean(child)
                        child.unwrap()
                        continue
                    # 清洗属性：仅 <a> 保留安全协议 href，其余属性（含 on*、ICON、style 等）全部移除
                    if name == 'a':
                        href = (child.get('href') or '').replace('\r', ' ').replace('\n', ' ').replace('\t', ' ').strip()
                        scheme_match = re.match(r'^([a-zA-Z][a-zA-Z0-9+.\-]*):', href)
                        safe_href = href if (href and scheme_match and scheme_match.group(1).lower() in safe_schemes) else ''
                        child.attrs = {'href': safe_href} if safe_href else {}
                    else:
                        child.attrs = {}
                    clean(child)
        clean(soup)
        return str(soup)

    # 2026-12-18 21:52 新增：B-书签内嵌 C方案——纯链接列表输出（作用：最安全的纯文本兜底；目的：危险协议不生成可点击链接）
    def _convert_bookmark_html_to_link_list(self, html_content, output_path):
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html_content or '', 'html.parser')
            anchors = soup.find_all('a')
            safe_schemes = ('http', 'https', 'ftp', 'ftps', 'mailto', 'tel')

            def _esc(text):
                # 2026-12-18 21:52 增强：B-书签内嵌C——标题中的尖括号转义为实体，避免纯文本输出被当作 HTML
                return ((text or '').replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')
                        .replace('<', '&lt;').replace('>', '&gt;'))

            def _code_span(text):
                # 2026-12-18 21:52 新增：B-书签内嵌C——行内代码中中和尖括号/反引号，避免危险协议原文被当作 HTML 解析
                text = text.replace('<', '&lt;').replace('>', '&gt;')
                max_run = max((len(m) for m in re.findall(r'`+', text)), default=0)
                if max_run:
                    fence = '`' * (max_run + 1)
                    return f"{fence} {text} {fence}"
                return f"`{text}`"

            lines = ['# Bookmarks（纯链接列表）', '']
            for anchor in anchors:
                title = re.sub(r'\s+', ' ', anchor.get_text(' ', strip=True)).strip()
                href = (anchor.get('href') or '').replace('\r', ' ').replace('\n', ' ').replace('\t', ' ').strip()
                title = title or href
                if not title and not href:
                    continue
                scheme_match = re.match(r'^([a-zA-Z][a-zA-Z0-9+.\-]*):', href)
                if href and scheme_match and scheme_match.group(1).lower() in safe_schemes \
                        and not any(ch in href for ch in '<> \t\r\n'):
                    lines.append(f"- [{_esc(title)}](<{href}>)")
                elif href:
                    lines.append(f"- {_esc(title)}：{_code_span(href)}")
                else:
                    lines.append(f"- {_esc(title)}")
            if len(lines) <= 2:
                return False
            self._write_markdown_content(output_path, '\n'.join(lines) + '\n')
            return True
        except Exception as e:
            print(f"书签纯链接列表转换失败: {str(e)}")
            return False

    def _write_image_assets_markdown(self, assets, output_path, images_dir, file_prefix):
        # 2026-12-18 21:12 修改：B5——无图片资产时不创建目录、不写空md，返回False由调用方判失败（此前空结果仍写文件并报成功）
        if not assets:
            return False
        os.makedirs(images_dir, exist_ok=True)
        parts = []
        for index, (title, data, ext) in enumerate(assets, 1):
            img_name = f"{file_prefix}_image_{index}{self._normalize_image_extension(ext)}"
            img_path = os.path.join(images_dir, img_name)
            with open(img_path, 'wb') as img_file:
                img_file.write(data)
            rel_path = os.path.relpath(img_path, os.path.dirname(output_path)).replace("\\", "/")
            parts.append(f"![{title}]({rel_path})")
        self._write_markdown_content(output_path, "\n\n".join(parts))
        return True

    # 【逻辑锁定】PDF 处理模块·B 簇成员，未经专门批准禁止修改（见 A 簇头部锁定说明）。
    def _render_pdf_image_block(self, page, block):  # 2026-04-03 20:05:00 修改：新增PDF图片区域渲染，按页面实际显示效果高保真导出图片
        raw_image_bytes = block.get("image")
        raw_image_ext = self._normalize_image_extension(block.get("ext"), ".png")
        try:
            import fitz
            bbox = block.get("bbox") or [0, 0, 0, 0]
            clip_rect = fitz.Rect(bbox)
            if clip_rect.width < 1 or clip_rect.height < 1:
                return raw_image_bytes, raw_image_ext
            scale = max(2.0, min(4.0, 1200.0 / max(clip_rect.width, 1.0)))
            pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip_rect, alpha=False)
            return pixmap.tobytes("png"), ".png"
        except Exception:
            return raw_image_bytes, raw_image_ext

    def _extract_pdf_text_sections(self, input_file):
        geom_pages = self._extract_pdf_geom_pages_markdown(input_file)  # 2026-12-19 10:20 修改：R40方案二——优先使用几何抽取结果（作用：按版面恢复阅读顺序；目的：保留旧pdftotext链路作为异常回退）
        if geom_pages is not None:
            sections = []
            for page_num, text in enumerate(geom_pages, 1):
                if text:
                    sections.append((f'第 {page_num} 页', text))
            return sections
        sections = []
        for page_num, text in enumerate(self._extract_pdf_page_texts(input_file), 1):
            text = self._postprocess_pdf_page_text(text)
            if text:
                sections.append((f'第 {page_num} 页', text))
        return sections

    # 【逻辑锁定】PDF 处理模块·B 簇成员（PDF 图文混排引擎主入口），未经专门批准禁止修改（见 A 簇头部锁定说明）。
    def _convert_pdf_to_mixed_markdown(self, input_file, output_path, images_dir, image_prefix=None):  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二（锁定区经批准最小修改）——新增可选参数image_prefix（作用：允许调用方指定最终输出前缀；目的：批量自动重命名时图片资源隔离，默认None保持原逻辑）
        try:
            import base64
            import fitz
            import mimetypes
        except Exception:
            return False
        os.makedirs(images_dir, exist_ok=True)
        embed_images = hasattr(self, 'embed_images_var') and self.embed_images_var.get()
        pdf_prefix = image_prefix or os.path.splitext(os.path.basename(input_file))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——优先使用调用方指定前缀（默认回退原逻辑）
        markdown_parts = []
        image_index = 0
        page_ocr_backfilled_images = set()  # 2026-12-19 10:50 新增：R45需求1——记录已被页面级OCR回退覆盖的图片Markdown（作用：供输出后处理跳过，避免同页整页图重复识别；目的：保证“原图+识别”档每页只识别一次）
        doc = None  # 2026-12-19 14:54 修改：R51第一批P0-5（锁定区经批准最小修改）——预先初始化doc（作用：供finally安全关闭；目的：不改转换逻辑，仅防止异常路径句柄泄漏）
        try:
            geom_pages = self._extract_pdf_geom_pages_markdown(input_file, include_image_placeholders=True)  # 2026-12-19 10:27 修改：R43第1项——开启图片占位符（作用：几何抽取按版面位置输出图片token；目的：供本函数原位替换为真实图片链接，实现图文原位锚定）
            page_texts = [] if geom_pages is not None else self._extract_pdf_page_texts(input_file)
            doc = fitz.open(input_file)
            for page_num, page in enumerate(doc, 1):
                page_parts = []
                if geom_pages is not None:
                    page_text = geom_pages[page_num - 1] if page_num - 1 < len(geom_pages) else ''
                else:
                    page_text = page_texts[page_num - 1] if page_num - 1 < len(page_texts) else ''
                    page_text = self._postprocess_pdf_page_text(page_text)

                blocks = page.get_text("dict").get("blocks", [])
                page_image_markdowns = {}  # 2026-12-19 10:27 新增：R43第1项——raw block序号到图片Markdown的映射（作用：供占位token原位回填；目的：未能匹配的图片仍走页尾追加兜底）
                unmatched_images = []
                used_image_indices = set()
                page_width = float(page.rect.width or 0)
                page_height = float(page.rect.height or 0)
                image_covered_area = 0.0  # 2026-12-19 10:29 新增：R43第2项——累计页面显著图片覆盖面积（作用：评估页面图片占比；目的：仅对“基本无文本且图片占比高”的页面触发混排OCR回退）
                for raw_index, block in enumerate(blocks):
                    block_type = block.get("type")
                    if block_type != 1:
                        continue
                    bbox = block.get("bbox") or [0, 0, 0, 0]
                    width = max(0, (bbox[2] or 0) - (bbox[0] or 0))
                    height = max(0, (bbox[3] or 0) - (bbox[1] or 0))
                    if width < 48 or height < 48:
                        continue
                    image_covered_area += min(width, page_width) * min(height, page_height)  # 2026-12-19 10:29 新增：R43第2项——累计显著图片面积（作用：用于图片覆盖率计算）
                    image_bytes, image_ext = self._render_pdf_image_block(page, block)  # 2026-04-03 20:05:00 修改：图片改为按页面区域渲染，避免颜色失真与看不清
                    if not image_bytes:
                        continue
                    image_index += 1
                    image_name = f"{pdf_prefix}_page_{page_num}_image_{image_index}{image_ext}"
                    image_path = os.path.join(images_dir, image_name)
                    with open(image_path, "wb") as image_file:
                        image_file.write(image_bytes)
                    if embed_images:
                        mime_type = mimetypes.guess_type(image_path)[0] or "image/png"
                        image_ref = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
                    else:
                        image_ref = os.path.relpath(image_path, os.path.dirname(output_path)).replace("\\", "/")
                    image_markdown = f"![第 {page_num} 页图片 {image_index}]({image_ref})"
                    if geom_pages is not None:
                        page_image_markdowns[raw_index] = image_markdown
                    else:
                        unmatched_images.append(image_markdown)
                # 2026-12-19 10:29 新增：R43第2项——混合模式无文本层页面可选OCR回退（作用：页面有效文本不足且图片覆盖率高、且用户开启RapidOCR开关时，渲染整页OCR补充文字；目的：扫描页/图片页在图文混排模式下不再只有图片，普通文本页不触发）
                # 2026-12-19 10:50 修改：R45需求1——三档门控页面级OCR回退仅在“原图+识别”档触发（作用：保留原图档不识别、仅结构化替代档由图片后处理统一替换原图；目的：确保无文本页OCR能力保留且不与图片后处理重复识别）
                if page_width > 0 and page_height > 0 and self._get_rapidocr_settings()[0] and self._get_mixed_image_content_mode() == 'origin_ocr':
                    coverage_ratio = image_covered_area / (page_width * page_height)
                    if self._count_pdf_page_effective_chars(page_text) < 30 and coverage_ratio >= 0.3:
                        try:
                            pixmap = page.get_pixmap(dpi=180, alpha=False)
                            ocr_text = self._ocr_image_bytes(pixmap.tobytes("png"))
                        except Exception:
                            ocr_text = ''
                        ocr_text = self._postprocess_pdf_page_text(ocr_text) if ocr_text else ''
                        if ocr_text:
                            # 2026-12-19 10:50 新增：R45需求1——该页图片已被页面级OCR覆盖（作用：登记到跳过集合；目的：避免后处理再次识别同一页图片）
                            page_ocr_backfilled_images.update(page_image_markdowns.values())
                            if not page_text:
                                page_text = ocr_text
                            else:
                                norm_base = re.sub(r'\s+', '', re.sub(r'<!--.*?-->', '', page_text, flags=re.S))
                                norm_ocr = re.sub(r'\s+', '', ocr_text)
                                if norm_base and norm_base in norm_ocr:
                                    page_text = ocr_text
                                elif norm_ocr and norm_ocr not in norm_base:
                                    page_text = page_text + "\n\n" + ocr_text
                if geom_pages is not None:
                    # 2026-12-19 10:27 新增：R43第1项——按占位token原位回填图片Markdown（作用：图片出现在原文对应位置；目的：未匹配/渲染失败残留token统一清除，避免泄漏到最终Markdown）
                    def _replace_image_token(match):
                        raw_block_index = int(match.group(1))
                        image_markdown = page_image_markdowns.get(raw_block_index)
                        if image_markdown and raw_block_index not in used_image_indices:
                            used_image_indices.add(raw_block_index)
                            return image_markdown
                        return ''
                    if page_text:
                        page_text = re.sub(r'<!--ANYTOMD_IMAGE_BLOCK:(\d+)-->', _replace_image_token, page_text)
                        page_text = re.sub(r'\n{3,}', '\n\n', page_text).strip()
                    for raw_block_index, image_markdown in page_image_markdowns.items():
                        if raw_block_index not in used_image_indices:
                            unmatched_images.append(image_markdown)
                if page_text:
                    page_parts.append(page_text)
                if unmatched_images:
                    page_parts.extend(unmatched_images)  # 2026-12-19 10:27 修改：R43第1项——未被占位符匹配的图片回退页尾追加（作用：兜底保证图片不丢失；目的：兼容旧链路与异常情况）
                if page_parts:
                    markdown_parts.append(f"## 第 {page_num} 页\n\n" + "\n\n".join(page_parts))
        except Exception as e:
            print(f"PDF图文混排转换失败: {str(e)}")
            return False
        finally:
            # 2026-12-19 14:54 修改：R51第一批P0-5——无论成功失败统一安全关闭doc（作用：释放PDF文件句柄；目的：避免异常路径未关闭导致临时文件无法清理/文件被占用）
            if doc is not None:
                try:
                    doc.close()
                except Exception:
                    pass
        if not markdown_parts:
            return False
        self._write_markdown_content(output_path, "\n\n".join(markdown_parts))
        # 2026-12-19 10:50 新增：R45需求1——PDF图文混排输出后按三档策略处理图片内容（默认保留原图不处理；已由页面级OCR覆盖的图片跳过）
        self._apply_mixed_image_content_postprocess(output_path, skip_image_markers=page_ocr_backfilled_images)
        return True

    def _convert_pdf_hybrid_markdown(self, input_file, output_path, images_dir, image_prefix=None):  # 2026-12-19 10:50 新增：R45需求2方案3——混合保真PDF转换（作用：每页整页快照图片+结构化文字/表格；目的：视觉外观与可检索语义兼得，失败返回False由调用方回退语义保真）  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二（锁定区经批准最小修改）——新增可选参数image_prefix（默认None保持原逻辑）
        """混合保真：整页快照图 + 该页几何抽取结构化内容（文字/表格）"""
        import base64
        pymupdf_module = self._get_pymupdf_module()
        if pymupdf_module is None:
            return False
        doc = None
        try:
            os.makedirs(images_dir, exist_ok=True)
            embed_images = hasattr(self, 'embed_images_var') and self.embed_images_var.get()
            pdf_prefix = image_prefix or os.path.splitext(os.path.basename(input_file))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——优先使用调用方指定前缀（默认回退原逻辑）
            doc = pymupdf_module.open(input_file)
            parts = []
            page_postprocess_skips = set()  # 2026-12-19 11:30 新增：R46方案B——记录已有结构化文字的整页快照图Markdown（作用：传给图片内容识别后处理跳过；目的：避免混合保真重复识别整页图或ocr_only替换快照导致混合保真退化）
            for page_num, page in enumerate(doc, 1):
                pixmap = page.get_pixmap(dpi=150, alpha=False)
                image_bytes = pixmap.tobytes("png")
                image_name = f"{pdf_prefix}_page_{page_num}.png"
                image_path = os.path.join(images_dir, image_name)
                with open(image_path, "wb") as image_file:
                    image_file.write(image_bytes)
                if embed_images:
                    image_ref = f"data:image/png;base64,{base64.b64encode(image_bytes).decode('ascii')}"
                else:
                    image_ref = os.path.relpath(image_path, os.path.dirname(os.path.abspath(output_path))).replace("\\", "/")
                page_parts = [f"![页面 {page_num}]({image_ref})"]
                structured = self._extract_pdf_geometric_page_markdown(page, include_image_placeholders=False)
                if structured:
                    page_parts.append(structured)
                    page_postprocess_skips.add(page_parts[0])  # 2026-12-19 11:30 新增：R46方案B——该页已有结构化文字，整页快照不参与图片内容识别（无结构化文字的页如扫描页仍允许识别补充）
                parts.append(f"## 第 {page_num} 页\n\n" + "\n\n".join(page_parts))
            if not parts:
                return False
            self._write_markdown_content(output_path, "\n\n".join(parts))
            # 2026-12-19 11:30 修改：R46方案B——跳过已有结构化文字页的整页快照识别（作用：仅对无结构化文字的页保留三档图片识别补充；目的：消除混合保真+三档策略叠加造成的重复识别/快照被替换问题）
            self._apply_mixed_image_content_postprocess(output_path, skip_image_markers=page_postprocess_skips)
            return True
        except Exception as e:
            print(f"PDF混合保真转换失败: {str(e)}")
            return False
        finally:
            if doc is not None:
                try:
                    doc.close()
                except Exception:
                    pass

    def _convert_pdf_smart_markdown(self, input_file, output_path, images_dir, image_prefix=None):  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二（锁定区经批准最小修改）——新增可选参数image_prefix并透传各子路径（默认None保持原逻辑）
        """2026-12-19 10:31 新增：R43第5项——统一PDF智能模式路由（作用：GUI与批处理共用同一套引擎策略分支；目的：消除两处重复路由代码，避免后续策略修改不一致）"""
        # 2026-12-19 10:50 修改：R45需求2——按版式保真目标优先级分流（作用：visual整页快照、hybrid整页快照+结构化、semantic原路由；目的：支持动态选择视觉外观/混合/语义保真）
        # 2026-12-19 15:06 修改：R51第一批P0-1——记录本次智能PDF转换是否采用整页快照（作用：供统一收尾判断跳过PDF附图提取；目的：visual/hybrid整页快照不会被再当附图抽取/追加附录）
        self._last_pdf_smart_page_snapshot = False
        layout_fidelity = self._get_layout_fidelity()
        _visual_failed = False  # 2026-12-19 15:40 新增：R52第二批P1-11——保真回退提示标记初始化（作用/目的：避免非visual/hybrid策略引用未定义变量）
        _hybrid_failed = False
        if layout_fidelity == 'visual':
            embed_images = hasattr(self, 'embed_images_var') and self.embed_images_var.get()
            if self._convert_pdf_pages_to_markdown(input_file, output_path, images_dir, embed_images=embed_images, image_prefix=image_prefix):
                self._last_pdf_smart_page_snapshot = True
                return True
            # 2026-12-19 15:40 修改：R52第二批P1-11——记录视觉保真失败标记（作用/目的：回退成功后给出可见提示，不静默降级；回退逻辑本身不变）
            _visual_failed = True
        elif layout_fidelity == 'hybrid':
            if self._convert_pdf_hybrid_markdown(input_file, output_path, images_dir, image_prefix=image_prefix):
                self._last_pdf_smart_page_snapshot = True
                return True
            # 2026-12-19 15:40 修改：R52第二批P1-11——记录混合保真失败标记（作用/目的：回退成功后给出可见提示，不静默降级；回退逻辑本身不变）
            _hybrid_failed = True
        engine_strategy = self._get_pdf_engine_strategy()
        conversion_success = False
        if engine_strategy == 'auto':
            # 自动：detect_pdf 分类，text_based 用 pdf-inspector，否则回退图文混排
            conversion_success = self._convert_pdf_with_pdfinspector(input_file, output_path, force=False)
        elif engine_strategy == 'inspector_first':
            # pdf-inspector 优先：不预判类型直接尝试，失败回退图文混排
            conversion_success = self._convert_pdf_with_pdfinspector(input_file, output_path, force=True)
        if conversion_success:
            # 2026-12-19 15:40 新增：R52第二批P1-11——保真策略失败回退语义保真时给出可见提示（作用/目的：避免静默跨策略降级）
            if _visual_failed:
                self._add_conversion_notice('PDF 整页视觉保真不可用，已回退语义保真（pdf-inspector）')
            elif _hybrid_failed:
                self._add_conversion_notice('PDF 混合保真不可用，已回退语义保真（pdf-inspector）')
            return True
        # 2026-12-19 15:40 新增：R52第二批P1-11——记录pdf-inspector失败（作用/目的：回退图文混排成功后给出可见提示）
        _inspector_failed = engine_strategy in ('auto', 'inspector_first')
        # 回退：几何图文混排路径（layout_first 或 pdf-inspector 失败/被守卫拦截）
        fallback_ok = self._convert_pdf_to_mixed_markdown(input_file, output_path, images_dir, image_prefix=image_prefix)
        # 2026-12-19 15:40 新增：R52第二批P1-11——最终回退路径给出可见提示（作用/目的：不静默跨引擎/跨保真降级）
        if _visual_failed:
            self._add_conversion_notice('PDF 整页视觉保真不可用，已回退图文混排策略')
        elif _hybrid_failed:
            self._add_conversion_notice('PDF 混合保真不可用，已回退图文混排策略')
        elif _inspector_failed:
            self._add_conversion_notice('PDF pdf-inspector 引擎未生成内容，已回退图文混排策略')
        return fallback_ok

    def _pdf_has_significant_raster_images(self, input_file, min_side=48, min_area_ratio=0.05):
        """2026-12-19 10:31 新增：R43第5项——判断PDF是否含显著栅格图片（作用：供自动策略决定是否跳过pdf-inspector；目的：纯文本引擎会丢弃图片，含显著图片时交给几何图文混排保留原位图片）"""
        pymupdf_module = self._get_pymupdf_module()
        if pymupdf_module is None:
            return False
        doc = None
        try:
            doc = pymupdf_module.open(input_file)
            for page in doc:
                page_width = float(page.rect.width or 0)
                page_height = float(page.rect.height or 0)
                if page_width <= 0 or page_height <= 0:
                    continue
                page_area = page_width * page_height
                blocks = (page.get_text('dict') or {}).get('blocks') or []
                for block in blocks:
                    if block.get('type') != 1:
                        continue
                    bbox = block.get('bbox') or [0, 0, 0, 0]
                    width = max(0, (bbox[2] or 0) - (bbox[0] or 0))
                    height = max(0, (bbox[3] or 0) - (bbox[1] or 0))
                    if width < min_side or height < min_side:
                        continue
                    if (width * height) / page_area >= min_area_ratio:
                        return True
            return False
        except Exception:
            return False
        finally:
            if doc is not None:
                try:
                    doc.close()
                except Exception:
                    pass

    def _extract_word_text_sections(self, input_file):
        try:
            import docx
            doc = docx.Document(input_file)
            lines = [para.text.strip() for para in doc.paragraphs if para.text.strip()]
            return [('正文', "\n\n".join(lines))] if lines else []
        except Exception:
            return []

    def _extract_pptx_text_sections(self, input_file):
        try:
            from pptx import Presentation
        except Exception:
            return []
        sections = []
        try:
            prs = Presentation(input_file)
            for slide_index, slide in enumerate(prs.slides, 1):
                lines = []
                for shape in slide.shapes:
                    text = getattr(shape, 'text', '')
                    if text and text.strip():
                        lines.append(text.strip())
                if lines:
                    sections.append((f'第 {slide_index} 张幻灯片', "\n\n".join(lines)))
        except Exception:
            return []
        return sections

    def _extract_html_text_sections(self, input_file):
        try:
            from bs4 import BeautifulSoup
        except Exception:
            return []
        try:
            with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
                html_content = f.read()
            soup = BeautifulSoup(html_content, 'html.parser')
            for tag in soup(['script', 'style', 'noscript']):
                tag.decompose()
            text = soup.get_text("\n")
            text = re.sub(r'\n{3,}', '\n\n', text).strip()
            return [('正文', text)] if text else []
        except Exception:
            return []

    def _open_log_directory(self):  # 2026-12-19 16:00 新增：R54第四批P2-16——打开日志目录（作用：方便用户查看本地日志；目的：提升可排查性）
        try:
            log_dir = _get_log_directory()
            os.makedirs(log_dir, exist_ok=True)
            if os.name == 'nt':
                os.startfile(log_dir)
            else:
                webbrowser.open(f'file://{log_dir}')
        except Exception as e:
            messagebox.showerror('打开失败', f'无法打开日志目录：\n{e}')

    def _clear_log_files(self):  # 2026-12-19 16:00 新增：R54第四批P2-16——清除日志（作用：仅删除日志目录下 anytomd_app.log* 文件并重建日志；目的：给用户可控的日志清理能力）
        try:
            log_dir = _get_log_directory()
            if not messagebox.askyesno('清除日志', f'仅删除日志目录下的 anytomd_app.log* 文件：\n{log_dir}\n\n是否继续？'):
                return
            logger = logging.getLogger('anytomd.app')
            for handler in list(logger.handlers):
                try:
                    handler.close()
                except Exception:
                    pass
                try:
                    logger.removeHandler(handler)
                except Exception:
                    pass
            deleted = 0
            failed = 0
            if os.path.isdir(log_dir):
                for name in os.listdir(log_dir):
                    if not name.startswith('anytomd_app.log'):
                        continue
                    target = os.path.join(log_dir, name)
                    if not os.path.isfile(target):
                        continue
                    try:
                        os.remove(target)
                        deleted += 1
                    except Exception:
                        failed += 1
            _rebuild_module_logger().info(json.dumps({"event": "console", "message": f"日志已清除：删除 {deleted} 个文件，失败 {failed} 个"}, ensure_ascii=False))
            if failed:
                messagebox.showwarning('清除日志', f'日志已清除：删除 {deleted} 个文件，失败 {failed} 个（可能仍被其他程序占用）。')
            else:
                messagebox.showinfo('清除日志', f'日志已清除：删除 {deleted} 个文件。')
        except Exception as e:
            try:
                _rebuild_module_logger()
            except Exception:
                pass
            messagebox.showerror('清除日志失败', f'清除日志时出错：\n{e}')

    def _browse_rapidocr_model_dir(self):  # 2026-12-18 23:22 新增：选择RapidOCR模型目录（作用：GUI浏览选择；目的：方便外置模型部署）
        try:
            current = str(self.rapidocr_model_dir_var.get() or '').strip()
        except Exception:
            current = ''
        initial = current if current and os.path.isdir(current) else os.path.expanduser('~')
        try:
            selected = filedialog.askdirectory(title='选择 RapidOCR 模型目录（含det/cls/rec三个onnx文件）', initialdir=initial)
        except Exception:
            selected = ''
        if selected:
            self.rapidocr_model_dir_var.set(selected)

    def show_rapidocr_model_help(self):  # 2026-12-19 01:35 修改：R34——原messagebox改为可复制/可直接下载/可检测地址的窗口（作用：解决地址无法复制且无法点击的问题；目的：链接失效或变化时可主动检测，点击下载后自动校验SHA256）
        try:
            existing = getattr(self, '_rapidocr_model_help_window', None)
            if existing is not None and existing.winfo_exists():
                # 2026-12-19 01:58 修改：R37——复用窗口时主动刷新“当前模型保存目录”（作用：再次点击“下载地址”即显示最新目录；目的：避免旧窗口目录信息过期）
                refresh_header = getattr(self, '_rapidocr_model_help_refresh_header', None)
                if callable(refresh_header):
                    try:
                        refresh_header()
                    except Exception:
                        pass
                existing.deiconify()
                existing.lift()
                existing.focus_force()
                return
        except Exception:
            pass

        try:
            dialog = tk.Toplevel(self.root)
        except Exception:
            lines = ['RapidOCR 3.10.1 需要以下3个模型文件（放入模型目录，文件名必须一致）：', '']
            for key in ('det', 'cls', 'rec'):
                lines.append(_RAPIDOCR_MODEL_FILES[key])
                lines.append(f'  主地址: {_RAPIDOCR_MODEL_URLS[key]}')
                # 2026-12-19 01:53 修改：R36——降级文本同时列出备用下载地址（作用：窗口创建失败时仍可查看备用地址；目的：保证备用地址信息完整）
                for backup_index, backup_url in enumerate(_RAPIDOCR_MODEL_BACKUP_URLS.get(key, []), start=1):
                    lines.append(f'  备用{backup_index}: {backup_url}')
                lines.append(f'  SHA256: {_RAPIDOCR_MODEL_SHA256[key]}')
                lines.append('')
            lines.extend([
                '说明：',
                '1. 也可随软件外置分发，将3个文件拷贝到模型目录（留空时自动使用默认外置目录）。',
                '2. 程序不会自动联网下载模型；模型缺失或校验失败时自动回退 Tesseract。',
                '3. 在“设置”页点击“保存设置”后生效。',
            ])
            text = '\n'.join(lines)
            try:
                messagebox.showinfo('RapidOCR 模型下载地址', text)
            except Exception:
                print(text)
            return

        dialog.title('RapidOCR 模型下载地址与检测')
        dialog.minsize(780, 480)
        try:
            dialog.transient(self.root)
        except Exception:
            pass
        try:
            self.root.update_idletasks()
            x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - 920) // 2)
            y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - 580) // 2)
            dialog.geometry(f'920x580+{x}+{y}')
        except Exception:
            dialog.geometry('920x580')

        # 2026-12-19 01:58 修改：R37——头部“当前模型保存目录”改为动态文本（作用：设置页更改模型目录时自动跟随更新；目的：目录显示始终与当前生效目录一致）
        def resolve_target_display_dir():
            try:
                configured_dir = str(self.rapidocr_model_dir_var.get() or '').strip()
            except Exception:
                configured_dir = ''
            return configured_dir or _get_rapidocr_external_model_dir()

        def build_header_text(target_display_dir):
            return (
                'RapidOCR 3.10.1 需要以下3个模型文件（文件名必须一致）。\n'
                '每个模型提供1个主地址和2个备用地址，均可选中后按 Ctrl+C 或点击“复制”；点击“下载到模型目录”会直接下载并校验SHA256；点击“检测全部地址”可检测全部主/备用地址是否失效或变化。\n'
                f'当前模型保存目录：{target_display_dir}'
            )

        header_var = tk.StringVar(value=build_header_text(resolve_target_display_dir()))
        header = ttk.Label(
            dialog,
            textvariable=header_var,
            justify=tk.LEFT,
            wraplength=880,
        )  # 2026-12-19 01:53 修改：R36——更新头部说明（作用：告知主地址与备用地址及检测范围；目的：与新增备用地址和滚动页面保持一致）
        header.pack(fill=tk.X, padx=12, pady=(10, 4))

        # 2026-12-19 01:58 修改：R37——监听模型目录变量变化并刷新头部目录（作用：选择/输入/清空模型目录时窗口说明立即更新；目的：实现“当前模型保存目录”动态跟随）
        def refresh_target_dir_header(*_args):
            try:
                if not dialog.winfo_exists():
                    return
                header_var.set(build_header_text(resolve_target_display_dir()))
            except Exception:
                pass

        self._rapidocr_model_help_refresh_header = refresh_target_dir_header
        dir_var = getattr(self, 'rapidocr_model_dir_var', None)
        dir_trace_id = None
        if dir_var is not None:
            try:
                dir_trace_id = dir_var.trace_add('write', refresh_target_dir_header)
            except Exception:
                dir_trace_id = None

        def cleanup_dir_trace():
            nonlocal dir_trace_id
            if dir_trace_id is not None and dir_var is not None:
                try:
                    dir_var.trace_remove('write', dir_trace_id)
                except Exception:
                    pass
                dir_trace_id = None

        def on_dialog_destroy(event):
            if event.widget is dialog:
                cleanup_dir_trace()
                try:
                    if getattr(self, '_rapidocr_model_help_refresh_header', None) is refresh_target_dir_header:
                        self._rapidocr_model_help_refresh_header = None
                except Exception:
                    pass

        dialog.bind('<Destroy>', on_dialog_destroy, add='+')

        # 2026-12-19 01:53 修改：R36——内容区改为Canvas+垂直滚动条（作用：主/备用地址增多后可垂直滚动查看；目的：超过一屏时内容不被遮挡）
        body_container = ttk.Frame(dialog)
        body_container.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)
        canvas = tk.Canvas(body_container, highlightthickness=0)
        scrollbar = ttk.Scrollbar(body_container, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set, yscrollincrement=20)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        body = ttk.Frame(canvas)
        body_window = canvas.create_window((0, 0), window=body, anchor='nw')

        def update_scroll_region(event=None):
            try:
                canvas.configure(scrollregion=canvas.bbox('all'))
            except Exception:
                pass

        def update_body_width(event):
            try:
                canvas.itemconfigure(body_window, width=event.width)
            except Exception:
                pass

        def on_mousewheel(event):
            try:
                delta = int(-1 * (event.delta / 120)) * 3 if event.delta else 0
                if delta:
                    canvas.yview_scroll(delta, 'units')
            except Exception:
                pass

        body.bind('<Configure>', update_scroll_region)
        canvas.bind('<Configure>', update_body_width)
        dialog.bind('<MouseWheel>', on_mousewheel)

        rows = {}
        state = {'checking': False, 'downloading': {}}
        import queue  # 2026-12-19 01:35 修改：R34——后台线程通过队列向主线程回传状态（作用：避免子线程直接操作Tk控件；目的：保证检测/下载进度刷新稳定安全）
        ui_queue = queue.Queue()

        def poll_ui_queue():
            try:
                while True:
                    callback = ui_queue.get_nowait()
                    try:
                        callback()
                    except Exception:
                        pass
            except queue.Empty:
                pass
            try:
                if dialog.winfo_exists():
                    dialog.after(80, poll_ui_queue)
            except Exception:
                pass

        def get_address(key, index=0):
            row = rows.get(key)
            if not row:
                return None
            addresses = row.get('addresses') or []
            if 0 <= index < len(addresses):
                return addresses[index]
            return None

        def set_address_status(key, index, text, color='#555555'):
            address = get_address(key, index)
            if not address:
                return
            try:
                if not dialog.winfo_exists():
                    return
                address['status_var'].set(text)
                address['status_label'].configure(foreground=color)
            except Exception:
                pass

        def set_row_status(key, text, color='#555555'):
            set_address_status(key, 0, text, color)

        for key in ('det', 'cls', 'rec'):
            filename = _RAPIDOCR_MODEL_FILES[key]
            sha256 = _RAPIDOCR_MODEL_SHA256[key]
            row_frame = ttk.LabelFrame(body, text=f'{key.upper()}：{filename}', padding=8)
            row_frame.pack(fill=tk.X, pady=4, padx=(0, 4))
            row_frame.columnconfigure(1, weight=1)
            address_entries = [('主地址', _RAPIDOCR_MODEL_URLS[key])]
            for backup_index, backup_url in enumerate(_RAPIDOCR_MODEL_BACKUP_URLS.get(key, []), start=1):
                address_entries.append((f'备用{backup_index}', backup_url))
            rows[key] = {'addresses': []}
            grid_row = 0
            for address_index, (address_label_text, url) in enumerate(address_entries):
                address_label = ttk.Label(row_frame, text=f'{address_label_text}：')
                address_label.grid(row=grid_row, column=0, sticky='w', padx=(0, 4), pady=(0, 2))
                # 2026-12-19 01:42 修改：R35——地址框改为显式白底黑字tk.Entry并直接写入地址（作用：避免ttk只读样式/变量回收导致地址不显示；目的：确保各下载地址始终清晰可见、可选中复制）
                url_entry = tk.Entry(
                    row_frame,
                    state='normal',
                    readonlybackground='#ffffff',
                    bg='#ffffff',
                    fg='#000000',
                    relief='solid',
                    bd=1,
                    exportselection=False,
                )
                url_entry.insert(0, url)
                url_entry.configure(state='readonly')
                url_entry.bind('<Control-a>', lambda event: (event.widget.selection_range(0, tk.END), event.widget.icursor(tk.END), 'break')[2])
                url_entry.grid(row=grid_row, column=1, sticky='ew', padx=(0, 6), pady=(0, 2))
                copy_btn = ttk.Button(row_frame, text='复制', width=7, command=lambda k=key, i=address_index: copy_url(k, i))
                copy_btn.grid(row=grid_row, column=2, padx=(0, 4), pady=(0, 2))
                download_btn = ttk.Button(row_frame, text='下载到模型目录', width=16, command=lambda k=key, i=address_index: start_download(k, i))
                download_btn.grid(row=grid_row, column=3, padx=(0, 4), pady=(0, 2))
                status_var = tk.StringVar(value='状态：未检测')
                status_label = ttk.Label(row_frame, textvariable=status_var, foreground='#555555')
                status_label.grid(row=grid_row + 1, column=1, columnspan=3, sticky='w', pady=(0, 6))
                rows[key]['addresses'].append({
                    'label': address_label_text,
                    'url': url,
                    'url_entry': url_entry,
                    'copy_btn': copy_btn,
                    'download_btn': download_btn,
                    'status_var': status_var,
                    'status_label': status_label,
                })
                grid_row += 2
            sha_label = ttk.Label(row_frame, text=f'SHA256: {sha256}')
            sha_label.grid(row=grid_row, column=0, columnspan=4, sticky='w', pady=(2, 0))
            # 兼容保留首个地址引用（作用：保持既有调用/测试可读取主地址；目的：降低改造影响范围）
            primary_address = rows[key]['addresses'][0]
            rows[key].update({
                'url_entry': primary_address['url_entry'],
                'status_var': primary_address['status_var'],
                'status_label': primary_address['status_label'],
                'download_btn': primary_address['download_btn'],
            })

        global_status_var = tk.StringVar(
            value='提示：检测与下载均为显式操作，程序不会自动联网下载模型；下载完成后需在“设置”页点击“保存设置”。'
        )

        def copy_url(key, index=0):
            address = get_address(key, index)
            url = address['url'] if address else _RAPIDOCR_MODEL_URLS[key]
            try:
                entry = (address or {}).get('url_entry')
                if entry is not None:
                    displayed_url = str(entry.get() or '').strip()
                    if displayed_url:
                        url = displayed_url
            except Exception:
                pass
            try:
                dialog.clipboard_clear()
                dialog.clipboard_append(url)
                dialog.update_idletasks()
                set_address_status(key, index, '已复制下载地址到剪贴板', '#1a7f37')
            except Exception as e:
                try:
                    messagebox.showerror('复制失败', f'复制下载地址时出错:\n{e}', parent=dialog)
                except Exception:
                    pass

        def iter_all_addresses():
            for key in ('det', 'cls', 'rec'):
                for address_index, address in enumerate((rows.get(key) or {}).get('addresses') or []):
                    yield key, address_index, address

        def start_check():
            if state['checking']:
                return
            state['checking'] = True
            try:
                check_btn.configure(state='disabled')
            except Exception:
                pass
            # 2026-12-19 01:53 修改：R36——检测范围扩展到全部主/备用地址（作用：同时检测每个模型的主地址和备用地址；目的：及时发现某个地址失效并提示可切换备用地址）
            targets = [(key, index, address['url']) for key, index, address in iter_all_addresses()]
            for key, index, _url in targets:
                set_address_status(key, index, '检测中...', '#555555')
            global_status_var.set(f'正在检测{len(targets)}个下载地址，请稍候...')

            def worker():
                results = {}
                for key, index, url in targets:
                    ok, message = _check_rapidocr_model_url(
                        url, _RAPIDOCR_MODEL_FILES[key], timeout=15
                    )
                    results[(key, index)] = ok
                    text = ('正常：' if ok else '异常：') + message
                    color = '#1a7f37' if ok else '#c62828'
                    ui_queue.put(lambda k=key, i=index, t=text, c=color: set_address_status(k, i, t, c))

                def finish():
                    state['checking'] = False
                    try:
                        if dialog.winfo_exists():
                            check_btn.configure(state='normal')
                    except Exception:
                        pass
                    try:
                        if dialog.winfo_exists():
                            ok_count = sum(1 for value in results.values() if value)
                            if ok_count == len(results):
                                global_status_var.set(f'检测完成：{len(results)}个下载地址均有效。')
                            else:
                                global_status_var.set(
                                    f'检测完成：{ok_count}/{len(results)} 个地址有效；异常地址可能已失效或发生变化，可改用同模型的其他有效地址或手动处理。'
                                )
                    except Exception:
                        pass

                ui_queue.put(finish)

            threading.Thread(target=worker, daemon=True).start()

        def start_download(key, index=0):
            if state['downloading'].get(key):
                return
            address = get_address(key, index)
            if not address:
                return
            filename = _RAPIDOCR_MODEL_FILES[key]
            # 2026-12-19 01:53 修改：R36——下载按钮支持主/备用地址（作用：从对应地址读取下载链接，下载后仍校验同一SHA256；目的：主地址异常时可直接点击备用地址下载）
            url = address['url']
            try:
                displayed_url = str(address.get('url_entry').get() or '').strip()
                if displayed_url:
                    url = displayed_url
            except Exception:
                pass
            expected_sha = _RAPIDOCR_MODEL_SHA256[key]
            try:
                current_dir = str(self.rapidocr_model_dir_var.get() or '').strip()
            except Exception:
                current_dir = ''
            target_dir_path = os.path.abspath(current_dir or _get_rapidocr_external_model_dir())
            dest_path = os.path.join(target_dir_path, filename)
            if os.path.isfile(dest_path):
                try:
                    digest = hashlib.sha256()
                    with open(dest_path, 'rb') as f:
                        for chunk in iter(lambda: f.read(1024 * 1024), b''):
                            digest.update(chunk)
                    if digest.hexdigest().lower() == expected_sha.lower():
                        set_address_status(key, index, f'已存在且SHA256校验通过：{dest_path}', '#1a7f37')
                        return
                except Exception:
                    pass
            state['downloading'][key] = True
            row = rows.get(key) or {}
            download_buttons = [
                item.get('download_btn') for item in (row.get('addresses') or []) if item.get('download_btn')
            ]
            for button in download_buttons:
                try:
                    button.configure(state='disabled')
                except Exception:
                    pass
            source_label = '主地址' if index == 0 else f'备用{index}'
            set_address_status(key, index, f'准备从{source_label}下载到：{dest_path}', '#555555')
            global_status_var.set(f'正在从{source_label}下载 {filename}，请稍候...')
            try:
                os.makedirs(target_dir_path, exist_ok=True)
                _write_rapidocr_model_guide(target_dir_path)
            except Exception as e:
                state['downloading'][key] = False
                for button in download_buttons:
                    try:
                        button.configure(state='normal')
                    except Exception:
                        pass
                set_address_status(key, index, f'失败：无法创建模型目录（{e}）', '#c62828')
                global_status_var.set(f'{filename} 下载失败')
                return

            last_report = {'downloaded': -1}

            def progress_callback(downloaded, total):
                if last_report['downloaded'] >= 0 and downloaded - last_report['downloaded'] < 1024 * 1024:
                    if total <= 0 or downloaded < total:
                        return
                last_report['downloaded'] = downloaded
                if total > 0:
                    percent = min(100, int(downloaded * 100 / total))
                    text = f'下载中 {percent}%（{_format_model_size(downloaded)} / {_format_model_size(total)}）'
                else:
                    text = f'下载中（已接收 {_format_model_size(downloaded)}）'
                ui_queue.put(lambda k=key, i=index, t=text: set_address_status(k, i, t, '#555555'))

            def worker():
                ok, message = _download_rapidocr_model_file(
                    url,
                    dest_path,
                    expected_sha256=expected_sha,
                    expected_filename=filename,
                    progress_callback=progress_callback,
                )

                def finish():
                    state['downloading'][key] = False
                    try:
                        if dialog.winfo_exists():
                            for button in download_buttons:
                                button.configure(state='normal')
                    except Exception:
                        pass
                    set_address_status(key, index, ('完成：' if ok else '失败：') + message, '#1a7f37' if ok else '#c62828')
                    try:
                        if dialog.winfo_exists():
                            global_status_var.set(
                                f'{filename} '
                                + ('下载完成并SHA256校验通过，请点击“保存设置”后使用。'
                                   if ok else '下载失败，请查看该行状态、改用备用地址或点击“检测全部地址”。')
                            )
                    except Exception:
                        pass

                ui_queue.put(finish)

            threading.Thread(target=worker, daemon=True).start()

        def close_dialog():
            # 2026-12-19 01:58 修改：R37——关闭窗口时清理目录动态监听（作用：移除trace回调并清空刷新引用；目的：防止窗口关闭后残留回调或资源泄漏）
            cleanup_dir_trace()
            try:
                if getattr(self, '_rapidocr_model_help_refresh_header', None) is refresh_target_dir_header:
                    self._rapidocr_model_help_refresh_header = None
            except Exception:
                pass
            self._rapidocr_model_help_window = None
            try:
                dialog.destroy()
            except Exception:
                pass

        bottom = ttk.Frame(dialog)
        bottom.pack(fill=tk.X, padx=12, pady=(4, 10))
        check_btn = ttk.Button(bottom, text='检测全部地址', width=14, command=start_check)
        check_btn.pack(side=tk.LEFT)
        global_label = ttk.Label(bottom, textvariable=global_status_var, wraplength=620, foreground='#555555')
        global_label.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
        close_btn = ttk.Button(bottom, text='关闭', width=8, command=close_dialog)
        close_btn.pack(side=tk.RIGHT)

        dialog.protocol('WM_DELETE_WINDOW', close_dialog)
        self._rapidocr_model_help_window = dialog
        dialog.after(80, poll_ui_queue)

    def _get_rapidocr_settings(self):
        enabled = False
        model_dir = ''
        enabled_var = getattr(self, 'rapidocr_enabled_var', None)
        if enabled_var is not None:
            try:
                enabled = bool(enabled_var.get())
            except Exception:
                enabled = False
        dir_var = getattr(self, 'rapidocr_model_dir_var', None)
        if dir_var is not None:
            try:
                model_dir = str(dir_var.get() or '').strip()
            except Exception:
                model_dir = ''
        return enabled, model_dir

    def _resolve_rapidocr_model_paths(self, model_dir=''):
        """按优先级解析RapidOCR三模型并校验SHA256（作用：仅本地模型齐全且校验通过才启用；目的：防止RapidOCR自动联网下载模型）"""
        candidates = []
        if model_dir:
            candidates.append(model_dir)
        module = _get_rapidocr_module()
        if module is not None:
            pkg_dir = os.path.dirname(getattr(module, '__file__', '') or '')
            if pkg_dir:
                candidates.append(os.path.join(pkg_dir, 'models'))
        candidates.append(_get_rapidocr_external_model_dir())
        tried = []
        for cand in candidates:
            if not cand or cand in tried:
                continue
            tried.append(cand)
            paths = {}
            for key in ('det', 'cls', 'rec'):
                path = os.path.join(cand, _RAPIDOCR_MODEL_FILES[key])
                if not os.path.isfile(path):
                    paths = None
                    break
                paths[key] = path
            if not paths:
                continue
            valid = True
            for key in ('det', 'cls', 'rec'):
                try:
                    digest = hashlib.sha256()
                    with open(paths[key], 'rb') as model_file:
                        for chunk in iter(lambda: model_file.read(1024 * 1024), b''):
                            digest.update(chunk)
                    if digest.hexdigest().lower() != _RAPIDOCR_MODEL_SHA256[key]:
                        valid = False
                        break
                except Exception:
                    valid = False
                    break
            if valid:
                return paths
        return None

    def _ensure_rapidocr_engine(self, model_dir=''):
        """初始化并缓存RapidOCR引擎（作用：显式传入3个本地模型路径；目的：失败返回None并仅提示一次，调用方自动回退Tesseract）"""
        with _RAPIDOCR_INIT_LOCK:
            if getattr(self, '_rapidocr_engine', None) is not None:
                return self._rapidocr_engine
            if getattr(self, '_rapidocr_init_attempted', False):
                return None
            self._rapidocr_init_attempted = True
            self._rapidocr_engine = None
            module = _get_rapidocr_module()
            if module is None:
                print('[AnyToMD] RapidOCR 未安装或未打包，已自动回退 Tesseract。')
                return None
            paths = self._resolve_rapidocr_model_paths(model_dir)
            if not paths:
                print('[AnyToMD] RapidOCR 模型缺失或SHA256校验失败，已自动回退 Tesseract（不会联网下载模型）。')
                return None
            try:
                params = {
                    'Det.model_path': paths['det'],
                    'Cls.model_path': paths['cls'],
                    'Rec.model_path': paths['rec'],
                }
                engine = module.RapidOCR(params=params)
                self._rapidocr_engine = engine
                return engine
            except Exception as exc:
                print(f'[AnyToMD] RapidOCR 初始化失败（{exc}），已自动回退 Tesseract。')
                return None

    def _extract_rapidocr_records(self, result):
        """2026-12-19 10:32 新增：R43第3项——统一解析RapidOCR结果（支持RapidOCROutput对象.txts/.boxes/.scores、旧版(txts,boxes,scores)元组与[(box,text,score),...]列表；作用：保留文字、坐标与置信度；目的：供坐标重排与段落重建使用）"""
        txts = None
        boxes = None
        scores = None
        if hasattr(result, 'txts') or hasattr(result, 'boxes'):
            txts = getattr(result, 'txts', None)
            boxes = getattr(result, 'boxes', None)
            scores = getattr(result, 'scores', None)
        elif isinstance(result, (tuple, list)):
            seq = list(result)
            if not seq:
                return []
            first = seq[0]
            if len(seq) == 3 and isinstance(first, (list, tuple)) and first and isinstance(first[0], str):
                txts, boxes, scores = seq[0], seq[1], seq[2]
            else:
                items = first if isinstance(result, tuple) else seq
                if items and isinstance(items[0], (list, tuple)) and len(items[0]) >= 2 and isinstance(items[0][1], str):
                    parsed = []
                    for item in items:
                        text = str(item[1]).strip() if item[1] is not None else ''
                        if not text:
                            continue
                        parsed.append({'text': text, 'box': item[0], 'score': item[2] if len(item) > 2 else None})
                    return parsed
                if len(seq) >= 2 and isinstance(first, (list, tuple)) and first and isinstance(first[0], str):
                    txts = seq[0]
                    boxes = seq[1]
                    scores = seq[2] if len(seq) > 2 else None
                else:
                    txts = first if not isinstance(result, tuple) else None
                    if isinstance(result, tuple) and len(seq) == 1:
                        txts = first
        if not txts:
            return []
        records = []
        for index in range(len(txts)):
            raw_text = txts[index]
            text = str(raw_text).strip() if raw_text is not None else ''
            if not text:
                continue
            box = None
            score = None
            if boxes is not None:
                try:
                    box = boxes[index]
                except Exception:
                    box = None
            if scores is not None:
                try:
                    score = scores[index]
                except Exception:
                    score = None
            records.append({'text': text, 'box': box, 'score': score})
        return records

    def _rapidocr_box_to_bbox(self, box):
        # 2026-12-19 10:32 新增：R43第3项——将RapidOCR四点框/矩形框规范化为(x0,y0,x1,y1)（作用：消除numpy/列表/扁平坐标差异；目的：为按y分行与按x排序提供统一坐标）
        if box is None:
            return None
        try:
            if hasattr(box, 'tolist'):
                box = box.tolist()
            if not isinstance(box, (list, tuple)) or not box:
                return None
            if len(box) == 4 and all(isinstance(v, (int, float)) for v in box):
                x1, y1, x2, y2 = [float(v) for v in box]
                return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            points = []
            for point in box:
                if hasattr(point, 'tolist'):
                    point = point.tolist()
                if isinstance(point, (list, tuple)) and len(point) >= 2:
                    points.append((float(point[0]), float(point[1])))
            if not points:
                return None
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            return (min(xs), min(ys), max(xs), max(ys))
        except Exception:
            return None

    def _format_rapidocr_records(self, records):
        """2026-12-19 10:32 新增：R43第3项——RapidOCR结果按坐标重排并重建段落（作用：按y重叠分行、行内按x排序并合并行/段落；目的：纠正OCR输出顺序错乱与碎片化；返回None表示缺少坐标需回退旧换行拼接）"""
        usable = []
        for record in records:
            score = record.get('score')
            if score is not None:
                try:
                    if float(score) < 0.25:
                        continue
                except Exception:
                    pass
            bbox = self._rapidocr_box_to_bbox(record.get('box'))
            if bbox is None:
                return None
            x0, y0, x1, y1 = bbox
            usable.append({
                'text': record.get('text', ''),
                'x0': x0,
                'y0': y0,
                'x1': x1,
                'y1': y1,
                'cy': (y0 + y1) / 2.0,
                'h': max(1.0, y1 - y0),
            })
        if not usable:
            return ''
        usable.sort(key=lambda r: (r['cy'], r['x0']))
        lines = []
        for rec in usable:
            placed = False
            if lines:
                line = lines[-1]
                overlap = min(rec['y1'], line['y1']) - max(rec['y0'], line['y0'])
                if overlap > 0.5 * min(rec['h'], line['h']):
                    line['items'].append(rec)
                    line['y0'] = min(line['y0'], rec['y0'])
                    line['y1'] = max(line['y1'], rec['y1'])
                    line['h'] = max(line['h'], rec['h'])
                    placed = True
            if not placed:
                lines.append({'y0': rec['y0'], 'y1': rec['y1'], 'h': rec['h'], 'items': [rec]})
        heights = sorted(line['h'] for line in lines)
        median_h = heights[len(heights) // 2] if heights else 12.0
        paragraphs = []
        current = ''
        prev_line = None
        for line in lines:
            line['items'].sort(key=lambda r: r['x0'])
            line_text = ''
            for rec in line['items']:
                line_text = self._join_pdf_geom_texts(line_text, rec['text'])
            line_text = line_text.strip()
            if not line_text:
                continue
            if prev_line is None:
                current = line_text
            else:
                gap = line['y0'] - prev_line['y1']
                if gap > max(median_h * 0.8, 4.0):
                    paragraphs.append(current)
                    current = line_text
                else:
                    current = self._join_pdf_geom_texts(current, line_text)
            prev_line = line
        if current:
            paragraphs.append(current)
        return '\n\n'.join(paragraphs).strip()

    def _try_rapidocr_image_bytes(self, image_bytes):
        """尝试用RapidOCR识别图片（返回空字符串表示未启用/失败/无结果，由调用方回退Tesseract）"""
        enabled, model_dir = self._get_rapidocr_settings()
        if not enabled:
            return ''
        try:
            engine = self._ensure_rapidocr_engine(model_dir)
            if engine is None:
                return ''
            result = engine(image_bytes)
            records = self._extract_rapidocr_records(result)  # 2026-12-19 10:32 修改：R43第3项——解析为带坐标与置信度的记录列表（作用：保留坐标信息；目的：支持后续按阅读顺序重排）
            if not records:
                return ''
            formatted = self._format_rapidocr_records(records)  # 2026-12-19 10:32 修改：R43第3项——优先按坐标重排并重建段落（作用：纠正识别顺序并合并碎片；目的：输出更接近自然阅读顺序的文本）
            if formatted is not None:
                return formatted
            lines = [record['text'] for record in records if record.get('text')]  # 2026-12-19 10:32 修改：R43第3项——缺少坐标时回退旧换行拼接（作用：兼容无坐标结果；目的：保证功能不中断）
            return '\n'.join(lines).strip()
        except Exception as exc:
            if not getattr(self, '_rapidocr_runtime_warned', False):
                self._rapidocr_runtime_warned = True
                print(f'[AnyToMD] RapidOCR 识别异常（{exc}），已自动回退 Tesseract。')
            return ''

    def _ocr_image_bytes(self, image_bytes):
        # 2026-12-18 23:22 修改：优先尝试RapidOCR（开关开启且模型校验通过时），无结果或异常自动回退原Tesseract逻辑（作用：提升OCR质量并保持旧行为兜底；目的：不改调用方，PDF锁定区_extract_pdf_text_sections_with_ocr经本入口自动受益）
        rapidocr_text = self._try_rapidocr_image_bytes(image_bytes)
        if rapidocr_text:
            return rapidocr_text
        try:
            import pytesseract
            from PIL import Image
            from io import BytesIO
            pytesseract.get_tesseract_version()
            image = Image.open(BytesIO(image_bytes))
            if image.mode not in ('L', 'RGB'):
                image = image.convert('RGB')
            for lang in ('chi_sim+eng', 'eng'):
                try:
                    text = pytesseract.image_to_string(image, lang=lang)
                    if text and text.strip():
                        return text.strip()
                except Exception:
                    continue
        except Exception:
            return ''
        return ''

    def _format_rapidocr_records_as_table(self, records):
        """2026-12-19 10:50 新增：R45需求1——按OCR坐标尝试重建GFM表格（作用：把图片内表格还原为结构化表格Markdown；目的：非表格/无法判断列结构时返回None，由段落格式化处理）"""
        entries = []
        for record in records or []:
            try:
                score = float(record.get('score') or 0)
            except Exception:
                score = 0.0
            if score < 0.25:
                continue
            bbox = self._rapidocr_box_to_bbox(record.get('box'))
            if not bbox:
                return None
            x0, y0, x1, y1 = bbox
            text = re.sub(r'\s+', ' ', str(record.get('text') or '')).strip()
            if not text:
                continue
            entries.append({
                'text': text,
                'x0': float(x0),
                'y0': float(y0),
                'x1': float(x1),
                'y1': float(y1),
                'h': max(1.0, float(y1) - float(y0)),
            })
        if len(entries) < 4:
            return None
        # 按y重叠分行（与段落格式化保持一致的同行判定）
        rows = []
        for entry in sorted(entries, key=lambda e: (e['y0'], e['x0'])):
            target_row = None
            for row in rows:
                overlap = min(row['y1'], entry['y1']) - max(row['y0'], entry['y0'])
                if overlap > 0.5 * min(row['h'], entry['h']):
                    target_row = row
                    break
            if target_row is None:
                rows.append({'y0': entry['y0'], 'y1': entry['y1'], 'h': entry['h'], 'items': [entry]})
            else:
                target_row['items'].append(entry)
                target_row['y0'] = min(target_row['y0'], entry['y0'])
                target_row['y1'] = max(target_row['y1'], entry['y1'])
        rows.sort(key=lambda r: r['y0'])
        if len(rows) < 2:
            return None
        for row in rows:
            row['items'].sort(key=lambda e: e['x0'])
        # 行内相邻文本框按水平间隙合并为列（间隙<=2像素视为同一列）
        def _build_columns(row_items):
            columns = []
            for item in row_items:
                if columns and item['x0'] <= columns[-1]['x1'] + 2:
                    columns[-1]['text'] = (columns[-1]['text'] + ' ' + item['text']).strip()
                    columns[-1]['x1'] = max(columns[-1]['x1'], item['x1'])
                else:
                    columns.append({'x0': item['x0'], 'x1': item['x1'], 'text': item['text']})
            return columns
        row_columns = [_build_columns(row['items']) for row in rows]
        max_cols = max(len(cols) for cols in row_columns)
        if max_cols < 2:
            return None
        multi_col_rows = sum(1 for cols in row_columns if len(cols) >= 2)
        if multi_col_rows < max(2, len(rows) // 2):
            return None
        # 以列数最多的一行作为列锚点，其余行按列中心就近归类，保证GFM列数一致
        anchor = max(row_columns, key=len)
        anchors = [(col['x0'] + col['x1']) / 2.0 for col in anchor]
        table_rows = []
        for cols in row_columns:
            cells = [''] * len(anchors)
            for col in cols:
                center = (col['x0'] + col['x1']) / 2.0
                idx = min(range(len(anchors)), key=lambda i: abs(anchors[i] - center))
                cells[idx] = (cells[idx] + ' ' + col['text']).strip() if cells[idx] else col['text']
            table_rows.append(cells)
        if not any(table_rows[0]):
            return None
        def _escape_cell(cell):
            return str(cell or '').replace('|', '\\|').replace('\n', ' ').strip()
        header = [_escape_cell(c) for c in table_rows[0]]
        lines = ['| ' + ' | '.join(header) + ' |', '| ' + ' | '.join(['---'] * len(header)) + ' |']
        for cells in table_rows[1:]:
            lines.append('| ' + ' | '.join(_escape_cell(c) for c in cells) + ' |')
        return '\n'.join(lines)

    def _ocr_image_structured_markdown(self, image_bytes):
        """2026-12-19 10:50 新增：R45需求1——识别图片内容并输出结构化Markdown（作用：供“原图+识别”“仅结构化替代”两档使用；目的：表格输出GFM、普通文字输出分段文本，RapidOCR不可用时回退Tesseract纯文本）"""
        if not image_bytes:
            return ''
        # 优先 RapidOCR：保留坐标以便还原表格；未启用/失败时自动回退
        try:
            enabled, model_dir = self._get_rapidocr_settings()
            if enabled:
                engine = self._ensure_rapidocr_engine(model_dir)
                if engine is not None:
                    result = engine(image_bytes)
                    records = self._extract_rapidocr_records(result)
                    if records:
                        table_md = self._format_rapidocr_records_as_table(records)
                        if table_md:
                            return table_md
                        formatted = self._format_rapidocr_records(records)
                        if formatted:
                            return formatted
                        lines = [record['text'] for record in records if record.get('text')]
                        joined = '\n'.join(lines).strip()
                        if joined:
                            return joined
        except Exception:
            pass
        try:
            text = self._ocr_image_bytes(image_bytes)
        except Exception:
            text = ''
        return (text or '').strip()

    def _apply_mixed_image_content_postprocess(self, md_path, base_dir=None, skip_image_markers=None):
        """2026-12-19 10:50 新增：R45需求1——按三档策略对Markdown图片内容执行识别后处理（作用：origin不处理；origin_ocr在原图后附加识别内容；ocr_only用结构化内容替换原图；目的：统一图文混排/文档智能转换中图片内容的输出方式）"""
        mode = self._get_mixed_image_content_mode()
        if mode == 'origin' or not md_path or not os.path.exists(md_path):
            return
        try:
            with open(md_path, 'r', encoding='utf-8') as f:
                content = f.read()
        except Exception:
            return
        if not content:
            return
        # 已处理标记：防止同一输出文件被多个成功路径重复追加识别内容
        if '<!--ANYTOMD_MIXED_IMAGE_OCR_DONE-->' in content:
            return
        import base64
        import urllib.parse
        workspace_dir = base_dir or os.path.dirname(os.path.abspath(md_path))

        def _load_image_bytes(target):
            target = (target or '').strip()
            if not target:
                return None
            if target.startswith('<') and target.endswith('>'):
                target = target[1:-1].strip()
            if target.startswith('data:'):
                try:
                    header, b64_data = target.split(',', 1)
                except Exception:
                    return None
                if ';base64' not in header:
                    return None
                try:
                    return base64.b64decode(b64_data)
                except Exception:
                    return None
            if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*://', target):
                return None  # 远程图片不下载不识别，避免联网副作用
            local_target = urllib.parse.unquote(target.split('#', 1)[0].split('?', 1)[0]).replace('\\', os.sep)
            if not local_target:
                return None
            candidate = local_target if os.path.isabs(local_target) else os.path.join(workspace_dir, local_target)
            try:
                if not os.path.isfile(candidate):
                    return None
                with open(candidate, 'rb') as image_file:
                    return image_file.read()
            except Exception:
                return None

        image_pattern = re.compile(r'!\[([^\]]*)\]\(([^)]+)\)')

        def _process_image(match):
            alt_text = match.group(1)
            # 2026-12-19 10:50 新增：R45需求1——跳过已被页面级OCR覆盖的图片（作用：避免重复识别；目的：保证“原图+识别”档整页图只识别一次）
            if skip_image_markers and match.group(0) in skip_image_markers:
                return match.group(0)
            image_bytes = _load_image_bytes(match.group(2))
            if not image_bytes:
                return match.group(0)
            try:
                recognized = self._ocr_image_structured_markdown(image_bytes)
            except Exception:
                recognized = ''
            if not recognized:
                # 识别为空时保留原图，避免丢图
                return match.group(0)
            # 2026-12-19 10:50 新增：R45需求1——识别内容已在正文中存在时跳过（作用：避免与页面级OCR回退重复输出同一识别文本；目的：保证每张图片只识别一次、不重复追加）
            norm_probe = re.sub(r'\s+', '', recognized.strip())[:60]
            if len(norm_probe) >= 8 and norm_probe in re.sub(r'\s+', '', content):
                return match.group(0)
            label = alt_text.strip() or '图片'
            block = f"**图片识别内容（{label}）**\n\n{recognized.strip()}"
            if mode == 'ocr_only':
                return block
            return match.group(0) + '\n\n' + block

        new_content = image_pattern.sub(_process_image, content)
        if new_content != content:
            new_content = new_content.rstrip() + '\n\n<!--ANYTOMD_MIXED_IMAGE_OCR_DONE-->\n'
            try:
                with open(md_path, 'w', encoding='utf-8') as f:
                    f.write(new_content)
            except Exception:
                pass

    def _extract_pdf_text_sections_with_ocr(self, input_file):
        raw_page_texts = self._extract_pdf_page_texts(input_file)
        geom_pages = self._extract_pdf_geom_pages_markdown(input_file)  # 2026-12-19 10:20 修改：R40方案二——有文本页优先使用几何抽取结果（作用：保持与混排模式一致；目的：扫描页仍按原逻辑走OCR回退）
        if geom_pages is not None:
            processed_page_texts = list(geom_pages)
        else:
            processed_page_texts = [self._postprocess_pdf_page_text(text) for text in raw_page_texts]
        try:
            from pdf2image import convert_from_path
        except Exception:
            return [
                (f'第 {page_num} 页', text)
                for page_num, text in enumerate(processed_page_texts, 1)
                if text
            ]
        poppler_path = self.find_poppler_bin()
        try:
            images = convert_from_path(input_file, dpi=180, poppler_path=poppler_path)
        except Exception:
            return [
                (f'第 {page_num} 页', text)
                for page_num, text in enumerate(processed_page_texts, 1)
                if text
            ]
        sections = []
        for page_index, image in enumerate(images, 1):
            base_text_raw = raw_page_texts[page_index - 1] if page_index - 1 < len(raw_page_texts) else ''
            base_text_processed = processed_page_texts[page_index - 1] if page_index - 1 < len(processed_page_texts) else ''
            # 2026-12-19 10:29 修改：R43第2项——页面判定改用有效字符数（作用：几何抽取已剔除页眉页脚等噪音后按有效字符判断是否走OCR；目的：避免仅页眉页脚/符号的页面被误判为有文本而漏OCR，geom不可用时保留旧阈值兜底）
            if geom_pages is not None:
                page_has_text = self._count_pdf_page_effective_chars(base_text_processed) >= 30
            else:
                page_has_text = len(self._normalize_compare_text(base_text_raw)) >= 30
            if page_has_text:
                if base_text_processed:
                    sections.append((f'第 {page_index} 页', base_text_processed))
                continue
            temp_buffer = tempfile.NamedTemporaryFile(prefix='anytomd_ocr_', suffix='.png', delete=False)
            temp_buffer.close()
            self._register_temp_file(temp_buffer.name)
            try:
                image.save(temp_buffer.name, 'PNG')
                with open(temp_buffer.name, 'rb') as img_file:
                    ocr_text = self._ocr_image_bytes(img_file.read())
            except Exception:
                ocr_text = ''
            final_text = self._postprocess_pdf_page_text(ocr_text or base_text_processed or base_text_raw)
            if final_text:
                sections.append((f'第 {page_index} 页', final_text))
        return sections

    def _collect_image_ocr_sections(self, assets, title_prefix):
        sections = []
        for index, (_, data, _) in enumerate(assets, 1):
            text = self._ocr_image_bytes(data)
            if text:
                sections.append((f'{title_prefix} {index}', text))
        return sections

    def _convert_document_to_layout_markdown(self, original_input_file, input_file, output_path, images_dir, original_file_ext):
        pdf_source = None
        if original_file_ext == '.pdf':
            pdf_source = original_input_file
        elif original_file_ext in ['.doc', '.docx', '.ppt', '.pptx']:  # 2026-09-02 修改：旧版 .ppt 一并支持 Office 版式保持
            pdf_source = self._convert_office_document_to_pdf(input_file, original_file_ext)
        elif original_file_ext in ['.html', '.htm', '.mhtml', '.mht']:
            pdf_source = self._convert_html_like_to_pdf(input_file)
        if not pdf_source:
            return False
        embed_images = hasattr(self, 'embed_images_var') and self.embed_images_var.get()
        return self._convert_pdf_pages_to_markdown(pdf_source, output_path, images_dir, embed_images=embed_images, image_prefix=os.path.splitext(os.path.basename(output_path))[0])  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——图片前缀按最终输出名派生

    def _convert_document_to_image_markdown(self, original_input_file, input_file, output_path, images_dir, original_file_ext):
        if original_file_ext == '.pdf':
            assets = self._collect_pdf_image_assets(original_input_file)
            if not assets and self._is_scanned_pdf(original_input_file):
                embed_images = hasattr(self, 'embed_images_var') and self.embed_images_var.get()
                return self._convert_pdf_pages_to_markdown(original_input_file, output_path, images_dir, embed_images=embed_images, image_prefix=os.path.splitext(os.path.basename(output_path))[0])  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——图片前缀按最终输出名派生
        elif original_file_ext in ['.doc', '.docx']:
            assets = self._collect_word_image_assets(input_file)
        elif original_file_ext == '.pptx':
            assets = self._collect_pptx_image_assets(input_file)
        elif original_file_ext == '.ppt':
            # 2026-12-19 15:40 新增：R52第二批P1-11——补齐旧版 .ppt 图片优先模式（作用：经Office转临时PDF后复用PDF图片资产/扫描页整页渲染；目的：不再因空assets失败，与layout能力对齐）
            temp_pdf = None
            try:
                temp_pdf = self._convert_office_document_to_pdf(input_file, original_file_ext)
            except Exception:
                temp_pdf = None
            if not temp_pdf or not os.path.exists(temp_pdf):
                reason = self._diagnose_ppt_office_unavailable_reason('图片')
                self._last_mode_failure_reason = reason
                self._add_conversion_notice(reason)
                return False
            assets = self._collect_pdf_image_assets(temp_pdf)
            if not assets and self._is_scanned_pdf(temp_pdf):
                embed_images = hasattr(self, 'embed_images_var') and self.embed_images_var.get()
                return self._convert_pdf_pages_to_markdown(
                    temp_pdf,
                    output_path,
                    images_dir,
                    embed_images=embed_images,
                    image_prefix=os.path.splitext(os.path.basename(output_path))[0]  # 2026-12-19 15:40 新增：R52第二批P1-11——经PDF渲染的图片前缀按最终输出名派生（与P1-9一致）
                )
        elif original_file_ext in ['.html', '.htm', '.mhtml', '.mht']:
            assets = self._collect_html_image_assets(input_file)
        else:
            assets = []
        return self._write_image_assets_markdown(
            assets,
            output_path,
            images_dir,
            os.path.splitext(os.path.basename(output_path or original_input_file))[0]  # 2026-12-18 20:56 修改：B7——图片前缀改由最终输出文件output_path派生（作用：批量自动重命名时避免沿用原名覆盖首个文件资源；目的：Markdown与图片资源命名一致）
        )

    def _convert_document_to_text_markdown(self, original_input_file, input_file, output_path, original_file_ext):
        ppt_office_unavailable_reason = None  # 2026-12-19 15:40 新增：R52第二批P1-11——旧版.ppt经Office渲染不可用原因（作用/目的：回退失败时给出明确原因）
        if original_file_ext == '.pdf':
            sections = self._extract_pdf_text_sections(original_input_file)
        elif original_file_ext == '.ppt':
            # 2026-12-19 15:40 新增：R52第二批P1-11——补齐旧版 .ppt 保留文字模式（作用：Office转临时PDF后复用PDF文本抽取；目的：文本提取可用且与PDF语义一致）
            temp_pdf = None
            try:
                temp_pdf = self._convert_office_document_to_pdf(input_file, original_file_ext)
            except Exception:
                temp_pdf = None
            if temp_pdf and os.path.exists(temp_pdf):
                sections = self._extract_pdf_text_sections(temp_pdf)
            else:
                sections = []
                ppt_office_unavailable_reason = self._diagnose_ppt_office_unavailable_reason('文字')
        elif original_file_ext in ['.doc', '.docx']:
            if original_file_ext == '.doc' and str(input_file).lower().endswith('.doc'):
                text = self.extract_text_from_doc(input_file)
                sections = [('正文', text)] if text else []
            else:
                sections = self._extract_word_text_sections(input_file)
        elif original_file_ext == '.pptx':
            sections = self._extract_pptx_text_sections(input_file)
        elif original_file_ext in ['.html', '.htm', '.mhtml', '.mht']:
            sections = self._extract_html_text_sections(input_file)
        else:
            sections = []
        if sections:
            return self._write_markdown_sections(output_path, sections)
        converted = self._convert_with_markitdown_api(input_file, output_path)
        if not converted and original_file_ext == '.ppt':
            # 2026-12-19 15:40 新增：R52第二批P1-11——.ppt文字模式失败明确原因（作用/目的：无Office或渲染失败时不静默空成功）
            if ppt_office_unavailable_reason:
                reason = ppt_office_unavailable_reason + '；MarkItDown 回退亦失败'
            else:
                reason = '旧版 .ppt 文字提取失败：经 Office 渲染为 PDF 后未提取到文字，MarkItDown 回退亦失败；请确认文件内容或另存为 .pptx 后重试'
            self._last_mode_failure_reason = reason
            self._add_conversion_notice(reason)
        return converted

    def _convert_document_to_text_with_ocr_markdown(self, original_input_file, input_file, output_path, original_file_ext):
        if original_file_ext == '.ppt':
            # 2026-12-19 15:40 新增：R52第二批P1-11——补齐旧版 .ppt 文字含OCR模式（作用：Office转临时PDF后复用PDF文字/OCR分段；目的：与PDF语义一致）
            temp_pdf = None
            try:
                temp_pdf = self._convert_office_document_to_pdf(input_file, original_file_ext)
            except Exception:
                temp_pdf = None
            if temp_pdf and os.path.exists(temp_pdf):
                ppt_sections = self._extract_pdf_text_sections_with_ocr(temp_pdf)
                if ppt_sections:
                    return self._write_markdown_sections(output_path, ppt_sections)
            # OCR 无结果或 Office 不可用：统一回退文字模式（其内部会记录明确失败原因并提示）
            return self._convert_document_to_text_markdown(original_input_file, input_file, output_path, original_file_ext)
        if original_file_ext == '.pdf':
            sections = self._extract_pdf_text_sections_with_ocr(original_input_file)
            if sections:
                return self._write_markdown_sections(output_path, sections)
            return self._convert_document_to_text_markdown(original_input_file, input_file, output_path, original_file_ext)
        if original_file_ext in ['.doc', '.docx']:
            if original_file_ext == '.doc' and str(input_file).lower().endswith('.doc'):
                text = self.extract_text_from_doc(input_file)
                base_sections = [('正文', text)] if text else []
                ocr_sections = []
            else:
                base_sections = self._extract_word_text_sections(input_file)
                ocr_sections = self._collect_image_ocr_sections(self._collect_word_image_assets(input_file), '识别图片')
        elif original_file_ext == '.pptx':
            base_sections = self._extract_pptx_text_sections(input_file)
            ocr_sections = self._collect_image_ocr_sections(self._collect_pptx_image_assets(input_file), '识别图片')
        elif original_file_ext in ['.html', '.htm', '.mhtml', '.mht']:
            base_sections = self._extract_html_text_sections(input_file)
            ocr_sections = self._collect_image_ocr_sections(self._collect_html_image_assets(input_file), '识别图片')
        else:
            base_sections = []
            ocr_sections = []
        sections = self._filter_ocr_sections(base_sections, ocr_sections)
        if sections:
            return self._write_markdown_sections(output_path, sections)
        return self._convert_document_to_text_markdown(original_input_file, input_file, output_path, original_file_ext)

    def _try_ppt_smart_via_pdf(self, original_file_ext, input_file, output_path, images_dir):
        """2026-09-02 新增：PPT 智能（图文并存）增强——“重映射 + 复用”。

        若本机装有 Office（PowerPoint），先把 .ppt/.pptx 渲染为 PDF，再复用现有 PDF 图文混排引擎
        _convert_pdf_to_mixed_markdown 输出“页级文字 + 图块按序混排”，从而绕开 markitdown 0.1.7
        “图片全前置、背景图每页重复、图片断链”的问题；Office 缺失或渲染失败返回 False，由调用方回退原路径。
        """
        if original_file_ext not in ('.ppt', '.pptx'):
            return False
        try:
            pdf_source = self._convert_office_document_to_pdf(input_file, original_file_ext)
            if not pdf_source or not os.path.exists(pdf_source):
                # 2026-12-19 15:40 新增：R52第二批P1-11——PPT智能PDF渲染不可用时记录可见提示（作用/目的：不静默回退，单/批结果中说明已回退默认引擎）
                self._add_conversion_notice(self._diagnose_ppt_smart_unavailable_notice(original_file_ext) + '，已回退默认转换引擎')
                return False
            ok = self._convert_pdf_to_mixed_markdown(pdf_source, output_path, images_dir, image_prefix=os.path.splitext(os.path.basename(output_path))[0])  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——PPT经PDF转换时图片前缀按最终输出名派生
            if not ok:
                # 2026-12-19 15:40 新增：R52第二批P1-11——PDF图文混排未生成内容时记录可见提示（作用/目的：不静默回退）
                self._add_conversion_notice('PPT 智能渲染增强：PDF 图文混排未生成内容，已回退默认转换引擎')
            return bool(ok)
        except Exception as e:
            print(f"PPT 智能渲染增强失败(将回退原路径): {e}")
            # 2026-12-19 15:40 新增：R52第二批P1-11——异常回退同样记录可见提示（作用/目的：不静默回退）
            self._add_conversion_notice(f'PPT 智能渲染增强异常（{e}），已回退默认转换引擎')
            return False

    def _reset_conversion_notices(self):  # 2026-12-19 15:40 新增：R52第二批P1-11——每次转换开始重置过程提示与模式失败原因（作用/目的：避免上次任务的提示/原因串到本次结果）
        self._conversion_notices = []
        self._last_mode_failure_reason = None

    def _add_conversion_notice(self, notice):  # 2026-12-19 15:40 新增：R52第二批P1-11——记录过程提示并刷新状态栏（作用/目的：静默回退与模式失败原因在状态栏/结果消息可见，便于用户理解输出差异）
        if not notice:
            return
        notices = getattr(self, '_conversion_notices', None)
        if notices is None:
            notices = []
            self._conversion_notices = notices
        if notice not in notices:
            notices.append(notice)
        try:
            print(f"[转换提示] {notice}")
        except Exception:
            pass
        try:
            self._update_ui(status=notice, is_batch=bool(getattr(self, '_current_conversion_is_batch', False)))
        except Exception:
            pass

    def _get_conversion_notices(self):  # 2026-12-19 15:40 新增：R52第二批P1-11——读取本次转换过程提示副本（作用/目的：供单文件/批量结果消息统一汇总）
        return list(getattr(self, '_conversion_notices', None) or [])

    def _diagnose_ppt_office_unavailable_reason(self, purpose):  # 2026-12-19 15:40 新增：R52第二批P1-11——生成旧版.ppt经Office渲染不可用的明确原因（作用/目的：无Office/渲染失败明确提示，不静默空成功）
        try:
            has_office = bool(self._find_office_executable('.ppt'))
        except Exception:
            has_office = False
        if has_office:
            return (f'旧版 .ppt {purpose}提取失败：Microsoft Office（PowerPoint）渲染为 PDF 未成功，'
                    f'请确认 PowerPoint 可正常打开该文件或另存为 .pptx 后重试')
        return (f'旧版 .ppt {purpose}提取失败：未检测到本机 Microsoft Office（PowerPoint），'
                f'无法将 .ppt 渲染为 PDF；请安装 Microsoft Office，或用 PowerPoint 另存为 .pptx 后重试')

    def _diagnose_ppt_smart_unavailable_notice(self, original_file_ext):  # 2026-12-19 15:40 新增：R52第二批P1-11——生成PPT智能PDF渲染不可用提示（作用/目的：区分未装Office与渲染失败，提示可见）
        try:
            has_office = bool(self._find_office_executable(original_file_ext))
        except Exception:
            has_office = False
        if has_office:
            return 'PPT 智能 PDF 渲染未成功'
        return '未检测到本机 Microsoft Office（PowerPoint），PPT 智能 PDF 渲染不可用'

    def _convert_document_by_mode(self, original_input_file, input_file, output_path, images_dir, original_file_ext):
        mode = self._get_document_output_mode()
        if mode == 'layout':
            return self._convert_document_to_layout_markdown(original_input_file, input_file, output_path, images_dir, original_file_ext)
        if mode == 'image':
            return self._convert_document_to_image_markdown(original_input_file, input_file, output_path, images_dir, original_file_ext)
        if mode == 'text':
            return self._convert_document_to_text_markdown(original_input_file, input_file, output_path, original_file_ext)
        if mode == 'text_ocr':
            return self._convert_document_to_text_with_ocr_markdown(original_input_file, input_file, output_path, original_file_ext)
        return False

    def _finalize_conversion_output(self, original_input_file, input_file, output_path, images_dir, original_file_ext, extract_images=False, embed_images=False, page_snapshot_output=False):
        """2026-12-19 15:10 新增：R51第一批P0-1——单文件/批量转换成功后的统一图片收尾管线（作用：集中处理原始图片提取、内嵌、图片内容识别后处理；目的：单/批行为一致，补齐单文件早退路径遗漏，整页快照输出不被再当附图提取）"""
        html_exts = ['.mhtml', '.mht', '.html', '.htm']
        office_exts = ['.docx', '.doc', '.pptx']
        if extract_images:
            if original_file_ext in html_exts:
                # 2026-12-19 15:10 新增：R51第一批P0-1——HTML勾选提取即处理；内嵌同时勾选时force_save先落盘再内嵌，实现提取+内嵌并存
                self._process_html_images(input_file, output_path, images_dir, force_save=bool(embed_images))
            elif original_file_ext in office_exts:
                self._process_base64_images_in_md(output_path, images_dir)
                self._apply_office_image_output_policy(original_file_ext, input_file, output_path, images_dir)
            elif original_file_ext == '.pdf' and not page_snapshot_output:
                # 2026-12-18 21:00 修改：B8——锁定函数extract_images_from_pdf自身不建目录，此处按需确保目录存在（仅非原位策略实际落盘时创建）
                if self._get_image_output_policy() != 'inplace':
                    os.makedirs(images_dir, exist_ok=True)
                self._apply_pdf_image_output_policy(original_input_file, output_path, images_dir, image_prefix=os.path.splitext(os.path.basename(output_path))[0])  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——统一收尾提取PDF附图时按最终输出名派生前缀（作用：批量重命名不与首个文件图片冲突）
        if embed_images:
            self._inline_local_images_in_md(output_path)
        # 2026-12-19 10:50 新增：R45需求1——成功后按三档策略处理图片内容（默认保留原图不处理；函数自带完成标记，重复调用安全）
        self._apply_mixed_image_content_postprocess(output_path)

    def _show_conversion_result(self, success, message, output_path=None, output_folder=None):
        """在主线程中显示转换结果"""
        if success:
            # 2026-12-19 15:40 修改：R52第二批P1-11——成功结果附加过程提示（作用/目的：PDF/PPT静默回退与PPT智能渲染不可用等提示在结果弹窗可见）
            notices = self._get_conversion_notices()
            if notices:
                message = message + '\n\n过程提示:\n' + '\n'.join(notices)
            messagebox.showinfo('成功', message)
            if output_path:
                self.last_output_path = output_path
                try:
                    # 检查文件大小，避免大文件卡死 UI
                    file_size = os.path.getsize(output_path)
                    # 2026-12-18 21:08 修改：预览直接显示阈值改为读取设置项（作用：不再硬编码1MB；目的：允许用户按需调整）
                    preview_max_bytes = self._get_preview_display_max_mb() * 1024 * 1024
                    if file_size > preview_max_bytes:
                        markdown_content = "文件过大 (%.2f MB)，无法在预览窗口直接显示。请在输出目录中查看。" % (file_size / (1024 * 1024))
                    else:
                        with open(output_path, 'r', encoding='utf-8') as f:
                            markdown_content = f.read()
                    
                    self.preview_text.delete(1.0, tk.END)
                    self.preview_text.insert(tk.END, markdown_content)
                except Exception as e:
                    print(f"预览更新失败: {e}")
            
            if output_folder and self.auto_open_folder_var.get():
                self.open_output_folder(output_folder)
        else:
            messagebox.showerror('错误', message)

    def convert_file(self, snapshot=None):
        """转换单个文件"""
        # 2026-12-19 17:10 修改：R52第二批P0-2/P1-13——支持接收主线程启动快照（作用：转换全程使用冻结配置与固定路径；目的：worker不直接读Tk变量，同时兼容无参直接调用）
        self._ensure_conversion_state()
        if snapshot is None:
            snapshot = self._build_worker_snapshot_fallback(is_batch=False)
        task_id = snapshot.get('task_id', 0) if isinstance(snapshot, dict) else 0
        try:
            self._current_conversion_is_batch = False  # 2026-12-19 15:40 新增：R52第二批P1-11——标记当前为单文件转换（作用/目的：过程提示刷新到单文件状态栏）
            if task_id:
                # 主线程启动前已完成占位与界面禁用
                pass
            else:
                # 2026-12-19 17:10 修改：R52第二批P0-2——旧/测试直接调用路径仍在工作线程内占位并禁用相关控件
                self.conversion_in_progress = True
                self._set_conversion_controls_busy(True)
            self._update_ui(status='正在转换...', progress=0)
            
            # 2026-12-19 17:35 修改：R52第二批P1-13——缺省值改取快照中的变量值而非工作线程再次读Tk变量（作用/目的：worker彻底不访问Tk变量）
            input_file = snapshot.get('input_file') or snapshot.get('input_path_var') or ''
            original_input_file = input_file
            output_folder = snapshot.get('output_folder') or snapshot.get('output_path_var') or ''

            def _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——协作式取消检查（作用：在安全检查点响应取消请求；目的：不强行中断底层转换，保留已生成部分输出）
                if self._is_conversion_cancelled():
                    self._update_ui(status='已取消转换', progress=0)
                    try:
                        self.root.after(0, lambda: messagebox.showinfo('已取消', '转换已取消。已生成的部分输出（如有）将保留。'))
                    except Exception:
                        pass
                    return True
                return False
            
            # 初始化临时文件列表（如果还没有）
            if not hasattr(self, 'temp_files'):
                self.temp_files = []

            # 创建图片目录
            images_dir = os.path.join(output_folder, "images")
            # 2026-12-18 21:00 修改：B8——取消无条件创建images目录，改为各落盘函数按需创建（作用：内嵌模式不再产生空images目录；目的：与“内嵌不依赖images文件夹”一致）
            
            # 记录原始文件类型用于后续处理
            original_file_ext = os.path.splitext(input_file)[1].lower()
            self._last_pdf_smart_page_snapshot = False  # 2026-12-19 15:12 修改：R51第一批P0-1——每次转换开始前复位整页快照标记（作用/目的：避免沿用上次转换状态）
            self._reset_conversion_notices()  # 2026-12-19 15:40 新增：R52第二批P1-11——每次转换开始重置过程提示与模式失败原因（作用/目的：避免上次提示串入本次结果）
            
            # 2026-12-18 20:35 修改：N1方案B硬闸门——未经用户确认，音频文件一律拒绝转换（避免 MarkItDown 音频转换器隐式联网上传）
            if original_file_ext in _AUDIO_FILE_EXTENSIONS and not getattr(self, '_audio_upload_confirmed', False):
                self._update_ui(status='已拒绝音频转换（未确认上传第三方）')
                self.root.after(0, lambda: messagebox.showinfo('已拒绝', '音频转换需上传至第三方语音识别服务，未获确认，未执行转换。'))
                return
            if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——启动后取消检查点
                return
            
            # 处理.doc文件
            if original_file_ext == '.doc':
                input_file = self.handle_doc_file(input_file)
            
            # 生成输出路径
            os.makedirs(output_folder, exist_ok=True)
            # 2026-12-19 15:12 修改：R51第一批P0-1——输出名改用任务起始记录的原始输入路径（作用：避免工作线程中再次读取界面变量产生竞态；目的：转换全程使用同一任务快照路径）
            output_filename = os.path.splitext(os.path.basename(original_input_file))[0] + '.md'
            output_path = os.path.join(output_folder, output_filename)
            document_mode = self._get_document_output_mode()
            document_mode_exts = ['.pdf', '.docx', '.doc', '.ppt', '.pptx', '.html', '.htm', '.mhtml', '.mht']  # 2026-09-02 修改：补充旧版 .ppt，使其可用“保持版式”等模式
            if document_mode != 'smart' and original_file_ext in document_mode_exts:
                if original_file_ext in ['.mhtml', '.mht']:
                    self._update_ui(status='正在解析HTML/MHTML文件...', progress=10)
                    temp_html = self._parse_mhtml_to_html(input_file, images_dir, embed_images=True, mode=self._get_mhtml_mode())
                    if not temp_html:
                        self._update_ui(status='MHTML解析失败')
                        self.root.after(0, lambda: messagebox.showerror('转换失败', 'MHTML解析失败'))
                        return
                    input_file = temp_html
                if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——非智能模式转换前取消检查点
                    return
                conversion_success = self._convert_document_by_mode(
                    original_input_file,
                    input_file,
                    output_path,
                    images_dir,
                    original_file_ext
                )
                if conversion_success:
                    if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——成功收尾前取消检查点
                        return
                    if original_file_ext == '.ppt':
                        # 2026-12-19 15:40 新增：R52第二批P1-11——旧版.ppt非智能成功按PDF规则走统一收尾（作用：与P0-1衔接，统一内嵌/后处理；目的：.ppt与PDF输出收尾一致）
                        self._finalize_conversion_output(
                            original_input_file,
                            input_file,
                            output_path,
                            images_dir,
                            original_file_ext,
                            extract_images=hasattr(self, 'extract_images_var') and self.extract_images_var.get(),
                            embed_images=hasattr(self, 'embed_images_var') and self.embed_images_var.get(),
                            page_snapshot_output=(document_mode == 'layout')
                        )
                    self._update_ui(status='转换完成', progress=100)
                    msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                    self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
                    return
                if document_mode == 'layout':
                    self._update_ui(status='版式转换失败，自动回退智能转换...', progress=35)
                    input_file = original_input_file
                else:
                    # 2026-12-19 15:40 修改：R52第二批P1-11——非智能模式失败优先展示具体原因（如.ppt无Office/渲染失败），无则保留原通用提示（作用/目的：明确错误提示，不静默空成功）
                    fail_reason = getattr(self, '_last_mode_failure_reason', None) or '文档输出模式转换失败或未检测到可输出内容'
                    self._update_ui(status='转换失败：' + fail_reason)
                    self.root.after(0, lambda r=fail_reason: messagebox.showerror('转换失败', r))
                    return
            
            # 处理.mhtml/.mht/html/htm文件
            if original_file_ext in ['.mhtml', '.mht', '.html', '.htm']:
                self._update_ui(status='正在解析HTML/MHTML文件...', progress=10)
                if original_file_ext in ['.mhtml', '.mht']:
                    mhtml_mode = self._get_mhtml_mode()
                    # MHTML 强制使用内嵌图片，以保证其作为独立包的完整性
                    embed_images = True 
                    
                    if mhtml_mode == 'layout':
                        self._update_ui(status='MHTML版式保持：提取CSS并保持原样式布局...', progress=30)
                    elif mhtml_mode == 'text':
                        self._update_ui(status='MHTML文本优先：清理样式提取纯文本...', progress=30)
                    elif mhtml_mode == 'image':
                        self._update_ui(status='MHTML图片优先：重点处理高保真图片...', progress=30)
                    
                    # 将 mhtml_mode 传递给解析器
                    temp_html = self._parse_mhtml_to_html(input_file, images_dir, embed_images=embed_images, mode=mhtml_mode)
                    if temp_html:
                        input_file = temp_html
                    else:
                        self._update_ui(status='MHTML解析失败')
                        self.root.after(0, lambda: messagebox.showerror('转换失败', 'MHTML解析失败'))
                        return
                
                if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——HTML转换前取消检查点
                    return
                conversion_success = self._convert_html_like_to_mixed_markdown(input_file, output_path, images_dir)
                if not conversion_success:
                    conversion_success = self.convert_html_to_markdown(input_file, output_path)
                if conversion_success:
                    if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——HTML收尾前取消检查点
                        return
                    self._update_ui(status='基本转换完成，处理图片...', progress=50)
                    # 2026-12-19 15:12 修改：R51第一批P0-1——HTML/MHTML改走统一收尾管线（作用：勾选提取即提取、勾选内嵌则内嵌，两者可并存；目的：与批量规则一致，消除重复收尾代码）
                    self._finalize_conversion_output(
                        original_input_file,
                        input_file,
                        output_path,
                        images_dir,
                        original_file_ext,
                        extract_images=hasattr(self, 'extract_images_var') and self.extract_images_var.get(),
                        embed_images=hasattr(self, 'embed_images_var') and self.embed_images_var.get()
                    )
                    
                    self._update_ui(status='转换完成', progress=100)
                    
                    msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                    self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
                else:
                    self._update_ui(status='转换失败')
                    self.root.after(0, lambda: messagebox.showerror('转换失败', 'HTML转换失败：HTML到Markdown转换未成功'))
                return
            
            if original_file_ext == '.pdf':
                if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——PDF分支转换前取消检查点
                    return
                pdf_mode = self._get_pdf_mode()
                embed_images = hasattr(self, 'embed_images_var') and self.embed_images_var.get()

                if pdf_mode == 'layout':
                    self._update_ui(status='PDF版式保持：按页转换为图片...', progress=30)
                    # 2026-12-19 15:14 修改：R51第一批P0-1——使用任务固定原始路径（作用：避免线程中重读界面变量；目的：路径一致）
                    conversion_success = self._convert_pdf_pages_to_markdown(
                        original_input_file,
                        output_path,
                        images_dir,
                        embed_images=embed_images,
                        image_prefix=os.path.splitext(os.path.basename(output_path))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——图片前缀按最终输出名派生
                    )
                    if conversion_success:
                        if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——PDF版式收尾前取消检查点
                            return
                        # 2026-12-19 15:14 修改：R51第一批P0-1——版式整页快照输出后补齐统一收尾（作用：内嵌/图片内容后处理生效且不重复抽取附图；目的：与批量收尾一致）
                        self._finalize_conversion_output(
                            original_input_file,
                            original_input_file,
                            output_path,
                            images_dir,
                            original_file_ext,
                            extract_images=hasattr(self, 'extract_images_var') and self.extract_images_var.get(),
                            embed_images=embed_images,
                            page_snapshot_output=True
                        )
                        self._update_ui(status='转换完成', progress=100)
                        msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                        self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
                    else:
                        self._update_ui(status='转换失败')
                        self.root.after(0, lambda: messagebox.showerror('转换失败', 'PDF版式转换失败'))
                    return

                if pdf_mode == 'auto_scanned':
                    # 2026-12-19 15:14 修改：R51第一批P0-1——使用任务固定原始路径（作用/目的：同上）
                    is_scanned = self._is_scanned_pdf(original_input_file)
                    if is_scanned:
                        self._update_ui(status='检测到扫描件PDF，转换为图片...', progress=30)
                        conversion_success = self._convert_pdf_pages_to_markdown(
                            original_input_file,
                            output_path,
                            images_dir,
                            embed_images=embed_images,
                            image_prefix=os.path.splitext(os.path.basename(output_path))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——图片前缀按最终输出名派生
                        )
                        if conversion_success:
                            if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——PDF扫描件收尾前取消检查点
                                return
                            # 2026-12-19 15:14 修改：R51第一批P0-1——扫描件整页快照输出后补齐统一收尾（作用/目的：同版式路径）
                            self._finalize_conversion_output(
                                original_input_file,
                                original_input_file,
                                output_path,
                                images_dir,
                                original_file_ext,
                                extract_images=hasattr(self, 'extract_images_var') and self.extract_images_var.get(),
                                embed_images=embed_images,
                                page_snapshot_output=True
                            )
                            self._update_ui(status='转换完成', progress=100)
                            msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                            self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
                        else:
                            self._update_ui(status='转换失败')
                            self.root.after(0, lambda: messagebox.showerror('转换失败', 'PDF扫描件转换失败'))
                        return

                if pdf_mode == 'normal':
                    self._update_ui(status='PDF智能转换：按原文图文顺序重建内容...', progress=25)
                    # 2026-12-19 10:31 修改：R43第5项——GUI智能转换统一走_convert_pdf_smart_markdown路由（作用：与批处理共用同一套策略分支；目的：消除重复路由代码，避免两处行为不一致）
                    # 2026-12-19 15:14 修改：R51第一批P0-1——使用任务固定原始路径（作用/目的：避免线程中重读界面变量）
                    conversion_success = self._convert_pdf_smart_markdown(
                        original_input_file,
                        output_path,
                        images_dir,
                        image_prefix=os.path.splitext(os.path.basename(output_path))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——图片前缀按最终输出名派生
                    )
                    if conversion_success:
                        if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——PDF智能收尾前取消检查点
                            return
                        # 2026-12-19 15:14 修改：R51第一批P0-1——PDF智能转换成功补齐统一收尾（作用：visual/hybrid整页快照不重复提取附图，其他按PDF策略提取并内嵌/后处理；目的：与批量收尾一致）
                        self._finalize_conversion_output(
                            original_input_file,
                            original_input_file,
                            output_path,
                            images_dir,
                            original_file_ext,
                            extract_images=hasattr(self, 'extract_images_var') and self.extract_images_var.get(),
                            embed_images=embed_images,
                            page_snapshot_output=bool(getattr(self, '_last_pdf_smart_page_snapshot', False))
                        )
                        self._update_ui(status='转换完成', progress=100)
                        msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                        self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
                        return

            # 2026-09-02 新增：PPT 智能（图文并存）增强——Office→PDF→复用 PDF 图文混排引擎
            if original_file_ext in ('.ppt', '.pptx'):
                if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——PPT智能分支前取消检查点
                    return
                self._update_ui(status='PPT智能转换：Office渲染PDF后按页图文混排...', progress=35)
                if self._try_ppt_smart_via_pdf(original_file_ext, input_file, output_path, images_dir):
                    if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——PPT智能收尾前取消检查点
                        return
                    # 2026-12-19 15:16 修改：R51第一批P0-1——PPT智能成功补齐统一收尾（作用：按Office规则提取/内嵌/图片内容后处理；目的：与批量成功路径一致）
                    self._finalize_conversion_output(
                        original_input_file,
                        input_file,
                        output_path,
                        images_dir,
                        original_file_ext,
                        extract_images=hasattr(self, 'extract_images_var') and self.extract_images_var.get(),
                        embed_images=hasattr(self, 'embed_images_var') and self.embed_images_var.get()
                    )
                    self._update_ui(status='转换完成', progress=100)
                    msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                    self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
                    return
                self._update_ui(status='Office渲染不可用，回退默认转换引擎...', progress=35)

            # 2026-12-20 13:40 新增：R64——Excel无pandas化（混合方案）：.xls首选xlrd直接生成Markdown表格；.xlsx首选AnyDoc原生引擎；失败时继续走原有CLI/API/AnyDoc兜底链路
            if original_file_ext == '.xls':
                if _abort_if_cancelled():
                    return
                self._update_ui(status='旧版Excel(.xls)：使用xlrd直接生成Markdown表格...', progress=40)
                if self._convert_xls_with_xlrd(original_input_file, output_path):
                    self._finalize_conversion_output(
                        original_input_file,
                        original_input_file,
                        output_path,
                        images_dir,
                        original_file_ext,
                        extract_images=hasattr(self, 'extract_images_var') and self.extract_images_var.get(),
                        embed_images=hasattr(self, 'embed_images_var') and self.embed_images_var.get()
                    )
                    self._update_ui(status='转换完成', progress=100)
                    msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                    self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
                    return
            if original_file_ext == '.xlsx':
                if _abort_if_cancelled():
                    return
                self._update_ui(status='Excel(.xlsx)：使用AnyDoc引擎直接生成Markdown表格...', progress=40)
                if self.convert_office_with_anydoc(original_input_file, output_path):
                    self._finalize_conversion_output(
                        original_input_file,
                        original_input_file,
                        output_path,
                        images_dir,
                        original_file_ext,
                        extract_images=hasattr(self, 'extract_images_var') and self.extract_images_var.get(),
                        embed_images=hasattr(self, 'embed_images_var') and self.embed_images_var.get()
                    )
                    self._update_ui(status='转换完成', progress=100)
                    msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                    self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
                    return

            if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——CLI转换前取消检查点
                return
            cmd = ["markitdown", input_file, "-o", output_path]
            
            # 2026-12-19 01:16 修改：R32修复DOC原位图片——Office格式始终让MarkItDown保留Base64数据（作用：不再受“提取图片”复选框是否勾选影响，避免0.1.10输出data:image占位符；目的：确保“图文并存/内嵌图片/仅原位”等设置下图片均保留原位，后续再按设置决定提取或内嵌）
            if original_file_ext in ['.docx', '.doc', '.pptx']:
                cmd.append("--keep-data-uris")
                
            print(f"执行命令: {' '.join(cmd)}")
            process = None
            try:
                process = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=_MARKITDOWN_CLI_TIMEOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
            except FileNotFoundError:  # 2026-03-29 13:41:12 修改：markitdown命令不可用时自动API回退
                ok = self._convert_with_markitdown_api(input_file, output_path)
                if ok:
                    class _Proc:
                        returncode = 0
                        stderr = ""
                    process = _Proc()
                else:
                    # 2026-12-20 13:40 修改：R64——CLI缺失且API回退失败时不再直接抛出（作用：让Office/Excel继续进入后续AnyDoc兜底或统一失败提示；目的：修复无pandas/无CLI环境的失败路径断点）
                    class _Proc:
                        returncode = 1
                        stderr = "未找到markitdown命令，且内置转换API回退失败"
                    process = _Proc()

            # 2026-12-19 01:16 修改：R32修复DOC原位图片——Office格式CLI失败时先用API（放宽归档限制+保留Base64）重试（作用：MarkItDown 0.1.10 CLI默认单成员32MB/累计128MB限制导致大DOC/DOCX失败后直接走AnyDoc丢图；目的：让归档限制设置对大文档生效并保留原位图片，仅影响Office格式，PDF/HTML等仍按原逻辑）
            if process.returncode != 0 and original_file_ext in ['.docx', '.doc', '.pptx']:
                self._update_ui(status='MarkItDown CLI受限，放宽归档限制重试...', progress=45)
                if self._convert_with_markitdown_api(input_file, output_path):
                    class _Proc:
                        returncode = 0
                        stderr = ""
                    process = _Proc()

            # 2026-12-19 17:10 新增：R52第二批P0-2——外部转换返回后取消检查点（作用：取消后不再做OCR/图片收尾；目的：尽快结束）
            if _abort_if_cancelled():
                return

            # 检查基本转换是否成功
            if process.returncode == 0:
                # 2026-12-19 00:25 修改：smart模式图片CLI输出为空时回退OCR（作用：调用_ocr_image_bytes写入识别文本；目的：补齐MarkItDown空结果）
                if original_file_ext in _IMAGE_FILE_EXTENSIONS:
                    try:
                        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
                            self._fallback_image_ocr_markdown(input_file, output_path)
                    except OSError:
                        pass
                self._update_ui(status='基本转换完成，处理图片...', progress=50)
                
                # 2026-12-19 15:18 修改：R51第一批P0-1——通用智能转换成功改走统一收尾管线（作用：提取/内嵌/图片内容后处理集中一处，路径统一使用任务原始输入文件；目的：消除单/批重复逻辑与线程重读界面变量）
                extract_images = hasattr(self, 'extract_images_var') and self.extract_images_var.get()
                embed_images = hasattr(self, 'embed_images_var') and self.embed_images_var.get()
                if extract_images:
                    self._update_ui(status='处理并保留图片原位...')
                self._finalize_conversion_output(
                    original_input_file,
                    input_file,
                    output_path,
                    images_dir,
                    original_file_ext,
                    extract_images=extract_images,
                    embed_images=embed_images
                )
                
                self._update_ui(status='转换完成', progress=100)
                
                msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
            else:
                stderr_output = process.stderr
                
                # AnyDoc 兜底：以上所有方法均失败时，对 Office 格式启用 AnyDoc（新增处理方法）
                if original_file_ext in ['.doc', '.docx', '.ppt', '.pptx', '.xls', '.xlsx']:
                    if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——AnyDoc兜底前取消检查点
                        return
                    if self.convert_office_with_anydoc(original_input_file, output_path):
                        if _abort_if_cancelled():  # 2026-12-19 17:10 新增：R52第二批P0-2——AnyDoc收尾前取消检查点
                            return
                        # 2026-12-19 15:18 修改：R51第一批P0-1——AnyDoc兜底成功补齐统一收尾（作用：按Office/对应规则处理图片；目的：与批量兜底成功后的收尾一致）
                        self._finalize_conversion_output(
                            original_input_file,
                            input_file,
                            output_path,
                            images_dir,
                            original_file_ext,
                            extract_images=hasattr(self, 'extract_images_var') and self.extract_images_var.get(),
                            embed_images=hasattr(self, 'embed_images_var') and self.embed_images_var.get()
                        )
                        self._update_ui(status='转换完成', progress=100)
                        msg = f'文件已成功转换为 Markdown 格式并保存到:\n{output_path}'
                        self.root.after(0, lambda: self._show_conversion_result(True, msg, output_path, output_folder))
                        return
                
                self._update_ui(status='转换失败')
                
                # 针对 PDF 依赖缺失的特殊处理
                if "MissingDependencyException" in stderr_output and "pdf" in stderr_output.lower():
                    error_msg = "检测到 MarkItDown 缺少 PDF 转换组件。\n\n请在终端运行以下命令修复：\npip install \"markitdown[pdf]\""
                elif original_file_ext == '.xls':  # 2026-12-20 13:40 新增：R64——.xls所有引擎均失败时提示另存为.xlsx（先转XLSX）
                    error_msg = ("旧版 Excel（.xls）转换失败：xlrd 不可用，或文件已加密/损坏。\n\n"
                                 "建议：请先用 Excel/WPS 打开该文件，另存为 .xlsx 格式（先转 XLSX）后再转换。\n\n"
                                 f"原始错误信息:\n{stderr_output}")
                else:
                    error_msg = f'转换过程中出错:\n{stderr_output}'
                
                self.root.after(0, lambda: messagebox.showerror('转换失败', error_msg))
        except Exception as e:
            self._update_ui(status=f"转换出错: {str(e)}")
            try:
                self.root.after(0, lambda: messagebox.showerror('错误', f'转换过程中出错:\n{str(e)}'))
            except Exception:
                pass
        finally:
            # 2026-12-19 17:10 修改：R52第二批P0-2/P1-13——统一收尾改由主线程完成（作用：还原快照代理、复位互斥/音频确认/控件/进度并清理临时资源；目的：消除worker直接操作Tk与状态竞态）
            self._finish_conversion_task(task_id=task_id, is_batch=False)

    def _process_base64_images_in_md(self, md_path, images_dir):
        """解析Markdown文件中的base64图片，保存为文件并将MD中的base64替换为相对路径"""
        import base64
        import re
        import mimetypes
        # 2026-12-18 21:00 修改：B8——内嵌模式直接返回，保留data URI不落盘（作用：避免默认内嵌模式生成冗余images文件；目的：Markdown自包含）
        if hasattr(self, 'embed_images_var') and self.embed_images_var.get():
            return
        
        try:
            with open(md_path, 'r', encoding='utf-8') as f:
                content = f.read()
                
            # 正则表达式匹配 base64 图片: ![alt](data:image/png;base64,xxxx)
            pattern = r'!\[(.*?)\]\(data:(image/[a-zA-Z0-9]+);base64,([^)]+)\)'
            
            img_count = 0
            doc_prefix = os.path.splitext(os.path.basename(md_path))[0]
            
            def replace_image(match):
                nonlocal img_count
                alt_text = match.group(1)
                mime_type = match.group(2)
                b64_data = match.group(3)
                
                img_count += 1
                
                # 确定扩展名
                ext = mimetypes.guess_extension(mime_type) or '.png'
                
                # 清理alt_text，使其适合作为文件名的一部分（可选）
                safe_alt = "".join(c for c in alt_text if c.isalnum() or c in (' ', '_', '-'))[:20]
                if safe_alt:
                    img_name = f"{doc_prefix}_{safe_alt}_{img_count}{ext}"
                else:
                    img_name = f"{doc_prefix}_image_{img_count}{ext}"
                    
                img_path = os.path.join(images_dir, img_name)
                
                try:
                    img_data = base64.b64decode(b64_data, validate=False)
                    os.makedirs(images_dir, exist_ok=True)  # 2026-12-18 21:00 修改：B8——落盘前按需创建images目录（原依赖convert_file/batch预建）
                    with open(img_path, 'wb') as img_f:
                        img_f.write(img_data)
                        
                    rel_path = f"images/{img_name}"
                    if hasattr(self, 'embed_images_var') and self.embed_images_var.get():
                        return match.group(0)
                    return f"![{alt_text}]({rel_path})"
                except Exception as e:
                    print(f"保存图片 {img_name} 失败: {str(e)}")
                    return match.group(0) # 失败则保留原样
                    
            # 替换内容
            new_content = re.sub(pattern, replace_image, content)
            
            # 写回文件
            if img_count > 0:
                with open(md_path, 'w', encoding='utf-8') as f:
                    f.write(new_content)
                self._update_ui(status=f'已提取并保留 {img_count} 张原位图片')
                print(f"已处理 {img_count} 张 base64 图片")
                
        except Exception as e:
            print(f"处理 base64 图片失败: {str(e)}")
            self._update_ui(status=f'图片处理失败: {str(e)}')

    def _process_html_images(self, html_path, md_path, images_dir, force_save=False):
        """处理HTML文档中的图片，将其下载/拷贝到本地并替换MD中的路径"""
        # 2026-12-19 15:08 修改：R51第一批P0-1——新增force_save参数（作用：内嵌与提取同时勾选时仍落盘images并返回相对路径，供后续内嵌步骤生成data URI；目的：实现“提取+内嵌并存”最强能力，默认False保持原行为）
        import re
        import urllib.parse
        import requests
        import base64
        import mimetypes
        
        try:
            with open(md_path, 'r', encoding='utf-8') as f:
                md_content = f.read()
                
            # 正则匹配普通图片链接 ![alt](src) 和 HTML 格式的 <img src="src" ...>
            # 排除已经是 images/ 开头的链接
            md_img_pattern = r'!\[(.*?)\]\((?!images/)(.*?)\)'
            html_img_pattern = r'<img\s+[^>]*?src=["\'](?!images/)(.*?)["\'][^>]*?>'
            
            img_count = 0
            doc_prefix = os.path.splitext(os.path.basename(md_path))[0]
            
            def get_and_save_image(img_src, alt_text="image"):
                nonlocal img_count
                img_count += 1
                img_data = None
                img_ext = '.png'
                
                try:
                    if img_src.startswith('data:'):
                        m = re.match(r'^data:([^;]+);base64,(.+)$', img_src, flags=re.IGNORECASE | re.DOTALL)
                        if not m:
                            return None
                        mime_type = m.group(1).strip()
                        b64_part = m.group(2).strip()
                        img_data = base64.b64decode(b64_part, validate=False)
                        img_ext = mimetypes.guess_extension(mime_type) or '.png'
                    elif img_src.startswith('http://') or img_src.startswith('https://'):
                    # 处理网络图片
                        # 2026-12-18 20:58 修改：B9——远程图片统一走 _fetch_remote_image_bytes（状态码200/10MB上限/仅http(s)）
                        img_data = self._fetch_remote_image_bytes(img_src)
                        if img_data:
                            parsed_url = urllib.parse.urlparse(img_src)
                            ext = os.path.splitext(parsed_url.path)[1]
                            if ext and len(ext) <= 5:
                                img_ext = ext
                    # 处理本地图片
                    else:
                        img_path_abs = img_src
                        base_dir = os.path.dirname(html_path)
                        if not os.path.isabs(img_src):
                            img_path_abs = os.path.join(base_dir, img_src)
                        img_path_abs = os.path.abspath(img_path_abs)
                        if hasattr(self, 'enable_path_boundary_var') and self.enable_path_boundary_var.get():
                            if not self._is_path_within_dir(img_path_abs, base_dir):
                                return None
                        if os.path.exists(img_path_abs):
                            with open(img_path_abs, 'rb') as img_file:
                                img_data = img_file.read()
                            img_ext = os.path.splitext(img_src)[1]
                            
                    if img_data:
                        if not img_ext or len(img_ext) > 10:
                            img_ext = '.png'
                        # 2026-12-18 21:00 修改：B8——内嵌模式直接返回data URI，不建目录不落盘（作用：避免冗余images文件；目的：默认内嵌保持Markdown自包含）
                        # 2026-12-19 15:08 修改：R51第一批P0-1——force_save=True时不受内嵌影响先落盘（作用：供提取+内嵌并存；目的：images文件保留同时MD内嵌Base64）
                        if not force_save and hasattr(self, 'embed_images_var') and self.embed_images_var.get():
                            mime_type = mimetypes.guess_type('image' + img_ext)[0] or "image/png"
                            b64 = base64.b64encode(img_data).decode('ascii')
                            return f"data:{mime_type};base64,{b64}"

                        os.makedirs(images_dir, exist_ok=True)  # 2026-12-18 21:00 修改：B8——落盘前按需创建images目录（原依赖convert_file/batch预建）
                        img_name = f"{doc_prefix}_image_{img_count}{img_ext}"
                        img_save_path = os.path.join(images_dir, img_name)
                        with open(img_save_path, 'wb') as f:
                            f.write(img_data)

                        return f"images/{img_name}"
                except Exception as e:
                    print(f"处理图片 {img_src} 时出错: {str(e)}")
                return None

            def replace_md_image(match):
                alt_text = match.group(1)
                img_src = match.group(2)
                new_rel_path = get_and_save_image(img_src, alt_text)
                if new_rel_path:
                    return f"![{alt_text}]({new_rel_path})"
                return match.group(0)

            def replace_html_img_tag(match):
                img_src = match.group(1)
                
                # 尝试提取 alt 属性
                alt_match = re.search(r'alt=["\'](.*?)["\']', match.group(0))
                alt_text = alt_match.group(1) if alt_match else "image"
                
                new_rel_path = get_and_save_image(img_src, alt_text)
                if new_rel_path:
                    return f"![{alt_text}]({new_rel_path})"
                return match.group(0)
                
            # 替换内容
            md_content = re.sub(md_img_pattern, replace_md_image, md_content)
            md_content = re.sub(html_img_pattern, replace_html_img_tag, md_content)
            
            # 写回文件
            if img_count > 0:
                with open(md_path, 'w', encoding='utf-8') as f:
                    f.write(md_content)
                self._update_ui(status=f'已提取并保留 {img_count} 张 HTML 原位图片')
                
        except Exception as e:
            print(f"处理 HTML 图片失败: {str(e)}")
            self._update_ui(status=f'处理 HTML 图片失败: {str(e)}')

    # 添加图片提取方法
    def extract_images_from_word(self, input_file, output_path, images_dir):
        """从Word文档提取图片并添加到Markdown文件中"""
        try:
            import hashlib  # 2026-03-29 14:30:53 修改：仅补缺模式使用hash去重，避免文末重复图片
            # 从docx中提取图片
            import docx
            doc = docx.Document(input_file)
            
            # 文档名前缀
            doc_prefix = os.path.splitext(os.path.basename(output_path or input_file))[0]  # 2026-12-18 20:56 修改：B7——图片前缀改由最终输出文件output_path派生（作用：批量自动重命名时不与首个文件图片冲突；目的：输出命名一致）
            
            # 保存提取的图片
            img_count = 0
            policy = self._get_image_output_policy()  # 2026-03-29 14:30:53 修改：根据图片输出策略决定是否追加/补缺
            if policy == 'inplace':  # 2026-03-29 14:30:53 修改：仅原位不做文末追加
                return
            os.makedirs(images_dir, exist_ok=True)  # 2026-12-18 21:00 修改：B8——落盘前按需创建images目录（原依赖convert_file/batch预建）
            existing_hashes = self._get_existing_image_hashes(output_path) if policy == 'supplement' else set()  # 2026-03-29 14:30:53 修改：补缺模式按hash去重
            
            # 遍历文档中的关系
            for rel in doc.part.rels.values():
                if "image" in rel.reltype:
                    try:
                        img_count += 1
                        img_ext = os.path.splitext(rel.target_ref)[1] if '.' in rel.target_ref else '.png'
                        img_name = f"{doc_prefix}_image_{img_count}{img_ext}"
                        img_path = os.path.join(images_dir, img_name)
                        
                        # 保存图片
                        with open(img_path, "wb") as f:
                            img_bytes = rel.target_part.blob  # 2026-03-29 14:30:53 修改：用于hash去重与保存
                            f.write(img_bytes)
                        img_hash = hashlib.sha256(img_bytes).hexdigest()  # 2026-03-29 14:30:53 修改：补缺模式按hash去重
                        
                        # 构建相对路径用于Markdown
                        rel_path = os.path.relpath(img_path, os.path.dirname(output_path))
                        rel_path = rel_path.replace("\\", "/")  # 确保路径分隔符正确
                        should_append = policy == 'appendix' or (policy == 'supplement' and img_hash not in existing_hashes)  # 2026-03-29 14:30:53 修改：补缺模式仅追加缺失图片
                        if should_append:
                            with open(output_path, "a", encoding="utf-8") as md_file:
                                md_file.write(f"\n\n![图片 {img_count}]({rel_path})\n")
                            existing_hashes.add(img_hash)  # 2026-03-29 14:30:53 修改：避免同次追加出现重复
                        
                    except Exception as e:
                        print(f"处理图片 {img_count} 时出错: {str(e)}")
            
            print(f"已从Word文档中提取 {img_count} 张图片")
            self._update_ui(status=f'已提取 {img_count} 张图片')
            
        except Exception as e:
            print(f"从Word提取图片失败: {str(e)}")
            self._update_ui(status=f'图片提取失败: {str(e)}')

    def extract_images_from_pdf(self, input_file, output_path, images_dir, image_prefix=None):  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二（锁定区经批准最小修改）——新增可选参数image_prefix（默认None保持原逻辑）
        """从PDF提取图片并添加到Markdown文件中"""
        try:
            # 尝试使用pdf2image将PDF页面转为图片
            from pdf2image import convert_from_path
            import hashlib  # 2026-03-29 14:30:53 修改：仅补缺模式使用hash去重，避免文末重复图片
            import base64
            import mimetypes
            policy = self._get_image_output_policy()  # 2026-03-29 14:30:53 修改：根据图片输出策略决定是否追加/补缺
            if policy == 'inplace':  # 2026-03-29 14:30:53 修改：仅原位不做文末追加
                return
            existing_hashes = self._get_existing_image_hashes(output_path) if policy == 'supplement' else set()  # 2026-03-29 14:30:53 修改：补缺模式按hash去重
            
            # 文档名前缀
            pdf_prefix = image_prefix or os.path.splitext(os.path.basename(input_file))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——优先使用调用方指定前缀（默认回退原逻辑）
            
            # 获取 poppler 路径并打印
            poppler_path = self.find_poppler_bin()
            print(f"PDF 提取图片使用 Poppler 路径: {poppler_path}")
            
            # 转换PDF页面为图片
            try:
                # 尝试转换每一页
                # 修复：添加 poppler_path 参数以确保在非系统路径环境下能找到二进制文件
                images = convert_from_path(input_file, dpi=150, poppler_path=poppler_path) 
                
                for i, image in enumerate(images):
                    # 保存图片
                    img_name = f"{pdf_prefix}_page_{i+1}.png"
                    img_path = os.path.join(images_dir, img_name)
                    image.save(img_path, "PNG")
                    
                    # 构建相对路径用于Markdown
                    rel_path = os.path.relpath(img_path, os.path.dirname(output_path))
                    rel_path = rel_path.replace("\\", "/")  # 确保路径分隔符正确

                    with open(img_path, 'rb') as img_f:
                        img_bytes = img_f.read()
                    img_hash = hashlib.sha256(img_bytes).hexdigest()  # 2026-03-29 14:30:53 修改：补缺模式按hash去重
                    should_append = policy == 'appendix' or (policy == 'supplement' and img_hash not in existing_hashes)  # 2026-03-29 14:30:53 修改：补缺模式仅追加缺失图片
                    if not should_append:
                        continue

                    with open(output_path, "a", encoding="utf-8") as md_file:
                        if hasattr(self, 'embed_images_var') and self.embed_images_var.get():
                            mime_type = mimetypes.guess_type(img_path)[0] or "image/png"
                            b64 = base64.b64encode(img_bytes).decode('ascii')
                            md_file.write(f"\n\n![页面 {i+1}](data:{mime_type};base64,{b64})\n")
                        else:
                            md_file.write(f"\n\n![页面 {i+1}]({rel_path})\n")
                    existing_hashes.add(img_hash)  # 2026-03-29 14:30:53 修改：避免同次追加出现重复
                
                print(f"已从PDF提取 {len(images)} 页图片")
                self._update_ui(status=f'已提取 {len(images)} 页图片')
                
            except Exception as e:
                print(f"PDF转图片失败: {str(e)}")
                self._update_ui(status=f'PDF转图片失败: {str(e)}')
            
        except ImportError:
            print("pdf2image模块不可用，无法提取PDF图片")
            self._update_ui(status='pdf2image模块不可用，无法提取PDF图片')

    # 【逻辑锁定】PDF 处理模块·C 簇成员（扫描件判定），未经专门批准禁止修改（见 A 簇头部锁定说明）。
    def _is_scanned_pdf(self, input_file):
        try:
            import pdfplumber
            total_pages = 0
            total_text_len = 0
            with pdfplumber.open(input_file) as pdf:
                total_pages = len(pdf.pages)
                for page in pdf.pages[:10]:
                    text = page.extract_text() or ""
                    total_text_len += len(text.strip())
            if total_pages == 0:
                return False
            avg_text = total_text_len / min(total_pages, 10)
            return avg_text < 30
        except Exception:
            try:
                import PyPDF2
                with open(input_file, 'rb') as f:
                    reader = PyPDF2.PdfReader(f)
                    pages = reader.pages[:10]
                    total = 0
                    for p in pages:
                        t = p.extract_text() or ""
                        total += len(t.strip())
                    if not pages:
                        return False
                    return (total / len(pages)) < 30
            except Exception:
                return False

    # 【逻辑锁定】PDF 处理模块·C 簇成员（整页转图），未经专门批准禁止修改（见 A 簇头部锁定说明）。
    def _convert_pdf_pages_to_markdown(self, input_file, output_path, images_dir, embed_images=True, image_prefix=None):  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二（锁定区经批准最小修改）——新增可选参数image_prefix（默认None保持原逻辑）
        try:
            from pdf2image import convert_from_path
            import base64
            import mimetypes

            os.makedirs(images_dir, exist_ok=True)
            poppler_path = self.find_poppler_bin()
            print(f"使用 Poppler 路径: {poppler_path}")

            pdf_prefix = image_prefix or os.path.splitext(os.path.basename(input_file))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——优先使用调用方指定前缀（默认回退原逻辑）
            
            # 使用 poppler_path 参数
            images = convert_from_path(input_file, dpi=150, poppler_path=poppler_path)
            parts = []
            for i, image in enumerate(images):
                img_name = f"{pdf_prefix}_page_{i+1}.png"
                img_path = os.path.join(images_dir, img_name)
                image.save(img_path, "PNG")

                if embed_images:
                    with open(img_path, 'rb') as img_f:
                        img_bytes = img_f.read()
                    mime_type = mimetypes.guess_type(img_path)[0] or "image/png"
                    b64 = base64.b64encode(img_bytes).decode('ascii')
                    parts.append(f"![页面 {i+1}](data:{mime_type};base64,{b64})")
                else:
                    rel_path = os.path.relpath(img_path, os.path.dirname(output_path)).replace("\\", "/")
                    parts.append(f"![页面 {i+1}]({rel_path})")

            with open(output_path, 'w', encoding='utf-8') as f:
                f.write("\n\n".join(parts) + "\n")
            return True
        except Exception as e:
            print(f"PDF转图片失败: {str(e)}")
            return False

    def _inline_local_images_in_md(self, md_path):
        import base64
        import mimetypes
        import re
        import urllib.parse

        try:
            with open(md_path, 'r', encoding='utf-8') as f:
                content = f.read()

            md_dir = os.path.dirname(md_path)

            def repl(m):
                alt = m.group(1)
                target = m.group(2).strip()
                if not target or target.startswith('data:'):
                    return m.group(0)
                if re.match(r'^[a-zA-Z]+://', target):
                    return m.group(0)
                target = urllib.parse.unquote(target)
                target = target.split('#', 1)[0].split('?', 1)[0]
                if target.startswith('<') and target.endswith('>'):
                    target = target[1:-1]
                if os.path.isabs(target):
                    img_path = os.path.abspath(target)
                else:
                    img_path = os.path.abspath(os.path.join(md_dir, target))
                if hasattr(self, 'enable_path_boundary_var') and self.enable_path_boundary_var.get():
                    if not self._is_path_within_dir(img_path, md_dir):
                        return m.group(0)
                if not os.path.exists(img_path):
                    return m.group(0)
                mime_type = mimetypes.guess_type(img_path)[0]
                if not mime_type or not mime_type.startswith('image/'):
                    return m.group(0)
                with open(img_path, 'rb') as img_f:
                    data = img_f.read()
                b64 = base64.b64encode(data).decode('ascii')
                return f"![{alt}](data:{mime_type};base64,{b64})"

            pattern = r'!\[([^\]]*)\]\(([^)]+)\)'
            new_content = re.sub(pattern, repl, content)

            if new_content != content:
                with open(md_path, 'w', encoding='utf-8') as f:
                    f.write(new_content)
        except Exception as e:
            print(f"内嵌图片失败: {str(e)}")

    def extract_images_from_pptx(self, input_file, output_path, images_dir):
        """从PowerPoint提取图片并添加到Markdown文件中"""
        try:
            import hashlib  # 2026-03-29 14:30:53 修改：仅补缺模式使用hash去重，避免文末重复图片
            # 使用pptx库处理PowerPoint文件
            from pptx import Presentation
            
            # 文档名前缀
            ppt_prefix = os.path.splitext(os.path.basename(output_path or input_file))[0]  # 2026-12-18 20:56 修改：B7——图片前缀改由最终输出文件output_path派生（作用：批量自动重命名时不与首个文件图片冲突；目的：输出命名一致）
            
            # 打开演示文稿
            prs = Presentation(input_file)
            
            img_count = 0
            policy = self._get_image_output_policy()  # 2026-03-29 14:30:53 修改：根据图片输出策略决定是否追加/补缺
            if policy == 'inplace':  # 2026-03-29 14:30:53 修改：仅原位不做文末追加
                return
            os.makedirs(images_dir, exist_ok=True)  # 2026-12-18 21:00 修改：B8——落盘前按需创建images目录（原依赖convert_file/batch预建）
            existing_hashes = self._get_existing_image_hashes(output_path) if policy == 'supplement' else set()  # 2026-03-29 14:30:53 修改：补缺模式按hash去重
            # 遍历所有幻灯片
            for i, slide in enumerate(prs.slides):
                # 遍历幻灯片中的所有形状
                for shape in slide.shapes:
                    # 检查是否是图片
                    if shape.shape_type == 13:  # MSO_SHAPE_TYPE.PICTURE
                        try:
                            img_count += 1
                            img_name = f"{ppt_prefix}_slide_{i+1}_image_{img_count}.png"
                            img_path = os.path.join(images_dir, img_name)
                            
                            # 获取图片数据并保存
                            image = shape.image
                            img_bytes = image.blob  # 2026-03-29 14:30:53 修改：用于hash去重与保存
                            with open(img_path, "wb") as f:
                                f.write(img_bytes)
                            img_hash = hashlib.sha256(img_bytes).hexdigest()  # 2026-03-29 14:30:53 修改：补缺模式按hash去重
                            
                            # 构建相对路径用于Markdown
                            rel_path = os.path.relpath(img_path, os.path.dirname(output_path))
                            rel_path = rel_path.replace("\\", "/")
                            should_append = policy == 'appendix' or (policy == 'supplement' and img_hash not in existing_hashes)  # 2026-03-29 14:30:53 修改：补缺模式仅追加缺失图片
                            if should_append:
                                with open(output_path, "a", encoding="utf-8") as md_file:
                                    md_file.write(f"\n\n![幻灯片 {i+1} 图片 {img_count}]({rel_path})\n")
                                existing_hashes.add(img_hash)  # 2026-03-29 14:30:53 修改：避免同次追加出现重复
                        except Exception as e:
                            print(f"处理幻灯片 {i+1} 中的图片时出错: {str(e)}")
                            
            print(f"已从PowerPoint中提取 {img_count} 张图片")
            self._update_ui(status=f'已提取 {img_count} 张图片')  # 2026-12-18 21:05 修改：B3——工作线程不再直接操作Tk变量，改为经_update_ui调度到主线程（避免高负载界面异常）
                        
        except Exception as e:
            print(f"从PowerPoint提取图片失败: {str(e)}")
            self._update_ui(status=f'图片提取失败: {str(e)}')  # 2026-12-18 21:05 修改：B3——同上，经_update_ui线程安全更新状态栏

    # 2026-12-18 21:05 删除：B16——未引用的死方法 extract_images_from_html（其中含无校验 requests.get，删除以消除死代码与隐患）

    def preview_markdown(self):
        try:
            last_output = getattr(self, 'last_output_path', None)  # 2026-03-29 13:41:12 修改：修复预览功能，优先预览最近输出
            output_path = last_output
            if not output_path:
                input_file = self.input_path_var.get() if hasattr(self, 'input_path_var') else ''
                output_folder = self.output_path_var.get() if hasattr(self, 'output_path_var') else ''
                if input_file and output_folder:
                    output_filename = os.path.splitext(os.path.basename(input_file))[0] + '.md'
                    output_path = os.path.join(output_folder, output_filename)
            if not output_path:
                messagebox.showinfo('提示', '未找到可预览的 Markdown 文件，请先转换。')
                return
            if not os.path.exists(output_path):
                # 2026-12-19 16:02 修改：R51第一批P1-10——区分“尚未转换”与“预览文件已丢失”（作用：明确提示文件不存在及具体路径；目的：用户可快速定位重新转换或查找文件）
                if last_output:
                    messagebox.showwarning('提示', f'预览文件不存在（可能已被移动、重命名或删除）：\n{output_path}\n\n请重新转换后再预览。')
                else:
                    messagebox.showinfo('提示', '未找到可预览的 Markdown 文件，请先转换。')
                return
            file_size = os.path.getsize(output_path)
            # 2026-12-18 21:08 修改：预览直接显示阈值改为读取设置项（作用：不再硬编码1MB；目的：允许用户按需调整）
            if file_size > self._get_preview_display_max_mb() * 1024 * 1024:
                markdown_content = "文件过大 (%.2f MB)，无法在预览窗口直接显示。请在输出目录中查看。" % (file_size / (1024 * 1024))
            else:
                with open(output_path, 'r', encoding='utf-8', errors='ignore') as f:
                    markdown_content = f.read()
            self.preview_text.delete(1.0, tk.END)
            self.preview_text.insert(tk.END, markdown_content)
            self.status_var.set('预览已更新')
        except Exception as e:
            messagebox.showerror('错误', f'预览失败:\n{str(e)}')

    def copy_to_clipboard(self):
        """复制预览内容到剪贴板"""
        content = self.preview_text.get(1.0, tk.END)
        
        if not content.strip():
            messagebox.showinfo('提示', '预览内容为空')
            return
        
        self.root.clipboard_clear()
        self.root.clipboard_append(content)
        self.status_var.set('已复制到剪贴板')

    def save_preview(self):
        """保存预览内容"""
        content = self.preview_text.get(1.0, tk.END)
        # 2026-12-18 21:52 修改：B20——保存前规整末尾换行（作用：去掉 Text 控件附带的额外结尾空行；目的：保存的 Markdown 与转换结果一致）
        content = content.rstrip('\n') + '\n'
        
        if not content.strip():
            messagebox.showinfo('提示', '预览内容为空')
            return
        
        file_path = filedialog.asksaveasfilename(
            title='保存预览',
            defaultextension='.md',
            filetypes=[('Markdown 文件', '*.md'), ('文本文件', '*.txt'), ('所有文件', '*.*')]
        )
        
        if not file_path:
            return
        
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            
            self.status_var.set(f'预览已保存到: {file_path}')
            messagebox.showinfo('成功', f'预览内容已保存到:\n{file_path}')
        except Exception as e:
            messagebox.showerror('保存失败', f'保存预览内容时出错:\n{str(e)}')

    def open_output_folder(self, folder_path):
        """打开输出文件夹"""
        try:
            if os.name == 'nt':  # Windows
                os.startfile(folder_path)
            elif os.name == 'posix':  # macOS 和 Linux
                subprocess.run(['xdg-open', folder_path], timeout=10)  # 2026-03-29 13:41:12 修改：外部打开命令增加超时，防卡死
        except Exception as e:
            messagebox.showerror('错误', f'无法打开输出文件夹:\n{str(e)}')

    def load_settings(self):
        """加载设置"""
        settings_file = os.path.join(os.path.expanduser('~'), '.markitdown_gui_settings.json')
        
        if os.path.exists(settings_file):
            # 2026-12-19 16:15 修改：R51第一批P1-12——加载前校验JSON根节点类型并备份损坏配置（作用：损坏文件不覆盖、备份为.corrupt_时间戳.bak并给出可见提示；目的：保证启动不崩溃、用户可恢复现场）
            try:
                with open(settings_file, 'r', encoding='utf-8') as f:
                    loaded_settings = json.load(f)
                if not isinstance(loaded_settings, dict):
                    raise ValueError(f'配置根节点应为JSON对象，实际为{type(loaded_settings).__name__}')
                settings = loaded_settings
            except Exception as load_err:
                backup_path = None
                try:
                    import time as _time_for_backup
                    backup_path = f"{settings_file}.corrupt_{_time_for_backup.strftime('%Y%m%d_%H%M%S')}.bak"
                    shutil.copy2(settings_file, backup_path)
                except Exception:
                    backup_path = None
                warning_msg = f'设置文件已损坏或格式不正确，本次已使用默认设置。\n原因：{load_err}'
                if backup_path:
                    warning_msg += f'\n\n损坏文件已备份到：\n{backup_path}'
                warning_msg += '\n原配置文件未被覆盖，可手动修复后重启程序恢复设置。'
                self._pending_settings_warning = warning_msg
                try:
                    self.root.after(200, self._show_pending_settings_warning)
                except Exception:
                    pass
                return
            try:
                # 应用设置
                # 2026-12-19 16:15 修改：R51第一批P1-12——逐键类型校验容错（作用：单个键值类型非法时忽略/回落默认，不影响其余键；目的：避免一个坏值导致整份配置加载中断）
                if 'default_output_folder' in settings and isinstance(settings.get('default_output_folder'), str):
                    self.default_output_var.set(settings['default_output_folder'])
                
                if 'auto_open_folder' in settings and isinstance(settings.get('auto_open_folder'), bool):
                    self.auto_open_folder_var.set(settings['auto_open_folder'])
                
                # 2026-12-18 21:35 删除：B15-②——不再读取已移除的死配置键 auto_preview（旧配置文件中的该键自动忽略）

                # 2026-12-19 16:15 修改：R51第一批P1-12——布尔键类型校验（作用：非布尔值忽略并使用默认；目的：逐键容错）
                if 'embed_images' in settings and isinstance(settings.get('embed_images'), bool) and hasattr(self, 'embed_images_var'):
                    self.embed_images_var.set(settings['embed_images'])

                if 'enable_path_boundary_guard' in settings and isinstance(settings.get('enable_path_boundary_guard'), bool) and hasattr(self, 'enable_path_boundary_var'):
                    self.enable_path_boundary_var.set(settings['enable_path_boundary_guard'])

                # 2026-12-18 21:42 新增：B9完整版——读取远程图片下载总开关（作用：恢复用户配置；目的：旧配置缺省或值非法时按默认开启）
                if hasattr(self, 'remote_image_download_enabled_var'):
                    enabled = settings.get('remote_image_download_enabled', _REMOTE_IMAGE_DOWNLOAD_ENABLED_DEFAULT)
                    if not isinstance(enabled, bool):
                        enabled = _REMOTE_IMAGE_DOWNLOAD_ENABLED_DEFAULT
                    self.remote_image_download_enabled_var.set(enabled)

                # 2026-12-18 20:54 新增：读取远程图片单张下载上限设置（作用：恢复用户配置；目的：动态调整上限，非法值回落默认50MB）
                if 'remote_image_max_mb' in settings and hasattr(self, 'remote_image_max_mb_var'):
                    try:
                        max_mb = int(settings.get('remote_image_max_mb'))
                    except Exception:
                        max_mb = _REMOTE_IMAGE_MAX_MB_DEFAULT
                    if not (_REMOTE_IMAGE_MAX_MB_MIN <= max_mb <= _REMOTE_IMAGE_MAX_MB_MAX):
                        max_mb = _REMOTE_IMAGE_MAX_MB_DEFAULT
                    self.remote_image_max_mb_var.set(str(max_mb))

                # 2026-12-18 21:08 新增：读取远程图片下载超时设置（作用：恢复用户配置；目的：动态调整超时，非法值回落默认10秒）
                if 'remote_image_timeout_sec' in settings and hasattr(self, 'remote_image_timeout_var'):
                    try:
                        timeout_sec = int(settings.get('remote_image_timeout_sec'))
                    except Exception:
                        timeout_sec = _REMOTE_IMAGE_TIMEOUT_SEC_DEFAULT
                    if not (_REMOTE_IMAGE_TIMEOUT_SEC_MIN <= timeout_sec <= _REMOTE_IMAGE_TIMEOUT_SEC_MAX):
                        timeout_sec = _REMOTE_IMAGE_TIMEOUT_SEC_DEFAULT
                    self.remote_image_timeout_var.set(str(timeout_sec))

                # 2026-12-19 15:48 新增：R53第三批P0-6/P0-7——读取离线渲染与禁止内网远程图片开关（作用：恢复用户配置；目的：旧配置缺省或非布尔值回落默认关闭）
                if hasattr(self, 'remote_image_block_private_var'):
                    block_private = settings.get('remote_image_block_private', _REMOTE_IMAGE_BLOCK_PRIVATE_DEFAULT)
                    if not isinstance(block_private, bool):
                        block_private = _REMOTE_IMAGE_BLOCK_PRIVATE_DEFAULT
                    self.remote_image_block_private_var.set(block_private)
                if hasattr(self, 'offline_render_var'):
                    offline_render = settings.get('offline_browser_render', _OFFLINE_BROWSER_RENDER_DEFAULT)
                    if not isinstance(offline_render, bool):
                        offline_render = _OFFLINE_BROWSER_RENDER_DEFAULT
                    self.offline_render_var.set(offline_render)

                # 2026-12-18 21:08 新增：读取预览直接显示上限设置（作用：恢复用户配置；目的：动态调整预览阈值，非法值回落默认1MB）
                if 'preview_display_max_mb' in settings and hasattr(self, 'preview_display_max_mb_var'):
                    try:
                        preview_mb = int(settings.get('preview_display_max_mb'))
                    except Exception:
                        preview_mb = _PREVIEW_DISPLAY_MAX_MB_DEFAULT
                    if not (_PREVIEW_DISPLAY_MAX_MB_MIN <= preview_mb <= _PREVIEW_DISPLAY_MAX_MB_MAX):
                        preview_mb = _PREVIEW_DISPLAY_MAX_MB_DEFAULT
                    self.preview_display_max_mb_var.set(str(preview_mb))

                # 2026-12-18 23:22 新增：B升级——读取文档归档解压限制设置（作用：恢复用户配置；目的：非法值回落默认值）
                if hasattr(self, 'archive_member_limit_mb_var'):
                    try:
                        member_mb = int(settings.get('archive_member_limit_mb', _ARCHIVE_MEMBER_LIMIT_MB_DEFAULT))
                    except Exception:
                        member_mb = _ARCHIVE_MEMBER_LIMIT_MB_DEFAULT
                    if not (_ARCHIVE_MEMBER_LIMIT_MB_MIN <= member_mb <= _ARCHIVE_MEMBER_LIMIT_MB_MAX):
                        member_mb = _ARCHIVE_MEMBER_LIMIT_MB_DEFAULT
                    self.archive_member_limit_mb_var.set(str(member_mb))
                if hasattr(self, 'archive_total_limit_mb_var'):
                    try:
                        total_mb = int(settings.get('archive_total_limit_mb', _ARCHIVE_TOTAL_LIMIT_MB_DEFAULT))
                    except Exception:
                        total_mb = _ARCHIVE_TOTAL_LIMIT_MB_DEFAULT
                    if not (_ARCHIVE_TOTAL_LIMIT_MB_MIN <= total_mb <= _ARCHIVE_TOTAL_LIMIT_MB_MAX):
                        total_mb = _ARCHIVE_TOTAL_LIMIT_MB_DEFAULT
                    self.archive_total_limit_mb_var.set(str(total_mb))

                # 2026-12-18 23:22 新增：读取RapidOCR启用开关与模型目录设置（作用：恢复用户配置；目的：使OCR开关与模型目录持久生效，非法类型回落默认关闭/空目录）
                if hasattr(self, 'rapidocr_enabled_var'):
                    rapidocr_enabled = settings.get('rapidocr_enabled', False)
                    if not isinstance(rapidocr_enabled, bool):
                        rapidocr_enabled = False
                    self.rapidocr_enabled_var.set(rapidocr_enabled)
                if hasattr(self, 'rapidocr_model_dir_var'):
                    rapidocr_model_dir = settings.get('rapidocr_model_dir', '')
                    if not isinstance(rapidocr_model_dir, str):
                        rapidocr_model_dir = ''
                    rapidocr_model_dir = rapidocr_model_dir.strip()
                    # 2026-12-19 01:42 修改：R35——保存值为空时回显默认模型目录（作用：让设置页文本框始终显示当前生效目录；目的：解决默认目录情况下文本框空白的问题）
                    if not rapidocr_model_dir:
                        rapidocr_model_dir = _get_rapidocr_external_model_dir()
                    self.rapidocr_model_dir_var.set(rapidocr_model_dir)

                if 'image_output_policy' in settings and hasattr(self, 'image_output_policy_var'):
                    policy = settings.get('image_output_policy')
                    if policy == 'appendix':
                        self.image_output_policy_var.set('全量附录')
                    elif policy == 'supplement':
                        self.image_output_policy_var.set('仅补缺')
                    else:
                        self.image_output_policy_var.set('仅原位')

                if 'batch_overwrite_policy' in settings and hasattr(self, 'batch_overwrite_policy_var'):  # 2026-03-29 13:41:12 修改：批量覆盖策略持久化读取
                    policy = settings.get('batch_overwrite_policy')
                    if policy == 'overwrite':
                        self.batch_overwrite_policy_var.set('覆盖')
                    elif policy == 'rename':
                        self.batch_overwrite_policy_var.set('自动重命名')
                    else:
                        self.batch_overwrite_policy_var.set('跳过')

                if 'document_output_mode' in settings and hasattr(self, 'document_output_mode_var'):
                    # 2026-12-19 16:15 修改：R51第一批P1-12——仅接受字符串键值（作用：非字符串忽略并回落默认映射；目的：逐键容错）
                    mode_value = settings.get('document_output_mode')
                    self._set_document_output_mode_label(mode_value if isinstance(mode_value, str) else None)
                elif hasattr(self, 'document_output_mode_var'):
                    self._set_document_output_mode_label(self._map_legacy_output_mode(settings))

                if 'pdf_engine_strategy' in settings and hasattr(self, 'pdf_engine_strategy_var'):
                    strategy = settings.get('pdf_engine_strategy')
                    if strategy == 'layout_first':
                        self.pdf_engine_strategy_var.set('图文混排优先')
                    elif strategy == 'inspector_first':
                        self.pdf_engine_strategy_var.set('pdf-inspector优先')
                    else:
                        self.pdf_engine_strategy_var.set(PDF_ENGINE_STRATEGY_DEFAULT)

                # 2026-12-18 21:52 新增：B-书签内嵌兜底模式读取（作用：恢复用户选择；目的：旧配置缺省或非法值回落白名单清洗）
                if hasattr(self, 'bookmark_inline_mode_var'):
                    inline_mode = settings.get('bookmark_inline_mode', BOOKMARK_INLINE_MODE_DEFAULT)
                    # 2026-12-19 16:15 修改：R51第一批P1-12——成员判断前校验字符串（作用：避免列表/字典等不可哈希值抛异常；目的：逐键容错）
                    if not isinstance(inline_mode, str) or inline_mode not in BOOKMARK_INLINE_MODE_LABELS:
                        inline_mode = BOOKMARK_INLINE_MODE_DEFAULT
                    self.bookmark_inline_mode_var.set(BOOKMARK_INLINE_MODE_LABELS[inline_mode])

                # 2026-12-19 10:50 新增：R45——读取图片内容识别三档策略与版式保真优先级（作用：恢复用户动态设置；目的：旧配置缺省或非法值回落默认）
                if hasattr(self, 'mixed_image_content_mode_var'):
                    mixed_image_mode = settings.get('mixed_image_content_mode', MIXED_IMAGE_CONTENT_MODE_DEFAULT)
                    # 2026-12-19 16:15 修改：R51第一批P1-12——成员判断前校验字符串（作用/目的：逐键容错，避免不可哈希值异常）
                    if not isinstance(mixed_image_mode, str) or mixed_image_mode not in MIXED_IMAGE_CONTENT_MODE_LABELS:
                        mixed_image_mode = MIXED_IMAGE_CONTENT_MODE_DEFAULT
                    self.mixed_image_content_mode_var.set(MIXED_IMAGE_CONTENT_MODE_LABELS[mixed_image_mode])
                if hasattr(self, 'layout_fidelity_var'):
                    layout_fidelity = settings.get('layout_fidelity', LAYOUT_FIDELITY_DEFAULT)
                    # 2026-12-19 16:15 修改：R51第一批P1-12——成员判断前校验字符串（作用/目的：逐键容错，避免不可哈希值异常）
                    if not isinstance(layout_fidelity, str) or layout_fidelity not in LAYOUT_FIDELITY_LABELS:
                        layout_fidelity = LAYOUT_FIDELITY_DEFAULT
                    self.layout_fidelity_var.set(LAYOUT_FIDELITY_LABELS[layout_fidelity])
                # 2026-12-19 11:30 新增：R46方案A——设置加载后按文档输出模式刷新智能转换相关子选项的启用/置灰状态（作用：恢复上次保存的非智能转换模式时自动置灰；目的：保持界面状态与配置一致）
                self._refresh_output_option_states()
            except Exception as e:
                print(f"加载设置时出错: {str(e)}")
                # 2026-12-19 16:15 修改：R51第一批P1-12——加载异常给出可见提示（作用：不再仅后台print；目的：用户可知配置加载存在异常）
                self._pending_settings_warning = f'加载部分设置时出错，已尽量使用默认值：\n{str(e)}'
                try:
                    self.root.after(200, self._show_pending_settings_warning)
                except Exception:
                    pass

    def _show_pending_settings_warning(self):  # 2026-12-19 16:15 新增：R51第一批P1-12——延迟显示配置加载提示（作用：窗口就绪后弹一次提示；目的：避免初始化早期弹窗阻塞或丢失）
        """显示待提示的配置加载警告（只显示一次）"""
        warning_msg = getattr(self, '_pending_settings_warning', None)
        if not warning_msg:
            return
        self._pending_settings_warning = None
        try:
            messagebox.showwarning('配置加载提示', warning_msg)
        except Exception:
            pass

    def save_settings(self):
        """保存设置"""
        # 2026-12-18 20:54 新增：保存前校验远程图片单张下载上限（作用：防止非法值写入配置；目的：保证设置有效）
        remote_max_mb_text = str(self.remote_image_max_mb_var.get()).strip() if hasattr(self, 'remote_image_max_mb_var') else str(_REMOTE_IMAGE_MAX_MB_DEFAULT)
        try:
            remote_max_mb = int(remote_max_mb_text)
            if not (_REMOTE_IMAGE_MAX_MB_MIN <= remote_max_mb <= _REMOTE_IMAGE_MAX_MB_MAX):
                raise ValueError
        except Exception:
            messagebox.showwarning('输入无效', f'远程图片单张下载上限需为 {_REMOTE_IMAGE_MAX_MB_MIN}~{_REMOTE_IMAGE_MAX_MB_MAX} 之间的整数(MB)')
            return

        # 2026-12-18 21:08 新增：保存前校验远程图片下载超时（作用：防止非法值写入配置；目的：保证设置有效）
        remote_timeout_text = str(self.remote_image_timeout_var.get()).strip() if hasattr(self, 'remote_image_timeout_var') else str(_REMOTE_IMAGE_TIMEOUT_SEC_DEFAULT)
        try:
            remote_timeout_sec = int(remote_timeout_text)
            if not (_REMOTE_IMAGE_TIMEOUT_SEC_MIN <= remote_timeout_sec <= _REMOTE_IMAGE_TIMEOUT_SEC_MAX):
                raise ValueError
        except Exception:
            messagebox.showwarning('输入无效', f'远程图片下载超时需为 {_REMOTE_IMAGE_TIMEOUT_SEC_MIN}~{_REMOTE_IMAGE_TIMEOUT_SEC_MAX} 之间的整数(秒)')
            return

        # 2026-12-18 21:08 新增：保存前校验预览直接显示上限（作用：防止非法值写入配置；目的：保证设置有效）
        preview_max_text = str(self.preview_display_max_mb_var.get()).strip() if hasattr(self, 'preview_display_max_mb_var') else str(_PREVIEW_DISPLAY_MAX_MB_DEFAULT)
        try:
            preview_max_mb = int(preview_max_text)
            if not (_PREVIEW_DISPLAY_MAX_MB_MIN <= preview_max_mb <= _PREVIEW_DISPLAY_MAX_MB_MAX):
                raise ValueError
        except Exception:
            messagebox.showwarning('输入无效', f'预览直接显示上限需为 {_PREVIEW_DISPLAY_MAX_MB_MIN}~{_PREVIEW_DISPLAY_MAX_MB_MAX} 之间的整数(MB)')
            return

        # 2026-12-18 23:22 新增：B升级——保存前校验文档归档单个成员解压上限（作用：防止非法值写入配置；目的：保证设置有效）
        archive_member_text = str(self.archive_member_limit_mb_var.get()).strip() if hasattr(self, 'archive_member_limit_mb_var') else str(_ARCHIVE_MEMBER_LIMIT_MB_DEFAULT)
        try:
            archive_member_mb = int(archive_member_text)
            if not (_ARCHIVE_MEMBER_LIMIT_MB_MIN <= archive_member_mb <= _ARCHIVE_MEMBER_LIMIT_MB_MAX):
                raise ValueError
        except Exception:
            messagebox.showwarning('输入无效', f'文档归档单个成员解压上限需为 {_ARCHIVE_MEMBER_LIMIT_MB_MIN}~{_ARCHIVE_MEMBER_LIMIT_MB_MAX} 之间的整数(MB)')
            return

        # 2026-12-18 23:22 新增：B升级——保存前校验文档归档累计解压上限（作用：防止非法值写入配置；目的：保证设置有效）
        archive_total_text = str(self.archive_total_limit_mb_var.get()).strip() if hasattr(self, 'archive_total_limit_mb_var') else str(_ARCHIVE_TOTAL_LIMIT_MB_DEFAULT)
        try:
            archive_total_mb = int(archive_total_text)
            if not (_ARCHIVE_TOTAL_LIMIT_MB_MIN <= archive_total_mb <= _ARCHIVE_TOTAL_LIMIT_MB_MAX):
                raise ValueError
        except Exception:
            messagebox.showwarning('输入无效', f'文档归档累计解压上限需为 {_ARCHIVE_TOTAL_LIMIT_MB_MIN}~{_ARCHIVE_TOTAL_LIMIT_MB_MAX} 之间的整数(MB)')
            return

        # 2026-12-18 21:42 新增：B9完整版——读取并持久化远程图片下载总开关；关闭时清除本次会话确认状态，重新开启后再次首次确认
        remote_download_enabled = bool(self.remote_image_download_enabled_var.get()) if hasattr(self, 'remote_image_download_enabled_var') else _REMOTE_IMAGE_DOWNLOAD_ENABLED_DEFAULT
        if not remote_download_enabled:
            if hasattr(self, '_remote_image_session_permission'):
                self._remote_image_session_permission = None

        # 2026-12-19 15:48 新增：R53第三批P0-6/P0-7——读取离线渲染与禁止内网远程图片开关用于持久化
        remote_image_block_private = bool(self.remote_image_block_private_var.get()) if hasattr(self, 'remote_image_block_private_var') else _REMOTE_IMAGE_BLOCK_PRIVATE_DEFAULT
        offline_browser_render = bool(self.offline_render_var.get()) if hasattr(self, 'offline_render_var') else _OFFLINE_BROWSER_RENDER_DEFAULT

        # 2026-12-18 23:22 新增：读取RapidOCR开关与模型目录用于持久化（作用/目的：保存后下次启动保留OCR配置）
        rapidocr_enabled = bool(self.rapidocr_enabled_var.get()) if hasattr(self, 'rapidocr_enabled_var') else False
        rapidocr_model_dir = str(self.rapidocr_model_dir_var.get() or '').strip() if hasattr(self, 'rapidocr_model_dir_var') else ''
        # 2026-12-19 01:42 修改：R35——默认目录保存归一化（作用：文本框回显的默认目录保存时仍按“留空=自动默认”存储；目的：避免程序移动后保存旧默认路径）
        if rapidocr_model_dir:
            try:
                if os.path.normcase(os.path.abspath(rapidocr_model_dir)) == os.path.normcase(os.path.abspath(_get_rapidocr_external_model_dir())):
                    rapidocr_model_dir = ''
            except Exception:
                pass

        settings = {
            'default_output_folder': self.default_output_var.get(),
            'auto_open_folder': self.auto_open_folder_var.get(),
            # 2026-12-18 21:35 删除：B15-②——不再保存已移除的死配置键 auto_preview
            'embed_images': self.embed_images_var.get() if hasattr(self, 'embed_images_var') else False,
            'enable_path_boundary_guard': self.enable_path_boundary_var.get() if hasattr(self, 'enable_path_boundary_var') else False,
            'remote_image_download_enabled': remote_download_enabled,  # 2026-12-18 21:42 新增：B9完整版——远程图片下载总开关持久化
            'remote_image_max_mb': remote_max_mb,  # 2026-12-18 20:54 新增：远程图片单张下载上限持久化
            'remote_image_timeout_sec': remote_timeout_sec,  # 2026-12-18 21:08 新增：远程图片下载超时持久化
            'remote_image_block_private': remote_image_block_private,  # 2026-12-19 15:48 新增：R53第三批P0-7——禁止下载内网/私有地址远程图片开关持久化
            'offline_browser_render': offline_browser_render,  # 2026-12-19 15:48 新增：R53第三批P0-6——保版式渲染离线开关持久化
            'preview_display_max_mb': preview_max_mb,  # 2026-12-18 21:08 新增：预览直接显示上限持久化
            'archive_member_limit_mb': archive_member_mb,  # 2026-12-18 23:22 新增：B升级——文档归档单个成员解压上限持久化
            'archive_total_limit_mb': archive_total_mb,  # 2026-12-18 23:22 新增：B升级——文档归档累计解压上限持久化
            'rapidocr_enabled': rapidocr_enabled,  # 2026-12-18 23:22 新增：RapidOCR启用开关持久化（默认关闭回退Tesseract）
            'rapidocr_model_dir': rapidocr_model_dir,  # 2026-12-18 23:22 新增：RapidOCR模型目录持久化（空则用内置/默认外置目录）
            'image_output_policy': self._get_image_output_policy(),
            'batch_overwrite_policy': self._get_batch_overwrite_policy(),  # 2026-03-29 13:41:12 修改：批量覆盖策略持久化写入
            'document_output_mode': self._get_document_output_mode(),
            'pdf_engine_strategy': self._get_pdf_engine_strategy(),  # 2026-09-01 新增：PDF 引擎策略持久化
            'bookmark_inline_mode': self._get_bookmark_inline_mode(),  # 2026-12-18 21:52 新增：B-书签内嵌兜底模式持久化
            'mixed_image_content_mode': self._get_mixed_image_content_mode(),  # 2026-12-19 10:50 新增：R45需求1——图片内容识别三档策略持久化
            'layout_fidelity': self._get_layout_fidelity()  # 2026-12-19 10:50 新增：R45需求2——版式保真目标优先级持久化
        }
        
        settings_file = os.path.join(os.path.expanduser('~'), '.markitdown_gui_settings.json')
        
        try:
            with open(settings_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, indent=2)
            # 2026-12-18 23:22 新增：保存设置后重置RapidOCR引擎缓存（作用：使新开关/模型目录无需重启即可生效；目的：动态切换OCR配置）
            self._rapidocr_engine = None
            self._rapidocr_init_attempted = False
            self._rapidocr_runtime_warned = False
            
            self.status_var.set('设置已保存')
            messagebox.showinfo('成功', '设置已保存')
        except Exception as e:
            messagebox.showerror('保存失败', f'保存设置时出错:\n{str(e)}')

    def get_markitdown_info(self):
        """获取markitdown版本和功能信息"""
        info = {
            'version': 'unknown',
            'extract_images_param': None,
            'images_dir_param': None,
            'pdf_extract_param': None,
            'html_mode_param': None,
            'preserve_links_param': None,
            'all_params': [],
            'features_text': '基本转换'
        }
        
        try:
            # 获取版本
            try:
                version_process = subprocess.run(
                    ["markitdown", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                version_text = version_process.stdout.strip()
                if version_text:
                    info['version'] = version_text
            except (subprocess.TimeoutExpired, Exception):
                pass
            
            # 获取帮助信息
            help_text = ""
            try:
                help_process = subprocess.run(
                    ["markitdown", "--help"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                help_text = help_process.stdout + help_process.stderr
            except (subprocess.TimeoutExpired, Exception):
                pass
            
            if help_text:
                # 提取所有参数
                params = re.findall(r'--([\w-]+)', help_text)
                info['all_params'] = params
                
                # 检查特定参数
                if "--extract-images" in help_text:
                    info['extract_images_param'] = "--extract-images"
                elif "--images" in help_text:
                    info['extract_images_param'] = "--images"
                
                if "--images-dir" in help_text:
                    info['images_dir_param'] = "--images-dir"
                
                if "--pdf-extract-images" in help_text:
                    info['pdf_extract_param'] = "--pdf-extract-images"
                
                # 更新功能描述文本
                features = []
                if info['extract_images_param']:
                    features.append("图片提取")
                if "pdf" in help_text.lower():
                    features.append("PDF")
                if "docx" in help_text.lower() or "doc" in help_text.lower():
                    features.append("Word")
                if "pptx" in help_text.lower():
                    features.append("PPT")
                
                if features:
                    info['features_text'] = "支持: " + "、".join(features)
            
            # 2026-12-18 23:55 修改：CLI不在PATH或--version无输出时回退读取模块版本（作用：避免已安装MarkItDown 0.1.10却显示unknown；目的：确保“重新检测转换引擎状态”/关于页显示正确版本）
            if info.get('version') == 'unknown':
                info['version'] = _get_markitdown_version()
            return info
        except Exception as e:
            print(f"获取markitdown信息失败: {str(e)}")
            if info.get('version') == 'unknown':
                info['version'] = _get_markitdown_version()
            return info

    def run_initial_feature_check(self):
        """运行初始功能检查，确保关键功能可用"""
        # 检查图片提取功能
        self.image_extraction_supported = bool(self.markitdown_info.get('extract_images_param'))
        if not self.image_extraction_supported:
            print("MarkItDown 命令行不支持图片提取，将使用自定义图片提取")
        
        # 检查PDF功能
        self.pdf_supported = False
        try:
            import pdfminer
            self.pdf_supported = True
            print("支持PDF处理")
        except ImportError:
            print("不支持PDF处理 (缺少pdfminer)")
        
        # 检查PDF图片提取
        self.pdf_image_extraction_supported = False
        try:
            import pdf2image
            # 仅检查模块是否存在，不再运行 noisy 的 pdfinfo_from_bytes
            self.pdf_image_extraction_supported = True
            print("支持PDF图片提取 (pdf2image)")
        except ImportError:
            print("不支持PDF图片提取 (缺少pdf2image)")
        
        # 检查Word文档支持
        self.word_supported = False
        try:
            import docx
            self.word_supported = True
            print("支持Word文档 (DOCX)")
        except ImportError:
            print("不支持Word文档 (缺少python-docx)")
        
        # 检查DOC转换支持
        self.doc_conversion_supported = False
        try:
            import win32com.client
            self.doc_conversion_supported = True
            print("支持Word DOC转换 (pywin32)")
        except ImportError:
            print("不支持Word DOC转换 (缺少pywin32)")

    def start_batch_conversion(self):
        """开始批量文件转换"""
        self._ensure_conversion_state()  # 2026-12-19 17:10 修改：R52第二批P0-2——确保并发状态字段存在（作用/目的：兼容早期构造与测试）
        if self.conversion_in_progress:
            messagebox.showinfo('提示', '转换正在进行中，请等待完成')
            return
            
        # 获取输入文件和输出目录
        # 2026-12-19 17:10 修改：R52第二批P0-2/P1-13——批量文件列表改为拷贝快照（作用：避免转换期间列表被修改影响任务；目的：任务使用固定文件集合）
        input_files = list(self.batch_files)
        output_folder = self.batch_output_var.get()
        
        # 检查是否有文件要转换
        if not input_files:
            messagebox.showwarning('警告', '请先添加需要转换的文件')
            return
        
        # 检查输出目录
        if not output_folder:
            messagebox.showwarning('警告', '请选择输出目录')
            return
        
        # 确保输出目录存在
        # 2026-12-19 14:45 修改：R51第一批P0-4——创建输出目录增加异常保护（作用：目录无权限/路径非法时catch并提示；目的：避免未捕获异常导致启动批量无反馈或界面异常）
        try:
            os.makedirs(output_folder, exist_ok=True)
        except Exception as e:
            messagebox.showerror('错误', f'创建输出目录失败: {str(e)}')
            return
        
        # 2026-12-18 20:35 修改：N1方案B——批量含音频时在主线程统一确认一次（默认拒绝）；未确认则工作线程跳过音频并计入跳过结果
        # 2026-12-19 17:10 修改：R52第二批P0-2——批量音频确认改用局部变量（作用：避免校验阶段提前写共享状态；目的：启动成功后再写入_audio_upload_confirmed）
        audio_confirmed = False
        audio_files = [f for f in input_files if os.path.splitext(f)[1].lower() in _AUDIO_FILE_EXTENSIONS]
        if audio_files and self._confirm_audio_upload():
            audio_confirmed = True

        # 2026-12-19 17:10 修改：R52第二批P0-2/P1-13——启动前主线程冻结配置并原子占位，再传入快照启动批量工作线程（作用/目的：同单文件，消除竞态并隔离配置）
        snapshot = self._snapshot_conversion_settings(
            input_file=None,
            output_folder=output_folder,
            is_batch=True,
            audio_confirmed=audio_confirmed
        )
        snapshot['input_files'] = input_files
        task_id = self._try_begin_conversion(snapshot)
        if not task_id:
            messagebox.showinfo('提示', '转换正在进行中，请等待完成')
            return
        
        # 在新线程中启动批量转换
        thread = threading.Thread(target=self._batch_conversion_worker, kwargs={'snapshot': snapshot}, daemon=True)
        try:
            self._active_conversion_thread = thread
            thread.start()
        except Exception as e:
            self._finish_conversion_task(task_id=task_id, is_batch=True)
            messagebox.showerror('错误', f'启动批量转换线程失败: {str(e)}')

    def _batch_conversion_worker(self, snapshot=None):
        """批量转换工作线程"""
        # 2026-12-19 17:10 修改：R52第二批P0-2/P1-13——支持接收主线程启动快照（作用：转换全程使用冻结配置与固定文件列表；目的：worker不直接读Tk变量，同时兼容无参直接调用）
        self._ensure_conversion_state()
        self._current_conversion_is_batch = True  # 2026-12-19 15:40 新增：R52第二批P1-11——标记当前为批量转换（作用/目的：过程提示刷新到批量状态栏）
        if snapshot is None:
            snapshot = self._build_worker_snapshot_fallback(is_batch=True)
        task_id = snapshot.get('task_id', 0) if isinstance(snapshot, dict) else 0
        try:
            if task_id:
                # 主线程启动前已完成占位与界面禁用
                pass
            else:
                # 2026-12-19 17:10 修改：R52第二批P0-2——旧/测试直接调用路径仍在工作线程内占位并禁用相关控件
                self.conversion_in_progress = True
                self._set_conversion_controls_busy(True)
            self._update_ui(status='准备批量转换...', progress=0, is_batch=True)
            
            # 清空不成功文件列表
            try:
                self.root.after(0, lambda: self.pending_files_listbox.delete(0, tk.END))
            except Exception:
                pass
            
            # 2026-12-19 17:10 修改：R52第二批P0-2/P1-13——使用启动快照中的固定文件列表与输出目录（作用：批量中途列表/输入框变化不影响本任务；目的：线程隔离）
            input_files = list(snapshot.get('input_files') or [])
            # 2026-12-19 17:35 修改：R52第二批P1-13——输出目录缺省值取快照变量值（作用/目的：worker彻底不访问Tk变量）
            output_folder = snapshot.get('output_folder') or snapshot.get('batch_output_var') or ''
            
            # 创建图片目录
            images_dir = os.path.join(output_folder, "images")
            # 2026-12-18 21:00 修改：B8——取消无条件创建images目录，改为各落盘函数按需创建（作用：内嵌模式不再产生空images目录；目的：与“内嵌不依赖images文件夹”一致）
            
            # 转换每个文件
            total_files = len(input_files)
            successful_conversions = 0
            failed_conversions = []
            skipped_conversions = []
            overwritten_images_notes = []  # 2026-12-19 17:50 新增：R52第二批P1-9阶段一——记录“覆盖”策略下存在旧图片资源的输出名（作用：在最终结果中明确提示图片将被覆盖；目的：覆盖前知情）
            conversion_notices = []  # 2026-12-19 15:40 新增：R52第二批P1-11——汇总批量各文件过程提示（作用/目的：静默回退提示在最终结果可见且不弹窗阻塞批量）
            last_success_output_path = None  # 2026-12-19 16:00 新增：R51第一批P1-10——记录批量中最近一个成功输出路径（作用：批量完成后更新预览；目的：批量结果可直接预览且不覆盖既有预览）
            
            for i, input_file in enumerate(input_files):
                # 2026-12-19 17:10 新增：R52第二批P0-2——每个文件开始前检查取消请求（作用：取消后不再启动后续文件并记录跳过；目的：批量可安全中止）
                if self._is_conversion_cancelled():
                    for remaining_file in input_files[i:]:
                        skipped_conversions.append((remaining_file, '用户已取消转换'))
                    self._update_ui(status='已取消批量转换', is_batch=True)
                    break
                self._reset_conversion_notices()  # 2026-12-19 15:40 新增：R52第二批P1-11——每个文件开始前重置过程提示与模式失败原因（作用/目的：提示归属到当前文件）
                try:
                    original_input_file = input_file
                    # 更新进度
                    progress_percent = (i / total_files) * 100
                    self._update_ui(
                        status=f'正在转换 {i+1}/{total_files}: {os.path.basename(input_file)}',
                        progress=progress_percent,
                        is_batch=True
                    )
                    
                    # 获取文件扩展名
                    original_file_ext = os.path.splitext(input_file)[1].lower()
                    
                    # 2026-12-18 20:35 修改：N1方案B——批量中音频未获用户确认时跳过并说明原因（不转换、不联网）
                    if original_file_ext in _AUDIO_FILE_EXTENSIONS and not getattr(self, '_audio_upload_confirmed', False):
                        skipped_conversions.append((input_file, '音频需上传第三方语音识别服务，未确认已跳过'))
                        continue
                    
                    # 处理.mhtml/.mht文件
                    if original_file_ext in ['.mhtml', '.mht']:
                        mhtml_mode = self._get_mhtml_mode()
                        temp_html = self._parse_mhtml_to_html(input_file, images_dir, embed_images=True, mode=mhtml_mode)
                        if temp_html:
                            input_file = temp_html
                        else:
                            # 2026-12-19 14:48 修改：R51第一批P0-3——MHTML解析失败记录源文件名（作用：统一失败条目为原始输入文件；目的：避免显示临时路径）
                            failed_conversions.append((original_input_file, "MHTML解析失败"))
                            continue
                            
                    # 处理.doc文件
                    elif original_file_ext == '.doc':
                        original_file = input_file
                        input_file = self.handle_doc_file(input_file)
                        # 如果转换失败，尝试直接转换
                        if input_file == original_file:
                            # 2026-12-18 21:18 修改：B6——直转前统一走批量命名策略，避免绕过“跳过/自动重命名”覆盖已有文件
                            direct_output_name = os.path.splitext(os.path.basename(original_input_file))[0] + '.md'
                            direct_output_path, conflict_reason = self._resolve_output_path_for_batch(output_folder, direct_output_name)
                            if not direct_output_path:
                                skipped_conversions.append((original_input_file, conflict_reason or "已跳过"))
                                continue
                            # 2026-12-19 17:50 新增：R52第二批P1-9阶段一——覆盖策略下记录同名图片资源覆盖提示
                            if self._get_batch_overwrite_policy() == 'overwrite' and self._batch_images_conflict_for_stem(output_folder, os.path.splitext(direct_output_name)[0]):
                                overwritten_images_notes.append(os.path.splitext(direct_output_name)[0])
                            output_path = self.convert_doc_directly(input_file, direct_output_path)
                            if output_path:
                                successful_conversions += 1
                                last_success_output_path = output_path  # 2026-12-19 16:00 修改：R51第一批P1-10——DOC直转成功也记录输出路径（作用/目的：批量预览可定位该结果）
                                continue
                    
                    # 生成输出路径
                    output_filename = os.path.splitext(os.path.basename(original_input_file))[0] + '.md'
                    output_path, conflict_reason = self._resolve_output_path_for_batch(output_folder, output_filename)
                    if not output_path:
                        skipped_conversions.append((original_input_file, conflict_reason or "已跳过"))
                        continue
                    # 2026-12-19 17:50 新增：R52第二批P1-9阶段一——覆盖策略下记录同名图片资源覆盖提示（不重复记录同一输出名）
                    if self._get_batch_overwrite_policy() == 'overwrite' and self._batch_images_conflict_for_stem(output_folder, os.path.splitext(output_filename)[0]):
                        _note_name = os.path.splitext(os.path.basename(output_path))[0]
                        if _note_name not in overwritten_images_notes:
                            overwritten_images_notes.append(_note_name)
                    document_mode = self._get_document_output_mode()
                    document_mode_exts = ['.pdf', '.docx', '.doc', '.ppt', '.pptx', '.html', '.htm', '.mhtml', '.mht']  # 2026-09-02 修改：补充旧版 .ppt，使其可用“保持版式”等模式
                    if document_mode != 'smart' and original_file_ext in document_mode_exts:
                        conversion_success = self._convert_document_by_mode(
                            original_input_file,
                            input_file,
                            output_path,
                            images_dir,
                            original_file_ext
                        )
                        if conversion_success:
                            if original_file_ext == '.ppt':
                                # 2026-12-19 15:40 新增：R52第二批P1-11——批量旧版.ppt非智能成功同样按PDF规则走统一收尾（作用/目的：与单文件及P0-1衔接一致）
                                self._finalize_conversion_output(
                                    original_input_file,
                                    input_file,
                                    output_path,
                                    images_dir,
                                    original_file_ext,
                                    extract_images=hasattr(self, 'batch_extract_images_var') and self.batch_extract_images_var.get(),
                                    embed_images=hasattr(self, 'embed_images_var') and self.embed_images_var.get(),
                                    page_snapshot_output=(document_mode == 'layout')
                                )
                            successful_conversions += 1
                            last_success_output_path = output_path  # 2026-12-19 16:20 修改：R51第一批P1-10——非智能模式批量成功也记录输出路径（作用：批量结束可刷新预览；目的：所有成功分支预览行为一致）
                            continue
                        if document_mode == 'layout':
                            input_file = original_input_file
                        else:
                            # 2026-12-19 15:40 修改：R52第二批P1-11——批量非智能失败优先记录具体原因（如.ppt无Office/渲染失败），无则保留通用提示（作用/目的：失败原因明确可见）
                            fail_reason = getattr(self, '_last_mode_failure_reason', None) or "文档输出模式转换失败或未检测到可输出内容"
                            failed_conversions.append((original_input_file, fail_reason))
                            self.root.after(0, lambda f=original_input_file: self.pending_files_listbox.insert(tk.END, os.path.basename(f)))
                            continue
                    
                    # 转换标志
                    conversion_success = False
                    converted_as_scanned_pdf = False
                    self._last_pdf_smart_page_snapshot = False  # 2026-12-19 15:20 修改：R51第一批P0-1——每个文件开始前复位整页快照标记（作用：避免沿用上一文件状态；目的：收尾判断仅基于本文件实际转换方式）
                    
                    # 2026-12-20 13:40 新增：R64——Excel无pandas化（批量与单文件一致）：.xls首选xlrd直接生成Markdown表格；.xlsx首选AnyDoc；失败时继续走原有CLI/API/AnyDoc兜底
                    if original_file_ext == '.xls':
                        conversion_success = self._convert_xls_with_xlrd(original_input_file, output_path)
                    elif original_file_ext == '.xlsx':
                        conversion_success = self.convert_office_with_anydoc(original_input_file, output_path)
                    
                    if original_file_ext in ['.mhtml', '.mht', '.html', '.htm']:
                        conversion_success = self._convert_html_like_to_mixed_markdown(input_file, output_path, images_dir)
                        if not conversion_success:
                            conversion_success = self.convert_html_to_markdown(input_file, output_path)
                    else:
                        if original_file_ext == '.pdf':
                            pdf_mode = self._get_pdf_mode()
                            embed_images = hasattr(self, 'embed_images_var') and self.embed_images_var.get()

                            if pdf_mode == 'layout':
                                conversion_success = self._convert_pdf_pages_to_markdown(
                                    original_input_file,
                                    output_path,
                                    images_dir,
                                    embed_images=embed_images,
                                    image_prefix=os.path.splitext(os.path.basename(output_path))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——图片前缀按最终输出名派生
                                )
                                converted_as_scanned_pdf = conversion_success
                            elif pdf_mode == 'auto_scanned':
                                if self._is_scanned_pdf(original_input_file):
                                    conversion_success = self._convert_pdf_pages_to_markdown(
                                        original_input_file,
                                        output_path,
                                        images_dir,
                                        embed_images=embed_images,
                                        image_prefix=os.path.splitext(os.path.basename(output_path))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——图片前缀按最终输出名派生
                                    )
                                    converted_as_scanned_pdf = conversion_success
                            elif pdf_mode == 'normal':
                                # 2026-12-19 10:31 修改：R43第5项——批处理智能转换统一走_convert_pdf_smart_markdown路由（作用：与GUI共用同一套策略分支；目的：消除重复路由代码，避免两处行为不一致）
                                conversion_success = self._convert_pdf_smart_markdown(
                                    original_input_file,
                                    output_path,
                                    images_dir,
                                    image_prefix=os.path.splitext(os.path.basename(output_path))[0]  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——图片前缀按最终输出名派生
                                )
                        
                        # 2026-09-02 新增：PPT 智能（图文并存）增强（批量）——Office→PDF→复用 PDF 图文混排引擎
                        if not conversion_success and original_file_ext in ('.ppt', '.pptx'):
                            try:
                                if self._try_ppt_smart_via_pdf(original_file_ext, input_file, output_path, images_dir):
                                    conversion_success = True
                            except Exception:
                                conversion_success = False
                        if not conversion_success:
                            try:
                                cmd = ["markitdown", input_file, "-o", output_path]
                                
                                # 2026-12-19 01:16 修改：R32修复DOC原位图片——批量Office格式始终保留Base64数据（作用：不受“提取图片”勾选影响，避免0.1.10输出占位符；目的：保证批量图文并存/内嵌/仅原位时图片保留原位置）
                                if original_file_ext in ['.docx', '.doc', '.pptx']:
                                    cmd.append("--keep-data-uris")
                                    
                                print(f"执行命令: {' '.join(cmd)}")
                                process = None
                                try:
                                    process = subprocess.run(
                                        cmd,
                                        capture_output=True,
                                        text=True,
                                        timeout=_MARKITDOWN_CLI_TIMEOUT,
                                        creationflags=subprocess.CREATE_NO_WINDOW
                                    )
                                except FileNotFoundError:  # 2026-03-29 13:41:12 修改：markitdown命令不可用时自动API回退
                                    ok = self._convert_with_markitdown_api(input_file, output_path)
                                    if ok:
                                        class _Proc:
                                            returncode = 0
                                            stderr = ""
                                        process = _Proc()
                                    else:
                                        raise

                                # 2026-12-19 01:16 修改：R32修复DOC原位图片——批量Office格式CLI失败时先用API（放宽归档限制+保留Base64）重试（作用/目的：避免0.1.10 CLI归档限制失败后直接落入纯文本兜底丢图，保持与单文件一致）
                                if process.returncode != 0 and original_file_ext in ['.docx', '.doc', '.pptx']:
                                    if self._convert_with_markitdown_api(input_file, output_path):
                                        class _Proc:
                                            returncode = 0
                                            stderr = ""
                                        process = _Proc()

                                if process.returncode == 0:
                                    # 2026-12-19 00:25 修改：批量smart模式图片CLI输出为空时回退OCR（作用：调用_ocr_image_bytes写入识别文本；目的：补齐MarkItDown空结果）
                                    if original_file_ext in _IMAGE_FILE_EXTENSIONS:
                                        try:
                                            if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
                                                self._fallback_image_ocr_markdown(input_file, output_path)
                                        except OSError:
                                            pass
                                    conversion_success = True
                                else:
                                    print(f"MarkItDown转换失败，错误: {process.stderr}")
                            except Exception as e:
                                print(f"MarkItDown转换异常: {str(e)}")
                    
                    # 如果常规转换失败，尝试备用方法
                    if not conversion_success:
                        if original_file_ext in ['.docx', '.doc']:
                            conversion_success = self.convert_word_to_markdown(input_file, output_path)
                        elif original_file_ext == '.pdf':
                            conversion_success = self.convert_pdf_to_markdown(input_file, output_path)
                        elif original_file_ext in ['.html', '.htm', '.mhtml', '.mht']:
                            conversion_success = self._convert_html_like_to_mixed_markdown(input_file, output_path, images_dir)
                            if not conversion_success:
                                conversion_success = self.convert_html_to_markdown(input_file, output_path)
                    
                    # AnyDoc 兜底：以上所有方法均失败时，对 Office 格式启用 AnyDoc（新增处理方法）
                    if not conversion_success and original_file_ext in ['.doc', '.docx', '.ppt', '.pptx', '.xls', '.xlsx']:
                        conversion_success = self.convert_office_with_anydoc(original_input_file, output_path)
                    
                    # 如果最终转换成功
                    if conversion_success:
                        # 2026-12-19 15:20 修改：R51第一批P0-1——批量成功改走单/批统一收尾管线（作用：PDF布局/扫描件及visual/hybrid整页快照不再重复抽取附图，HTML支持提取+内嵌并存；目的：与单文件收尾规则完全一致，避免两处漂移）
                        self._finalize_conversion_output(
                            original_input_file,
                            input_file,
                            output_path,
                            images_dir,
                            original_file_ext,
                            extract_images=hasattr(self, 'batch_extract_images_var') and self.batch_extract_images_var.get(),
                            embed_images=hasattr(self, 'embed_images_var') and self.embed_images_var.get(),
                            page_snapshot_output=(original_file_ext == '.pdf' and (converted_as_scanned_pdf or bool(getattr(self, '_last_pdf_smart_page_snapshot', False))))
                        )
                        
                        successful_conversions += 1
                        last_success_output_path = output_path  # 2026-12-19 16:00 修改：R51第一批P1-10——记录最近成功输出路径（作用/目的：同上）
                    else:
                        # 2026-12-19 14:48 修改：R51第一批P0-3——失败列表统一使用源文件名（作用：避免MHTML/DOC临时转换文件路径泄漏到失败提示/清单；目的：结果准确指向用户原始文件）
                        fail_reason = "所有转换方法均失败"
                        if original_file_ext == '.xls':  # 2026-12-20 13:40 修改：R64——.xls所有引擎均失败时失败原因提示另存为.xlsx
                            fail_reason = "所有转换方法均失败（旧版 .xls 请先用 Excel/WPS 另存为 .xlsx 后再转换）"
                        failed_conversions.append((original_input_file, fail_reason))
                        self.root.after(0, lambda f=original_input_file: self.pending_files_listbox.insert(tk.END, os.path.basename(f)))
                    
                except Exception as e:
                    # 2026-12-19 14:48 修改：R51第一批P0-3——异常分支统一记录/显示源文件名（作用：input_file可能已被替换为临时文件，用original_input_file兜底；目的：失败提示与待处理清单显示原始输入文件）
                    source_input_file = locals().get('original_input_file', input_file)
                    print(f"转换 {source_input_file} 出错: {str(e)}")
                    failed_conversions.append((source_input_file, str(e)))
                    self.root.after(0, lambda f=source_input_file: self.pending_files_listbox.insert(tk.END, os.path.basename(f)))
                finally:
                    # 2026-12-19 15:40 新增：R52第二批P1-11——汇总本文件产生的过程提示（作用/目的：批量全部成功/部分失败时结果消息均可见静默回退提示；失败原因已在失败列表的不重复记录）
                    try:
                        _file_name = os.path.basename(original_input_file)
                        _mode_fail = getattr(self, '_last_mode_failure_reason', None)
                        for _notice in self._get_conversion_notices():
                            if _mode_fail and _notice == _mode_fail:
                                continue
                            _entry = f"{_file_name}: {_notice}"
                            if _entry not in conversion_notices:
                                conversion_notices.append(_entry)
                    except Exception:
                        pass
            
            # 更新最终进度和状态
            self._update_ui(progress=100, is_batch=True)
            
            # 2026-12-19 16:02 修改：R51第一批P1-10——批量有成功文件时记录最近成功输出并刷新预览；全部失败时保留既有预览并在结果弹窗明确提示
            if successful_conversions > 0 and last_success_output_path:
                self.last_output_path = last_success_output_path
                self.root.after(0, self.preview_markdown)
            
            # 生成结果消息
            if failed_conversions or skipped_conversions:
                failed_msg = "\n".join([f"{os.path.basename(f)}: {err}" for f, err in failed_conversions])
                skipped_msg = "\n".join([f"{os.path.basename(f)}: {err}" for f, err in skipped_conversions])
                # 2026-12-19 17:40 修改：R52第二批P0-2——用户取消导致跳过时状态明确标注“已取消批量转换”及已完成数量（作用/目的：结果状态与弹窗一致，5秒后可复位）
                cancelled_skipped = any(err == '用户已取消转换' for _f, err in skipped_conversions)
                if cancelled_skipped:
                    self._update_ui(status=f'已取消批量转换：已完成 {successful_conversions}/{total_files}', is_batch=True)
                else:
                    self._update_ui(status=f'完成 {successful_conversions}/{total_files} 个文件转换', is_batch=True)
                preview_note = '' if successful_conversions > 0 else '\n\n未生成新的转换结果，预览窗口保留原有内容。'
                # 2026-12-19 17:50 新增：R52第二批P1-9阶段一——批量结果明确提示图片覆盖及旧图不自动删除
                overwrite_note = ''
                if overwritten_images_notes:
                    overwrite_note = '\n\n图片覆盖提示:\n' + '\n'.join(
                        f'{n}: 同名输出已存在，已按“覆盖”策略处理，同名图片资源将被覆盖；旧 images 中未被新结果引用的图片不会自动删除。'
                        for n in overwritten_images_notes
                    )
                # 2026-12-19 15:40 新增：R52第二批P1-11——批量结果附过程提示（作用/目的：静默回退提示可见且不弹窗阻塞）
                notices_note = ''
                if conversion_notices:
                    notices_note = '\n\n过程提示:\n' + '\n'.join(conversion_notices)
                result_warning_msg = (
                    f'成功转换: {successful_conversions}/{total_files}\n\n'
                    f'失败文件:\n{failed_msg}\n\n'
                    f'跳过文件:\n{skipped_msg}'
                    + preview_note + overwrite_note + notices_note
                )
                self.root.after(0, lambda m=result_warning_msg: messagebox.showwarning('批量转换结果', m))
            else:
                self._update_ui(status=f'成功完成所有 {total_files} 个文件转换', is_batch=True)
                # 2026-12-19 17:50 新增：R52第二批P1-9阶段一——全部成功但存在图片覆盖时同样在结果中提示
                overwrite_note = ''
                if overwritten_images_notes:
                    overwrite_note = '\n\n图片覆盖提示:\n' + '\n'.join(
                        f'{n}: 同名输出已存在，已按“覆盖”策略处理，同名图片资源将被覆盖；旧 images 中未被新结果引用的图片不会自动删除。'
                        for n in overwritten_images_notes
                    )
                # 2026-12-19 15:40 新增：R52第二批P1-11——全部成功时同样附过程提示（作用/目的：静默回退提示可见）
                notices_note = ''
                if conversion_notices:
                    notices_note = '\n\n过程提示:\n' + '\n'.join(conversion_notices)
                success_msg = f'所有 {total_files} 个文件已成功转换到:\n{output_folder}' + overwrite_note + notices_note
                self.root.after(0, lambda m=success_msg: messagebox.showinfo('成功', m))
                
                # 自动打开输出文件夹
                # 2026-12-19 17:10 修改：R52第二批P1-13——自动打开目录判断改用启动快照（作用：worker不读Tk变量；目的：线程隔离）
                if 'batch_auto_open_folder_var' in snapshot:
                    auto_open_folder = bool(snapshot.get('batch_auto_open_folder_var'))
                else:
                    auto_open_folder = bool(hasattr(self, 'batch_auto_open_folder_var') and self.batch_auto_open_folder_var.get())
                if auto_open_folder:
                    self.root.after(0, lambda: self.open_output_folder(output_folder))
        
        except Exception as e:
            self._update_ui(status=f"批量转换出错: {str(e)}", is_batch=True)
            try:
                self.root.after(0, lambda: messagebox.showerror('错误', f'批量转换过程中出错:\n{str(e)}'))
            except Exception:
                pass
        
        finally:
            # 2026-12-19 17:10 修改：R52第二批P0-2/P1-13——统一收尾改由主线程完成（作用：还原快照代理、复位互斥/音频确认/控件/进度并清理临时资源；目的：消除worker直接操作Tk和共享状态）
            self._finish_conversion_task(task_id=task_id, is_batch=True)

    def convert_doc_directly(self, input_file, output_path):
        """直接将DOC转换为Markdown，不经过DOCX中间格式（output_path由调用方按批量命名策略解析后传入）"""
        try:
            # 2026-12-18 21:18 修改：B6——输出路径改由调用方传入已解析好的output_path，不再自行按原名拼接
            # 尝试使用pandoc进行转换
            try:
                self._update_ui(status='尝试使用pandoc转换...')
                
                cmd = ["pandoc", input_file, "-o", output_path]
                process = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                
                if process.returncode == 0:
                    return output_path
            except:
                pass
            
            # 如果pandoc失败，尝试使用其他方法
            try:
                import textract
                text = textract.process(input_file).decode('utf-8')
                
                # 简单格式化文本
                with open(output_path, 'w', encoding='utf-8') as f:
                    f.write(text)
                
                return output_path
            except:
                pass
            
            return None
        except Exception as e:
            print(f"直接转换DOC失败: {str(e)}")
            return None

    def convert_office_with_anydoc(self, input_file, output_path):
        """AnyDoc 兜底：在其他方法均失败后，用 AnyDoc 将 Office 文档转换为 Markdown（新增处理方法，不改原有逻辑）"""
        try:
            import anydoc
        except Exception:
            return False
        try:
            markdown = anydoc.to_markdown(input_file)
            if not markdown or not str(markdown).strip():
                return False
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(str(markdown))
            return True
        except Exception as e:
            print(f"AnyDoc兜底转换失败: {str(e)}")
            return False

    def _convert_xls_with_xlrd(self, input_file, output_path):  # 2026-12-20 13:40 新增：R64——Excel无pandas化（混合方案首选）：用xlrd直接读取.xls并生成Markdown表格（不依赖pandas）
        """用 xlrd 直接读取 .xls 并生成 GFM Markdown 表格；成功返回 True，失败返回 False 由调用方走兜底提示"""
        try:
            import xlrd
        except Exception as e:
            print(f"xlrd 不可用，跳过 .xls 直接转换: {e}")
            return False
        try:
            try:
                book = xlrd.open_workbook(input_file, formatting_info=True)  # 作用：读取合并单元格信息；目的：准确还原表格结构
            except Exception:
                book = xlrd.open_workbook(input_file)  # 个别旧版BIFF/特殊文件不支持formatting_info时降级读取，仍可转换
        except Exception as e:
            print(f"xlrd 打开 .xls 失败: {e}")
            return False

        def _escape_cell(value):  # 转义Markdown表格特殊字符（竖线/反斜杠/换行）
            text = str(value).replace('\\', '\\\\').replace('|', '\\|')
            return text.replace('\r\n', '<br>').replace('\r', '<br>').replace('\n', '<br>').strip()

        def _format_cell(sheet, row, col):  # 按xlrd单元格类型格式化：空/文本/数字/日期/布尔/错误
            cell_type = sheet.cell_type(row, col)
            value = sheet.cell_value(row, col)
            if cell_type in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                return ''
            if cell_type == xlrd.XL_CELL_NUMBER:
                try:
                    number = float(value)
                    if number.is_integer():
                        return str(int(number))
                    return format(number, '.15g')
                except Exception:
                    return _escape_cell(value)
            if cell_type == xlrd.XL_CELL_DATE:
                try:
                    dt = xlrd.xldate_as_datetime(value, book.datemode)
                    if dt.hour == 0 and dt.minute == 0 and dt.second == 0 and dt.microsecond == 0:
                        return dt.strftime('%Y-%m-%d')
                    return dt.strftime('%Y-%m-%d %H:%M:%S')
                except Exception:
                    return _escape_cell(value)
            if cell_type == xlrd.XL_CELL_BOOLEAN:
                return 'TRUE' if value else 'FALSE'
            if cell_type == xlrd.XL_CELL_ERROR:
                try:
                    return str(xlrd.error_text_from_code.get(int(value), f'#ERROR({value})'))
                except Exception:
                    return f'#ERROR({value})'
            return _escape_cell(value)

        try:
            parts = []
            for sheet in book.sheets():
                sheet_name = _escape_cell(sheet.name or '').strip() or 'Sheet'
                last_row = -1
                last_col = -1
                for r in range(sheet.nrows):
                    for c in range(sheet.ncols):
                        if sheet.cell_type(r, c) not in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                            last_row = max(last_row, r)
                            last_col = max(last_col, c)
                if last_row < 0 or last_col < 0:
                    parts.append(f"## {sheet_name}\n\n（空工作表）")
                    continue
                first_row = 0
                for r in range(last_row + 1):  # 跳过表格开头空行，首个非空行作为Markdown表头
                    if any(sheet.cell_type(r, c) not in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) for c in range(last_col + 1)):
                        first_row = r
                        break
                table_rows = []
                for r in range(first_row, last_row + 1):
                    table_rows.append([_format_cell(sheet, r, c) for c in range(last_col + 1)])
                width = max(len(row) for row in table_rows) if table_rows else 0
                if width <= 0:
                    parts.append(f"## {sheet_name}\n\n（空工作表）")
                    continue

                def _pad(row, width=width):
                    return row + [''] * (width - len(row))

                lines = [
                    f"## {sheet_name}",
                    '',
                    '| ' + ' | '.join(_pad(table_rows[0])) + ' |',
                    '| ' + ' | '.join(['---'] * width) + ' |',
                ]
                for row in table_rows[1:]:
                    lines.append('| ' + ' | '.join(_pad(row)) + ' |')
                parts.append('\n'.join(lines))
            markdown = '\n\n'.join(parts).strip()
            if not markdown:
                return False
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(markdown + '\n')
            return True
        except Exception as e:
            print(f"xlrd 转换 .xls 失败: {e}")
            return False

    def convert_word_to_markdown(self, input_file, output_path):
        """Word到Markdown的备用转换方法"""
        try:
            # 尝试使用pandoc
            try:
                cmd = ["pandoc", input_file, "-o", output_path]
                process = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                
                if process.returncode == 0:
                    return True
            except:
                pass
            
            # 尝试使用python-docx和markdown库
            try:
                import docx
                from docx.shared import Pt
                
                # 读取Word文档
                doc = docx.Document(input_file)
                
                # 提取文本并转换为Markdown
                markdown_text = ""
                
                # 处理段落
                for para in doc.paragraphs:
                    if not para.text.strip():
                        continue
                    
                    # 检查段落样式
                    style = para.style.name.lower()
                    text = para.text.strip()
                    
                    # 标题处理
                    if 'heading' in style:
                        heading_level = int(style[-1]) if style[-1].isdigit() else 1
                        markdown_text += '#' * heading_level + ' ' + text + '\n\n'
                    else:
                        # 检查是否有粗体、斜体等格式
                        formatted_text = ""
                        for run in para.runs:
                            run_text = run.text
                            if run.bold and run.italic:
                                formatted_text += f"***{run_text}***"
                            elif run.bold:
                                formatted_text += f"**{run_text}**"
                            elif run.italic:
                                formatted_text += f"*{run_text}*"
                            else:
                                formatted_text += run_text
                        
                        markdown_text += formatted_text + '\n\n'
                
                # 保存Markdown文件
                with open(output_path, 'w', encoding='utf-8') as f:
                    f.write(markdown_text)
                
                return True
            except Exception as e:
                print(f"python-docx转换失败: {str(e)}")
            
            return False
        except Exception as e:
            print(f"Word备用转换失败: {str(e)}")
            return False

    def convert_pdf_to_markdown(self, input_file, output_path):
        """PDF到Markdown的备用转换方法"""
        try:
            images_dir = os.path.join(os.path.dirname(output_path), "images")
            if self._convert_pdf_to_mixed_markdown(input_file, output_path, images_dir, image_prefix=os.path.splitext(os.path.basename(output_path))[0]):  # 2026-12-19 17:45 修改：R52第二批P1-9阶段二——备用PDF转换图片前缀按最终输出名派生
                return True
            # 尝试使用pandoc
            try:
                cmd = ["pandoc", input_file, "-o", output_path]
                process = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                
                if process.returncode == 0:
                    return True
            except:
                pass
            
            sections = self._extract_pdf_text_sections(input_file)
            if sections:
                return self._write_markdown_sections(output_path, sections)
            return False
        except Exception as e:
            print(f"PDF备用转换失败: {str(e)}")
            return False

    # 【逻辑锁定】PDF 处理模块·D 簇成员（pdf-inspector 引擎转换），未经专门批准禁止修改（见 A 簇头部锁定说明）。
    def _convert_pdf_with_pdfinspector(self, input_file, output_path, force=False):
        """pdf-inspector 兜底：将文本型 PDF 转换为 Markdown（新增处理方法，不改原有逻辑）
        
        规则（仅作用于智能转换 normal 模式）：
        - try: import pdf_inspector，失败则回退返回 False
        - force=False（自动模式）：detect_pdf() 分类，仅 text_based → 用 pdf-inspector 输出 Markdown；否则回退返回 False
        - force=True（pdf-inspector优先模式）：不预判类型，直接尝试 pdf-inspector 输出
        - pdf-inspector 未安装或转换失败时返回 False，由调用方回退现有图文混排路径
        """
        try:
            import pdf_inspector
        except Exception:
            return False
        
        try:
            if not force:
                # 快速分类：仅 text_based 使用 pdf-inspector，其余回退现有路径
                try:
                    detection = pdf_inspector.detect_pdf(input_file)
                    pdf_type = getattr(detection, 'pdf_type', None)
                except Exception:
                    return False
                if pdf_type != 'text_based':
                    return False
                # 2026-12-19 10:31 修改：R43第5项（经用户批准）——自动模式增加含显著栅格图片守卫（作用：分类为text_based但含显著图片时不走pdf-inspector；目的：避免纯文本引擎丢弃图片，转由几何图文混排原位保留图片）
                if self._pdf_has_significant_raster_images(input_file):
                    return False
            
            result = pdf_inspector.process_pdf(input_file)
            markdown = getattr(result, 'markdown', None)
            if not markdown or not str(markdown).strip():
                return False
            
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(str(markdown))
            return True
        except Exception as e:
            print(f"pdf-inspector转换失败: {str(e)}")
            return False

    def convert_html_to_markdown(self, input_file, output_path):
        """HTML到Markdown的备用转换方法"""
        try:
            # 1. 优先尝试使用 markitdown 命令行工具
            try:
                cmd = ["markitdown", input_file, "-o", output_path]
                # 添加 --keep-data-uris 选项以保留base64图片
                cmd.append("--keep-data-uris")
                try:
                    process = subprocess.run(
                        cmd,
                        capture_output=True,
                        text=True,
                        timeout=60,
                        creationflags=subprocess.CREATE_NO_WINDOW
                    )
                except FileNotFoundError:
                    process = None
                    ok = self._convert_with_markitdown_api(input_file, output_path)
                    if ok and os.path.exists(output_path):
                        if os.path.getsize(output_path) > 0:
                            return True
                if process is not None and process.returncode == 0 and os.path.exists(output_path):
                    # 检查是否真的有内容（排除空文件）
                    if os.path.getsize(output_path) > 0:
                        return True
            except:
                pass

            # 2. 尝试使用 pandoc
            try:
                cmd = ["pandoc", input_file, "-o", output_path]
                process = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                if process.returncode == 0:
                    return True
            except:
                pass
            
            # 3. 尝试使用 html2text
            try:
                import html2text
                with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
                    html_content = f.read()
                
                converter = html2text.HTML2Text()
                converter.ignore_links = False
                converter.ignore_images = False
                converter.body_width = 0 # 不换行
                markdown_text = converter.handle(html_content)
                
                if markdown_text.strip():
                    with open(output_path, 'w', encoding='utf-8') as f:
                        f.write(markdown_text)
                    return True
            except:
                pass

            # 4. 尝试使用 BeautifulSoup (增强版，包含图片提取)
            try:
                from bs4 import BeautifulSoup
                with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
                    html_content = f.read()
                
                soup = BeautifulSoup(html_content, 'html.parser')
                
                # 简单提取内容并尝试保留图片
                parts = []
                
                # 处理所有主要标签
                for tag in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'ul', 'ol', 'img']):
                    if tag.name.startswith('h'):
                        level = int(tag.name[1])
                        parts.append('#' * level + ' ' + tag.get_text().strip())
                    elif tag.name == 'p':
                        parts.append(tag.get_text().strip())
                    elif tag.name in ['ul', 'ol']:
                        for li in tag.find_all('li'):
                            prefix = '* ' if tag.name == 'ul' else '1. '
                            parts.append(prefix + li.get_text().strip())
                    elif tag.name == 'img':
                        src = tag.get('src', '')
                        alt = tag.get('alt', 'image')
                        if src:
                            parts.append(f'![{alt}]({src})')
                
                markdown_text = "\n\n".join(parts)
                if markdown_text.strip():
                    with open(output_path, 'w', encoding='utf-8') as f:
                        f.write(markdown_text)
                    return True
            except:
                pass
            
            return False
        except Exception as e:
            print(f"HTML综合转换失败: {str(e)}")
            return False


    # 20250325新增def __del__(self)，功能是资源清理改进
    def __del__(self):
        """确保程序退出时清理资源"""
        # 2026-12-18 21:09 修改：B17——复用统一清理入口（作用：同时清理已登记临时文件与临时目录；目的：避免资源残留）
        try:
            self._cleanup_temp_resources()
        except Exception as e:
            print(f"清理资源时出错: {e}")

    # 20250325新增def __del__(self)结束

def main():
    root = tk.Tk()
    app = MarkItDownApp(root)
    root.mainloop()

if __name__ == '__main__':
    main()
