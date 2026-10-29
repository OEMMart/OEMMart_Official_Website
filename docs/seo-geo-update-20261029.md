# SEO / GEO 本地测试版

基于 `blog-section`，已同步远端主分支 `bd006eb`。保留主分支最新免费试用入口及追踪脚本移除结果。本轮没有推送、发布或改线上服务。

## 本地预览

需要 Python 3.10 或更高版本，无额外依赖。在仓库目录运行：

```powershell
python tools/seo.py check
python tools/preview.py
```

打开 [资源中心](http://127.0.0.1:4178/blog/)、[示例指南](http://127.0.0.1:4178/blog/rfi-rfq-rfp.html)、[术语页](http://127.0.0.1:4178/glossary/)。另一个终端运行：

```powershell
python tools/seo.py audit --base-url http://127.0.0.1:4178
```

检查桌面/手机布局、目录锚点、对照表横向滚动、FAQ 展开、术语跳转、手机菜单及 Escape 关闭。新页面默认可读，内容不依赖 JavaScript 生成。预览仅监听本机，响应带 `X-Robots-Tag: noindex`；预览策略阻止外部表单提交和追踪脚本。生产已有 Apollo 接入仅在正式域名运行。

如需验证禁用脚本的阅读体验，可另开终端运行 `python tools/preview.py --port 4179 --no-javascript`，访问同样路径。

## 这次借鉴的内容结构

- [Haifeng 资源中心](https://www.chinahaifeng.com/resources/)：按读者需求组织入口。OEMMart 第一版只展示实际存在的指南和术语，没有空分类或虚构客户案例。
- [Haifeng RIM 指南](https://www.chinahaifeng.com/what-is-reaction-injection-molding-rim-process-guide/)：问题开头、目录、作者、来源、相关文章。已移植结构，未复制正文或效果数字。
- [Haifeng 项目页](https://www.chinahaifeng.com/project/pu-insole-production-line-upgrade-project-in-china/)：实际项目证据可后续接入，当前没有编造 OEMMart 案例。

示例文章为本次撰写的英文内容，按美国联邦 FAR 举例，页内附原始官方来源和适用范围。署名使用已存在的 OEMMart 公司实体，没有虚构个人作者。交付供本地审阅，具体客户文案仍可调整。

## 发布文章的流程

1. 从 `blog/_template.html` 复制文章；草稿保留 `noindex`，替换全部 `【】` 标记。
2. 填写真实作者、实际发布日期和修改日期。个人署名时，将 JSON-LD 的 author 改为相应 Person，并保持可见署名一致。
3. 添加可核对的来源、目录、正文、相关文章。FAQ 只作为读者功能，不承诺搜索展示资格或 AI 引用。
4. 文章准备发布时移除 noindex，加入 `seo-pages.json` 的 pages，并在资源中心添加真实链接。
5. 运行 `python tools/seo.py sitemap`，再运行 `python tools/seo.py check`。
6. 运行 `python tools/package_site.py` 生成 `_site/` 静态产物。GitHub Pages 工作流也使用这一步；文档、工具和模板不进入产物。

`seo-pages.json` 维护公开页面清单、实际 lastmod 与页面类型。sitemap 只来自该清单；草稿与 404 不进入 sitemap。旧 Webflow 页面仍在仓库和部署包中，本次没有迁移其 URL。

## 上线前必须验证的 HTTP 行为

2026-10-29 实查线上 `/blog/`、`/robots.txt`、`/sitemap.xml` 和不存在路径均返回 200 + 首页。仓库改动不能证明服务端已经修好。发布后运行：

```powershell
python tools/seo.py audit --base-url https://oemmart.com
```

检查应确认：真实页面 200 且 canonical 对应当前页面；robots 返回纯文本；sitemap 返回正确 XML；不存在路径返回 404；没有首页兜底或意外 noindex。如果实际服务器使用 Nginx，可参考同目录的配置片段，先核实服务器配置后再采用。本轮没有应用此配置。

后续接 Search Console 观察页面收录、查询、曝光与点击，并结合试用/询盘来源衡量效果。未设置或修改 Search Console、DNS、生产访问策略。

## GEO 的边界

[Google 官方说明](https://developers.google.com/search/docs/appearance/ai-features)：AI 搜索功能沿用基础 SEO，无需特殊 AI 文件或专用 schema。此次没有把 llms.txt 当成必需功能，也没有承诺排名或 AI 引用提升。robots 沿用通用放行；搜索与训练爬虫的后续策略需分别决定。
