#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
批量转换工具 - 终端版本
可通过.config文件配置输入输出路径
打包成exe后可直接双击运行
"""

import os
import sys
import glob
import fnmatch
import json
import time
from pathlib import Path

# 导入转换函数
from pandoc_converter import detect_format, list_supported_formats, convert_document, PANDOC_PATH


def safe_input(prompt="按回车键继续...", timeout=0):
    """
    安全的输入函数，兼容打包后的exe
    
    Args:
        prompt: 提示信息
        timeout: 超时时间(秒)，0表示不超时，直接等待5秒后退出
    """
    try:
        # 检查是否是打包后的exe且没有控制台
        if getattr(sys, 'frozen', False) and not sys.stdin:
            # 打包后的exe，没有stdin，显示倒计时后自动退出
            if timeout == 0:
                timeout = 5
            print(f"\n{prompt}")
            for i in range(timeout, 0, -1):
                print(f"\r程序将在 {i} 秒后自动退出...", end='', flush=True)
                time.sleep(1)
            print()  # 换行
            return ""
        else:
            # 正常环境，使用input
            return input(f"\n{prompt}")
    except (EOFError, OSError, RuntimeError):
        # 如果input失败，等待5秒后退出
        print(f"\n{prompt}")
        print("(5秒后自动退出)")
        time.sleep(5)
        return ""


def load_config():
    """
    从.config/word_2_md.json文件加载配置
    
    Returns:
        dict: 配置字典
    """
    # 获取exe所在目录或脚本所在目录
    if getattr(sys, 'frozen', False):
        # 打包后的exe
        base_dir = os.path.dirname(sys.executable)
    else:
        # 脚本运行
        base_dir = os.path.dirname(os.path.abspath(__file__))
    
    # 配置文件在.config文件夹中
    config_dir = os.path.join(base_dir, ".config")
    config_file = os.path.join(config_dir, "word_2_md.json")
    
    # 默认配置
    default_config = {
        "input_dir": os.path.join(base_dir, "word"),
        "output_dir": os.path.join(base_dir, "md"),
        "images_dir": "",  # 空表示使用output_dir/images，否则使用自定义路径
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
    
    # 如果配置文件存在,读取配置
    if os.path.exists(config_file):
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
                # 合并默认配置
                for key, value in default_config.items():
                    if key not in config:
                        config[key] = value
                print(f"✓ 已加载配置文件: {config_file}")
                return config
        except Exception as e:
            print(f"⚠ 读取配置文件失败: {e}")
            print(f"使用默认配置")
    else:
        # 创建默认配置文件
        try:
            # 确保.config目录存在
            os.makedirs(config_dir, exist_ok=True)
            
            with open(config_file, 'w', encoding='utf-8') as f:
                json.dump(default_config, f, ensure_ascii=False, indent=4)
            print(f"✓ 已创建默认配置文件: {config_file}")
        except Exception as e:
            print(f"⚠ 创建配置文件失败: {e}")
    
    return default_config


def convert_batch(config):
    """
    批量转换文档
    
    Args:
        config: 配置字典
        
    Returns:
        tuple: (成功数量, 失败数量)
    """
    input_dir = config["input_dir"]
    output_dir = config["output_dir"]
    images_dir = config.get("images_dir", "")  # 自定义图片目录
    output_format = config["output_format"]
    file_patterns = config["file_patterns"]
    extract_images = config["extract_images"]
    include_metadata = config["include_metadata"]
    preserve_line_breaks = config["preserve_line_breaks"]
    use_code_block = config["use_code_block"]
    code_language = config["code_language"]
    force_convert = config["force_convert"]
    recursive_search = config["recursive_search"]
    remove_image_attrs = config["remove_image_attrs"]
    convert_to_webp = config.get("convert_to_webp", True)
    webp_quality = config.get("webp_quality", 85)
    delete_original_images = config.get("delete_original_images", True)
    
    # 检查输入目录是否存在
    if not os.path.exists(input_dir):
        print(f"✗ 输入目录不存在: {input_dir}")
        return 0, 0
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    # 获取所有匹配的文件
    all_files = []
    for pattern in file_patterns:
        if recursive_search:
            # 递归搜索
            for root, dirs, files in os.walk(input_dir):
                for file in files:
                    if fnmatch.fnmatch(file, pattern):
                        all_files.append(os.path.join(root, file))
        else:
            # 非递归搜索
            pattern_files = glob.glob(os.path.join(input_dir, pattern))
            all_files.extend([f for f in pattern_files if os.path.isfile(f)])
    
    # 去重
    all_files = list(set(all_files))
    total_files = len(all_files)
    
    if total_files == 0:
        print(f"✗ 未找到匹配的文件!")
        print(f"  输入目录: {input_dir}")
        print(f"  文件模式: {', '.join(file_patterns)}")
        return 0, 0
    
    print(f"\n开始批量转换:")
    print(f"  输入目录: {input_dir}")
    print(f"  输出目录: {output_dir}")
    print(f"  输出格式: {output_format}")
    print(f"  文件模式: {', '.join(file_patterns)}")
    print(f"  共找到 {total_files} 个文件")
    
    # 显示选项
    options = []
    if extract_images:
        options.append("提取图片")
    if include_metadata:
        options.append("包含元数据")
    if preserve_line_breaks:
        options.append("保留换行符")
    if use_code_block:
        options.append("使用代码块")
        if code_language:
            options.append(f"代码语言: {code_language}")
    if force_convert:
        options.append("强制转换")
    if recursive_search:
        options.append("递归搜索")
    if remove_image_attrs:
        options.append("移除图片宽高")
    if convert_to_webp:
        options.append(f"转换WebP(质量:{webp_quality})")
    
    if options:
        print(f"  转换选项: {', '.join(options)}")
    
    print("\n" + "=" * 60)
    
    # 处理每个文件
    success_count = 0
    fail_count = 0
    
    for i, file_path in enumerate(all_files, 1):
        try:
            file_name = os.path.basename(file_path)
            print(f"\n[{i}/{total_files}] 正在处理: {file_name}")
            
            # 设置输出路径
            doc_name = os.path.splitext(os.path.basename(file_path))[0]
            
            # 如果是递归搜索,保留相对目录结构
            if recursive_search:
                # 获取相对路径
                rel_path = os.path.relpath(os.path.dirname(file_path), input_dir)
                # 如果不是根目录,创建对应的输出子目录
                if rel_path != '.':
                    output_subdir = os.path.join(output_dir, rel_path)
                    os.makedirs(output_subdir, exist_ok=True)
                    output_file_dir = output_subdir
                else:
                    output_file_dir = output_dir
            else:
                output_file_dir = output_dir
            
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
            output_file = os.path.join(output_file_dir, f"{doc_name}{ext}")
            
            # 检测文件格式
            input_format = "自动检测"
            if force_convert:
                # 如果强制转换,尝试检测格式,如果检测不到则使用markdown
                detected_format = detect_format(file_path)
                if not detected_format or detected_format not in list_supported_formats()[0]:
                    print(f"  ⚠ 文件格式不受支持,尝试作为纯文本/markdown处理")
                    input_format = "markdown"  # 强制使用markdown作为输入格式
            
            # 转换文件
            result = convert_document(
                file_path, 
                output_file, 
                output_format,
                extract_images,
                include_metadata,
                preserve_line_breaks,
                input_format,  # 使用检测到的或强制的输入格式
                use_code_block,
                code_language,
                remove_image_attrs,
                convert_to_webp,
                webp_quality,
                delete_original_images,
                images_dir if images_dir else None  # 自定义图片目录
            )
            
            if result:
                success_count += 1
                print(f"  ✓ 转换成功: {os.path.basename(output_file)}")
            else:
                fail_count += 1
                print(f"  ✗ 转换失败")
            
        except Exception as e:
            fail_count += 1
            print(f"  ✗ 处理出错: {str(e)}")
    
    return success_count, fail_count


def main():
    """主程序"""
    print("=" * 60)
    print("批量文档转换工具 - 终端版本")
    print("=" * 60)
    
    # 检查 pandoc 是否存在
    if not os.path.exists(PANDOC_PATH):
        print(f"\n✗ 未找到 pandoc: {PANDOC_PATH}")
        print("请确保pandoc.exe在正确的位置。")
        safe_input("按回车键退出...")
        sys.exit(1)
    
    print(f"\n✓ 找到 pandoc: {PANDOC_PATH}")
    
    # 加载配置
    print("\n加载配置...")
    config = load_config()
    
    # 执行批量转换
    print("\n准备转换...")
    success_count, fail_count = convert_batch(config)
    
    # 显示结果
    print("\n" + "=" * 60)
    print("转换完成!")
    print(f"  成功: {success_count} 个文件")
    print(f"  失败: {fail_count} 个文件")
    
    if success_count > 0:
        print(f"\n✓ 输出目录: {config['output_dir']}")
    
    print("=" * 60)
    
    # 等待用户按键
    safe_input("按回车键退出...")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n程序运行出错: {str(e)}")
        import traceback
        traceback.print_exc()
        safe_input("按回车键退出...")
        sys.exit(1)

