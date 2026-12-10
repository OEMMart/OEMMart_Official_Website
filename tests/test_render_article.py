"""Tests for tools/render_article.py and the publishing checks in tools/seo.py."""
from functools import partial
from pathlib import Path
import ast
import contextlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import render_article as ra  # noqa: E402
import seo  # noqa: E402
import package_site  # noqa: E402

TEMPLATE = (ROOT / 'blog/_template.html').read_text(encoding='utf-8')
DRAFT = '''---
id: T99
title: Test guide title
path: /blog/test-guide.html
written: 2026-11-30
reviewed_by: Sparky Test
reviewed: 2026-12-01
---

# Test guide heading

Lead paragraph with a [source](https://example.com/a). Second sentence.

Scope: test scope.

## First section

Text with **bold**, `code` and [the guide](/blog/rfi-rfq-rfp.html).

| | Col A | Col B |
|---|---|---|
| Row | a | b |

- one
- two

1. first
2. second

### Sub heading

More text.

## FAQ

**Question one?**
Answer one.

## Sources

Checked on November 30, 2026.

- [Source A](https://example.com/a)
- [Source B](https://example.com/b)
'''
UNREVIEWED = DRAFT.replace('reviewed_by: Sparky Test\nreviewed: 2026-12-01\n', '')
PLACEHOLDERS = [
    '[NUMBER]', '[number]', '[Number: x]', '[Number: 12](https://example.com/n)', '[NUMBER: count]',
    '[ LINK ]', '\\[link]', '\\[LINK to FAR]', '[NUMBER of sites', '(NUMBER)', '(link)', '(LINK: FAR)',
    '{Link}', '{LINK}', '\u27e6number\u27e7', '\u27e6LINK: x\u27e7', '\uff08number\uff09',
    '\uff3bLink\uff3d', '\uff5bNUMBER\uff5d', '\u3014LINK\u3015', '\u3008link\u3009',
    'TODO', 'TBD', 'TBC', 't.b.d.', 'T.B.D.', 'T.B.D', '[todo]', '(tbd:', 'XX%', 'xx %',
    "NEEDS TOM'S REVIEW", 'NEEDS TOM\u2019S REVIEW', 'NEEDS REVIEW']
NOT_PLACEHOLDERS = [
    '[Link to the form](https://example.com/f)', '[Links and sources](https://example.com/s)',
    '[Number one guide](https://example.com/g)', '(number of firms)', '(numbers 1 to 3)', '(linked data)',
    'a todo list', 'Toronto', 'needs review by legal', 'XXL sizes', 'Number one', 'The tbd column',
    'Linkage matters.']
CONTROL = [chr(c) for c in (0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069,
                            0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0xFEFF, 0x2028, 0x07, 0x09)]


def signed(text):
    """Add reviewed_hash for the draft's current content, as a reviewer would."""
    if '\nreviewed: ' not in text or 'reviewed_hash:' in text:
        return text
    return re.sub(r'(\nreviewed: [^\n]*)', lambda m: m.group(1) + '\nreviewed_hash: ' + ra.content_hash(text),
                  text, count=1)


def draft(base=DRAFT, replace=()):
    text = base
    for old, new in replace:
        assert old in text, old
        text = text.replace(old, new)
    return text


def render(text, draft_mode=False, sign=True):
    text = signed(text) if sign else text
    article = ra.parse_draft(text, ra.template_ids(TEMPLATE), draft=draft_mode)
    return ra.render_page(article, TEMPLATE, 'https://oemmart.com', draft=draft_mode)


def ld_block(page):
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    assert len(blocks) == 1
    return blocks[0]


def ld_nodes(page):
    return json.loads(ld_block(page))['@graph']


class RenderStructureTests(unittest.TestCase):
    def test_page_matches_the_hand_made_guide_structure(self):
        page = render(DRAFT)
        parsed = seo.Page(page)
        self.assertEqual(parsed.errors, [])
        self.assertEqual(parsed.title, 'Test guide title | OEMMart')
        self.assertEqual(parsed.h1, ['Test guide heading'])
        self.assertEqual(parsed.canonicals, ['https://oemmart.com/blog/test-guide.html'])
        self.assertFalse(parsed.noindex())
        self.assertEqual(parsed.article_id, 'T99')
        for needle in ['<p class="lead">', '<p class="scope-note">Scope: test scope.</p>',
                       '<nav class="toc" aria-label="On this page">', '<div class="prose">',
                       '<div class="table-scroll" role="region"', '<th scope="row">Row</th>',
                       '<ul><li>one</li><li>two</li></ul>', '<ol><li>first</li><li>second</li></ol>',
                       '<h3>Sub heading</h3>', '<h2 id="questions">FAQ</h2>',
                       '<div class="faq"><details><summary>Question one?</summary><p>Answer one.</p>',
                       '<h2 id="sources">Sources</h2>', '<ol class="sources"><li>',
                       '<aside class="related"', '<div class="postend">',
                       'href="https://signalforge.oemmart.com/register?from=T99"',
                       '<strong>bold</strong>', '<code>code</code>',
                       '<time datetime="2026-11-30">2026-11-30</time>']:
            self.assertIn(needle, page)
        self.assertNotIn('href="https://signalforge.oemmart.com/register"', page)
        self.assertIn('content="Lead paragraph with a source. Second sentence."', page)

    def test_json_ld_has_article_and_faq_only_when_present(self):
        types = [n['@type'] for n in ld_nodes(render(DRAFT))]
        self.assertEqual(types, ['Organization', 'WebSite', 'BlogPosting', 'FAQPage', 'BreadcrumbList'])
        faq = ld_nodes(render(DRAFT))[3]
        self.assertEqual(faq['mainEntity'][0]['name'], 'Question one?')
        self.assertEqual(faq['mainEntity'][0]['acceptedAnswer']['text'], 'Answer one.')
        no_faq = draft(replace=[('## FAQ\n\n**Question one?**\nAnswer one.\n\n', '')])
        types = [n['@type'] for n in ld_nodes(render(no_faq))]
        self.assertEqual(types, ['Organization', 'WebSite', 'BlogPosting', 'BreadcrumbList'])
        self.assertNotIn('class="faq"', render(no_faq))


class EscapingTests(unittest.TestCase):
    def test_title_and_body_text_are_escaped(self):
        title = 'Fish & "chips" <b>x</b>'
        page = render(draft(replace=[('title: Test guide title', 'title: ' + title),
                                     ('More text.', 'Compare 5 < 6 & "quoted" text.')]))
        self.assertNotIn('<b>x</b>', page)
        self.assertIn('<title>Fish &amp; "chips" &lt;b&gt;x&lt;/b&gt; | OEMMart</title>', page)
        self.assertIn('content="Fish &amp; &quot;chips&quot; &lt;b&gt;x&lt;/b&gt; | OEMMart"', page)
        self.assertIn('<p>Compare 5 &lt; 6 &amp; "quoted" text.</p>', page)
        self.assertEqual(seo.Page(page).title, title + ' | OEMMart')

    def test_link_targets_are_attribute_escaped(self):
        url = 'https://example.com/?q="x"&y=<1>'
        page = render(draft(replace=[('(https://example.com/a). Second', f'({url}). Second')]))
        self.assertIn('href="https://example.com/?q=&quot;x&quot;&amp;y=&lt;1&gt;"', page)
        self.assertIn(url, seo.Page(page).refs)

    def test_raw_html_and_entities_are_rejected(self):
        for snippet in ['<script>alert(1)</script>', '<img src=x onerror=alert(1)>',
                        '<!-- hidden -->', '<https://example.com>', 'R&amp;D']:
            with self.subTest(snippet=snippet), self.assertRaises(ra.RenderError):
                render(draft(replace=[('More text.', snippet)]))


class LinkSchemeTests(unittest.TestCase):
    def link(self, url):
        return render(draft(replace=[('[the guide](/blog/rfi-rfq-rfp.html)', f'[x]({url})')]))

    def test_disallowed_schemes_are_rejected(self):
        for url in ['javascript:alert(1)', 'JavaScript:alert(1)', 'data:text/html;base64,PHNjcmlwdD4=',
                    'vbscript:msgbox(1)', 'file:///etc/passwd', 'ftp://example.com/x',
                    '//evil.example/x', '/\\evil.example/x', 'mailto:nobody', 'https:///no-host', '']:
            with self.subTest(url=url), self.assertRaises(ra.RenderError):
                self.link(url)

    def test_allowed_targets_render(self):
        for url in ['https://example.com/x', 'http://example.com/x', '/glossary/#rfi',
                    '#first-section', 'mailto:hello@oemmart.com', 'rfi-rfq-rfp.html']:
            with self.subTest(url=url):
                self.assertIn(f'href="{url}"', self.link(url))

    def test_in_page_links_must_match_a_heading(self):
        with self.assertRaises(ra.RenderError):
            self.link('#no-such-section')


class JsonLdTests(unittest.TestCase):
    def test_strings_cannot_break_out_of_the_script_element(self):
        title = 'A </script><script>alert(1)</script> <!-- & "q" \\ back'
        page = render(draft(replace=[('title: Test guide title', 'title: ' + title),
                                     ('Answer one.', 'Answer 1 < 2 & 3 > 0 "one".')]))
        raw = ld_block(page)
        self.assertNotIn('<', raw)
        self.assertNotIn('alert(1)</script>', page)
        nodes = ld_nodes(page)
        article = next(n for n in nodes if n['@type'] == 'BlogPosting')
        self.assertEqual(article['name'], title)
        faq = next(n for n in nodes if n['@type'] == 'FAQPage')
        self.assertEqual(faq['mainEntity'][0]['acceptedAnswer']['text'], 'Answer 1 < 2 & 3 > 0 "one".')
        parsed = seo.Page(page)
        self.assertEqual(parsed.errors, [])
        self.assertEqual(len(parsed.schemas), 1)

    def test_headline_matches_visible_h1(self):
        nodes = ld_nodes(render(DRAFT))
        self.assertEqual(nodes[2]['headline'], 'Test guide heading')
        self.assertEqual(nodes[2]['name'], 'Test guide title')


class RelatedTests(unittest.TestCase):
    def test_related_defaults_to_glossary_and_accepts_a_published_page(self):
        manifest = json.loads((ROOT / 'seo-pages.json').read_text(encoding='utf-8'))
        self.assertIn('href="/glossary/"', ra.related_block(ROOT, manifest, ''))
        block = ra.related_block(ROOT, manifest, '/blog/rfi-rfq-rfp.html')
        self.assertIn('<a href="/blog/rfi-rfq-rfp.html">RFI, RFQ or RFP? Read the request before you respond. →</a>',
                      block)
        for path in ['/blog/missing.html', '/', 'javascript:alert(1)']:
            with self.subTest(path=path), self.assertRaises(ra.RenderError):
                ra.related_block(ROOT, manifest, path)


class SlugTests(unittest.TestCase):
    def test_path_must_be_a_flat_blog_slug(self):
        for path in ['/blog/../index.html', '/blog/../../etc/x.html', '/blog/sub/x.html',
                     '/glossary/x.html', '/blog/index.html', '/blog/_template.html',
                     '/blog/Test.html', '/blog/x.htm', 'https://oemmart.com/blog/x.html',
                     '/blog/x.html?y=1', '/blog/%2e%2e.html', '/blog/.hidden.html',
                     'blog/x.html', '/blog/x-.html', '/blog/x..html']:
            with self.subTest(path=path), self.assertRaises(ra.RenderError):
                render(draft(replace=[('path: /blog/test-guide.html', 'path: ' + path)]))

    def test_output_path_is_checked_against_its_directory(self):
        article = ra.parse_draft(signed(DRAFT))
        self.assertEqual(ra.output_path(ROOT, article), ROOT / 'blog/test-guide.html')
        self.assertEqual(ra.output_path(ROOT, article, ra.DRAFTS), ROOT / '_drafts/blog/test-guide.html')
        for path, slug in [('/blog/../index.html', 'index'), ('/blog/x.html', '../x'), ('/blog/x.html', '_x')]:
            article.path, article.slug = path, slug
            with self.subTest(path=path, slug=slug), self.assertRaises(ra.RenderError):
                ra.output_path(ROOT, article)


class PlaceholderTests(unittest.TestCase):
    def test_writing_placeholders_block_publishing(self):
        for marker in PLACEHOLDERS + ['【x】']:
            with self.subTest(marker=marker), self.assertRaises(ra.RenderError) as caught:
                render(draft(replace=[('More text.', f'More {marker} text.')]))
            self.assertRegex(str(caught.exception), r'^line \d+:')
        with self.assertRaises(ra.RenderError):
            render(draft(replace=[('title: Test guide title', 'title: Test [NUMBER] guide')]))

    def test_draft_mode_only_warns_about_writing_placeholders(self):
        for marker in PLACEHOLDERS:
            with self.subTest(marker=marker):
                warnings = []
                ra.parse_draft(draft(replace=[('More text.', f'More {marker} text.')]), draft=True,
                               warnings=warnings)
                self.assertEqual(len(warnings), 1)
                self.assertIn('unfilled writing placeholder', warnings[0])

    def test_ordinary_text_is_not_a_placeholder(self):
        for text in NOT_PLACEHOLDERS:
            with self.subTest(text=text):
                self.assertEqual(seo.find_placeholders(text), [])
                render(draft(replace=[('More text.', text)]))

    def test_every_placeholder_variant_is_detected(self):
        for marker in PLACEHOLDERS:
            with self.subTest(marker=marker):
                self.assertNotEqual(seo.find_placeholders(f'More {marker} text.'), [])

    def test_unreplaced_template_placeholders_are_rejected(self):
        article = ra.parse_draft(signed(DRAFT))
        broken = [TEMPLATE.replace('<span class="bchip">Procurement guides</span>',
                                   '<span class="bchip">【Category】</span>'),
                  TEMPLATE.replace('</header>', '{{subtitle}}</header>'),
                  TEMPLATE.replace('<h1>【Article title】</h1>', '<h1>【Headline】</h1>'),
                  TEMPLATE.replace('<meta name="robots" content="noindex, follow">', '')]
        for template in broken:
            with self.subTest(), self.assertRaises(ra.RenderError):
                ra.render_page(article, template, 'https://oemmart.com')


class ControlCharacterTests(unittest.TestCase):
    def test_invisible_and_bidi_characters_are_rejected(self):
        for ch in CONTROL:
            for where, old in [('title', 'title: Test guide title'), ('heading', '# Test guide heading'),
                               ('body', 'More text.')]:
                with self.subTest(char=f'U+{ord(ch):04X}', where=where), self.assertRaises(ra.RenderError) as caught:
                    ra.parse_draft(draft(replace=[(old, old[:-2] + ch + old[-2:])]), draft=True)
                self.assertIn(f'U+{ord(ch):04X}', str(caught.exception))

    def test_leading_byte_order_mark_is_allowed(self):
        ra.parse_draft('\ufeff' + signed(DRAFT))


class ReviewGateTests(unittest.TestCase):
    def test_publishing_requires_reviewer_and_date(self):
        for text in [UNREVIEWED, DRAFT.replace('reviewed: 2026-12-01\n', ''),
                     DRAFT.replace('reviewed_by: Sparky Test\n', '')]:
            with self.subTest(), self.assertRaises(ra.RenderError) as caught:
                render(text)
            self.assertIn('--draft', str(caught.exception))
        with self.assertRaises(ra.RenderError) as caught:
            render(DRAFT, sign=False)
        self.assertIn('reviewed_hash', str(caught.exception))
        render(UNREVIEWED, draft_mode=True)

    def test_review_is_bound_to_the_content(self):
        reviewed = signed(DRAFT)
        render(reviewed)
        for old, new in [('More text.', 'More text, edited after review.'),
                         ('title: Test guide title', 'title: Edited title'),
                         ('path: /blog/test-guide.html', 'path: /blog/other-guide.html'),
                         ('- [Source B](https://example.com/b)\n', '')]:
            with self.subTest(new=new), self.assertRaises(ra.RenderError) as caught:
                render(reviewed.replace(old, new))
            self.assertIn('changed after review', str(caught.exception))

    def test_hash_ignores_review_fields_line_endings_and_bom(self):
        digest = ra.content_hash(DRAFT)
        self.assertRegex(digest, r'^[0-9a-f]{64}$')
        self.assertEqual(ra.content_hash(UNREVIEWED), digest)
        self.assertEqual(ra.content_hash(signed(DRAFT)), digest)
        self.assertEqual(ra.content_hash(DRAFT.replace('Sparky Test', 'Another Person')), digest)
        self.assertEqual(ra.content_hash('\ufeff' + DRAFT.replace('\n', '\r\n')), digest)
        self.assertNotEqual(ra.content_hash(DRAFT.replace('Answer one.', 'Answer two.')), digest)

    def test_hash_command_prints_the_value(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'draft.md'
            path.write_text(UNREVIEWED, encoding='utf-8')
            result = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/render_article.py'), str(path), '--hash'],
                                    capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), ra.content_hash(DRAFT))

    def test_review_must_cover_the_current_content(self):
        for old, new in [('reviewed: 2026-12-01', 'reviewed: 2026-11-29'),
                         ('written: 2026-11-30', 'written: 2026-11-30\nupdated: 2026-12-02'),
                         ('reviewed: 2026-12-01', 'reviewed: 2999-01-01'),
                         ('reviewed: 2026-12-01', 'reviewed: 1 Dec 2026')]:
            with self.subTest(new=new), self.assertRaises(ra.RenderError):
                render(draft(replace=[(old, new)]))

    def test_reviewer_name_is_plain_text(self):
        for name in ['Bob --> <script>alert(1)</script>', 'A--B', '<b>x</b>', '123', '_x', 'x' * 90]:
            with self.subTest(name=name), self.assertRaises(ra.RenderError):
                render(draft(replace=[('reviewed_by: Sparky Test', 'reviewed_by: ' + name)]))
        for name in ["Tom O'Neil", '\u674e\u96f7', 'Mary-Jane Li', 'Penny Lane', 'Abbott', 'Ai Weiwei']:
            with self.subTest(name=name):
                self.assertIn(f'Reviewed by {name} on 2026-12-01.',
                              render(draft(replace=[('reviewed_by: Sparky Test', 'reviewed_by: ' + name)])))

    def test_tool_and_role_names_are_not_reviewers(self):
        for name in ['Claude', 'claude', 'Claude Code', 'AI', 'ai', 'Bot', 'Penny', 'PENNY', 'GPT', 'GPT-4',
                     'gpt4o', 'ChatGPT', 'Assistant', 'AI Assistant', 'Writer', 'Codex', 'Copilot', 'Gemini',
                     'Review Bot', 'N/A', 'Reviewer']:
            with self.subTest(name=name):
                self.assertIsNotNone(seo.reviewer_problem(name))
                with self.assertRaises(ra.RenderError):
                    render(draft(replace=[('reviewed_by: Sparky Test', 'reviewed_by: ' + name)]))
        self.assertIsNotNone(seo.reviewer_problem(''))

    def test_review_record_is_visible_in_the_page_source(self):
        page = render(DRAFT)
        self.assertTrue(page.startswith('<!DOCTYPE html>\n<!-- Generated by tools/render_article.py from draft '
                                        'T99. Reviewed by Sparky Test on 2026-12-01. Content sha256 '
                                        + ra.content_hash(DRAFT) + '.'))
        self.assertEqual(seo.review_record_issues(seo.Page(page).marker), [])

    def test_draft_preview_is_noindex_and_marked(self):
        page = render(UNREVIEWED, draft_mode=True)
        parsed = seo.Page(page)
        self.assertTrue(parsed.noindex())
        self.assertTrue(parsed.draft)
        self.assertIsNone(parsed.article_id)
        self.assertNotIn('Reviewed by', page)


class SyntaxTests(unittest.TestCase):
    def test_unsupported_markdown_is_rejected(self):
        cases = {
            'code fence': ('More text.', '```\ncode\n```'),
            'blockquote': ('More text.', '> quoted'),
            'image': ('More text.', '![alt](/images/x.png)'),
            'h4': ('### Sub heading', '#### Sub heading'),
            'nested list': ('- two', '- two\n  - nested'),
            'italic star': ('More text.', 'More *emphasis*.'),
            'italic underscore': ('More text.', 'More _emphasis_.'),
            'bold italic': ('More text.', '***both***'),
            'strikethrough': ('More text.', '~~gone~~'),
            'reference link': ('More text.', 'See [a][b].'),
            'footnote': ('More text.', 'Claim[^1].'),
            'link definition': ('More text.', '[b]: https://example.com'),
            'link title': ('(/blog/rfi-rfq-rfp.html)', '(/blog/rfi-rfq-rfp.html "title")'),
            'table alignment': ('|---|---|---|', '|:---|---|---|'),
            'table cells': ('| Row | a | b |', '| Row | a |'),
            'horizontal rule': ('More text.', 'More text.\n\n---'),
            'setext heading': ('More text.', 'More text.\n==='),
            'unknown front matter': ('written: 2026-11-30', 'written: 2026-11-30\nauthor: X'),
            'missing sources': ('## Sources', '## References'),
            'second h1': ('More text.', '# Another title'),
            'faq without question': ('**Question one?**\nAnswer one.', 'Just text.'),
            'list without blank line': ('More text.', 'More text.\n- item'),
        }
        for name, (old, new) in cases.items():
            with self.subTest(name), self.assertRaises(ra.RenderError):
                render(draft(replace=[(old, new)]))

    def test_front_matter_dates_and_id_are_validated(self):
        for old, new in [('written: 2026-11-30', 'written: 30/11/2026'),
                         ('written: 2026-11-30', 'written: 2026-11-30\nupdated: 2026-11-01'),
                         ('id: T99', 'id: T 99'), ('id: T99\n', '')]:
            with self.subTest(new=new), self.assertRaises(ra.RenderError):
                ra.parse_draft(signed(draft(replace=[(old, new)])))


class SiteCase(unittest.TestCase):
    """Each test gets a throwaway copy of the website."""

    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.TemporaryDirectory(prefix='render-article-base-')
        cls.site = Path(cls.base.name) / 'site'
        shutil.copytree(ROOT, cls.site, ignore=shutil.ignore_patterns(
            '.git', '_site', '_drafts', '_mockups', '__pycache__', 'tests'))

    @classmethod
    def tearDownClass(cls):
        cls.base.cleanup()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='render-article-')
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.root = self.tmp / 'site'
        shutil.copytree(self.site, self.root)

    def run_tool(self, *args, text=None, name='draft.md', sign=True):
        command = [sys.executable, '-B', str(ROOT / 'tools/render_article.py')]
        if text is not None:
            path = self.tmp / name
            path.write_text(signed(text) if sign else text, encoding='utf-8')
            command.append(str(path))
        return subprocess.run(command + list(args) + ['--root', str(self.root)],
                              capture_output=True, text=True, encoding='utf-8')

    def snapshot(self):
        names = ['seo-pages.json', 'sitemap.xml'] + [p.relative_to(self.root).as_posix()
                                                     for p in (self.root / 'blog').iterdir()]
        return {name: (self.root / name).read_bytes() for name in sorted(names)}

    def manifest(self):
        return json.loads((self.root / 'seo-pages.json').read_text(encoding='utf-8'))

    def errors(self):
        return seo.validate(self.root, self.manifest())

    def edit(self, name, old, new):
        path = self.root / name
        text = path.read_text(encoding='utf-8')
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding='utf-8')
        return text

    @contextlib.contextmanager
    def changed(self, name, old, new):
        """Edit a site file for the duration of the block, restoring it even on failure."""
        original = self.edit(name, old, new)
        try:
            yield
        finally:
            (self.root / name).write_text(original, encoding='utf-8')

    def assertCheckFails(self, needle):
        errors = self.errors()
        self.assertTrue(any(needle in e for e in errors), errors)


class PublishTests(SiteCase):
    def test_publish_registers_page_and_is_idempotent(self):
        first = self.run_tool(text=DRAFT)
        self.assertEqual(first.returncode, 0, first.stderr)
        after_first = self.snapshot()
        second = self.run_tool(text=DRAFT)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(after_first, self.snapshot())
        self.assertEqual([line.split()[0] for line in second.stdout.splitlines()[:-1]], ['unchanged'] * 4)

        entries = [e for e in self.manifest()['pages'] if e['path'] == '/blog/test-guide.html']
        self.assertEqual(entries, [{'path': '/blog/test-guide.html', 'file': 'blog/test-guide.html',
                                    'lastmod': '2026-11-30', 'kind': 'article', 'id': 'T99'}])
        self.assertEqual(self.errors(), [])
        self.assertIn('<loc>https://oemmart.com/blog/test-guide.html</loc>',
                      (self.root / 'sitemap.xml').read_text(encoding='utf-8'))
        index = (self.root / 'blog/index.html').read_text(encoding='utf-8')
        self.assertEqual(index.count('href="/blog/test-guide.html"'), 1)
        self.assertIn('<span class="bchip">Procurement guides</span><time datetime="2026-11-30">November 30, 2026'
                      '</time></div><h2>Test guide heading</h2>', index)

    def test_manifest_layout_round_trips(self):
        text = (ROOT / 'seo-pages.json').read_text(encoding='utf-8')
        self.assertEqual(ra.format_manifest(json.loads(text)), text)

    def test_republishing_updates_card_and_entry_in_place(self):
        self.assertEqual(self.run_tool(text=DRAFT).returncode, 0)
        changed = draft(replace=[('# Test guide heading', '# Revised heading'),
                                 ('written: 2026-11-30', 'written: 2026-11-30\nupdated: 2026-12-01')])
        result = self.run_tool(text=changed)
        self.assertEqual(result.returncode, 0, result.stderr)
        index = (self.root / 'blog/index.html').read_text(encoding='utf-8')
        self.assertEqual(index.count('href="/blog/test-guide.html"'), 1)
        self.assertIn('<h2>Revised heading</h2>', index)
        self.assertEqual([e['lastmod'] for e in self.manifest()['pages'] if e['path'] == '/blog/test-guide.html'],
                         ['2026-12-01'])

    def test_failed_site_check_leaves_files_untouched(self):
        before = self.snapshot()
        result = self.run_tool(text=draft(replace=[('(/blog/rfi-rfq-rfp.html)', '(/blog/missing.html)')]))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('missing local target', result.stderr)
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.root / 'blog/test-guide.html').exists())

    def test_unreviewed_draft_cannot_be_published(self):
        before = self.snapshot()
        result = self.run_tool(text=UNREVIEWED)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('reviewed_by, reviewed (YYYY-MM-DD) and reviewed_hash', result.stderr)
        self.assertEqual(before, self.snapshot())

    def test_refuses_to_overwrite_pages_it_did_not_generate(self):
        before = self.snapshot()
        result = self.run_tool(text=draft(replace=[('path: /blog/test-guide.html', 'path: /blog/rfi-rfq-rfp.html')]))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not generated by this tool', result.stderr)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.run_tool(text=DRAFT).returncode, 0)
        other = self.run_tool(text=draft(replace=[('id: T99', 'id: T98')]))
        self.assertNotEqual(other.returncode, 0)
        self.assertIn('generated from draft T99', other.stderr)

    def test_refuses_to_write_through_symlinks(self):
        outside = self.tmp / 'outside'
        outside.mkdir()
        try:
            (self.root / '_drafts').symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('symbolic links are not available')
        result = self.run_tool('--draft', text=UNREVIEWED)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(outside.iterdir()), [])

    def junction(self, link, target):
        if sys.platform != 'win32':
            self.skipTest('directory junctions are Windows-only')
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
        self.assertFalse(link.is_symlink())  # the old is_symlink() check could not see it

    def test_refuses_to_write_through_a_junction_outside_the_repository(self):
        outside = self.tmp / 'outside'
        outside.mkdir()
        self.junction(self.root / '_drafts', outside)
        result = self.run_tool('--draft', text=UNREVIEWED)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('outside the website root', result.stderr)
        self.assertEqual(list(outside.iterdir()), [])

    def test_refuses_a_junction_that_points_back_into_the_repository(self):
        # _drafts -> the repository root would put a "draft" at blog/<slug>.html.
        self.junction(self.root / '_drafts', self.root)
        before = self.snapshot()
        result = self.run_tool('--draft', text=UNREVIEWED)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('link or junction', result.stderr)
        self.assertEqual(before, self.snapshot())

    def test_remove_refuses_a_junctioned_blog_folder(self):
        self.assertEqual(self.run_tool(text=DRAFT).returncode, 0)
        outside = self.tmp / 'outside'
        outside.mkdir()
        shutil.move(str(self.root / 'blog'), str(outside / 'blog'))
        self.junction(self.root / 'blog', outside / 'blog')
        result = self.run_tool('--remove', 'T99')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('outside the website root', result.stderr)
        self.assertTrue((outside / 'blog/test-guide.html').exists())


class DraftPreviewTests(SiteCase):
    def test_draft_writes_only_the_ignored_preview(self):
        before = self.snapshot()
        result = self.run_tool('--draft', text=draft(UNREVIEWED, replace=[('More text.', 'More TODO text.')]))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("WARN line", result.stderr)
        self.assertIn('/_drafts/blog/test-guide.html', result.stdout)
        self.assertEqual(before, self.snapshot())
        preview = self.root / '_drafts/blog/test-guide.html'
        parsed = seo.Page(preview.read_text(encoding='utf-8'))
        self.assertTrue(parsed.noindex() and parsed.draft)
        self.assertEqual(self.errors(), [])
        again = self.run_tool('--draft', text=draft(UNREVIEWED, replace=[('More text.', 'More TODO text.')]))
        self.assertIn('unchanged', again.stdout)

    def test_draft_still_rejects_unsafe_content(self):
        for old, new in [('(/blog/rfi-rfq-rfp.html)', '(javascript:alert(1))'), ('More text.', 'More \u202e text.')]:
            with self.subTest(new=new):
                result = self.run_tool('--draft', text=draft(UNREVIEWED, replace=[(old, new)]))
                self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / '_drafts/blog/test-guide.html').exists())

    def test_draft_does_not_overwrite_foreign_files(self):
        target = self.root / '_drafts/blog/test-guide.html'
        target.parent.mkdir(parents=True)
        target.write_text('<p>notes</p>', encoding='utf-8')
        result = self.run_tool('--draft', text=UNREVIEWED)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_text(encoding='utf-8'), '<p>notes</p>')

    def test_drafts_folder_is_git_ignored(self):
        result = subprocess.run(['git', 'check-ignore', '-q', '_drafts/blog/x.html'], cwd=ROOT)
        self.assertEqual(result.returncode, 0)

    def test_preview_server_serves_the_draft(self):
        self.assertEqual(self.run_tool('--draft', text=UNREVIEWED).returncode, 0)
        spec = importlib.util.spec_from_file_location('preview_under_test', ROOT / 'tools/preview.py')
        preview = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(preview)
        preview.ROOT = self.root.resolve()
        server = preview.ThreadingHTTPServer(('127.0.0.1', 0), partial(preview.Preview, directory=str(self.root)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f'http://127.0.0.1:{server.server_port}/_drafts/blog/test-guide.html', timeout=10) as r:
                self.assertEqual(r.status, 200)
                self.assertIn(seo.DRAFT_MARKER, r.read().decode('utf-8'))
        finally:
            server.shutdown()
            server.server_close()

    def test_package_never_ships_drafts(self):
        self.assertEqual(self.run_tool('--draft', text=UNREVIEWED).returncode, 0)
        argv = sys.argv[:]
        self.addCleanup(setattr, sys, 'argv', argv)
        self.assertEqual(package_site.main(self.root), 0)
        site = self.root / '_site'
        self.assertFalse(any('_drafts' in p.parts for p in site.rglob('*')))
        self.assertFalse(any(seo.DRAFT_MARKER in p.read_text(encoding='utf-8', errors='replace')
                             for p in site.rglob('*.html')))
        # Copied into a packaged folder, a preview is an unknown page for the SEO check...
        shutil.copy(self.root / '_drafts/blog/test-guide.html', self.root / 'css/test-guide.html')
        self.assertEqual(package_site.main(self.root), 1)
        (self.root / 'css/test-guide.html').unlink()
        # ...and under an unlisted folder the packaging guard still refuses it and deletes _site.
        shutil.copy(self.root / '_drafts/blog/test-guide.html', self.root / 'help/test-guide.html')
        self.assertEqual(package_site.main(self.root), 1)
        self.assertFalse(site.exists())


class RemoveTests(SiteCase):
    def test_changing_the_slug_requires_removing_the_old_page(self):
        self.assertEqual(self.run_tool(text=DRAFT).returncode, 0)
        moved = draft(replace=[('path: /blog/test-guide.html', 'path: /blog/moved-guide.html')])
        result = self.run_tool(text=moved)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--remove T99', result.stderr)
        self.assertFalse((self.root / 'blog/moved-guide.html').exists())

        removed = self.run_tool('--remove', 'T99')
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse((self.root / 'blog/test-guide.html').exists())
        self.assertFalse(any(e.get('id') == 'T99' for e in self.manifest()['pages']))
        self.assertNotIn('test-guide.html', (self.root / 'blog/index.html').read_text(encoding='utf-8'))
        self.assertNotIn('test-guide.html', (self.root / 'sitemap.xml').read_text(encoding='utf-8'))
        self.assertEqual(self.errors(), [])
        self.assertEqual(self.run_tool(text=moved).returncode, 0)

    def test_remove_restores_the_site_to_its_previous_state(self):
        before = self.snapshot()
        self.assertEqual(self.run_tool(text=DRAFT).returncode, 0)
        self.assertEqual(self.run_tool('--remove', 'T99').returncode, 0)
        after = self.snapshot()
        # Only the /blog/ lastmod bump from publishing remains.
        self.assertEqual({k for k in before if before[k] != after.get(k)}, {'seo-pages.json', 'sitemap.xml'})

    def test_remove_only_deletes_generated_pages(self):
        before = self.snapshot()
        for args in [('--remove', 'T42'), ('--remove', '../x'), ('--remove', '')]:
            with self.subTest(args=args):
                self.assertNotEqual(self.run_tool(*args).returncode, 0)
        manifest = self.manifest()
        for path in ['/blog/rfi-rfq-rfp.html', '/blog/../index.html', '/glossary/']:
            with self.subTest(path=path):
                text = (self.root / 'seo-pages.json').read_text(encoding='utf-8')
                entry = next((e for e in manifest['pages'] if e['path'] == path), None)
                if entry is None:
                    hacked = dict(manifest, pages=manifest['pages'] + [
                        {'path': path, 'file': path.lstrip('/'), 'lastmod': '2026-10-29', 'kind': 'article', 'id': 'T77'}])
                else:
                    hacked = dict(manifest, pages=[dict(e, id='T77') if e is entry else e for e in manifest['pages']])
                (self.root / 'seo-pages.json').write_text(ra.format_manifest(hacked), encoding='utf-8')
                result = self.run_tool('--remove', 'T77')
                self.assertNotEqual(result.returncode, 0)
                (self.root / 'seo-pages.json').write_text(text, encoding='utf-8')
        self.assertEqual(before, self.snapshot())
        self.assertTrue((self.root / 'blog/rfi-rfq-rfp.html').exists())
        self.assertTrue((self.root / 'index.html').exists())


class SeoCheckTests(SiteCase):
    PAGE = 'blog/rfi-rfq-rfp.html'
    ANCHOR = '<p>Use this editorial checklist to structure an internal review:</p>'

    def test_current_site_passes(self):
        self.assertEqual(self.errors(), [])

    def test_placeholders_in_registered_pages(self):
        for marker in PLACEHOLDERS:
            with self.subTest(marker=marker):
                with self.changed(self.PAGE, self.ANCHOR, f'<p>Use this {marker} checklist.</p>'):
                    self.assertCheckFails('unfilled writing placeholder')
        self.edit('index.html', '</body>', '<p>TBD</p></body>')
        self.assertCheckFails('index.html: unfilled writing placeholder')

    def test_blocked_link_schemes(self):
        for tag in ['<a href="javascript:alert(1)">x</a>', '<a href=" JaVaScRiPt:alert(1)">x</a>',
                    '<a href="java&#9;script:alert(1)">x</a>', '<a href="data:text/html,x">x</a>',
                    '<a href="vbscript:x">x</a>', '<img src="data:image/png;base64,AA" alt="">',
                    '<form action="javascript:x"></form>']:
            with self.subTest(tag=tag):
                with self.changed(self.PAGE, self.ANCHOR, self.ANCHOR + tag):
                    self.assertCheckFails('blocked link scheme')

    def test_external_scripts_need_an_allowed_package_version(self):
        self.assertEqual(seo.SCRIPT_PREFIXES, ('https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/',))
        cases = [('https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js', False),
                 ('https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/ScrollTrigger.min.js', False),
                 ('https://cdn.jsdelivr.net/npm/x.js', True),
                 ('https://cdn.jsdelivr.net/npm/evil@1/x.js', True),
                 ('https://cdn.jsdelivr.net/npm/gsap@3.12.6/dist/gsap.min.js', True),
                 ('https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/../../evil@1/x.js', True),
                 ('https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/%2e%2e/%2e%2e/evil@1/x.js', True),
                 ('https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/..%2f..%2fevil@1/x.js', True),
                 ('//cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js', True),
                 ('http://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js', True),
                 ('https://cdn.jsdelivr.net.evil.example/npm/gsap@3.12.5/dist/gsap.min.js', True),
                 ('https://evil.example/x.js', True)]
        for src, bad in cases:
            with self.subTest(src=src):
                with self.changed(self.PAGE, '</body>', f'<script src="{src}"></script></body>'):
                    errors = self.errors()
                    self.assertEqual(any('external script' in e for e in errors), bad, errors)

    def test_robots_meta_must_be_single_and_indexable(self):
        robots = '<meta name="robots" content="index, follow, max-image-preview:large">'
        for new, needle in [(robots + robots, 'more than one robots meta'),
                            ('<meta name="robots" content="NOINDEX">', 'noindex'),
                            ('<meta name="robots" content="none">', 'noindex'),
                            ('<meta name="robots" content="index, no-index">', 'noindex'),
                            ('<meta name="ROBOTS" content="NoIndex">', 'noindex'),
                            (robots + '<meta name="googlebot" content="noindex">', 'noindex')]:
            with self.subTest(new=new):
                with self.changed(self.PAGE, robots, new):
                    self.assertCheckFails(needle)

    def test_links_to_unpublished_paths(self):
        (self.root / '_drafts/blog').mkdir(parents=True)
        (self.root / '_drafts/blog/x.html').write_text('<p>x</p>', encoding='utf-8')
        for href in ['/docs/blog-todo.md', '/tools/seo.py', '/seo-pages.json', '/blog/_template.html',
                     '/_drafts/blog/x.html', '/.github/workflows/seo.yml', '/blog/../tools/seo.py']:
            with self.subTest(href=href):
                with self.changed(self.PAGE, self.ANCHOR, self.ANCHOR + f'<a href="{href}">x</a>'):
                    self.assertCheckFails('not published')

    def test_unknown_published_pages_fail_site_wide(self):
        for name in ['blog/extra.html', 'glossary/extra.html', 'new-page.html', 'NEW.HTM', 'Upper.HTML',
                     'css/x.html', 'images/x.HtMl', 'js/sub/x.htm', 'demo-2/x.html' if False else 'demo/../x.html']:
            path = (self.root / name).resolve()
            relative = path.relative_to(self.root.resolve()).as_posix()
            with self.subTest(name=name):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(TEMPLATE, encoding='utf-8')
                self.assertCheckFails(relative + ': published page is not registered')
                path.unlink()
        for name in ['help/new/index.html', '_private.html', 'docs/x.html', 'blog/_draft.html', '.hidden.html']:
            with self.subTest(name=name):
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(TEMPLATE, encoding='utf-8')
                self.assertFalse(any(name in e for e in self.errors()), name)
                path.unlink()

    def test_unlisted_pages_cover_the_existing_site(self):
        manifest = json.loads((ROOT / 'seo-pages.json').read_text(encoding='utf-8'))
        for name in ['about-2.html', 'contact.html', 'support.html', 'blog.html', 'oem-trends-to-watch.html',
                     'how-ai-transforms-bid-analysis.html', 'improving-after-sales-support.html',
                     'integrating-ai-into-workflows.html', 'demo/', 'help/', 'policies/']:
            self.assertIn(name, manifest['unlisted'])
        self.assertEqual(sorted(seo.published_pages(ROOT)), sorted(seo.published_pages(ROOT)))
        self.assertIn('policies/privacy/index.html', list(seo.published_pages(ROOT)))

    def test_upper_case_pages_are_packaged_like_the_check_sees_them(self):
        (self.root / 'Legacy.HTM').write_text('<p>legacy</p>', encoding='utf-8')
        manifest = self.manifest()
        manifest['unlisted'].append('Legacy.HTM')
        (self.root / 'seo-pages.json').write_text(ra.format_manifest(manifest), encoding='utf-8')
        argv = sys.argv[:]
        self.addCleanup(setattr, sys, 'argv', argv)
        self.assertEqual(package_site.main(self.root), 0)
        self.assertTrue((self.root / '_site/Legacy.HTM').is_file())

    def test_duplicate_ids_and_titles(self):
        self.assertEqual(self.run_tool(text=DRAFT).returncode, 0)
        manifest = self.manifest()
        shutil.copy(self.root / 'blog/test-guide.html', self.root / 'blog/test-copy.html')
        manifest['pages'].append({'path': '/blog/test-copy.html', 'file': 'blog/test-copy.html',
                                  'lastmod': '2026-11-30', 'kind': 'article', 'id': 'T99'})
        errors = seo.validate(self.root, manifest)
        self.assertTrue(any("article id 'T99' is registered more than once" in e for e in errors), errors)
        self.assertTrue(any("title 'Test guide title | OEMMart' is registered more than once" in e
                            for e in errors), errors)

    def test_generated_pages_must_keep_their_review_record(self):
        self.assertEqual(self.run_tool(text=DRAFT).returncode, 0)
        page = self.root / 'blog/test-guide.html'
        original = page.read_text(encoding='utf-8')
        record = re.search(r'Reviewed by .*?Content sha256 [0-9a-f]{64}\. ', original).group()
        for new, needle in [('', 'missing its review record'),
                            (record.replace('Sparky Test', 'Claude'), 'not a person'),
                            (record.replace('Sparky Test', 'AI Assistant'), 'not a person'),
                            (record.replace('2026-12-01', '2999-01-01'), 'in the future'),
                            (record.replace('2026-12-01', '2026-13-45'), 'not a valid'),
                            (re.sub(r'sha256 [0-9a-f]{64}', 'sha256 1234', record), 'missing its review record'),
                            (record.replace('Reviewed by Sparky Test on 2026-12-01. ', ''), 'missing its review record')]:
            with self.subTest(needle=needle, new=new[:40]):
                page.write_text(original.replace(record, new), encoding='utf-8')
                self.assertCheckFails(needle)
        page.write_text(original, encoding='utf-8')
        self.assertEqual(self.errors(), [])

    def test_generated_page_id_must_match_manifest(self):
        self.assertEqual(self.run_tool(text=DRAFT).returncode, 0)
        manifest = self.manifest()
        for entry in manifest['pages']:
            if entry.get('id') == 'T99':
                del entry['id']
        self.assertTrue(any('id and manifest id differ' in e for e in seo.validate(self.root, manifest)))

    def test_draft_preview_cannot_be_registered(self):
        self.assertEqual(self.run_tool('--draft', text=UNREVIEWED).returncode, 0)
        page = (self.root / '_drafts/blog/test-guide.html').read_text(encoding='utf-8')
        (self.root / 'blog/test-guide.html').write_text(
            page.replace('content="noindex, nofollow"', 'content="index, follow"'), encoding='utf-8')
        manifest = self.manifest()
        manifest['pages'].append({'path': '/blog/test-guide.html', 'file': 'blog/test-guide.html',
                                  'lastmod': '2026-11-30', 'kind': 'article'})
        self.assertTrue(any('draft preview page cannot be published' in e for e in seo.validate(self.root, manifest)))

    def test_article_dates_must_agree(self):
        cases = [('Updated <time datetime="2026-12-08">2026-12-08</time>',
                  'Updated <time datetime="2026-10-29">2026-10-29</time>', 'Published/Updated'),
                 ('<meta property="article:modified_time" content="2026-12-08">',
                  '<meta property="article:modified_time" content="2026-10-29">', 'modified_time'),
                 ('<meta property="article:published_time" content="2026-10-29">',
                  '<meta property="article:published_time" content="2026-10-30">', 'published_time'),
                 ('Sources reviewed on December 8, 2026', 'Sources reviewed on December 9, 2026',
                  'sources reviewed on 2026-12-09')]
        for old, new, needle in cases:
            with self.subTest(needle=needle):
                with self.changed(self.PAGE, old, new):
                    self.assertCheckFails(needle)

    def test_rfi_guide_dates_are_consistent(self):
        page = (ROOT / self.PAGE).read_text(encoding='utf-8')
        entry = next(e for e in json.loads((ROOT / 'seo-pages.json').read_text(encoding='utf-8'))['pages']
                     if e['file'] == self.PAGE)
        self.assertEqual(entry['lastmod'], '2026-12-08')
        for needle in ['"dateModified": "2026-12-08"', 'content="2026-12-08">',
                       'Updated <time datetime="2026-12-08">2026-12-08</time>', 'Sources reviewed on December 8, 2026']:
            self.assertIn(needle, page)
        self.assertIn('<loc>https://oemmart.com/blog/rfi-rfq-rfp.html</loc>\n    <lastmod>2026-12-08</lastmod>',
                      (ROOT / 'sitemap.xml').read_text(encoding='utf-8'))

    def test_card_label_must_match_article_label(self):
        self.assertIn('<span class="bchip">Procurement guides</span><time datetime="2026-10-29">',
                      (ROOT / 'blog/index.html').read_text(encoding='utf-8'))
        self.assertEqual(ra.CARD_CHIP, 'Procurement guides')
        self.edit('blog/index.html', '<span class="bchip">Procurement guides</span><time datetime="2026-10-29">',
                  '<span class="bchip">Procurement guide</span><time datetime="2026-10-29">')
        self.assertCheckFails("card label 'Procurement guide' differs")

    def test_published_path_rule_matches_packaging(self):
        for name, expected in [('index.html', True), ('blog/rfi-rfq-rfp.html', True), ('robots.txt', True),
                               ('OLD.HTM', True), ('Page.HTML', True), ('notes.txt', False),
                               ('blog/_template.html', False), ('_drafts/blog/x.html', False),
                               ('docs/blog-todo.md', False), ('tools/seo.py', False), ('tests/x.py', False),
                               ('seo-pages.json', False), ('.github/workflows/seo.yml', False),
                               ('_qa-theatre.html', False)]:
            with self.subTest(name=name):
                self.assertEqual(seo.is_published(name), expected)


class WorkflowTests(unittest.TestCase):
    def test_seo_workflow_runs_unit_tests_with_full_history(self):
        workflow = (ROOT / '.github/workflows/seo.yml').read_text(encoding='utf-8')
        self.assertIn('fetch-depth: 0', workflow)
        self.assertIn('python -B -m unittest discover -s tests -v', workflow)
        self.assertIn('git ls-files _drafts', workflow)
        self.assertLess(workflow.index('unittest discover'), workflow.index('tools/package_site.py'))


class StandardLibraryTests(unittest.TestCase):
    def test_tools_import_only_the_standard_library(self):
        for script in ('render_article.py', 'seo.py', 'package_site.py', 'preview.py'):
            tree = ast.parse((ROOT / 'tools' / script).read_text(encoding='utf-8'))
            names = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
                     for alias in node.names}
            names |= {node.module.split('.')[0] for node in ast.walk(tree)
                      if isinstance(node, ast.ImportFrom) and node.module}
            # The only non-stdlib name allowed is the sibling tools/seo.py module.
            self.assertEqual(sorted(n for n in names if n not in sys.stdlib_module_names and n != 'seo'), [],
                             script)


if __name__ == '__main__':
    unittest.main()
