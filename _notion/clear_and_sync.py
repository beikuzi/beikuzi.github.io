"""
清空页面并同步文章 - 优化版
支持: 表格、折叠块、有序列表、嵌套列表、分批上传
"""
import json
import re
import requests
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
CONFIG_PATH = PROJECT_ROOT / ".config" / "notion.json"
DEPLOY_CONFIG = PROJECT_ROOT / ".config" / "deploy.json"

# GitHub Pages 基础URL（用于图片绝对路径）
GITHUB_PAGES_BASE = "https://beikuzi.github.io/assets/articles"

def load_config():
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)

def load_deploy_config():
    with open(DEPLOY_CONFIG, 'r', encoding='utf-8') as f:
        return json.load(f)


class NotionAPI:
    BASE_URL = "https://api.notion.com/v1"
    
    def __init__(self, secret: str):
        self.headers = {
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "Notion-Version": "2022-06-28"
        }
    
    def get_block_children(self, block_id: str) -> list:
        """获取块的子块"""
        response = requests.get(
            f"{self.BASE_URL}/blocks/{block_id}/children",
            headers=self.headers,
            params={"page_size": 100}
        )
        if response.status_code == 200:
            return response.json().get('results', [])
        return []
    
    def delete_block(self, block_id: str) -> bool:
        """删除块"""
        response = requests.delete(
            f"{self.BASE_URL}/blocks/{block_id}",
            headers=self.headers
        )
        return response.status_code == 200
    
    def append_blocks(self, parent_id: str, blocks: list) -> bool:
        """向页面追加块"""
        if not blocks:
            return True
        
        response = requests.patch(
            f"{self.BASE_URL}/blocks/{parent_id}/children",
            headers=self.headers,
            json={"children": blocks}
        )
        
        if response.status_code != 200:
            print(f"      ⚠️ append 失败: {response.status_code}")
            print(f"      {response.text[:300]}")
            return False
        return True
    
    def clear_page(self, page_id: str):
        """清空页面所有内容"""
        print(f"🧹 清空页面内容...")
        blocks = self.get_block_children(page_id)
        
        if not blocks:
            print("   页面已经是空的")
            return
        
        print(f"   找到 {len(blocks)} 个块，正在删除...")
        deleted = 0
        for block in blocks:
            if self.delete_block(block['id']):
                deleted += 1
        
        print(f"   ✅ 删除了 {deleted} 个块")
    
    def create_article_page(self, parent_id: str, title: str, content: str, icon: str = "📄") -> dict:
        """创建文章页面（支持分批上传超过100块的内容）"""
        # 将内容转换为Notion块
        all_blocks = self._markdown_to_blocks(content)
        total_blocks = len(all_blocks)
        
        # 第一批：创建页面时最多带100个块
        first_batch = all_blocks[:100]
        remaining = all_blocks[100:]
        
        payload = {
            "parent": {"page_id": parent_id},
            "icon": {"type": "emoji", "emoji": icon},
            "properties": {
                "title": {"title": [{"type": "text", "text": {"content": title}}]}
            },
            "children": first_batch
        }
        
        response = requests.post(
            f"{self.BASE_URL}/pages",
            headers=self.headers,
            json=payload
        )
        
        if response.status_code != 200:
            print(f"   ❌ 创建失败: {response.status_code}")
            print(f"   {response.text[:500]}")
            return {}
        
        result = response.json()
        page_id = result.get('id', '')
        
        # 分批追加剩余的块
        if remaining and page_id:
            batch_num = 1
            while remaining:
                batch = remaining[:100]
                remaining = remaining[100:]
                batch_num += 1
                print(f"      📦 追加第 {batch_num} 批 ({len(batch)} 块)...")
                if not self.append_blocks(page_id, batch):
                    print(f"      ⚠️ 第 {batch_num} 批追加失败")
        
        if total_blocks > 100:
            print(f"      📊 共 {total_blocks} 块，分 {(total_blocks + 99) // 100} 批上传")
        
        return result
    
    def _markdown_to_blocks(self, content: str) -> list:
        """Markdown 转 Notion 块"""
        blocks = []
        lines = content.split('\n')
        i = 0
        
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            # 计算缩进层级（用于嵌套列表）
            indent = len(line) - len(line.lstrip())
            indent_level = indent // 2  # 每2个空格算一级
            
            # 跳过空行
            if not stripped:
                i += 1
                continue
            
            # === 标题 ===
            if stripped.startswith('### '):
                blocks.append(self._heading_block(3, stripped[4:]))
            elif stripped.startswith('## '):
                blocks.append(self._heading_block(2, stripped[3:]))
            elif stripped.startswith('# '):
                blocks.append(self._heading_block(1, stripped[2:]))
            
            # === 代码块 ===
            elif stripped.startswith('```'):
                lang = stripped[3:].strip()
                code_lines = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith('```'):
                    code_lines.append(lines[i])
                    i += 1
                blocks.append(self._code_block('\n'.join(code_lines), lang))
            
            # === Callout 自定义标记 ===
            elif stripped.startswith(':::callout'):
                callout_match = re.match(r':::callout\[(.+?)\]\[(.+?)\]', stripped)
                emoji = '💡'
                color = 'default'
                if callout_match:
                    emoji = callout_match.group(1)
                    color = callout_match.group(2)
                callout_lines = []
                i += 1
                while i < len(lines) and not lines[i].strip() == ':::':
                    callout_lines.append(lines[i].strip())
                    i += 1
                blocks.append(self._callout_block('\n'.join(callout_lines), emoji, color))
            
            # === 折叠块 <details> ===
            elif stripped.startswith('<details>'):
                # 收集 details 内容
                summary = ""
                toggle_content = []
                i += 1
                in_summary = False
                
                while i < len(lines):
                    curr = lines[i].strip()
                    if curr.startswith('<summary>') and '</summary>' in curr:
                        # 单行 summary
                        summary = re.sub(r'</?summary>', '', curr).strip()
                    elif curr.startswith('<summary>'):
                        in_summary = True
                        summary = curr.replace('<summary>', '').strip()
                    elif '</summary>' in curr:
                        in_summary = False
                        summary += ' ' + curr.replace('</summary>', '').strip()
                    elif curr == '</details>':
                        i += 1
                        break
                    elif in_summary:
                        summary += ' ' + curr
                    else:
                        toggle_content.append(lines[i])
                    i += 1
                
                # 创建 toggle 块，内容作为子块
                toggle_block = self._toggle_block(summary.strip())
                if toggle_content:
                    # 递归解析子内容
                    child_blocks = self._markdown_to_blocks('\n'.join(toggle_content))
                    if child_blocks:
                        toggle_block['toggle']['children'] = child_blocks
                blocks.append(toggle_block)
                continue
            
            # === 表格 ===
            elif stripped.startswith('|') and '|' in stripped[1:]:
                table_lines = [stripped]
                i += 1
                while i < len(lines) and lines[i].strip().startswith('|'):
                    table_lines.append(lines[i].strip())
                    i += 1
                blocks.append(self._create_table_block(table_lines))
                continue
            
            # === To-do ===
            elif stripped.startswith('- ['):
                todo_match = re.match(r'-\s*\[([ xX])\]\s*(.*)', stripped)
                if todo_match:
                    checked = todo_match.group(1).lower() == 'x'
                    text = todo_match.group(2)
                    blocks.append(self._todo_block(text, checked))
                else:
                    blocks.append(self._bullet_block(stripped[2:]))
            
            # === 有序列表 ===
            elif re.match(r'^\d+\.\s+', stripped):
                match = re.match(r'^\d+\.\s+(.*)', stripped)
                if match:
                    blocks.append(self._numbered_block(match.group(1)))
            
            # === 无序列表（支持嵌套）===
            elif stripped.startswith('- ') or stripped.startswith('* '):
                text = stripped[2:]
                block = self._bullet_block(text)
                
                # 检查是否有嵌套的子列表
                child_items = []
                j = i + 1
                while j < len(lines):
                    next_line = lines[j]
                    next_stripped = next_line.strip()
                    next_indent = len(next_line) - len(next_line.lstrip())
                    
                    # 如果下一行缩进更深且是列表项
                    if next_indent > indent and (next_stripped.startswith('- ') or next_stripped.startswith('* ')):
                        child_items.append(next_line)
                        j += 1
                    else:
                        break
                
                if child_items:
                    # 递归解析子列表
                    child_blocks = self._markdown_to_blocks('\n'.join(child_items))
                    if child_blocks:
                        block['bulleted_list_item']['children'] = child_blocks
                    i = j - 1  # 跳过已处理的行
                
                blocks.append(block)
            
            # === 引用 ===
            elif stripped.startswith('> '):
                blocks.append(self._quote_block(stripped[2:]))
            
            # === 分隔线 ===
            elif stripped in ['---', '***', '___']:
                blocks.append({"object": "block", "type": "divider", "divider": {}})
            
            # === 图片 ===
            elif stripped.startswith('!['):
                match = re.match(r'!\[(.*?)\]\((.*?)\)', stripped)
                if match:
                    alt, url = match.groups()
                    if url.startswith('http://') or url.startswith('https://'):
                        blocks.append(self._image_block(url, alt))
                    elif url.startswith('./images/') or url.startswith('../images/'):
                        if url.startswith('./'):
                            absolute_url = GITHUB_PAGES_BASE + url[1:]
                        else:
                            absolute_url = GITHUB_PAGES_BASE + '/images/' + url.split('/images/', 1)[-1]
                        blocks.append(self._image_block(absolute_url, alt))
                    else:
                        blocks.append(self._paragraph_block(f"📷 [图片: {url}]"))
            
            # === 普通段落 ===
            else:
                # 检查是否是其他特殊格式（避免误判）
                # 不要合并连续行，每行单独处理
                text = stripped
                if len(text) > 2000:
                    text = text[:1997] + "..."
                blocks.append(self._paragraph_block(text))
            
            i += 1
        
        return blocks
    
    def _parse_rich_text(self, text: str) -> list:
        """解析 Markdown 内联格式"""
        rich_text = []
        
        pattern = re.compile(
            r'(\*\*(.+?)\*\*)|'      # **加粗**
            r'(\*(.+?)\*)|'           # *斜体*
            r'(`(.+?)`)|'             # `代码`
            r'(~~(.+?)~~)'            # ~~删除线~~
        )
        
        last_end = 0
        for match in pattern.finditer(text):
            if match.start() > last_end:
                plain_text = text[last_end:match.start()]
                if plain_text:
                    rich_text.append({"type": "text", "text": {"content": plain_text}})
            
            if match.group(1):
                rich_text.append({"type": "text", "text": {"content": match.group(2)}, "annotations": {"bold": True}})
            elif match.group(3):
                rich_text.append({"type": "text", "text": {"content": match.group(4)}, "annotations": {"italic": True}})
            elif match.group(5):
                rich_text.append({"type": "text", "text": {"content": match.group(6)}, "annotations": {"code": True}})
            elif match.group(7):
                rich_text.append({"type": "text", "text": {"content": match.group(8)}, "annotations": {"strikethrough": True}})
            
            last_end = match.end()
        
        if last_end < len(text):
            remaining = text[last_end:]
            if remaining:
                rich_text.append({"type": "text", "text": {"content": remaining}})
        
        if not rich_text:
            rich_text.append({"type": "text", "text": {"content": text}})
        
        return rich_text
    
    def _paragraph_block(self, text: str) -> dict:
        return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": self._parse_rich_text(text)}}
    
    def _heading_block(self, level: int, text: str) -> dict:
        type_name = f"heading_{level}"
        return {"object": "block", "type": type_name, type_name: {"rich_text": self._parse_rich_text(text)}}
    
    def _bullet_block(self, text: str) -> dict:
        return {"object": "block", "type": "bulleted_list_item", "bulleted_list_item": {"rich_text": self._parse_rich_text(text)}}
    
    def _numbered_block(self, text: str) -> dict:
        return {"object": "block", "type": "numbered_list_item", "numbered_list_item": {"rich_text": self._parse_rich_text(text)}}
    
    def _quote_block(self, text: str) -> dict:
        return {"object": "block", "type": "quote", "quote": {"rich_text": self._parse_rich_text(text)}}
    
    def _todo_block(self, text: str, checked: bool = False) -> dict:
        return {"object": "block", "type": "to_do", "to_do": {"rich_text": self._parse_rich_text(text), "checked": checked}}
    
    def _toggle_block(self, text: str) -> dict:
        return {"object": "block", "type": "toggle", "toggle": {"rich_text": self._parse_rich_text(text)}}
    
    def _callout_block(self, text: str, emoji: str = "💡", color: str = "default") -> dict:
        return {"object": "block", "type": "callout", "callout": {"rich_text": self._parse_rich_text(text), "icon": {"type": "emoji", "emoji": emoji}, "color": color}}
    
    def _code_block(self, code: str, language: str = "") -> dict:
        lang_map = {'python': 'python', 'py': 'python', 'javascript': 'javascript', 'js': 'javascript',
                    'typescript': 'typescript', 'ts': 'typescript', 'bash': 'bash', 'shell': 'bash',
                    'json': 'json', 'html': 'html', 'css': 'css', '': 'plain text'}
        notion_lang = lang_map.get(language.lower(), 'plain text')
        return {"object": "block", "type": "code", "code": {"rich_text": [{"type": "text", "text": {"content": code[:2000]}}], "language": notion_lang}}
    
    def _image_block(self, url: str, caption: str = "") -> dict:
        return {"object": "block", "type": "image", "image": {"type": "external", "external": {"url": url}, "caption": [{"type": "text", "text": {"content": caption}}] if caption else []}}
    
    def _create_table_block(self, table_lines: list) -> dict:
        """创建 Notion 表格块"""
        # 解析表格
        rows = []
        for line in table_lines:
            # 跳过分隔行 (如 |---|---|)
            if re.match(r'^\|[\s\-:|]+\|$', line):
                continue
            # 解析单元格
            cells = [cell.strip() for cell in line.strip('|').split('|')]
            rows.append(cells)
        
        if not rows:
            return self._paragraph_block("(空表格)")
        
        # 确定列数
        table_width = max(len(row) for row in rows)
        
        # 创建 table_row 子块 (注意：table_row 不需要 "object": "block")
        table_rows = []
        for row in rows:
            # 补齐列数
            while len(row) < table_width:
                row.append("")
            # cells 是二维数组：每个 cell 是一个 rich_text 数组
            cells = [[{"type": "text", "text": {"content": cell}}] if cell else [] for cell in row]
            table_rows.append({
                "type": "table_row",
                "table_row": {"cells": cells}
            })
        
        return {
            "object": "block",
            "type": "table",
            "table": {
                "table_width": table_width,
                "has_column_header": True,
                "has_row_header": False,
                "children": table_rows
            }
        }


def main():
    print("=" * 50)
    print("清空页面并同步文章 (优化版)")
    print("=" * 50)
    print()
    
    config = load_config()
    deploy_config = load_deploy_config()
    
    parent_id = config['parent_page_id']
    print(f"📌 目标页面: {parent_id}")
    print()
    
    api = NotionAPI(config['integration_secret'])
    
    # 1. 清空页面
    api.clear_page(parent_id)
    print()
    
    # 2. 获取文章
    articles_dir = PROJECT_ROOT / deploy_config.get('output', 'assets/articles')
    md_files = list(articles_dir.glob("*.md"))
    
    print(f"📚 找到 {len(md_files)} 篇文章:")
    for i, f in enumerate(md_files, 1):
        print(f"   {i}. {f.stem}")
    print()
    
    # 3. 同步文章
    print("🚀 开始同步...")
    print()
    
    success = 0
    for md_file in md_files:
        title = md_file.stem
        print(f"📄 同步: {title}")
        
        with open(md_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 尝试从文件名或内容中提取图标
        icon = "📄"
        if "API" in title or "api" in title:
            icon = "🔧"
        elif "功能" in title or "介绍" in title:
            icon = "📚"
        elif "python" in title.lower():
            icon = "🐍"
        
        result = api.create_article_page(parent_id, title, content, icon)
        if result:
            print(f"   ✅ 成功! URL: {result.get('url', 'N/A')}")
            success += 1
        print()
    
    print("=" * 50)
    print(f"完成! 成功同步 {success}/{len(md_files)} 篇文章")
    print()
    print(f"🔗 打开 Notion 查看: https://www.notion.so/{parent_id.replace('-', '')}")


if __name__ == "__main__":
    main()
