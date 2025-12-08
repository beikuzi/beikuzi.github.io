# Notion 集成工具

将博客文章同步到 Notion，使用 Notion AI 编辑后拉回本地。

## 工作流程

```
article/md  ──[sync/push]──►  Notion (AI编辑)
                                 │
                            [pull/拉取]
                                 ▼
                          article_notion (预览检查)
                                 │
                            [merge/合并]
                                 ▼
                          article/md_mod (覆盖层)
                                 │
                            [blog_cli]
                                 ▼
                          assets/articles (部署)
```

## 快速开始

### 1. 配置密钥

编辑 `.config/notion.json`，填入集成密钥和页面ID：

```json
{
    "integration_secret": "secret_xxx",
    "parent_page_id": "页面ID"
}
```

### 2. 安装依赖

```bash
pip install requests
```

## 命令一览

| 命令 | 作用 |
|------|------|
| `python _notion/notion_sync.py` | **增量同步** - 只同步新文章，跳过已存在的 |
| `python _notion/clear_and_sync.py` | **全量同步** - 清空Notion页面后重新同步所有文章 |
| `python _notion/notion_pull.py` | **拉取** - 从Notion拉取文章到 article_notion |
| `python _notion/notion_merge.py` | **合并** - 将 article_notion 合并到 md_mod |

### 同步脚本选择
- **`notion_sync.py`** - 智能去重，已存在的文章会跳过，适合日常使用
- **`clear_and_sync.py`** - 全部重新同步，适合需要完全覆盖的情况

## 完整使用流程

### Step 1: 推送文章到 Notion
```bash
python _notion/clear_and_sync.py
```

### Step 2: 在 Notion 中编辑
- 打开 Notion 页面
- 使用 Notion AI 编辑文章
- 添加/修改内容

### Step 3: 拉取修改
```bash
python _notion/notion_pull.py
```
- 选择要拉取的文章
- 文章保存到 `article_notion/` 目录

### Step 4: 检查并合并
```bash
python _notion/notion_merge.py
```
- 查看文章状态（新修改/无变化/全新）
- 选择要合并的文章
- 合并到 `article/md_mod/`

### Step 5: 部署
```bash
blog_cli.exe
```
- 将 md + md_mod 合并部署到 assets/articles

## 目录说明

| 目录 | 作用 |
|------|------|
| `article/md/` | 原始文章 |
| `article/md_mod/` | 修改覆盖层 |
| `article_notion/` | Notion拉取的预览目录 |
| `assets/articles/` | 最终部署目录 |

## 图片处理

### 推送到 Notion
- 相对路径 `./images/xxx` → 绝对路径 `https://beikuzi.github.io/...`
- ⚠️ 新图片需要先 `git push` 部署到 GitHub Pages，才能在 Notion 中显示

### 从 Notion 拉取
- GitHub Pages 图片 URL → 自动转回相对路径
- **Notion 托管的图片** → 先下载到 `article_notion/images/`
- 其他外部图片 → 保持原 URL

### 合并时
- 文章: `article_notion/*.md` → `article/md_mod/`
- 图片: `article_notion/images/` → `article/images/`

### 图片目录结构
```
article_notion/          # 拉取预览目录
├── 文章A.md
├── 文章B.md
└── images/              # 拉取的图片（预览）
    └── 文章A/
        └── media/
            └── image1.png

article/                 # 正式文章目录
├── md/                  # Word转换的md文件
├── md_mod/              # 修改覆盖层
├── images/              # 统一图片目录
│   ├── 文章A/
│   │   └── media/
│   │       └── image1.png
│   └── 文章B/
│       └── media/
│           └── image1.png
└── word/                # Word源文件
```

## 文件说明

| 文件 | 说明 |
|------|------|
| `clear_and_sync.py` | 推送脚本（清空+同步） |
| `notion_pull.py` | 拉取脚本 |
| `notion_merge.py` | 合并脚本 |
| `notion_api_test.py` | API 测试工具 |
| `create_blog_page.py` | 创建页面工具 |

## 安全提示

⚠️ **密钥安全**：不要将 `.config/notion.json` 中的密钥上传到公开仓库！
