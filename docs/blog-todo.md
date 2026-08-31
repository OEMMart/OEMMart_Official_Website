# Blog 未完项

分支 `blog-section`。代码已就位，下面是**故意留空**和**还没做**的部分。

---

## 一、等人给内容（我不编，留空）

- [ ] **公司一句话简介** → 填进 `index.html` 的 Organization schema（`description` 字段目前整个缺失）
- [ ] **robots.txt 里 AI 爬虫放还是拦** → 等 Tom 定，`robots.txt` 底部注释着两种写法
- [ ] **客户向文案过目**，以下四处是我起草的，未经确认：
  - `blog/index.html` meta description 与刊头导语
  - `blog/index.html` 空状态 "No posts yet…"
  - `404.html` "This page is not here…"
- [ ] **作者署名规范** → 文章署谁的名、带不带头衔（模板里是 `【作者姓名】`）
- [ ] **封面图规范** → 尺寸建议 1200×630，但用什么图源没定

## 二、发布第一篇时必做

- [ ] 删掉 `blog/index.html` 的 `<meta name="robots" content="noindex, follow">`
- [ ] 删掉 `blog/index.html` 的空状态区块，启用下方注释里的卡片
- [ ] `sitemap.xml` 取消 `/blog/` 段注释，并为每篇文章加 `<url>`
- [ ] 文章从 `blog/_template.html` 复制，替换全部 `【】`

## 三、不在本仓库职责内（归负责上线的同事）

- [ ] `404.html` 需要服务器指过来才生效（`error_page 404 /404.html`）
- [ ] 兜底规则收窄 —— 现在任何不存在的路径都返回 200 + 首页
- [ ] `www` → 非 `www` 的 301（现在两个都返回 200，靠 canonical 兜着）

## 四、代码外的事

- [ ] **接 Google Search Console** —— 不接的话本次所有 SEO 判断都无法验证
- [ ] 提交 sitemap（前提是 `/sitemap.xml` 不再被兜底接管）

---

## 顺带发现的既有问题（不属于本次改动）

- 页尾 Privacy / Terms 两个链接是 `href="#"`，页面不存在
- 首页 `landing.css` 与线上版本差 40+ 个版本，部署链路情况不明
