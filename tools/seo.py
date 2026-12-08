#!/usr/bin/env python3
"""Check static SEO pages, generate their sitemap, or audit a running site.

Standard library only. Never uploads content or changes a running server.
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.meta, self.ids, self.refs, self.schemas = {}, set(), [], []
        self.canonicals, self.times, self.h1 = [], [], []
        self.title, self.capture, self.buffer = "", None, ""
        self.errors, self.author_links = [], 0
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            if a["id"] in self.ids:
                self.errors.append("duplicate id: " + a["id"])
            self.ids.add(a["id"])
        if tag == "meta":
            key = a.get("name", a.get("property", ""))
            if key:
                self.meta.setdefault(key, []).append(a.get("content", ""))
            if key == "og:image" and a.get("content"):
                self.refs.append(a["content"])
        if tag == "link" and a.get("rel") == "canonical":
            self.canonicals.append(a.get("href"))
        if tag in ("a", "link") and a.get("href"):
            self.refs.append(a["href"])
        if tag in ("img", "script", "iframe") and a.get("src"):
            self.refs.append(a["src"])
        if tag == "a" and "author" in a.get("rel", "").split():
            self.author_links += 1
        if tag == "time":
            self.times.append(a.get("datetime"))
        if tag in ("title", "h1") or (tag == "script" and a.get("type") == "application/ld+json"):
            self.capture, self.buffer = tag, ""

    def handle_data(self, data):
        if self.capture:
            self.buffer += data

    def handle_endtag(self, tag):
        if tag != self.capture:
            return
        value = self.buffer.strip()
        if tag == "title":
            self.title = value
        elif tag == "h1":
            self.h1.append(value)
        else:
            try:
                schema = json.loads(value)
                nodes = schema.get("@graph", [schema]) if isinstance(schema, dict) else schema
                if not isinstance(nodes, list) or not all(isinstance(n, dict) for n in nodes):
                    raise ValueError("expected JSON-LD objects or an array of objects")
                self.schemas.append(schema)
            except ValueError as exc:
                self.errors.append("invalid JSON-LD: " + str(exc))
        self.capture, self.buffer = None, ""

    def one(self, key):
        values = self.meta.get(key, [])
        return values[0] if len(values) == 1 else ""

    def noindex(self):
        return "noindex" in ",".join(self.meta.get("robots", []) + self.meta.get("googlebot", [])).lower()

    def nodes(self):
        for schema in self.schemas:
            yield from schema.get("@graph", [schema]) if isinstance(schema, dict) else schema


def local_file(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("path leaves the website directory: " + relative)
    return path


def validate(root, manifest, sitemap=True):
    errors, parsed = [], {}
    site = manifest["site_url"].rstrip("/")
    entries = manifest["pages"]
    urls, files = set(), set()
    today = datetime.now(timezone(timedelta(hours=8))).date()
    for entry in entries:
        route, name = entry["path"], entry["file"]
        if route in urls or name in files:
            errors.append(name + ": duplicate route or file in manifest")
        urls.add(route)
        files.add(name)
        if not route.startswith("/") or urlsplit(route).netloc or "?" in route or "#" in route:
            errors.append(name + ": expected an absolute URL path")
        expected_file = route.lstrip("/") + "index.html" if route.endswith("/") else route.lstrip("/")
        if name != expected_file:
            errors.append(name + ": route does not match its static file")
        try:
            if date.fromisoformat(entry["lastmod"]) > today:
                errors.append(name + ": future lastmod")
            text = local_file(root, name).read_text(encoding="utf-8")
        except (OSError, ValueError) as exc:
            errors.append(name + ": " + str(exc))
            continue
        p = Page(text)
        parsed[name] = p
        issues = list(p.errors)
        canonical = site + route
        if not p.title or not p.one("description"):
            issues.append("title and one non-empty description are required")
        if p.canonicals != [canonical]:
            issues.append("canonical must be " + canonical)
        if p.one("og:url") != canonical or not p.one("og:title") or not p.one("og:image"):
            issues.append("missing or inconsistent Open Graph metadata")
        if p.noindex():
            issues.append("a noindex page cannot be in the published manifest")
        if re.search(r"【[^】]*】", re.sub(r"<!--.*?-->", "", text, flags=re.S)):
            issues.append("unfilled template placeholder")
        nodes = list(p.nodes())
        if not nodes:
            issues.append("missing JSON-LD")
        if entry["kind"] != "home":
            if len(p.h1) != 1:
                issues.append("resource pages need exactly one h1")
            if not any(n.get("@type") == "BreadcrumbList" for n in nodes):
                issues.append("missing BreadcrumbList")
        if entry["kind"] == "article":
            articles = [n for n in nodes if n.get("@type") in ("Article", "BlogPosting")]
            if len(articles) != 1:
                issues.append("expected one Article or BlogPosting")
            else:
                a = articles[0]
                if a.get("headline") not in p.h1:
                    issues.append("article headline must match the visible h1")
                for key in ("headline", "description", "image", "author", "publisher", "mainEntityOfPage"):
                    if not a.get(key):
                        issues.append("article is missing " + key)
                try:
                    published = date.fromisoformat(a.get("datePublished", ""))
                    modified = date.fromisoformat(a.get("dateModified", ""))
                    if not published <= modified <= today or str(modified) != entry["lastmod"]:
                        issues.append("article dates must agree with lastmod and not be in the future")
                    if not {str(published), str(modified)}.issubset(p.times):
                        issues.append("article dates must also appear in visible time elements")
                except ValueError:
                    issues.append("article dates must use YYYY-MM-DD")
            if not p.author_links or "sources" not in p.ids:
                issues.append("article needs a visible author link and a sources section")
        errors.extend(name + ": " + issue for issue in issues)

    # Follow links and anchors locally; external links are not contacted by check.
    for name, p in parsed.items():
        route = next(e["path"] for e in entries if e["file"] == name)
        for ref in p.refs:
            target = urlsplit(urljoin(site + route, ref))
            if target.netloc != urlsplit(site).netloc or target.scheme not in ("http", "https"):
                continue
            relative = unquote(target.path).lstrip("/")
            relative += "index.html" if target.path.endswith("/") else ""
            file = local_file(root, relative)
            # A slashless link to a directory page (e.g. /policies/privacy) is
            # redirected to its index by the static host.
            if file.is_dir() and (file / "index.html").is_file():
                file = file / "index.html"
            if not file.is_file():
                errors.append(name + ": missing local target " + ref)
            elif target.fragment and file.suffix == ".html":
                target_page = parsed.get(relative) or Page(file.read_text(encoding="utf-8"))
                if unquote(target.fragment) not in target_page.ids:
                    errors.append(name + ": missing anchor " + ref)

    for name in manifest["excluded"]:
        p = Page(local_file(root, name).read_text(encoding="utf-8"))
        if not p.noindex():
            errors.append(name + ": excluded template/error page must stay noindex")
    for folder in ("blog", "glossary"):
        for file in (root / folder).rglob("*.html"):
            name = file.relative_to(root).as_posix()
            if name not in files and not Page(file.read_text(encoding="utf-8")).noindex():
                errors.append(name + ": indexable resource missing from manifest")

    robots_text = (root / "robots.txt").read_text(encoding="utf-8")
    robots = RobotFileParser()
    robots.parse(robots_text.splitlines())
    if site + "/sitemap.xml" not in (robots.site_maps() or []):
        errors.append("robots.txt: missing canonical sitemap location")
    for entry in entries:
        if not robots.can_fetch("Googlebot", site + entry["path"]):
            errors.append(entry["file"] + ": robots.txt blocks crawling")
    if not robots.can_fetch("Googlebot", site + "/blog/_template.html"):
        errors.append("robots.txt: allow template crawling so noindex can be read")
    if sitemap:
        try:
            tree = ET.parse(root / "sitemap.xml")
            found = [(n.findtext("{" + NS + "}loc"), n.findtext("{" + NS + "}lastmod")) for n in tree.getroot()]
            wanted = [(site + e["path"], e["lastmod"]) for e in entries]
            if tree.getroot().tag != "{" + NS + "}urlset" or sorted(found) != sorted(wanted):
                errors.append("sitemap.xml is stale; run python tools/seo.py sitemap")
        except (OSError, ET.ParseError, TypeError) as exc:
            errors.append("sitemap.xml: " + str(exc))
    return errors


def write_sitemap(root, manifest):
    ET.register_namespace("", NS)
    tree = ET.Element("{" + NS + "}urlset")
    for entry in manifest["pages"]:
        node = ET.SubElement(tree, "{" + NS + "}url")
        ET.SubElement(node, "{" + NS + "}loc").text = manifest["site_url"].rstrip("/") + entry["path"]
        ET.SubElement(node, "{" + NS + "}lastmod").text = entry["lastmod"]
    ET.indent(tree, space="  ")
    ET.ElementTree(tree).write(root / "sitemap.xml", encoding="utf-8", xml_declaration=True)


def fetch(url):
    request = Request(url, headers={"User-Agent": "OEMMart-SEO-Check/1.0"})
    try:
        response = urlopen(request, timeout=20)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, response.headers, response.read(), response.url


def audit(manifest, base):
    errors, fingerprints = [], {}
    paths = [e["path"] for e in manifest["pages"]] + ["/robots.txt", "/sitemap.xml", "/seo-check-missing-20261029"]
    for path in paths:
        try:
            status, headers, body, final = fetch(base + path)
        except (OSError, URLError) as exc:
            errors.append(path + ": " + str(exc))
            continue
        expected = 404 if path.startswith("/seo-check-missing-") else 200
        content_type = headers.get_content_type()
        print(f"{status} {path} [{content_type}]")
        if status != expected:
            errors.append(path + f": expected HTTP {expected}")
        if final != base + path:
            errors.append(path + ": unexpected redirect to " + final)
        fingerprints[path] = hashlib.sha256(body).hexdigest()
        text = body.decode("utf-8-sig", errors="replace")
        if path == "/robots.txt":
            if content_type != "text/plain" or "User-agent:" not in text:
                errors.append(path + ": expected a robots text file")
        elif path == "/sitemap.xml":
            try:
                tree = ET.fromstring(body)
                actual = [n.text for n in tree.iter("{" + NS + "}loc")]
                wanted = [manifest["site_url"].rstrip("/") + e["path"] for e in manifest["pages"]]
                if sorted(actual) != sorted(wanted):
                    errors.append(path + ": deployed URLs differ from the manifest")
            except ET.ParseError:
                errors.append(path + ": expected valid XML")
            if content_type not in ("application/xml", "text/xml"):
                errors.append(path + ": expected an XML Content-Type")
        elif expected == 200:
            p = Page(text)
            canonical = manifest["site_url"].rstrip("/") + path
            if content_type != "text/html":
                errors.append(path + ": expected an HTML Content-Type")
            if p.canonicals != [canonical] or p.one("og:url") != canonical or p.errors or not p.schemas:
                errors.append(path + ": deployed canonical or JSON-LD is invalid")
            is_local = urlsplit(base).hostname in ("localhost", "127.0.0.1", "::1")
            if not is_local and (p.noindex() or "noindex" in headers.get("X-Robots-Tag", "").lower()):
                errors.append(path + ": deployed published page is noindex")
    for path, fingerprint in fingerprints.items():
        if path != "/" and fingerprint == fingerprints.get("/"):
            errors.append(path + ": response is the homepage (fallback routing)")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "sitemap", "audit"))
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--base-url", default="http://127.0.0.1:4178")
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        manifest = json.loads((root / "seo-pages.json").read_text(encoding="utf-8"))
        errors = validate(root, manifest, sitemap=args.command != "sitemap")
        if not errors and args.command == "sitemap":
            write_sitemap(root, manifest)
        if not errors and args.command == "audit":
            errors = audit(manifest, args.base_url.rstrip("/"))
    except (OSError, ValueError, KeyError) as exc:
        errors = [str(exc)]
    for error in errors:
        print("FAIL " + error, file=sys.stderr)
    if not errors:
        print(f"PASS {args.command}: {len(manifest['pages'])} published pages")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
