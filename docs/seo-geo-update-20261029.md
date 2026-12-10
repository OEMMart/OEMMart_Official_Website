# 博客与 SEO 工具用法

本文说明官网博客版块的本地预览、文章发布和检查命令。需要 Python 3.10 或更高版本，无第三方依赖。

## 本地预览

```powershell
python tools/seo.py check
python tools/preview.py
```

打开 [资源中心](http://127.0.0.1:4178/blog/)、[示例指南](http://127.0.0.1:4178/blog/rfi-rfq-rfp.html)、[术语页](http://127.0.0.1:4178/glossary/)。预览只监听本机，响应带 `X-Robots-Tag: noindex`，并阻止外部表单提交和第三方脚本。

要验证禁用脚本时的阅读体验，另开终端运行 `python tools/preview.py --port 4179 --no-javascript`。

## 从 Markdown 稿子发布文章

稿子是带 front matter 的 Markdown，必填 `id`、`title`、`path`、`written`。

```powershell
# 1. 未审稿：只生成本地预览，不登记、不加卡片、不进 sitemap
python tools/render_article.py path/to/draft.md --draft
python tools/preview.py        # 打开命令提示的 /_drafts/blog/<slug>.html

# 2. 人审通过后：审稿人取内容哈希，连同姓名、日期填进 front matter，再正式生成
python tools/render_article.py path/to/draft.md --hash
python tools/render_article.py path/to/draft.md
python tools/seo.py check
python tools/package_site.py

# 3. 撤下已生成的文章（删页面、登记、卡片、sitemap 条目）
python tools/render_article.py --remove <id>
```

### 人审闸门

正式生成要求 front matter 同时有三项，缺一项就拒绝：

- `reviewed_by`：审稿人姓名。
- `reviewed`：审稿日期，YYYY-MM-DD。不能早于 `written` 或 `updated`，也不能晚于今天。
- `reviewed_hash`：审稿人读完后用 `--hash` 打印的内容哈希。

哈希覆盖这三项以外的全部稿子内容，换行符和行尾空格不计。审完再改任何一个字，哈希就对不上，必须重新审。审稿人、日期和哈希会写进生成页第一行的注释，在 PR 的 diff 里能看到。

`reviewed_by` 会拒绝空值和明显的工具名或角色名（清单见 `tools/seo.py` 的 `NOT_REVIEWERS` 和 `NOT_REVIEWER_WORDS`）。这只是防呆。是否真有人审过，由 PR 审阅者核对。

### 草稿预览

`--draft` 写到 `_drafts/blog/<slug>.html`，页面带 noindex 和草稿标记。`_drafts/` 已在 `.gitignore` 里，不会被打包，CI 发现它被提交会直接失败。不要用 `git add -f` 加入这个目录。

### 正式生成做的事

按 `blog/_template.html` 生成 `blog/<slug>.html`，在 `seo-pages.json` 登记，在资源中心列表顶部加上或刷新卡片，重新生成 sitemap。任何一步站点检查没过，全部文件回滚。同一份稿子重复运行不产生改动。同一 `id` 已发布在别的 path 时会拒绝，需先 `--remove`。工具不会覆盖或删除手写页面。

### 稿子写法

- 第一个 `#` 标题是 h1，其后第一段是导语，以 `Scope:` 开头的段落是适用范围。
- `## FAQ` 下每条问答：一行 `**问题**`，下面接答案。
- 必须有且只有一个 `## Sources`。
- 可选字段：`updated`、`description`、`related`。
- 只支持 `##` 和 `###` 标题、段落、不嵌套的列表、表格、粗体、链接和行内代码，其他写法会报错。
- 链接只允许 http、https、站内路径、`#锚点` 和 mailto。

### 会拦下的内容

- 待填标记（如 `[NUMBER: ...]`、`[LINK: ...]`、`TODO`、`TBD`、`XX%`、`NEEDS REVIEW`）：正式生成时报错，`--draft` 时只警告。
- 双向控制符、零宽字符等不可见字符：任何模式都报错。

## 站点检查

`python tools/seo.py check` 对所有登记页面（包括手写页）检查：

- 标题、描述、canonical、结构化数据和各处日期是否齐全一致；
- 待填标记；
- `javascript:`、`data:`、`vbscript:` 链接；
- 外部脚本是否在 `SCRIPT_PREFIXES` 白名单内。待办：给外部脚本加 SRI；
- robots meta 是否重复或含 noindex；
- 是否链接到不发布的路径；
- 全站 `.html` 和 `.htm` 页面是否已在 `seo-pages.json` 的 `pages`、`excluded` 或 `unlisted` 中列出，未知页面判 FAIL；
- 生成页的审稿记录是否完整；
- 是否有重复登记的 id 或标题。

`python tools/seo.py sitemap` 按 `seo-pages.json` 重新生成 sitemap。`python tools/seo.py audit --base-url <地址>` 对一个正在运行的站点做 HTTP 检查：真实页面返回 200 且 canonical 正确，robots 和 sitemap 的内容类型正确，不存在的路径返回 404。

`python tools/package_site.py` 生成 `_site/` 静态产物，其中不含文档、工具、测试、模板和草稿。

---

# Blog and SEO tooling

How to preview the blog section locally, publish an article and run the checks. Requires Python 3.10 or later and no third-party packages.

## Local preview

```powershell
python tools/seo.py check
python tools/preview.py
```

Open the [resource centre](http://127.0.0.1:4178/blog/), the [sample guide](http://127.0.0.1:4178/blog/rfi-rfq-rfp.html) and the [glossary](http://127.0.0.1:4178/glossary/). The preview listens on localhost only, sends `X-Robots-Tag: noindex`, and blocks external form posts and third-party scripts.

To read the pages with scripts disabled, run `python tools/preview.py --port 4179 --no-javascript` in a second terminal.

## Publishing an article from Markdown

A draft is a Markdown file with front matter. `id`, `title`, `path` and `written` are required.

```powershell
# 1. Not reviewed yet: local preview only. Nothing is registered or added to the sitemap.
python tools/render_article.py path/to/draft.md --draft
python tools/preview.py        # open the /_drafts/blog/<slug>.html address the command prints

# 2. After human review: the reviewer takes the content hash and adds it,
#    with their name and the date, to the front matter. Then publish.
python tools/render_article.py path/to/draft.md --hash
python tools/render_article.py path/to/draft.md
python tools/seo.py check
python tools/package_site.py

# 3. Take a generated article down (page, registration, card and sitemap entry).
python tools/render_article.py --remove <id>
```

### The review gate

Publishing is refused unless the front matter has all three:

- `reviewed_by`: the reviewer's name.
- `reviewed`: the review date, YYYY-MM-DD. Not earlier than `written` or `updated`, not later than today.
- `reviewed_hash`: the hash printed by `--hash` after the reviewer has read the draft.

The hash covers everything in the draft except these three fields; line endings and trailing spaces are ignored. Change one character after review and the hash no longer matches, so the draft must be reviewed again. The reviewer, date and hash are written into a comment on the first line of the generated page, where a PR reviewer can see them in the diff.

`reviewed_by` rejects empty values and obvious tool or role names (see `NOT_REVIEWERS` and `NOT_REVIEWER_WORDS` in `tools/seo.py`). That is a guard against mistakes, not proof. Whether a person really reviewed the draft is for the PR reviewer to confirm.

### Draft previews

`--draft` writes to `_drafts/blog/<slug>.html`, marked noindex and labelled as a draft. `_drafts/` is git-ignored and never packaged, and CI fails if it is committed. Do not add it with `git add -f`.

### What publishing does

It builds `blog/<slug>.html` from `blog/_template.html`, registers the page in `seo-pages.json`, adds or refreshes its card at the top of the resource centre list, and regenerates the sitemap. If the site check fails at any point, every file is restored. Running the same draft twice changes nothing. If the same `id` is already published at another path, publishing is refused until the old page is removed with `--remove`. The tool never overwrites or deletes a hand-written page.

### Writing a draft

- The first `#` heading is the h1. The paragraph after it is the lead. A paragraph starting with `Scope:` is the scope note.
- Under `## FAQ`, each entry is a `**question**` line followed by its answer.
- Exactly one `## Sources` section is required.
- Optional fields: `updated`, `description`, `related`.
- Supported Markdown: `##` and `###` headings, paragraphs, flat lists, tables, bold, links and inline code. Anything else is an error.
- Links may use http, https, site-relative paths, `#anchors` and mailto only.

### What is refused

- Unfilled placeholders such as `[NUMBER: ...]`, `[LINK: ...]`, `TODO`, `TBD`, `XX%` and `NEEDS REVIEW`: an error when publishing, a warning with `--draft`.
- Invisible characters such as bidirectional controls and zero-width characters: an error in every mode.

## Site check

`python tools/seo.py check` validates every registered page, hand-written ones included:

- title, description, canonical, structured data and consistent dates;
- unfilled placeholders;
- `javascript:`, `data:` and `vbscript:` links;
- external scripts outside the `SCRIPT_PREFIXES` allow-list. To do: add SRI to external scripts;
- duplicate robots meta tags, or one that says noindex;
- links to paths that are not deployed;
- every `.html` and `.htm` page on the site listed under `pages`, `excluded` or `unlisted` in `seo-pages.json`; an unknown page fails;
- a complete review record on generated pages;
- duplicate ids or titles.

`python tools/seo.py sitemap` regenerates the sitemap from `seo-pages.json`. `python tools/seo.py audit --base-url <address>` checks a running site over HTTP: real pages return 200 with the right canonical, robots and sitemap have the right content type, and a missing path returns 404.

`python tools/package_site.py` builds the `_site/` artifact, which leaves out docs, tools, tests, the template and drafts.
