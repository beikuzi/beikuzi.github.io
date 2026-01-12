#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
统一工具面板 - 整合 Word转MD、音乐处理、文章部署功能

功能：
    - Word 文档转 Markdown（支持 WebP 图片转换）
    - 音乐文件处理（格式转换、封面提取）
    - 文章部署（合并发布到 assets）
    - 一键操作（Word → MD → 部署）

配置文件：
    - .config/word_2_md.json    - Word转MD配置
    - .config/music_convert.json - 音乐转换配置
    - .config/deploy.json       - 部署配置
"""

import os
import sys
import json
import time
import shutil
import threading
from pathlib import Path
from typing import Optional, Dict, Callable

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QGroupBox, QLabel, QPushButton, QLineEdit, QTextEdit,
    QCheckBox, QSpinBox, QFileDialog, QMessageBox, QProgressBar,
    QFormLayout, QFrame, QScrollArea
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont


# ==================== 路径工具 ====================

def get_base_dir() -> Path:
    """获取程序基础目录（兼容打包环境）"""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent


def get_config_dir() -> Path:
    """获取配置目录"""
    return get_base_dir() / '.config'


# ==================== 配置管理 ====================

class ConfigManager:
    """统一配置管理器"""
    
    DEFAULT_WORD2MD = {
        "input_dir": "article/word",
        "output_dir": "article/md",
        "images_dir": "article/images",
        "output_format": "markdown",
        "file_patterns": ["*.docx"],
        "extract_images": True,
        "include_metadata": True,
        "preserve_line_breaks": True,
        "use_code_block": True,
        "code_language": "",
        "force_convert": False,
        "recursive_search": False,
        "remove_image_attrs": True,
        "convert_to_webp": True,
        "webp_quality": 85,
        "delete_original_images": True
    }
    
    DEFAULT_MUSIC = {
        "base_dir": ".",
        "src": "assets/music",
        "out_audio": "assets/music_m4a",
        "out_cover": "assets/music_covers"
    }
    
    DEFAULT_DEPLOY = {
        "input_md": "article/md",
        "input_mod": "article/md_mod",
        "input_images": "article/images",
        "output": "assets/articles",
        "docs_src": "docs",
        "docs_dest": "assets/docs",
        "clean_before_deploy": False,
        "sync_docs": True
    }
    
    def __init__(self):
        self.config_dir = get_config_dir()
        self.config_dir.mkdir(parents=True, exist_ok=True)
    
    def _load_config(self, filename: str, defaults: dict) -> dict:
        """加载配置文件"""
        config_path = self.config_dir / filename
        config = defaults.copy()
        
        if config_path.exists():
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                    config.update(loaded)
            except Exception as e:
                print(f"加载配置失败 {filename}: {e}")
        else:
            self._save_config(filename, config)
        
        return config
    
    def _save_config(self, filename: str, config: dict):
        """保存配置文件"""
        config_path = self.config_dir / filename
        try:
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"保存配置失败 {filename}: {e}")
    
    def load_word2md(self) -> dict:
        return self._load_config('word_2_md.json', self.DEFAULT_WORD2MD)
    
    def save_word2md(self, config: dict):
        self._save_config('word_2_md.json', config)
    
    def load_music(self) -> dict:
        return self._load_config('music_convert.json', self.DEFAULT_MUSIC)
    
    def save_music(self, config: dict):
        self._save_config('music_convert.json', config)
    
    def load_deploy(self) -> dict:
        return self._load_config('deploy.json', self.DEFAULT_DEPLOY)
    
    def save_deploy(self, config: dict):
        self._save_config('deploy.json', config)


# ==================== 工作线程 ====================

class WorkerThread(QThread):
    """通用工作线程"""
    log_signal = pyqtSignal(str)
    progress_signal = pyqtSignal(int)
    finished_signal = pyqtSignal(bool, str)
    
    def __init__(self, task_func: Callable, *args, **kwargs):
        super().__init__()
        self.task_func = task_func
        self.args = args
        self.kwargs = kwargs
        self.kwargs['log_callback'] = self.log
        self.kwargs['progress_callback'] = self.progress
    
    def log(self, message: str):
        self.log_signal.emit(message)
    
    def progress(self, value: int):
        self.progress_signal.emit(value)
    
    def run(self):
        try:
            result = self.task_func(*self.args, **self.kwargs)
            self.finished_signal.emit(True, "任务完成")
        except Exception as e:
            self.finished_signal.emit(False, str(e))


# ==================== Word转MD任务 ====================

def find_pandoc() -> Optional[str]:
    """查找 pandoc 可执行文件"""
    base_dir = get_base_dir()
    
    # 查找顺序
    search_paths = [
        base_dir / 'pandoc.exe',                    # exe 旁边
        base_dir / 'word_2_md' / 'pandoc.exe',      # word_2_md 子目录
        base_dir / 'pandoc' / 'pandoc.exe',         # pandoc 子目录
    ]
    
    # 如果是打包环境，也检查 _MEIPASS
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        search_paths.insert(0, Path(sys._MEIPASS) / 'pandoc.exe')
    
    for path in search_paths:
        if path.exists():
            return str(path)
    
    return None


def task_word2md(config: dict, log_callback: Callable, progress_callback: Callable):
    """Word转MD任务"""
    base_dir = get_base_dir()
    
    # 导入转换模块
    word2md_dir = base_dir / 'word_2_md'
    if str(word2md_dir) not in sys.path:
        sys.path.insert(0, str(word2md_dir))
    
    from pandoc_converter import convert_document, detect_format, list_supported_formats
    
    # 检查 pandoc（使用我们自己的查找函数）
    PANDOC_PATH = find_pandoc()
    if not PANDOC_PATH:
        raise FileNotFoundError("未找到 pandoc，请将 pandoc.exe 放在程序同目录下")
    
    log_callback(f"✓ 找到 pandoc: {PANDOC_PATH}")
    
    # 解析路径
    input_dir = Path(config["input_dir"])
    if not input_dir.is_absolute():
        input_dir = base_dir / input_dir
    
    output_dir = Path(config["output_dir"])
    if not output_dir.is_absolute():
        output_dir = base_dir / output_dir
    
    if not input_dir.exists():
        raise FileNotFoundError(f"输入目录不存在: {input_dir}")
    
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # 收集文件
    import glob
    import fnmatch
    
    all_files = []
    for pattern in config["file_patterns"]:
        if config["recursive_search"]:
            for root, dirs, files in os.walk(input_dir):
                for file in files:
                    if fnmatch.fnmatch(file, pattern):
                        all_files.append(os.path.join(root, file))
        else:
            pattern_files = glob.glob(str(input_dir / pattern))
            all_files.extend([f for f in pattern_files if os.path.isfile(f)])
    
    all_files = list(set(all_files))
    total = len(all_files)
    
    if total == 0:
        log_callback(f"✗ 未找到匹配的文件")
        return
    
    # 解析图片目录（直接使用配置中的绝对路径）
    images_dir = config.get("images_dir", "")
    if images_dir and not Path(images_dir).is_absolute():
        images_dir = str(base_dir / images_dir)
    
    log_callback(f"\n找到 {total} 个文件待转换")
    log_callback(f"输入目录: {input_dir}")
    log_callback(f"输出目录: {output_dir}")
    if images_dir:
        log_callback(f"图片目录: {images_dir}")
    
    if config.get("convert_to_webp"):
        log_callback(f"WebP 转换: 启用 (质量: {config.get('webp_quality', 85)})")
    
    log_callback("\n" + "=" * 50)
    
    success_count = 0
    fail_count = 0
    
    for i, file_path in enumerate(all_files):
        file_name = os.path.basename(file_path)
        log_callback(f"\n[{i+1}/{total}] 处理: {file_name}")
        
        try:
            doc_name = os.path.splitext(file_name)[0]
            output_file = str(output_dir / f"{doc_name}.md")
            
            result = convert_document(
                file_path,
                output_file,
                config["output_format"],
                config["extract_images"],
                config["include_metadata"],
                config["preserve_line_breaks"],
                None,  # 自动检测格式
                config["use_code_block"],
                config["code_language"],
                config["remove_image_attrs"],
                config.get("convert_to_webp", True),
                config.get("webp_quality", 85),
                config.get("delete_original_images", True),
                images_dir if images_dir else None
            )
            
            if result:
                success_count += 1
                log_callback(f"  ✓ 转换成功: {doc_name}.md")
            else:
                fail_count += 1
                log_callback(f"  ✗ 转换失败")
        except Exception as e:
            fail_count += 1
            log_callback(f"  ✗ 错误: {str(e)}")
        
        progress_callback(int((i + 1) / total * 100))
    
    log_callback(f"\n" + "=" * 50)
    log_callback(f"转换完成! 成功: {success_count}, 失败: {fail_count}")


# ==================== 音乐处理任务 ====================

def find_ffmpeg() -> Optional[str]:
    """查找 ffmpeg 可执行文件"""
    import subprocess
    SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
    
    base_dir = get_base_dir()
    
    # 查找顺序
    search_paths = [
        base_dir / 'ffmpeg.exe',                    # exe 旁边
        base_dir / 'music_depart' / 'ffmpeg.exe',   # music_depart 子目录
    ]
    
    # 如果是打包环境，也检查 _MEIPASS
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        search_paths.insert(0, Path(sys._MEIPASS) / 'ffmpeg.exe')
    
    for path in search_paths:
        if path.exists():
            return str(path)
    
    # 尝试系统 PATH
    for name in ['ffmpeg', 'ffmpeg.exe']:
        try:
            p = subprocess.run([name, '-version'], stdout=subprocess.PIPE, 
                             stderr=subprocess.PIPE, creationflags=SUBPROCESS_FLAGS)
            if p.returncode == 0:
                return name
        except Exception:
            pass
    
    return None


def task_music(config: dict, log_callback: Callable, progress_callback: Callable):
    """音乐处理任务"""
    base_dir = get_base_dir()
    
    # 导入音乐处理模块
    music_dir = base_dir / 'music_depart'
    if str(music_dir) not in sys.path:
        sys.path.insert(0, str(music_dir))
    
    from music_batch import extract_cover_ffmpeg, extract_cover_mutagen
    
    # 检查 ffmpeg（使用我们自己的查找函数）
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise FileNotFoundError("未找到 ffmpeg，请将 ffmpeg.exe 放在程序同目录下")
    
    log_callback(f"✓ 找到 ffmpeg: {ffmpeg}")
    
    # 解析路径
    base = Path(config.get("base_dir", "."))
    if base == Path("."):
        base = base_dir
    elif not base.is_absolute():
        base = base_dir / base
    
    src_dir = base / config.get("src", "music")
    out_audio_dir = base / config.get("out_audio", "music_m4a")
    out_cover_dir = base / config.get("out_cover", "music_covers")
    
    if not src_dir.exists():
        raise FileNotFoundError(f"源目录不存在: {src_dir}")
    
    out_audio_dir.mkdir(parents=True, exist_ok=True)
    out_cover_dir.mkdir(parents=True, exist_ok=True)
    
    log_callback(f"源目录: {src_dir}")
    log_callback(f"音频输出: {out_audio_dir}")
    log_callback(f"封面输出: {out_cover_dir}")
    
    # 收集音频文件
    exts = {'.mp3', '.m4a', '.ogg', '.wav', '.flac'}
    files = [p for p in sorted(src_dir.glob('*')) if p.is_file() and p.suffix.lower() in exts]
    total = len(files)
    
    if total == 0:
        log_callback(f"未找到音频文件")
        return
    
    log_callback(f"\n找到 {total} 个音频文件")
    log_callback("=" * 50)
    
    ok_audio = 0
    ok_cover = 0
    
    for i, src in enumerate(files):
        log_callback(f"\n[{i+1}/{total}] 处理: {src.name}")
        
        # 转换音频
        out_m4a = out_audio_dir / f"{src.stem}.m4a"
        if not out_m4a.exists():
            if src.suffix.lower() == '.m4a':
                cmd = [ffmpeg, '-y', '-i', str(src), '-vn', '-c:a', 'copy', '-movflags', '+faststart', str(out_m4a)]
            else:
                cmd = [ffmpeg, '-y', '-i', str(src), '-vn', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(out_m4a)]
            
            import subprocess
            SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
            result = subprocess.run(cmd, capture_output=True, creationflags=SUBPROCESS_FLAGS)
            
            if result.returncode == 0 and out_m4a.exists():
                ok_audio += 1
                log_callback(f"  ✓ 音频: {out_m4a.name}")
            else:
                log_callback(f"  ✗ 音频转换失败")
        else:
            ok_audio += 1
            log_callback(f"  - 音频已存在: {out_m4a.name}")
        
        # 提取封面
        cover_webp = out_cover_dir / f"{src.stem}.webp"
        if not cover_webp.exists():
            if extract_cover_ffmpeg(ffmpeg, src, cover_webp):
                ok_cover += 1
                log_callback(f"  ✓ 封面: {cover_webp.name}")
            elif extract_cover_mutagen(ffmpeg, src, cover_webp):
                ok_cover += 1
                log_callback(f"  ✓ 封面: {cover_webp.name}")
            else:
                log_callback(f"  ✗ 封面提取失败")
        else:
            ok_cover += 1
            log_callback(f"  - 封面已存在: {cover_webp.name}")
        
        progress_callback(int((i + 1) / total * 100))
    
    log_callback(f"\n" + "=" * 50)
    log_callback(f"处理完成! 音频: {ok_audio}/{total}, 封面: {ok_cover}/{total}")


# ==================== 文章部署任务 ====================

def task_deploy(config: dict, log_callback: Callable, progress_callback: Callable):
    """文章部署任务"""
    base_dir = get_base_dir()
    
    # 解析路径
    input_md = base_dir / config.get("input_md", "article/md")
    input_mod = base_dir / config.get("input_mod", "article/md_mod")
    input_images = base_dir / config.get("input_images", "article/images")
    output = base_dir / config.get("output", "assets/articles")
    docs_src = base_dir / config.get("docs_src", "docs")
    docs_dest = base_dir / config.get("docs_dest", "assets/docs")
    
    clean = config.get("clean_before_deploy", False)
    sync_docs = config.get("sync_docs", True)
    
    if not input_md.exists():
        raise FileNotFoundError(f"输入目录不存在: {input_md}")
    
    log_callback(f"MD 源目录: {input_md}")
    log_callback(f"修改目录: {input_mod}")
    log_callback(f"图片目录: {input_images}")
    log_callback(f"输出目录: {output}")
    
    # 清空输出目录
    if clean and output.exists():
        log_callback(f"\n🗑️ 清空输出目录...")
        shutil.rmtree(output)
    
    output.mkdir(parents=True, exist_ok=True)
    
    stats = {"md_copied": 0, "md_overwritten": 0, "images_copied": 0}
    
    # 1. 复制 MD 文件到 md 子目录
    md_output = output / "md"
    md_output.mkdir(parents=True, exist_ok=True)
    
    log_callback(f"\n📄 复制 MD 文件到 md/ 子目录...")
    md_files = list(input_md.glob("*.md"))
    for md_file in md_files:
        shutil.copy2(md_file, md_output / md_file.name)
        log_callback(f"  ✓ {md_file.name}")
        stats["md_copied"] += 1
    
    progress_callback(30)
    
    # 2. 复制图片目录（优先使用独立的 images 目录，否则使用 md/images）
    images_dest = output / "images"
    if images_dest.exists():
        shutil.rmtree(images_dest)
    
    images_copied = False
    
    # 优先从独立的 images 目录复制
    if input_images.exists():
        log_callback(f"\n🖼️ 复制独立图片目录...")
        shutil.copytree(input_images, images_dest)
        images_copied = True
        log_callback(f"  ✓ 来源: {input_images}")
    
    # 如果 md/images 也存在，合并复制
    images_src_md = input_md / "images"
    if images_src_md.exists():
        log_callback(f"\n🖼️ 复制 MD 内图片目录...")
        if not images_copied:
            shutil.copytree(images_src_md, images_dest)
        else:
            # 合并复制
            for item in images_src_md.iterdir():
                dest_item = images_dest / item.name
                if item.is_dir():
                    if dest_item.exists():
                        shutil.rmtree(dest_item)
                    shutil.copytree(item, dest_item)
                else:
                    shutil.copy2(item, dest_item)
        log_callback(f"  ✓ 来源: {images_src_md}")
    
    # 统计图片数量
    if images_dest.exists():
        for img in images_dest.rglob("*"):
            if img.is_file():
                stats["images_copied"] += 1
        log_callback(f"  ✓ 共 {stats['images_copied']} 个图片文件")
    
    progress_callback(60)
    
    # 3. 覆盖修改的 MD 文件（到 md 子目录）
    if input_mod.exists():
        log_callback(f"\n📝 检查修改目录...")
        for mod_file in input_mod.glob("*.md"):
            dest = md_output / mod_file.name
            if dest.exists():
                log_callback(f"  ⚡ 覆盖: {mod_file.name}")
                stats["md_overwritten"] += 1
            else:
                log_callback(f"  ➕ 新增: {mod_file.name}")
                stats["md_copied"] += 1
            shutil.copy2(mod_file, dest)
    
    progress_callback(80)
    
    # 4. 同步 docs 目录
    if sync_docs and docs_src.exists():
        log_callback(f"\n📚 同步 docs 目录...")
        docs_dest.mkdir(parents=True, exist_ok=True)
        
        for src_file in docs_src.rglob("*"):
            if src_file.is_file():
                rel_path = src_file.relative_to(docs_src)
                dest_file = docs_dest / rel_path
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dest_file)
                log_callback(f"  ✓ {rel_path}")
    
    progress_callback(100)
    
    log_callback(f"\n" + "=" * 50)
    log_callback(f"✅ 部署完成!")
    log_callback(f"   MD 文件: {stats['md_copied']} 个复制, {stats['md_overwritten']} 个覆盖")
    log_callback(f"   图片文件: {stats['images_copied']} 个")


# ==================== 一键操作任务 ====================

def task_oneclick(word2md_config: dict, deploy_config: dict, 
                  log_callback: Callable, progress_callback: Callable):
    """一键操作: Word → MD → 部署"""
    log_callback("🚀 开始一键操作: Word → MD → 部署")
    log_callback("=" * 50)
    
    # Step 1: Word 转 MD
    log_callback("\n📄 Step 1: Word 转 MD")
    log_callback("-" * 30)
    
    def step1_progress(v):
        progress_callback(int(v * 0.6))  # 0-60%
    
    task_word2md(word2md_config, log_callback, step1_progress)
    
    # Step 2: 部署
    log_callback("\n\n🚀 Step 2: 部署到 Assets")
    log_callback("-" * 30)
    
    def step2_progress(v):
        progress_callback(60 + int(v * 0.4))  # 60-100%
    
    task_deploy(deploy_config, log_callback, step2_progress)
    
    log_callback("\n\n" + "=" * 50)
    log_callback("🎉 一键操作全部完成!")


# ==================== GUI 组件 ====================

class PathSelector(QWidget):
    """路径选择组件"""
    
    def __init__(self, label: str, is_dir: bool = True, parent=None):
        super().__init__(parent)
        self.is_dir = is_dir
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        self.label = QLabel(label)
        self.label.setMinimumWidth(80)
        layout.addWidget(self.label)
        
        self.path_edit = QLineEdit()
        layout.addWidget(self.path_edit, 1)
        
        self.browse_btn = QPushButton("浏览...")
        self.browse_btn.setMaximumWidth(80)
        self.browse_btn.clicked.connect(self.browse)
        layout.addWidget(self.browse_btn)
    
    def browse(self):
        if self.is_dir:
            path = QFileDialog.getExistingDirectory(self, "选择目录")
        else:
            path, _ = QFileDialog.getOpenFileName(self, "选择文件")
        if path:
            self.path_edit.setText(path)
    
    def text(self) -> str:
        return self.path_edit.text()
    
    def setText(self, text: str):
        self.path_edit.setText(text)


class LogWidget(QWidget):
    """日志显示组件"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 9))
        layout.addWidget(self.log_text)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)
        
        btn_layout = QHBoxLayout()
        
        self.clear_btn = QPushButton("清空日志")
        self.clear_btn.clicked.connect(self.clear)
        btn_layout.addWidget(self.clear_btn)
        
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
    
    def append(self, text: str):
        self.log_text.append(text)
        # 滚动到底部
        scrollbar = self.log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    
    def clear(self):
        self.log_text.clear()
        self.progress_bar.setValue(0)
    
    def set_progress(self, value: int):
        self.progress_bar.setValue(value)


# ==================== 主窗口 ====================

class UnifiedToolsWindow(QMainWindow):
    """统一工具面板主窗口"""
    
    def __init__(self):
        super().__init__()
        self.config_manager = ConfigManager()
        self.worker = None
        
        self.init_ui()
        self.load_configs()
    
    def init_ui(self):
        self.setWindowTitle("统一工具面板 - Word转MD / 音乐处理 / 文章部署")
        self.setMinimumSize(800, 600)
        
        central = QWidget()
        self.setCentralWidget(central)
        
        main_layout = QVBoxLayout(central)
        
        # 标签页
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)
        
        # 创建各个标签页
        self.create_word2md_tab()
        self.create_music_tab()
        self.create_deploy_tab()
        self.create_oneclick_tab()
        
        # 日志区域
        log_group = QGroupBox("运行日志")
        log_layout = QVBoxLayout(log_group)
        self.log_widget = LogWidget()
        log_layout.addWidget(self.log_widget)
        main_layout.addWidget(log_group)
    
    def create_word2md_tab(self):
        """创建 Word转MD 标签页"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        # 路径设置
        paths_group = QGroupBox("路径设置")
        paths_layout = QVBoxLayout(paths_group)
        
        self.w2m_input = PathSelector("输入目录:")
        paths_layout.addWidget(self.w2m_input)
        
        self.w2m_output = PathSelector("输出目录:")
        paths_layout.addWidget(self.w2m_output)
        
        self.w2m_images = PathSelector("图片目录:")
        paths_layout.addWidget(self.w2m_images)
        
        layout.addWidget(paths_group)
        
        # 转换选项
        options_group = QGroupBox("转换选项")
        options_layout = QFormLayout(options_group)
        
        self.w2m_extract_images = QCheckBox("提取图片")
        self.w2m_extract_images.setChecked(True)
        options_layout.addRow("", self.w2m_extract_images)
        
        self.w2m_remove_attrs = QCheckBox("移除图片宽高属性")
        self.w2m_remove_attrs.setChecked(True)
        options_layout.addRow("", self.w2m_remove_attrs)
        
        self.w2m_convert_webp = QCheckBox("转换图片为 WebP 格式")
        self.w2m_convert_webp.setChecked(True)
        options_layout.addRow("", self.w2m_convert_webp)
        
        webp_quality_layout = QHBoxLayout()
        webp_quality_layout.addWidget(QLabel("WebP 质量:"))
        self.w2m_webp_quality = QSpinBox()
        self.w2m_webp_quality.setRange(1, 100)
        self.w2m_webp_quality.setValue(85)
        webp_quality_layout.addWidget(self.w2m_webp_quality)
        webp_quality_layout.addStretch()
        options_layout.addRow("", webp_quality_layout)
        
        layout.addWidget(options_group)
        
        # 操作按钮
        btn_layout = QHBoxLayout()
        
        self.w2m_save_btn = QPushButton("保存配置")
        self.w2m_save_btn.clicked.connect(self.save_word2md_config)
        btn_layout.addWidget(self.w2m_save_btn)
        
        self.w2m_run_btn = QPushButton("开始转换")
        self.w2m_run_btn.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold;")
        self.w2m_run_btn.clicked.connect(self.run_word2md)
        btn_layout.addWidget(self.w2m_run_btn)
        
        layout.addLayout(btn_layout)
        layout.addStretch()
        
        self.tabs.addTab(tab, "📄 Word → MD")
    
    def create_music_tab(self):
        """创建音乐处理标签页"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        # 路径设置
        paths_group = QGroupBox("路径设置")
        paths_layout = QVBoxLayout(paths_group)
        
        self.music_src = PathSelector("源目录:")
        paths_layout.addWidget(self.music_src)
        
        self.music_audio_out = PathSelector("音频输出:")
        paths_layout.addWidget(self.music_audio_out)
        
        self.music_cover_out = PathSelector("封面输出:")
        paths_layout.addWidget(self.music_cover_out)
        
        layout.addWidget(paths_group)
        
        # 说明
        info_group = QGroupBox("说明")
        info_layout = QVBoxLayout(info_group)
        info_label = QLabel(
            "• 支持的音频格式: mp3, m4a, ogg, wav, flac\n"
            "• 音频将转换为 AAC (m4a) 格式\n"
            "• 封面将提取并转换为 WebP 格式"
        )
        info_label.setStyleSheet("color: #666;")
        info_layout.addWidget(info_label)
        layout.addWidget(info_group)
        
        # 操作按钮
        btn_layout = QHBoxLayout()
        
        self.music_save_btn = QPushButton("保存配置")
        self.music_save_btn.clicked.connect(self.save_music_config)
        btn_layout.addWidget(self.music_save_btn)
        
        self.music_run_btn = QPushButton("开始处理")
        self.music_run_btn.setStyleSheet("background-color: #2196F3; color: white; font-weight: bold;")
        self.music_run_btn.clicked.connect(self.run_music)
        btn_layout.addWidget(self.music_run_btn)
        
        layout.addLayout(btn_layout)
        layout.addStretch()
        
        self.tabs.addTab(tab, "🎵 音乐处理")
    
    def create_deploy_tab(self):
        """创建文章部署标签页"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        # 路径设置
        paths_group = QGroupBox("路径设置")
        paths_layout = QVBoxLayout(paths_group)
        
        self.deploy_input_md = PathSelector("MD 源目录:")
        paths_layout.addWidget(self.deploy_input_md)
        
        self.deploy_input_mod = PathSelector("修改目录:")
        paths_layout.addWidget(self.deploy_input_mod)
        
        self.deploy_output = PathSelector("输出目录:")
        paths_layout.addWidget(self.deploy_output)
        
        self.deploy_docs_src = PathSelector("Docs 源:")
        paths_layout.addWidget(self.deploy_docs_src)
        
        self.deploy_docs_dest = PathSelector("Docs 目标:")
        paths_layout.addWidget(self.deploy_docs_dest)
        
        layout.addWidget(paths_group)
        
        # 选项
        options_group = QGroupBox("选项")
        options_layout = QVBoxLayout(options_group)
        
        self.deploy_clean = QCheckBox("部署前清空输出目录")
        options_layout.addWidget(self.deploy_clean)
        
        self.deploy_sync_docs = QCheckBox("同步 Docs 目录")
        self.deploy_sync_docs.setChecked(True)
        options_layout.addWidget(self.deploy_sync_docs)
        
        layout.addWidget(options_group)
        
        # 操作按钮
        btn_layout = QHBoxLayout()
        
        self.deploy_save_btn = QPushButton("保存配置")
        self.deploy_save_btn.clicked.connect(self.save_deploy_config)
        btn_layout.addWidget(self.deploy_save_btn)
        
        self.deploy_run_btn = QPushButton("开始部署")
        self.deploy_run_btn.setStyleSheet("background-color: #FF9800; color: white; font-weight: bold;")
        self.deploy_run_btn.clicked.connect(self.run_deploy)
        btn_layout.addWidget(self.deploy_run_btn)
        
        layout.addLayout(btn_layout)
        layout.addStretch()
        
        self.tabs.addTab(tab, "🚀 文章部署")
    
    def create_oneclick_tab(self):
        """创建一键操作标签页"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        # 说明
        info_group = QGroupBox("一键操作说明")
        info_layout = QVBoxLayout(info_group)
        info_label = QLabel(
            "一键操作将按以下顺序执行:\n\n"
            "1️⃣  Word → MD\n"
            "    将 Word 文档转换为 Markdown\n"
            "    自动提取图片并转换为 WebP 格式\n\n"
            "2️⃣  部署到 Assets\n"
            "    将 MD 文件和图片部署到 assets/articles\n"
            "    合并 md_mod 目录的修改\n"
            "    同步 docs 目录\n\n"
            "⚠️  请确保在其他标签页中正确配置了路径!"
        )
        info_label.setStyleSheet("font-size: 11pt;")
        info_layout.addWidget(info_label)
        layout.addWidget(info_group)
        
        # 操作按钮
        self.oneclick_btn = QPushButton("⚡ 一键执行: Word → MD → 部署")
        self.oneclick_btn.setMinimumHeight(60)
        self.oneclick_btn.setStyleSheet("""
            QPushButton {
                background-color: #9C27B0;
                color: white;
                font-size: 14pt;
                font-weight: bold;
                border-radius: 8px;
            }
            QPushButton:hover {
                background-color: #7B1FA2;
            }
            QPushButton:pressed {
                background-color: #6A1B9A;
            }
        """)
        self.oneclick_btn.clicked.connect(self.run_oneclick)
        layout.addWidget(self.oneclick_btn)
        
        layout.addStretch()
        
        self.tabs.addTab(tab, "⚡ 一键操作")
    
    def load_configs(self):
        """加载所有配置"""
        base_dir = get_base_dir()
        
        # Word2MD 配置
        w2m = self.config_manager.load_word2md()
        input_dir = w2m.get("input_dir", "")
        if input_dir and not Path(input_dir).is_absolute():
            input_dir = str(base_dir / input_dir)
        self.w2m_input.setText(input_dir)
        
        output_dir = w2m.get("output_dir", "")
        if output_dir and not Path(output_dir).is_absolute():
            output_dir = str(base_dir / output_dir)
        self.w2m_output.setText(output_dir)
        
        images_dir = w2m.get("images_dir", "article/images")
        if images_dir and not Path(images_dir).is_absolute():
            images_dir = str(base_dir / images_dir)
        self.w2m_images.setText(images_dir)
        
        self.w2m_extract_images.setChecked(w2m.get("extract_images", True))
        self.w2m_remove_attrs.setChecked(w2m.get("remove_image_attrs", True))
        self.w2m_convert_webp.setChecked(w2m.get("convert_to_webp", True))
        self.w2m_webp_quality.setValue(w2m.get("webp_quality", 85))
        
        # 音乐配置
        music = self.config_manager.load_music()
        music_base = music.get("base_dir", ".")
        if music_base == ".":
            music_base = base_dir
        else:
            music_base = Path(music_base)
            if not music_base.is_absolute():
                music_base = base_dir / music_base
        
        self.music_src.setText(str(music_base / music.get("src", "music")))
        self.music_audio_out.setText(str(music_base / music.get("out_audio", "music_m4a")))
        self.music_cover_out.setText(str(music_base / music.get("out_cover", "music_covers")))
        
        # 部署配置
        deploy = self.config_manager.load_deploy()
        self.deploy_input_md.setText(str(base_dir / deploy.get("input_md", "article/md")))
        self.deploy_input_mod.setText(str(base_dir / deploy.get("input_mod", "article/md_mod")))
        self.deploy_output.setText(str(base_dir / deploy.get("output", "assets/articles")))
        self.deploy_docs_src.setText(str(base_dir / deploy.get("docs_src", "docs")))
        self.deploy_docs_dest.setText(str(base_dir / deploy.get("docs_dest", "assets/docs")))
        self.deploy_clean.setChecked(deploy.get("clean_before_deploy", False))
        self.deploy_sync_docs.setChecked(deploy.get("sync_docs", True))
    
    def get_word2md_config(self) -> dict:
        """获取 Word2MD 配置"""
        config = self.config_manager.load_word2md()
        config["input_dir"] = self.w2m_input.text()
        config["output_dir"] = self.w2m_output.text()
        config["images_dir"] = self.w2m_images.text()
        config["extract_images"] = self.w2m_extract_images.isChecked()
        config["remove_image_attrs"] = self.w2m_remove_attrs.isChecked()
        config["convert_to_webp"] = self.w2m_convert_webp.isChecked()
        config["webp_quality"] = self.w2m_webp_quality.value()
        return config
    
    def get_music_config(self) -> dict:
        """获取音乐配置"""
        return {
            "base_dir": ".",
            "src": self.music_src.text(),
            "out_audio": self.music_audio_out.text(),
            "out_cover": self.music_cover_out.text()
        }
    
    def get_deploy_config(self) -> dict:
        """获取部署配置"""
        return {
            "input_md": self.deploy_input_md.text(),
            "input_mod": self.deploy_input_mod.text(),
            "output": self.deploy_output.text(),
            "docs_src": self.deploy_docs_src.text(),
            "docs_dest": self.deploy_docs_dest.text(),
            "clean_before_deploy": self.deploy_clean.isChecked(),
            "sync_docs": self.deploy_sync_docs.isChecked()
        }
    
    def save_word2md_config(self):
        """保存 Word2MD 配置"""
        self.config_manager.save_word2md(self.get_word2md_config())
        QMessageBox.information(self, "成功", "Word2MD 配置已保存")
    
    def save_music_config(self):
        """保存音乐配置"""
        self.config_manager.save_music(self.get_music_config())
        QMessageBox.information(self, "成功", "音乐配置已保存")
    
    def save_deploy_config(self):
        """保存部署配置"""
        self.config_manager.save_deploy(self.get_deploy_config())
        QMessageBox.information(self, "成功", "部署配置已保存")
    
    def set_buttons_enabled(self, enabled: bool):
        """设置所有操作按钮的启用状态"""
        self.w2m_run_btn.setEnabled(enabled)
        self.music_run_btn.setEnabled(enabled)
        self.deploy_run_btn.setEnabled(enabled)
        self.oneclick_btn.setEnabled(enabled)
    
    def on_task_log(self, message: str):
        """任务日志回调"""
        self.log_widget.append(message)
    
    def on_task_progress(self, value: int):
        """任务进度回调"""
        self.log_widget.set_progress(value)
    
    def on_task_finished(self, success: bool, message: str):
        """任务完成回调"""
        self.set_buttons_enabled(True)
        self.worker = None
        
        if success:
            self.log_widget.append(f"\n✅ {message}")
        else:
            self.log_widget.append(f"\n❌ 错误: {message}")
            QMessageBox.warning(self, "错误", message)
    
    def run_task(self, task_func, *args, **kwargs):
        """运行任务"""
        if self.worker is not None:
            QMessageBox.warning(self, "提示", "已有任务在运行中")
            return
        
        self.set_buttons_enabled(False)
        self.log_widget.clear()
        
        self.worker = WorkerThread(task_func, *args, **kwargs)
        self.worker.log_signal.connect(self.on_task_log)
        self.worker.progress_signal.connect(self.on_task_progress)
        self.worker.finished_signal.connect(self.on_task_finished)
        self.worker.start()
    
    def run_word2md(self):
        """运行 Word2MD 转换"""
        config = self.get_word2md_config()
        self.run_task(task_word2md, config)
    
    def run_music(self):
        """运行音乐处理"""
        config = self.get_music_config()
        self.run_task(task_music, config)
    
    def run_deploy(self):
        """运行文章部署"""
        config = self.get_deploy_config()
        self.run_task(task_deploy, config)
    
    def run_oneclick(self):
        """运行一键操作"""
        w2m_config = self.get_word2md_config()
        deploy_config = self.get_deploy_config()
        self.run_task(task_oneclick, w2m_config, deploy_config)


# ==================== 主程序 ====================

def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    
    window = UnifiedToolsWindow()
    window.show()
    
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()

