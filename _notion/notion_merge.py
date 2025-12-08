"""
Notion 文章合并脚本 (notion_merge.py)
将 article_notion 中的文章和图片合并到 article/md_mod 和 article/images
"""
import json
import shutil
from pathlib import Path
from datetime import datetime

# 配置路径
PROJECT_ROOT = Path(__file__).parent.parent
DEPLOY_CONFIG = PROJECT_ROOT / ".config" / "deploy.json"

# 源目录（从Notion拉取的）
NOTION_DIR = PROJECT_ROOT / "article_notion"
NOTION_IMAGES_DIR = NOTION_DIR / "images"

# 图片目标目录
IMAGES_TARGET_DIR = PROJECT_ROOT / "article" / "images"

def load_deploy_config():
    with open(DEPLOY_CONFIG, 'r', encoding='utf-8') as f:
        return json.load(f)


def get_file_preview(filepath: Path, lines: int = 5) -> str:
    """获取文件前几行预览"""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.readlines()[:lines]
        return ''.join(content)
    except:
        return "(无法读取)"


def compare_files(file1: Path, file2: Path) -> bool:
    """比较两个文件是否相同"""
    try:
        with open(file1, 'r', encoding='utf-8') as f1:
            content1 = f1.read()
        with open(file2, 'r', encoding='utf-8') as f2:
            content2 = f2.read()
        return content1 == content2
    except:
        return False


def merge_images() -> int:
    """
    合并图片目录
    
    Returns:
        合并的图片数量
    """
    if not NOTION_IMAGES_DIR.exists():
        return 0
    
    # 统计图片数量
    image_count = 0
    
    # 遍历 article_notion/images 下的所有文章图片目录
    for article_dir in NOTION_IMAGES_DIR.iterdir():
        if not article_dir.is_dir():
            continue
        
        # 目标目录
        target_article_dir = IMAGES_TARGET_DIR / article_dir.name
        
        # 合并/覆盖整个文章图片目录
        if target_article_dir.exists():
            # 合并：复制新文件，覆盖已存在的
            for src_file in article_dir.rglob("*"):
                if src_file.is_file():
                    rel_path = src_file.relative_to(article_dir)
                    dst_file = target_article_dir / rel_path
                    dst_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, dst_file)
                    image_count += 1
        else:
            # 目标不存在，直接复制整个目录
            shutil.copytree(article_dir, target_article_dir)
            for f in target_article_dir.rglob("*"):
                if f.is_file():
                    image_count += 1
    
    return image_count


def clean_notion_dir():
    """清空 article_notion 目录（保留目录本身）"""
    # 清空 md 文件
    for f in NOTION_DIR.glob("*.md"):
        f.unlink()
    
    # 清空 images 目录
    if NOTION_IMAGES_DIR.exists():
        shutil.rmtree(NOTION_IMAGES_DIR)


def main():
    print("=" * 50)
    print("Notion 文章合并工具")
    print("=" * 50)
    print()
    
    deploy_config = load_deploy_config()
    
    # 目标目录
    target_dir = PROJECT_ROOT / deploy_config.get('input_mod', 'article/md_mod')
    target_dir.mkdir(parents=True, exist_ok=True)
    
    # 原始文章目录（用于比较）
    original_dir = PROJECT_ROOT / deploy_config.get('input_md', 'article/md')
    
    print(f"📥 源目录: {NOTION_DIR}")
    print(f"📤 文章目标: {target_dir}")
    print(f"🖼️ 图片目标: {IMAGES_TARGET_DIR}")
    print()
    
    if not NOTION_DIR.exists():
        print("❌ article_notion 目录不存在")
        print("   请先运行 notion_pull.py 拉取文章")
        return
    
    # 获取所有文章
    md_files = list(NOTION_DIR.glob("*.md"))
    
    # 检查是否有图片
    has_images = NOTION_IMAGES_DIR.exists() and any(NOTION_IMAGES_DIR.iterdir())
    
    if not md_files and not has_images:
        print("📭 article_notion 中没有内容")
        return
    
    # 显示文章列表
    if md_files:
        print(f"📚 找到 {len(md_files)} 篇文章:")
        print()
        
        # 分析每篇文章的状态
        articles = []
        for i, f in enumerate(md_files, 1):
            name = f.stem
            target_file = target_dir / f.name
            original_file = original_dir / f.name
            
            # 判断状态
            if target_file.exists():
                if compare_files(f, target_file):
                    status = "📗 已合并(无变化)"
                else:
                    status = "📙 已存在(有更新)"
            elif original_file.exists():
                if compare_files(f, original_file):
                    status = "📘 与原文相同"
                else:
                    status = "📕 新修改"
            else:
                status = "📓 全新文章"
            
            articles.append({
                'index': i,
                'name': name,
                'file': f,
                'target': target_file,
                'status': status
            })
            
            print(f"   {i}. {status} {name}")
    else:
        articles = []
        print("📭 没有文章")
    
    # 显示图片信息
    if has_images:
        image_dirs = [d for d in NOTION_IMAGES_DIR.iterdir() if d.is_dir()]
        print()
        print(f"🖼️ 找到 {len(image_dirs)} 个文章的图片目录")
    
    print()
    print("🔄 开始合并...")
    print()
    
    # 合并文章
    success = 0
    for article in articles:
        src = article['file']
        dst = article['target']
        name = article['name']
        
        try:
            print(f"📄 {name}")
            shutil.copy2(src, dst)
            print(f"   ✅ 已合并到 {dst.relative_to(PROJECT_ROOT)}")
            success += 1
        except Exception as e:
            print(f"   ❌ 失败: {e}")
        
        print()
    
    # 合并图片
    if has_images:
        print("🖼️ 合并图片...")
        image_count = merge_images()
        print(f"   ✅ 合并了 {image_count} 个图片文件到 {IMAGES_TARGET_DIR.relative_to(PROJECT_ROOT)}")
        print()
    
    print("=" * 50)
    print(f"完成! 文章: {success}/{len(articles)} 篇")
    if has_images:
        print(f"      图片: {image_count} 个")
    print()
    
    # 自动清空 article_notion
    clean_notion_dir()
    print("✅ article_notion 已清空")
    
    print()
    print("💡 下一步:")
    print("   运行 blog_cli.exe 部署文章到 assets/articles")


if __name__ == "__main__":
    main()
