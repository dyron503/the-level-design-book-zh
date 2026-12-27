# 翻译工作流与文件结构

[返回首页](README.md) · [参与翻译](#参与翻译) · [文件结构](#文件结构) · [维护术语表](#维护术语表) · [同步与版本管理](#同步与版本管理)

## 参与翻译

### 1. 安装工具

准备 Git、Python 3.11 或更高版本、curl 7.71 或更高版本。Fork 仓库并克隆到本地，在仓库根目录打开终端。以下命令适用于 Windows PowerShell。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m book status
```

macOS 或 Linux 可用 `python3 -m venv .venv` 创建环境，再运行 `source .venv/bin/activate`。后续命令相同。

### 2. 选择章节并开稿

从状态列表中选择章节，记下第一列的固定编号。以[《门》](process/scripting/doors.md)为例，运行以下命令。

```sh
python -m book start P0036
```

工具会准备英文原文和本地图片，并打印草稿路径与开稿版本号。打开 `translation/drafts/active/P0036/`，对照 `en.md` 编辑 **`zh.md`**。已有译文会作为草稿起点。再次运行同一命令可找回路径和版本号，不会覆盖草稿。

草稿只保存在本机，Git 不会备份。翻译时请保留图片署名、来源链接和 GitBook 特殊标记。遇到不确定的译名，可以用 `python -m book glossary search flow` 查询。新增或修订术语时，直接编辑[术语表](appendix/glossary.md)，再运行 `python -m book glossary sort` 排序。

图片下载因网络问题失败时，可以先翻译正文。请保留草稿里的 `book-pending:` 占位地址，保存编辑后重新运行同一条 `start` 命令补图。工具只替换占位地址，补图后请在编辑器中重新加载文件。中文稿仍有占位地址时不能写入正式页面。

### 3. 核对、写入并提交

先用开稿时的版本号预览差异。以下命令中的 `REV` 需替换为 `start` 打印的版本号。

```sh
python -m book glossary check P0036
python -m book finish P0036 --rev REV
```

第一条命令仅提示可能遗漏的译名。确认译文、图片和目录无误后，再执行以下命令。**`--apply` 会写入中文页面，并把该版本标记为已审校。**

```sh
python -m book finish P0036 --rev REV --apply
python -m book check
git status --short
```

在个人分支提交本次译文、所需图片、更新的索引及相关目录或术语变更。推送至自己的 Fork 后，向 [dyron503/the-level-design-book-zh](https://github.com/dyron503/the-level-design-book-zh) 的 `main` 分支发起 PR，注明章节编号、翻译范围和待讨论的译名。

### 4. 跟进原书更新

| 命令 | 用途 |
| --- | --- |
| `python -m book sync` | 从英文原站更新索引和快照，保留中文文件及草稿 |
| `python -m book status` | 查看新增、占位、待核对、已审或待更新的章节 |
| `python -m book diff P0015` | 对比上次审校与最新英文。首次核对时显示完整原文 |
| `python -m book check` | 检查路径冲突、快照、目录内页面、本地图片引用和术语表 |
| `python -m unittest discover -s tests` | 运行离线回归测试 |

首页的进度表是手动更新的快照。运行 `python -m book status` 可以查看本机各页的最新状态，包括正在翻译的草稿。

## 文件结构

```text
.
├── README.md                  GitBook 首页与翻译进度
├── SUMMARY.md                 中文目录和章节顺序
├── what_is_level_design.md    导读
├── process/                   第一册 · 流程
├── culture/                   第二册 · 文化
├── studies/                   第三册 · 研究
├── learning/                  第四册 · 教育
├── appendix/                  附录、资源与版权信息
│   └── glossary.md            中英文术语表
├── .gitbook/assets/           书稿引用的图片
├── translation/
│   ├── pages.json             固定编号、路径和审校版本
│   ├── sources/               按章节编号和版本保存的英文快照
│   ├── assets.json            已跟踪的原书图片
│   ├── legacy-assets.json     旧图片名与迁移路径的对应关系
│   └── drafts/                本地翻译草稿与存档，Git 忽略
├── book/                      命令行、同步、图片与术语工具
├── tests/                     自动化测试
├── .github/workflows/         原书同步与 PR 术语检查
├── requirements.txt           Python 依赖
└── TRANSLATION_WORKFLOW.md    翻译工作流与文件结构
```

首次开稿时加 `--keep-original` 可保留原图。下载缓存和原始响应位于 `.cache/book/`。草稿另存于 `translation/drafts/active/编号/`，其中 `state.json` 记录开稿版本和中文文件校验值。写入成功后，工具会在同一父目录下将草稿改名存档。

## 维护术语表

[公共术语表](appendix/glossary.md) 是唯一维护的词表。首次从 Notion「专有名词表」迁入，原表的含义、迭代译名及备注收在第三列。请直接在 Markdown 表格中添加或修改词条，随翻译 PR 一起审核。每行依次填写英文、中文和备注，缺译写“待译”，多种译法用“／”分隔，备注内换行用 `<br>`。保留文件开头的说明和表头。可在任意现有表格末尾添加新行，再运行排序命令重新分组。

```powershell
python -m book glossary search flow
python -m book glossary sort
python -m book glossary check
python -m book glossary check P0015
```

查询支持中英文。PR 校验和 `book check` 检查目录入口、表格格式、排序和重复英文词条。大小写、全半角括号等差异会归为同一词条，同名异义可用括号注明语境。只有手动指定章节才会提示可能遗漏的译名，优先读取本地草稿，否则对比最新英文和中文页。按整页字面匹配，不能判定语境或每一次出现是否正确，提示不阻止提交。开稿和同步均不提取术语。

批量导入可用 `python -m book glossary import-csv terms.csv --english 原文 --chinese 译文 --note 含义`。默认仅预览，核对后加 `--apply`。请使用 UTF-8 CSV，先处理空译名和冲突行。只导入指定列，省略 `--note` 可排除备注。原始导出包无需提交。

## 存量图片迁移

原有 121 个图片文件已去重为 109 个 WebP 文件。静态图无损压缩，动画保留原始文件。17 篇译文共更新 117 处引用。两份独有但未引用的图片以 `unused-` 开头，保留备查。`translation/legacy-assets.json` 记录原始文件名、哈希、图号、尺寸和迁移路径。开稿时按像素匹配复用存量图片，并为未匹配的新图分配新号。存量图片没有强行绑定到英文图片地址，开稿配对后才进入定期换图检查。

## 同步与版本管理

翻译者可以直接使用仓库里的英文快照。维护者运行 `python -m book sync` 时，工具从[原书索引](https://book.leveldesignbook.com/llms.txt)读取目录，按固定编号保存英文 Markdown 快照。文件使用 `.txt` 后缀，路径为 `translation/sources/编号/版本.txt`。

- **翻译期间原书更新**。继续用开稿版本完成审校。写入后页面会显示「待更新」，用 `diff` 查看后续变化。
- **中文文件被其他人修改**。工具会停止写入。把旧草稿目录移到安全位置，重新开稿后手动合并。
- **原书同时新增和下线页面**。先排查改名或迁移。确认改名后，在 [pages.json](translation/pages.json) 中更新原记录的 `slug`，将旧路径加入 `aliases` 数组。确认是独立增删时才运行 `python -m book sync --accept-changes`。大量页面消失时请先检查索引。
- **图片未核验**。已跟踪图片会在同步时重验。下载失败时保留旧记录，下次同步重试。未开稿的图片只比较引用地址。提交前请预览复杂表格、外部嵌入、图注和章节锚点。

### GitHub Actions

[原书同步工作流](.github/workflows/book-sync.yml) 合入默认分支后，需要启用 Actions，并允许工作流写入自动化分支和创建 PR。工作流每周一北京时间 09:17 触发，也可手动运行。有变化时，它会从 `automation/book-sync` 分支发起或更新 PR，由维护者审核合并。合并英文快照不会改变中文审校记录。

[术语表检查](.github/workflows/glossary.yml) 在 PR 中运行，校验表格格式、排序、重复项及目录入口。章节译名由译者按需手动检查。
