"""Check repository-local documentation references without Git or a network.

Supports the Markdown conventions used here (inline and reference destinations,
ATX and setext headings, code spans and fenced examples), static HTML and SVG.
External URLs and IDs created by JavaScript are outside the scope of this check.
"""

import os
import re
from collections import Counter
from fnmatch import fnmatchcase
from html import unescape
from html.parser import HTMLParser
from math import isfinite
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
SVG = "{http://www.w3.org/2000/svg}svg"
IMAGES = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".ico"}


def inventory(root):
    """Honor this project's root ignore file, including the JSON exceptions."""
    rules = []
    ignore = root / ".gitignore"
    if ignore.exists():
        for line in ignore.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                rules.append(
                    (
                        line.lstrip("!").rstrip("/"),
                        line.endswith("/"),
                        line.startswith("!"),
                    )
                )

    def include(path, directory):
        if path.is_symlink() or path.name in {".git", "build"}:
            return False
        rel = path.relative_to(root).as_posix()
        available = True
        for pattern, folder, allow in rules:
            if folder and not directory:
                continue
            value = rel if "/" in pattern else path.name
            if fnmatchcase(value, pattern.lstrip("/")):
                available = allow
        return available

    # Build a case-sensitive path index even on a case-insensitive volume.
    files, folders = set(), {Path(".")}
    for parent, children, names in os.walk(root):
        here = Path(parent)
        children[:] = [d for d in children if include(here / d, True)]
        for name in names:
            path = here / name
            if include(path, False):
                rel = path.relative_to(root)
                files.add(rel)
                folders.update(rel.parents)
    return files, folders


class Markup(HTMLParser):
    """Collect IDs and links while preserving source lines for diagnostics."""

    def __init__(self):
        super().__init__()
        self.ids = Counter()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        anchor = attr.get("id") or (tag == "a" and attr.get("name"))
        if anchor:
            self.ids[anchor] += 1
        for key in ("href", "src"):
            if attr.get(key):
                self.links.append(
                    (self.getpos()[0], attr[key], tag in {"img", "image"})
                )


def markdown(text):
    """Approximate GitHub heading slugs and skip literal link examples."""
    parsed = Markup()
    headings, fence, previous = set(), "", ""
    text = re.sub(
        r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), text, flags=re.DOTALL
    )
    for number, line in enumerate(text.splitlines(), 1):
        if fence:
            parsed.feed("\n")
            if re.fullmatch(
                r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line
            ):
                fence = ""
            continue
        start = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if start:
            parsed.feed("\n")
            fence, previous = start[1], ""
            continue
        heading = re.match(r" {0,3}#{1,6}\s+(.+)", line)
        if heading or (previous and re.fullmatch(r" {0,3}(?:=+|-+)\s*", line)):
            title = re.sub(r"\s+#+\s*$", "", heading[1]) if heading else previous
            title = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", title)
            title = re.sub(r"<[^>]+>", "", title)
            base = re.sub(r"[^\w -]", "", unescape(title).lower().strip()).replace(
                " ", "-"
            )
            slug, i = base, 0
            while slug in headings:
                i += 1
                slug = f"{base}-{i}"
            headings.add(slug)
        previous = line.strip()
        line = re.sub(r"(`+).*?\1", "", line)
        # Check reference definitions directly, even when shared by many links.
        definition = re.match(r" {0,3}\[(?!\^)[^]]+\]:\s*(?:<([^>]+)>|(\S+))", line)
        if definition:
            parsed.links.append((number, definition[1] or definition[2], False))
        # Permit one level of balanced parentheses in a bare destination.
        for match in re.finditer(
            r"\]\(\s*(?:<([^>]+)>|((?:[^()\s]|\([^()]*\))+))", line
        ):
            if "[" not in line[: match.start()]:
                continue
            image = bool(re.search(r"!\[[^]]*$", line[: match.start()]))
            parsed.links.append((number, unescape(match[1] or match[2]), image))
        parsed.feed(line + "\n")
    parsed.close()
    parsed.ids.update(headings)
    return parsed


def drawing(text):
    if "<!DOCTYPE" in text:
        raise ValueError("SVG must be self-contained without a DTD")
    root = ElementTree.fromstring(text)
    if root.tag != SVG:
        raise ValueError("expected an SVG root in the SVG namespace")
    if "viewBox" in root.attrib:
        bounds = list(map(float, re.split(r"[\s,]+", root.get("viewBox").strip())))
        if len(bounds) != 4 or not all(map(isfinite, bounds)) or min(bounds[2:]) <= 0:
            raise ValueError("invalid SVG viewBox")
    parsed = Markup()
    for node in root.iter():
        if node.get("id"):
            parsed.ids[node.get("id")] += 1
        for attr, value in node.attrib.items():
            if attr.rsplit("}", 1)[-1] == "href":
                parsed.links.append((1, value, node.tag.endswith("}image")))
            if attr in {"aria-labelledby", "aria-describedby"}:
                parsed.links.extend(
                    (1, "#" + target, False) for target in value.split()
                )
            parsed.links.extend(
                (1, "#" + target, False)
                for target in re.findall(r"url\(#([^)]+)\)", value)
            )
    return parsed


def check_link(source, url, image, files, folders, documents):
    parts = urlsplit(url.strip())
    if parts.scheme in {"http", "https", "mailto", "tel"} or (
        not parts.scheme and parts.netloc
    ):
        return
    if parts.scheme:
        raise ValueError("unsupported link scheme")
    path = unquote(parts.path)
    target = source
    if path:
        relative = (
            source.parent / path if not path.startswith("/") else Path(path.lstrip("/"))
        )
        target = Path(os.path.normpath(relative))
    if target not in files and target not in folders:
        raise ValueError("missing, ignored or incorrectly capitalized path")
    if image and (target not in files or target.suffix.lower() not in IMAGES):
        raise ValueError("image link must point to an image file")
    fragment = unquote(parts.fragment)
    if not fragment:
        return
    if target in folders:
        target = target / "README.md"
    if fragment == "top" and target.suffix.lower() != ".svg":
        return
    if target in documents and fragment not in documents[target].ids:
        raise ValueError("missing anchor")


def main():
    files, folders = inventory(ROOT)
    errors, documents = [], {}
    for source in sorted(files):
        ext = source.suffix.lower()
        if ext not in {".md", ".html", ".svg"} or source.parts[:2] == ("tools", "site"):
            continue
        try:
            text = (ROOT / source).read_text(encoding="utf-8")
            if ext == ".md":
                parsed = markdown(text)
            elif ext == ".svg":
                parsed = drawing(text)
            else:
                parsed = Markup()
                parsed.feed(text)
                parsed.close()
            documents[source] = parsed
            for anchor, count in parsed.ids.items():
                if count > 1:
                    errors.append(f"{source}: duplicate ID {anchor!r}")
        except (ValueError, ElementTree.ParseError) as exc:
            errors.append(f"{source}: {exc}")
    for source, parsed in documents.items():
        for line, url, image in parsed.links:
            try:
                check_link(source, url, image, files, folders, documents)
            except ValueError as exc:
                errors.append(f"{source}:{line}: {exc} ({url})")
    if errors:
        raise SystemExit("\n".join(errors))
    counts = Counter(source.suffix.lower() for source in documents)
    print(
        f"Checked local links and anchors in {counts['.md']} Markdown, {counts['.html']} HTML and {counts['.svg']} SVG files."
    )


if __name__ == "__main__":
    main()
