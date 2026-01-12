"""
Notion 文章拉取脚本 (notion_pull.py)
从 Notion 拉取修改后的文章到 article_notion 目录
支持自动下载 Notion 中的图片到本地
"""
import json
import re
import os
import hashlib
import requests
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse, unquote

# 配置路径
PROJECT_ROOT = Path(__file__).parent.parent
CONFIG_PATH = PROJECT_ROOT / ".config" / "notion.json"
DEPLOY_CONFIG = PROJECT_ROOT / ".config" / "deploy.json"

# GitHub Pages URL（用于转换回相对路径）
GITHUB_PAGES_BASE = "https://beikuzi.github.io/assets/articles"

# Notion 图片 URL 特征
NOTION_IMAGE_HOSTS = [
    'secure.notion-static.com',
    'prod-files-secure.s3',
    's3.us-west-2.amazonaws.com',
    'notion.so'
]

# 拉取目标目录
PULL_OUTPUT_DIR = PROJECT_ROOT / "article_notion"

# 图片下载目录（先下载到 article_notion/images，merge 时再合并到 article/images）
IMAGES_OUTPUT_DIR = PULL_OUTPUT_DIR / "images"


def load_config():
    """加载Notion配置"""
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)


def is_notion_image_url(url: str) -> bool:
    """判断是否是 Notion 托管的图片 URL"""
    if not url:
        return False
    parsed = urlparse(url)
    return any(host in parsed.netloc for host in NOTION_IMAGE_HOSTS)


def download_image(url: str, save_path: Path) -> bool:
    """
    下载图片到本地
    
    Args:
        url: 图片URL
        save_path: 保存路径
        
    Returns:
        是否成功
    """
    try:
        # 添加请求头，模拟浏览器
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        response = requests.get(url, headers=headers, timeout=30, stream=True)
        response.raise_for_status()
        
        # 确保目录存在
        save_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 保存文件
        with open(save_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        return True
    except Exception as e:
        print(f"      ⚠️ 下载图片失败: {e}")
        return False


def get_image_filename(url: str, index: int) -> str:
    """
    从 URL 生成图片文件名
    
    Args:
        url: 图片URL
        index: 图片序号
        
    Returns:
        文件名
    """
    parsed = urlparse(url)
    path = unquote(parsed.path)
    
    # 尝试从 URL 中提取原始文件名
    if '/' in path:
        original_name = path.split('/')[-1]
        # 清理文件名
        if '?' in original_name:
            original_name = original_name.split('?')[0]
        
        # 检查是否有有效扩展名
        name, ext = os.path.splitext(original_name)
        if ext.lower() in ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.bmp']:
            # 如果文件名太长或包含特殊字符，简化它
            if len(name) > 50 or not name.replace('-', '').replace('_', '').isalnum():
                name = f"image{index}"
            return f"{name}{ext}"
    
    # 无法提取有效文件名，生成一个
    # 尝试从 Content-Type 或 URL 猜测扩展名
    ext = '.png'  # 默认扩展名
    if '.jpg' in url.lower() or '.jpeg' in url.lower():
        ext = '.jpg'
    elif '.gif' in url.lower():
        ext = '.gif'
    elif '.webp' in url.lower():
        ext = '.webp'
    
    return f"image{index}{ext}"


def load_deploy_config():
    """加载部署配置"""
    with open(DEPLOY_CONFIG, 'r', encoding='utf-8') as f:
        return json.load(f)


class NotionPuller:
    """Notion内容拉取器"""
    
    BASE_URL = "https://api.notion.com/v1"
    
    def __init__(self, secret: str):
        self.headers = {
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "Notion-Version": "2022-06-28"
        }
        # 用于收集需要下载的图片
        self.images_to_download = []
        self.image_counter = 0
        self.current_article_title = ""
    
    def get_child_pages(self, parent_id: str) -> list:
        """获取父页面下的所有子页面"""
        url = f"{self.BASE_URL}/blocks/{parent_id}/children"
        pages = []
        
        try:
            response = requests.get(url, headers=self.headers, params={"page_size": 100})
            if response.status_code == 200:
                data = response.json()
                for block in data.get('results', []):
                    if block['type'] == 'child_page':
                        pages.append({
                            'id': block['id'],
                            'title': block['child_page']['title']
                        })
            else:
                print(f"❌ 获取子页面失败: {response.status_code}")
                print(f"   {response.text}")
        except Exception as e:
            print(f"❌ 异常: {e}")
        
        return pages
    
    def get_page_blocks(self, page_id: str) -> list:
        """获取页面的所有内容块"""
        url = f"{self.BASE_URL}/blocks/{page_id}/children"
        all_blocks = []
        has_more = True
        start_cursor = None
        
        while has_more:
            params = {"page_size": 100}
            if start_cursor:
                params["start_cursor"] = start_cursor
            
            response = requests.get(url, headers=self.headers, params=params)
            
            if response.status_code == 200:
                data = response.json()
                all_blocks.extend(data.get('results', []))
                has_more = data.get('has_more', False)
                start_cursor = data.get('next_cursor')
            else:
                print(f"❌ 获取内容失败: {response.status_code}")
                break
        
        return all_blocks
    
    def blocks_to_markdown(self, blocks: list, indent: int = 0) -> str:
        """将Notion块转换为Markdown"""
        md_lines = []
        indent_str = "  " * indent
        prev_type = None
        
        # 需要在前后加空行的块类型
        block_types_need_spacing = {'paragraph', 'heading_1', 'heading_2', 'heading_3', 'image', 'code', 'quote', 'callout', 'divider'}
        # 列表项不需要空行分隔（连续的列表项之间）
        list_types = {'bulleted_list_item', 'numbered_list_item', 'to_do'}
        
        for block in blocks:
            block_type = block.get('type', '')
            block_data = block.get(block_type, {})
            
            # 获取富文本内容
            rich_text = block_data.get('rich_text', [])
            text = self._extract_text(rich_text)
            
            # 判断是否需要在前面加空行
            need_blank_before = False
            if prev_type is not None:
                # 如果当前块或前一个块需要空行分隔，且不是连续的列表项
                if block_type in block_types_need_spacing or prev_type in block_types_need_spacing:
                    if not (block_type in list_types and prev_type in list_types):
                        need_blank_before = True
            
            if need_blank_before and md_lines and md_lines[-1] != '':
                md_lines.append('')
            
            if block_type == 'paragraph':
                if text:
                    md_lines.append(f"{indent_str}{text}")
                else:
                    md_lines.append("")
            
            elif block_type == 'heading_1':
                md_lines.append(f"# {text}")
            
            elif block_type == 'heading_2':
                md_lines.append(f"## {text}")
            
            elif block_type == 'heading_3':
                md_lines.append(f"### {text}")
            
            elif block_type == 'bulleted_list_item':
                md_lines.append(f"{indent_str}- {text}")
            
            elif block_type == 'numbered_list_item':
                md_lines.append(f"{indent_str}1. {text}")
            
            elif block_type == 'to_do':
                checked = "x" if block_data.get('checked', False) else " "
                md_lines.append(f"{indent_str}- [{checked}] {text}")
            
            elif block_type == 'toggle':
                md_lines.append(f"{indent_str}<details>")
                md_lines.append(f"{indent_str}<summary>{text}</summary>")
                md_lines.append("")
                # 递归获取 toggle 子内容
                if block.get('has_children', False):
                    child_blocks = self.get_page_blocks(block['id'])
                    if child_blocks:
                        child_md = self.blocks_to_markdown(child_blocks, indent)
                        md_lines.append(child_md)
                md_lines.append(f"{indent_str}</details>")
            
            elif block_type == 'code':
                language = block_data.get('language', '')
                md_lines.append(f"```{language}")
                md_lines.append(text)
                md_lines.append("```")
            
            elif block_type == 'quote':
                for line in text.split('\n'):
                    md_lines.append(f"> {line}")
            
            elif block_type == 'divider':
                md_lines.append("---")
            
            elif block_type == 'callout':
                icon = block_data.get('icon', {})
                emoji = icon.get('emoji', '💡') if icon else '💡'
                color = block_data.get('color', 'default')
                # 使用自定义标记保留完整信息，方便还原
                md_lines.append(f":::callout[{emoji}][{color}]")
                md_lines.append(text)
                # 如果有子内容
                if block.get('has_children', False):
                    child_blocks = self.get_page_blocks(block['id'])
                    if child_blocks:
                        child_md = self.blocks_to_markdown(child_blocks, indent)
                        md_lines.append(child_md)
                md_lines.append(":::")
            
            elif block_type == 'table':
                # 获取表格子块（行）
                if block.get('has_children', False):
                    rows = self.get_page_blocks(block['id'])
                    if rows:
                        for i, row in enumerate(rows):
                            if row.get('type') == 'table_row':
                                cells = row.get('table_row', {}).get('cells', [])
                                cell_texts = [self._extract_cell_text(c) for c in cells]
                                md_lines.append('| ' + ' | '.join(cell_texts) + ' |')
                                # 表头后加分隔线
                                if i == 0:
                                    md_lines.append('|' + '---|' * len(cells))
            
            elif block_type == 'image':
                img_data = block_data
                if img_data.get('type') == 'external':
                    url = img_data['external']['url']
                elif img_data.get('type') == 'file':
                    url = img_data['file']['url']
                else:
                    url = ''
                caption = self._extract_text(img_data.get('caption', []))
                if url:
                    # 将 GitHub Pages 绝对路径转回相对路径（md文件在md子目录中，所以用../）
                    if url.startswith(GITHUB_PAGES_BASE):
                        # 从 https://xxx/assets/articles/images/... 提取 /images/... 部分
                        relative_part = url[len(GITHUB_PAGES_BASE):]
                        local_url = ".." + relative_part
                        md_lines.append(f"![{caption}]({local_url})")
                    # 检测 Notion 托管的图片，准备下载
                    elif is_notion_image_url(url):
                        self.image_counter += 1
                        filename = get_image_filename(url, self.image_counter)
                        # 生成本地路径：../images/文章名/media/filename（因为md文件在md子目录中）
                        local_path = f"../images/{self.current_article_title}/media/{filename}"
                        # 记录需要下载的图片
                        self.images_to_download.append({
                            'url': url,
                            'filename': filename,
                            'local_path': local_path
                        })
                        md_lines.append(f"![{caption}]({local_path})")
                    else:
                        # 其他外部图片保持原样
                        md_lines.append(f"![{caption}]({url})")
            
            elif block_type == 'child_page':
                # 跳过子页面
                pass
            
            # 处理嵌套块
            if block.get('has_children', False) and block_type not in ['child_page']:
                child_blocks = self.get_page_blocks(block['id'])
                if child_blocks:
                    child_md = self.blocks_to_markdown(child_blocks, indent + 1)
                    md_lines.append(child_md)
            
            prev_type = block_type
        
        return '\n'.join(md_lines)
    
    def reset_image_state(self, article_title: str):
        """重置图片状态，准备处理新文章"""
        self.images_to_download = []
        self.image_counter = 0
        self.current_article_title = article_title
    
    def download_images(self, images_base_dir: Path) -> int:
        """
        下载收集到的所有图片
        
        Args:
            images_base_dir: 图片保存的基础目录
            
        Returns:
            成功下载的数量
        """
        if not self.images_to_download:
            return 0
        
        success = 0
        article_images_dir = images_base_dir / self.current_article_title / "media"
        article_images_dir.mkdir(parents=True, exist_ok=True)
        
        for img_info in self.images_to_download:
            save_path = article_images_dir / img_info['filename']
            print(f"      📥 下载: {img_info['filename']}")
            
            if download_image(img_info['url'], save_path):
                success += 1
        
        return success
    
    def _extract_cell_text(self, cell: list) -> str:
        """从表格单元格提取文本"""
        return self._extract_text(cell)
    
    def _extract_text(self, rich_text: list) -> str:
        """从富文本中提取纯文本，保留格式标记"""
        result = []
        for item in rich_text:
            text = item.get('plain_text', '')
            annotations = item.get('annotations', {})
            
            # 应用格式
            if annotations.get('bold'):
                text = f"**{text}**"
            if annotations.get('italic'):
                text = f"*{text}*"
            if annotations.get('strikethrough'):
                text = f"~~{text}~~"
            if annotations.get('code'):
                text = f"`{text}`"
            
            # 处理链接
            href = item.get('href')
            if href and not annotations.get('code'):
                text = f"[{text}]({href})"
            
            result.append(text)
        
        return ''.join(result)


def main():
    print("=" * 50)
    print("Notion 文章拉取工具 (脚本B)")
    print("=" * 50)
    print()
    
    # 加载配置
    config = load_config()
    deploy_config = load_deploy_config()
    
    parent_id = config.get('parent_page_id', '')
    if not parent_id:
        print("❌ 未配置 parent_page_id")
        return
    
    # 输出到 article_notion 目录（预览/检查）
    output_dir = PULL_OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"📁 输出目录: {output_dir}")
    print(f"   (预览目录，确认后用 notion_merge.py 合并到 md_mod)")
    print(f"📌 父页面ID: {parent_id}")
    print()
    
    # 初始化拉取器
    puller = NotionPuller(config['integration_secret'])
    
    # 获取子页面（文章）
    print("🔍 获取文章列表...")
    pages = puller.get_child_pages(parent_id)
    
    if not pages:
        print("📭 没有找到文章")
        return
    
    print(f"📚 找到 {len(pages)} 篇文章:")
    for i, page in enumerate(pages, 1):
        print(f"   {i}. {page['title']}")
    print()
    
    # 自动拉取全部文章
    selected = pages
    
    print()
    print(f"📥 开始拉取 {len(selected)} 篇文章...")
    print()
    
    success = 0
    total_images = 0
    
    for page in selected:
        title = page['title']
        page_id = page['id']
        
        print(f"📄 拉取: {title}")
        
        # 重置图片状态
        puller.reset_image_state(title)
        
        # 获取页面内容
        blocks = puller.get_page_blocks(page_id)
        
        # 转换为Markdown（不自动添加标题，保持原样）
        md_content = puller.blocks_to_markdown(blocks)
        full_content = md_content
        
        # 保存文件
        filename = f"{title}.md"
        filepath = output_dir / filename
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(full_content)
        
        print(f"   ✅ 保存到: {filepath}")
        
        # 下载 Notion 图片
        if puller.images_to_download:
            print(f"   🖼️ 发现 {len(puller.images_to_download)} 张 Notion 图片，开始下载...")
            downloaded = puller.download_images(IMAGES_OUTPUT_DIR)
            total_images += downloaded
            print(f"   ✅ 成功下载 {downloaded} 张图片")
        
        success += 1
    
    print()
    print("=" * 50)
    print(f"完成! 成功拉取 {success}/{len(selected)} 篇")
    if total_images > 0:
        print(f"      下载了 {total_images} 张图片到 {IMAGES_OUTPUT_DIR}")
    print()
    print("💡 下一步:")
    print(f"   1. 检查 {output_dir} 中的文章和图片")
    print("   2. 运行 python _notion/notion_merge.py 合并文章和图片到 article/")
    print("   3. 运行 blog_cli.exe 部署文章")


if __name__ == "__main__":
    main()

