#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import sys
import logging
import subprocess
import time
import shutil
import re
from pathlib import Path

# Windows 下隐藏子进程窗口的标志
SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0

# 尝试导入 PIL，用于 WebP 转换
try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Pandoc路径
def get_pandoc_path():
    """
    获取pandoc可执行文件的路径
    
    Returns:
        str: pandoc可执行文件的路径
    """
    # 首先检查当前脚本所在目录
    script_dir = os.path.dirname(os.path.abspath(__file__))
    pandoc_path = os.path.join(script_dir, "pandoc.exe")
    
    # 如果是打包后的exe，需要检查不同的位置
    if getattr(sys, 'frozen', False):
        if hasattr(sys, '_MEIPASS'):
            # PyInstaller打包的环境，使用临时目录（直接在根目录）
            pandoc_path = os.path.join(sys._MEIPASS, "pandoc.exe")
        else:
            # 其他打包环境，检查exe所在目录
            exe_dir = os.path.dirname(sys.executable)
            pandoc_path = os.path.join(exe_dir, "pandoc.exe")
    
    # 如果上面的路径不存在，尝试其他可能的位置
    if not os.path.exists(pandoc_path):
        # 尝试在当前工作目录下查找（直接在根目录）
        cwd_pandoc = os.path.join(os.getcwd(), "pandoc.exe")
        if os.path.exists(cwd_pandoc):
            pandoc_path = cwd_pandoc
        else:
            # 尝试在exe所在目录查找（如果是打包环境）
            if getattr(sys, 'frozen', False):
                exe_dir = os.path.dirname(sys.executable)
                possible_paths = [
                    os.path.join(exe_dir, "pandoc.exe"),
                    os.path.join(exe_dir, "pandoc", "pandoc.exe"),  # 向后兼容嵌套目录
                    os.path.join(exe_dir, "pandoc", "bin", "pandoc.exe")
                ]
                for path in possible_paths:
                    if os.path.exists(path):
                        pandoc_path = path
                        break
            else:
                # 开发环境下，也尝试嵌套目录（向后兼容）
                nested_pandoc = os.path.join(script_dir, "pandoc", "pandoc.exe")
                if os.path.exists(nested_pandoc):
                    pandoc_path = nested_pandoc
    
    # 记录找到的pandoc路径
    logger.info(f"使用pandoc路径: {pandoc_path}")
    return pandoc_path

PANDOC_PATH = get_pandoc_path()

def list_supported_formats():
    """
    列出pandoc支持的输入和输出格式
    
    Returns:
        tuple: (输入格式列表, 输出格式列表)
    """
    try:
        # 获取输入格式
        input_cmd = [PANDOC_PATH, "--list-input-formats"]
        input_result = subprocess.run(input_cmd, capture_output=True, text=True, creationflags=SUBPROCESS_FLAGS)
        input_formats = input_result.stdout.strip().split('\n')
        
        # 获取输出格式
        output_cmd = [PANDOC_PATH, "--list-output-formats"]
        output_result = subprocess.run(output_cmd, capture_output=True, text=True, creationflags=SUBPROCESS_FLAGS)
        output_formats = output_result.stdout.strip().split('\n')
        
        return input_formats, output_formats
    except Exception as e:
        logger.error(f"获取支持的格式时出错: {str(e)}")
        return [], []

def detect_format(file_path):
    """
    根据文件扩展名检测格式
    
    Args:
        file_path: 文件路径
        
    Returns:
        str: 文件格式
    """
    ext = os.path.splitext(file_path)[1].lower()
    
    # 扩展名到pandoc格式的映射
    format_map = {
        '.docx': 'docx',
        '.doc': 'docx',  # pandoc通过docx格式处理doc文件
        '.html': 'html',
        '.htm': 'html',
        '.txt': 'markdown',  # 将txt文件视为markdown格式
        '.text': 'markdown', # 将text文件视为markdown格式
        '.md': 'markdown',
        '.markdown': 'markdown',
        '.epub': 'epub',
        '.odt': 'odt',
        '.tex': 'latex',
        '.rtf': 'rtf',
        '.org': 'org',
        '.xml': 'docbook',
        '.wiki': 'mediawiki',
        '.json': 'json',
        '.csv': 'csv',
        '.ipynb': 'ipynb',
        '.pdf': 'pdf',
        '.rst': 'rst',
    }
    
    return format_map.get(ext)

def extract_media_dir(output_dir, input_file, images_dir=None):
    """
    创建媒体文件目录
    
    Args:
        output_dir: 输出目录
        input_file: 输入文件路径，用于创建唯一的图片目录
        images_dir: 自定义图片根目录（可选），如果为None则在output_dir下创建images目录
        
    Returns:
        str: 媒体目录路径
    """
    # 从输入文件名创建唯一的图片目录
    base_name = os.path.splitext(os.path.basename(input_file))[0]
    # 规范化base_name，移除不适合作为目录名的字符
    import re
    base_name = re.sub(r'[\\/:*?"<>|]', '_', base_name)
    
    # 确定图片根目录
    if images_dir:
        # 使用自定义图片目录
        images_root_dir = images_dir
    else:
        # 默认在输出目录下创建images目录
        images_root_dir = os.path.join(output_dir, "images")
    
    os.makedirs(images_root_dir, exist_ok=True)
    
    # 在images目录下创建以文档名命名的子目录
    doc_images_dir = os.path.join(images_root_dir, base_name)
    os.makedirs(doc_images_dir, exist_ok=True)
    
    # 创建media子目录
    media_dir = os.path.join(doc_images_dir, "media")
    os.makedirs(media_dir, exist_ok=True)
    
    # 返回文档特定的图片目录路径，而不是media子目录
    # 这样pandoc会将图片提取到正确的位置
    return doc_images_dir

def convert_document(input_file, output_file=None, output_format='markdown', extract_images=True, include_metadata=False, preserve_line_breaks=True, input_format=None, use_code_block=True, code_language="", remove_image_attributes=True, convert_to_webp=False, webp_quality=85, delete_original_images=True, images_dir=None):
    """
    转换文档格式
    
    Args:
        input_file: 输入文件路径
        output_file: 输出文件路径，如果为None则使用输入文件名和输出格式
        output_format: 输出格式，默认为markdown
        extract_images: 是否提取图片，默认为True
        include_metadata: 是否包含元数据，默认为False
        preserve_line_breaks: 是否保留换行符，默认为True
        input_format: 输入格式，如果为None则自动检测
        use_code_block: 是否使用代码块包装不支持的格式，默认为True
        code_language: 代码块的语言，默认为空
        remove_image_attributes: 是否移除图片的宽高属性，默认为True
        convert_to_webp: 是否将图片转换为WebP格式，默认为False
        webp_quality: WebP压缩质量(0-100)，默认为85
        delete_original_images: 转换WebP后是否删除原图，默认为True
        images_dir: 自定义图片输出目录（可选），用于将图片与md文件分离存放
        
    Returns:
        str: 输出文件路径或None（如果转换失败）
    """
    # 检查输入文件
    if not os.path.exists(input_file):
        logger.error(f"输入文件不存在: {input_file}")
        return None
    
    # 检测输入格式
    if input_format is None or input_format == "自动检测":
        detected_format = detect_format(input_file)
        if not detected_format:
            logger.error(f"无法识别输入文件格式: {input_file}")
            return None
        input_format = detected_format
    
    # 检查输出格式是否支持
    _, output_formats = list_supported_formats()
    if output_format not in output_formats:
        logger.error(f"不支持的输出格式: {output_format}")
        return None
    
    # 设置输出文件路径
    if output_file is None:
        base_name = os.path.splitext(os.path.basename(input_file))[0]
        output_dir = os.path.dirname(input_file)
        # 根据输出格式确定扩展名
        ext_map = {
            'markdown': '.md',
            'html': '.html',
            'docx': '.docx',
            'pdf': '.pdf',
            'epub': '.epub',
            'odt': '.odt',
            'latex': '.tex',
            'rtf': '.rtf',
            'json': '.json',
            'asciidoc': '.adoc',
        }
        ext = ext_map.get(output_format, f".{output_format}")
        output_file = os.path.join(output_dir, f"{base_name}{ext}")
    else:
        # 如果输出文件没有目录部分，添加当前目录
        if os.path.dirname(output_file) == '':
            output_file = os.path.join(os.getcwd(), output_file)
        # 如果提供的是相对路径，保持相对路径
        elif not os.path.isabs(output_file) and os.path.isabs(input_file):
            # 如果输入是绝对路径，输出是相对路径，则将输出路径相对于输入目录
            input_dir = os.path.dirname(input_file)
            output_file = os.path.join(input_dir, output_file)
    
    # 确保输出目录存在
    output_dir = os.path.dirname(output_file)
    if output_dir == '':  # 如果输出目录为空，使用当前目录
        output_dir = os.getcwd()
        output_file = os.path.join(output_dir, os.path.basename(output_file))
    
    os.makedirs(output_dir, exist_ok=True)
    
    # 获取文件扩展名
    _, ext = os.path.splitext(input_file)
    ext = ext.lower()
    
    # 检查是否需要使用代码块包装
    need_code_block = (use_code_block and input_format == 'markdown' and 
                      output_format == 'markdown')
    
    # 如果需要代码块包装，先创建一个临时文件
    temp_input_file = input_file
    if need_code_block:
        # 创建临时文件
        temp_dir = os.path.join(output_dir, "temp")
        os.makedirs(temp_dir, exist_ok=True)
        temp_input_file = os.path.join(temp_dir, f"temp_{int(time.time())}_{os.path.basename(input_file)}")
        
        # 读取原始文件内容
        try:
            with open(input_file, 'r', encoding='utf-8') as f:
                content = f.read()
        except UnicodeDecodeError:
            # 如果UTF-8解码失败，尝试使用系统默认编码
            with open(input_file, 'r') as f:
                content = f.read()
        
        # 写入临时文件，添加代码块标记
        with open(temp_input_file, 'w', encoding='utf-8') as f:
            if code_language:
                f.write(f"```{code_language}\n")
            else:
                f.write("```\n")
            f.write(content)
            f.write("\n```")
        
        logger.info(f"已创建带代码块的临时文件: {temp_input_file}")
    
    # 提取媒体文件的目录
    media_dir = None
    if extract_images:
        media_dir = extract_media_dir(output_dir, input_file, images_dir)
    
    # 构建pandoc命令
    cmd = [PANDOC_PATH]
    
    # 为纯文本文件添加特殊处理
    if (ext in ['.txt', '.text'] and preserve_line_breaks) or input_format == 'markdown':
        # 保留制表符和换行
        cmd.append("--preserve-tabs")
        cmd.append("--wrap=preserve")
        
        # 对于markdown输出，使用硬换行
        if output_format == 'markdown':
            cmd.append("--columns=80")
            cmd.append("--markdown-headings=atx")
    
    # 添加输入文件和格式
    cmd.extend(["-f", input_format, temp_input_file])
    
    # 添加输出格式
    cmd.extend(["-t", output_format])
    
    # 添加元数据选项
    if not include_metadata:
        cmd.append("--standalone")
    
    # 添加图片提取选项
    if extract_images:
        # 规范化媒体目录路径
        media_dir = os.path.normpath(media_dir)
        # Windows系统上，确保路径使用的是正确的斜杠类型
        if os.name == 'nt':
            media_dir_cmd = media_dir.replace('\\', '/')
        else:
            media_dir_cmd = media_dir
            
        # 确保传递给pandoc的是images/doc_name目录，而不是media子目录
        # pandoc会自动在其下创建media子目录
        cmd.extend(["--extract-media", media_dir_cmd])
    
    # 添加输出文件
    cmd.extend(["-o", output_file])
    
    # 执行转换
    try:
        logger.info(f"执行命令: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True, creationflags=SUBPROCESS_FLAGS)
        
        # 清理临时文件
        if need_code_block and os.path.exists(temp_input_file):
            try:
                os.remove(temp_input_file)
                logger.info(f"已删除临时文件: {temp_input_file}")
            except:
                pass
        
        if result.returncode == 0:
            logger.info(f"成功转换文档: {input_file} -> {output_file}")
            
            # 如果是Markdown输出，修复图片路径
            if output_format == 'markdown' and extract_images:
                # 获取文档名
                doc_name = os.path.splitext(os.path.basename(input_file))[0]
                
                # 修复MD文件中的图片路径（传入自定义图片目录用于计算相对路径）
                fix_markdown_image_paths(output_file, doc_name, remove_image_attributes, images_dir)
                
                # 如果启用了 WebP 转换
                if convert_to_webp and media_dir:
                    logger.info(f"正在将图片转换为 WebP 格式...")
                    webp_stats = convert_images_in_directory(
                        media_dir, 
                        quality=webp_quality, 
                        delete_original=delete_original_images
                    )
                    if webp_stats['converted'] > 0:
                        logger.info(f"WebP 转换完成: {webp_stats['converted']} 个成功, "
                                  f"{webp_stats['failed']} 个失败, "
                                  f"节省 {webp_stats['saved_bytes'] / 1024:.1f} KB")
                        # 更新 Markdown 文件中的图片扩展名
                        update_markdown_image_extensions(output_file)
            
            return output_file
        else:
            logger.error(f"转换失败: {result.stderr}")
            return None
    except Exception as e:
        logger.error(f"执行pandoc命令时出错: {str(e)}")
        return None

def fix_markdown_image_paths(markdown_file, doc_name, remove_image_attributes=True, images_dir=None):
    """
    修复Markdown文件中的图片路径，使其指向正确的子目录
    
    Args:
        markdown_file: Markdown文件路径
        doc_name: 文档名，用于构建图片子目录路径
        remove_image_attributes: 是否移除图片的宽高属性，默认为True
        images_dir: 自定义图片目录（可选），用于计算正确的相对路径
    """
    try:
        # 读取Markdown文件
        with open(markdown_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        import re
        
        # 计算图片目录的相对路径前缀
        md_dir = os.path.dirname(os.path.abspath(markdown_file))
        
        if images_dir:
            # 如果指定了自定义图片目录，计算相对路径
            images_dir_abs = os.path.abspath(images_dir)
            try:
                rel_images_path = os.path.relpath(images_dir_abs, md_dir).replace('\\', '/')
                # 确保路径格式正确
                if not rel_images_path.startswith('.'):
                    rel_images_path = './' + rel_images_path
                images_prefix = rel_images_path
            except ValueError:
                # 跨驱动器等情况，使用默认
                images_prefix = './images'
        else:
            images_prefix = './images'
        
        logger.info(f"图片路径前缀: {images_prefix}")
        
        # 定义正则表达式模式来匹配图片引用路径
        # 匹配形如 ![alt text](path/to/image.ext) 或 <img src="path/to/image.ext"> 的路径
        img_pattern = re.compile(r'!\[.*?\]\((.*?)\)|<img.*?src=["\'](.*?)["\']')
        
        def normalize_path(match):
            path = match.group(1) if match.group(1) else match.group(2)
            if not path:
                return match.group(0)
                
            # 判断是否是图片路径
            lower_path = path.lower()
            is_image_path = any(lower_path.endswith(ext) for ext in 
                              ('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.svg', '.webp'))
            
            if not is_image_path:
                return match.group(0)
                
            # 归一化路径（处理混合斜杠）
            norm_path = os.path.normpath(path).replace('\\', '/')
            
            # 确保路径是相对路径
            if os.path.isabs(norm_path):
                # 尝试将绝对路径转换为相对路径
                try:
                    rel_path = os.path.relpath(norm_path, md_dir)
                    norm_path = rel_path.replace('\\', '/')
                except ValueError:
                    # 如果无法转换为相对路径（例如跨驱动器），保留原路径
                    pass
            
            # 修复路径，确保指向正确的子目录
            new_path = norm_path
            
            # 处理media目录的情况
            if '/media/' in norm_path:
                # 如果路径包含media目录，使用正确的图片前缀
                new_path = f'{images_prefix}/{doc_name}/media/{os.path.basename(norm_path)}'
            # 处理images目录的情况
            elif '/images/' in norm_path:
                # 如果已经包含images目录，确保正确引用
                parts = norm_path.split('/images/')
                if len(parts) > 1:
                    # 提取images后面的路径部分
                    image_path = parts[1]
                    # 如果路径中已经包含doc_name，不要重复添加
                    if image_path.startswith(f'{doc_name}/'):
                        new_path = f'{images_prefix}/{image_path}'
                    else:
                        new_path = f'{images_prefix}/{doc_name}/{image_path}'
            else:
                # 其他情况，使用默认路径格式
                new_path = f'{images_prefix}/{doc_name}/{os.path.basename(norm_path)}'
                
            # 重建原始格式
            if match.group(1):
                return f'![{match.group(0).split("]")[0][2:]}]({new_path})'
            else:
                src_attr = match.group(0).split('src=')[0] + f'src="{new_path}"'
                return src_attr + match.group(0).split('"', 2)[2]
        
        # 应用正则替换
        updated_content = img_pattern.sub(normalize_path, content)
        
        # 去除图片宽高属性
        if remove_image_attributes:
            # 匹配形如 ![...](path/to/image.jpg){width="123" height="456"}
            img_attr_pattern = re.compile(r'(\!\[.*?\]\([^)]+\))(\{[^}]*?(width|height)=["\']\d+["\'].*?\})')
            # 更广泛的匹配，包括{width="XXXin", height="XXXin"}格式
            updated_content = img_attr_pattern.sub(r'\1', updated_content)
            
            # 再次匹配可能的其他格式，如{width="XXXin"}
            img_attr_pattern2 = re.compile(r'(\!\[.*?\]\([^)]+\))(\{[^}]*?(width|height)=["\']\d+.*?["\'](.*?)\})')
            updated_content = img_attr_pattern2.sub(r'\1', updated_content)
        
        # 写回文件
        with open(markdown_file, 'w', encoding='utf-8') as f:
            f.write(updated_content)
            
        logger.info(f"已修复Markdown文件中的图片路径: {markdown_file}")
        
        # 检查并移动可能直接放在images目录下的图片到文档特定子目录
        # 只在没有自定义图片目录时执行（避免在md目录下创建不需要的images文件夹）
        if not images_dir:
            move_images_to_doc_subdirectory(markdown_file, doc_name)
        
    except Exception as e:
        logger.error(f"修复Markdown图片路径时出错: {str(e)}")

def convert_image_to_webp(input_path, quality=85):
    """
    将单张图片转换为 WebP 格式
    
    Args:
        input_path: 输入图片路径
        quality: 压缩质量 (0-100)
        
    Returns:
        dict: 包含转换结果的字典
    """
    if not HAS_PIL:
        return {'success': False, 'error': 'PIL/Pillow 未安装'}
    
    try:
        input_path = Path(input_path)
        output_path = input_path.with_suffix('.webp')
        
        # 如果已经是 webp，跳过
        if input_path.suffix.lower() == '.webp':
            return {'success': True, 'output': str(output_path), 'skipped': True}
        
        img = Image.open(input_path)
        
        # 处理透明度
        if img.mode in ('RGBA', 'LA', 'P'):
            img = img.convert('RGBA')
        else:
            img = img.convert('RGB')
        
        # 保存为 WebP
        img.save(output_path, 'WEBP', quality=quality, method=6)
        
        # 比较文件大小
        original_size = input_path.stat().st_size
        webp_size = output_path.stat().st_size
        saved_percent = ((original_size - webp_size) / original_size * 100) if original_size > 0 else 0
        
        return {
            'success': True,
            'output': str(output_path),
            'original_size': original_size,
            'webp_size': webp_size,
            'saved_percent': saved_percent
        }
    except Exception as e:
        return {'success': False, 'error': str(e)}


def convert_images_in_directory(directory, quality=85, delete_original=True):
    """
    将目录中的所有图片转换为 WebP 格式
    
    Args:
        directory: 图片目录
        quality: 压缩质量
        delete_original: 转换成功后是否删除原图
        
    Returns:
        dict: 转换统计
    """
    if not HAS_PIL:
        logger.warning("PIL/Pillow 未安装，跳过 WebP 转换")
        return {'converted': 0, 'failed': 0, 'skipped': 0}
    
    directory = Path(directory)
    if not directory.exists():
        return {'converted': 0, 'failed': 0, 'skipped': 0}
    
    stats = {'converted': 0, 'failed': 0, 'skipped': 0, 'saved_bytes': 0}
    supported_formats = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.emf', '.wmf'}
    
    for img_file in directory.rglob('*'):
        if img_file.is_file() and img_file.suffix.lower() in supported_formats:
            result = convert_image_to_webp(img_file, quality)
            
            if result.get('skipped'):
                stats['skipped'] += 1
            elif result['success']:
                stats['converted'] += 1
                stats['saved_bytes'] += result.get('original_size', 0) - result.get('webp_size', 0)
                logger.info(f"已转换: {img_file.name} -> .webp (节省 {result.get('saved_percent', 0):.1f}%)")
                
                # 删除原图
                if delete_original:
                    try:
                        img_file.unlink()
                    except Exception as e:
                        logger.warning(f"删除原图失败: {img_file} - {e}")
            else:
                stats['failed'] += 1
                logger.warning(f"转换失败: {img_file.name} - {result.get('error', '未知错误')}")
    
    return stats


def update_markdown_image_extensions(markdown_file):
    """
    更新 Markdown 文件中的图片扩展名为 .webp
    
    Args:
        markdown_file: Markdown 文件路径
    """
    try:
        with open(markdown_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 替换图片扩展名
        old_extensions = ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.emf', '.wmf']
        for ext in old_extensions:
            # 匹配 ![...](...ext) 格式，使用 [\s\S] 匹配包括换行在内的任意字符
            # 支持 alt 文本跨行的情况
            content = re.sub(
                rf'(\!\[[\s\S]*?\]\([^)]+){re.escape(ext)}(\))',
                r'\1.webp\2',
                content,
                flags=re.IGNORECASE
            )
            # 匹配 <img src="...ext"> 格式
            content = re.sub(
                rf'(<img[^>]*src=["\'][^"\']+){re.escape(ext)}(["\'])',
                r'\1.webp\2',
                content,
                flags=re.IGNORECASE
            )
        
        with open(markdown_file, 'w', encoding='utf-8') as f:
            f.write(content)
        
        logger.info(f"已更新 Markdown 图片路径: {markdown_file}")
    except Exception as e:
        logger.error(f"更新 Markdown 图片路径失败: {e}")


def move_images_to_doc_subdirectory(markdown_file, doc_name):
    """
    将可能直接放在images目录下的图片移动到文档特定的子目录
    
    Args:
        markdown_file: Markdown文件路径
        doc_name: 文档名，用于构建图片子目录路径
    """
    try:
        output_dir = os.path.dirname(markdown_file)
        images_dir = os.path.join(output_dir, 'images')
        doc_images_dir = os.path.join(images_dir, doc_name)
        
        # 确保目标目录存在
        os.makedirs(doc_images_dir, exist_ok=True)
        
        # 创建media子目录
        media_dir = os.path.join(doc_images_dir, 'media')
        os.makedirs(media_dir, exist_ok=True)
        
        # 分析markdown文件中的图片引用，确保只创建需要的目录
        with open(markdown_file, 'r', encoding='utf-8') as f:
            content = f.read()
            
        import re
        # 找出所有图片引用
        img_pattern = re.compile(r'!\[.*?\]\((.*?)\)|<img.*?src=["\'](.*?)["\']')
        referenced_paths = []
        
        for match in img_pattern.finditer(content):
            path = match.group(1) if match.group(1) else match.group(2)
            if path:
                referenced_paths.append(path)
        
        # 如果images目录存在，检查其中的文件
        if os.path.exists(images_dir) and os.path.isdir(images_dir):
            # 只处理直接在images目录下的文件，不处理子目录
            for item in os.listdir(images_dir):
                item_path = os.path.join(images_dir, item)
                if os.path.isfile(item_path):
                    # 移动文件到文档特定子目录
                    target_path = os.path.join(doc_images_dir, item)
                    # 如果目标文件已存在，添加序号避免覆盖
                    if os.path.exists(target_path):
                        base, ext = os.path.splitext(item)
                        counter = 1
                        while os.path.exists(os.path.join(doc_images_dir, f"{base}_{counter}{ext}")):
                            counter += 1
                        target_path = os.path.join(doc_images_dir, f"{base}_{counter}{ext}")
                    
                    # 移动文件
                    shutil.move(item_path, target_path)
                    logger.info(f"已移动图片: {item_path} -> {target_path}")
                    
        # 检查是否有错误创建的嵌套目录（如doc_name/doc_name/media）
        nested_dir = os.path.join(output_dir, doc_name)
        if os.path.exists(nested_dir) and os.path.isdir(nested_dir):
            # 检查是否有嵌套的doc_name目录
            nested_doc_dir = os.path.join(nested_dir, doc_name)
            if os.path.exists(nested_doc_dir) and os.path.isdir(nested_doc_dir):
                # 检查是否有嵌套的media目录
                nested_media_dir = os.path.join(nested_doc_dir, 'media')
                if os.path.exists(nested_media_dir) and os.path.isdir(nested_media_dir):
                    # 如果存在且为空，删除这些不必要的目录
                    try:
                        if not os.listdir(nested_media_dir):
                            os.rmdir(nested_media_dir)
                            logger.info(f"已删除空的嵌套media目录: {nested_media_dir}")
                    except:
                        pass
                
                # 尝试删除空的嵌套doc_name目录
                try:
                    if os.path.exists(nested_doc_dir) and not os.listdir(nested_doc_dir):
                        os.rmdir(nested_doc_dir)
                        logger.info(f"已删除空的嵌套doc_name目录: {nested_doc_dir}")
                except:
                    pass
            
            # 尝试删除空的doc_name目录
            try:
                if os.path.exists(nested_dir) and not os.listdir(nested_dir):
                    os.rmdir(nested_dir)
                    logger.info(f"已删除空的doc_name目录: {nested_dir}")
            except:
                pass
        
    except Exception as e:
        logger.error(f"移动图片到文档子目录时出错: {str(e)}")

def main():
    # 解析命令行参数
    if len(sys.argv) < 2 or sys.argv[1] in ["--help", "-h"]:
        print("用法: python pandoc_converter.py <输入文件> [输出文件] [--format=输出格式] [--list-formats] [--no-line-breaks] [--keep-image-attrs]")
        print("默认输出格式为markdown")
        print("选项:")
        print("  --format=FORMAT   指定输出格式")
        print("  --list-formats    列出支持的格式")
        print("  --no-line-breaks  不保留纯文本文件的换行符")
        print("  --keep-image-attrs 保留图片的宽高属性")
        sys.exit(1)
    
    # 如果只是列出支持的格式
    if sys.argv[1] == "--list-formats":
        input_formats, output_formats = list_supported_formats()
        print("支持的输入格式:")
        for fmt in input_formats:
            print(f"  - {fmt}")
        print("\n支持的输出格式:")
        for fmt in output_formats:
            print(f"  - {fmt}")
        sys.exit(0)
    
    try:
        # 检查pandoc是否存在
        if not os.path.exists(PANDOC_PATH):
            logger.error(f"未找到pandoc: {PANDOC_PATH}")
            print(f"错误: 未找到pandoc，请确保pandoc.exe在正确的位置。")
            print("尝试以下解决方案:")
            print("1. 将pandoc目录放在程序所在目录下")
            print("2. 如果是打包后的程序，确保pandoc目录与exe文件在同一目录")
            print(f"当前尝试查找的路径: {PANDOC_PATH}")
            
            # 如果是打包环境，显示更多信息
            if getattr(sys, 'frozen', False):
                if hasattr(sys, '_MEIPASS'):
                    print(f"PyInstaller临时目录: {sys._MEIPASS}")
                print(f"程序所在目录: {os.path.dirname(sys.executable)}")
                print(f"当前工作目录: {os.getcwd()}")
            else:
                print(f"脚本所在目录: {os.path.dirname(os.path.abspath(__file__))}")
                print(f"当前工作目录: {os.getcwd()}")
            
            sys.exit(1)
        
        input_file = sys.argv[1]
        output_file = None
        output_format = "markdown"  # 默认输出格式
        preserve_line_breaks = True  # 默认保留换行符
        remove_image_attributes = True  # 默认移除图片属性
        
        # 处理其余参数
        for arg in sys.argv[2:]:
            if arg.startswith("--format="):
                output_format = arg[9:]
            elif arg == "--no-line-breaks":
                preserve_line_breaks = False
            elif arg == "--keep-image-attrs":
                remove_image_attributes = False
            elif not arg.startswith("--"):
                output_file = arg
        
        output_path = convert_document(
            input_file, 
            output_file, 
            output_format, 
            extract_images=True, 
            include_metadata=True,
            preserve_line_breaks=preserve_line_breaks,
            input_format=None,  # 自动检测
            use_code_block=True, # 默认使用代码块包装
            code_language="", # 默认代码语言为空
            remove_image_attributes=remove_image_attributes # 是否移除图片属性
        )
        
        if output_path:
            print(f"成功转换文档: {input_file} -> {output_path}")
        else:
            print("转换失败")
    except Exception as e:
        logger.exception(f"转换过程中发生错误: {str(e)}")
        print(f"转换过程中发生错误: {str(e)}")
        
        # 如果是路径相关错误，提供更多信息
        if "No such file" in str(e) or "找不到" in str(e) or "not found" in str(e).lower():
            print("\n可能是路径问题，请检查:")
            print(f"- pandoc路径: {PANDOC_PATH}")
            print(f"- 当前工作目录: {os.getcwd()}")
            if getattr(sys, 'frozen', False):
                print(f"- 程序所在目录: {os.path.dirname(sys.executable)}")
        
        sys.exit(1)

if __name__ == "__main__":
    main() 