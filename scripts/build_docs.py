#!/usr/bin/env python3
"""Build the Veryl API docs and group their module listings by source directory."""

from dataclasses import dataclass
from html import escape
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "doc"
MODULE_TABLE = re.compile(
    r'<h[12]\b[^>]*>(?:<a\b[^>]*>)?Modules(?:</a>)?</h[12]>\s*(?:<hr>\s*)?'
    r'(?P<table><table class="table_list">.*?</table>)',
    re.DOTALL,
)
MODULE_ROW = re.compile(r'<tr>\s*<th\b[^>]*><a href="(\w+\.html)">.*?</tr>', re.DOTALL)
SIDEBAR_MODULES = re.compile(
    r'<a href="modules\.html"(?: target="_parent")?>Modules</a>.*?</span>'
    r'(?P<children><ol class="section">.*?</ol>)'
)


@dataclass
class Section:
    title: str
    modules: list[str]
    children: tuple["Section", ...] = ()

    @property
    def anchor(self):
        return self.title.lower().replace(" ", "-")


def group_modules(rows):
    remaining = rows.copy()

    def from_source(title, directory):
        pages = {f"{source.stem}.html" for source in (ROOT / "src" / directory).glob("*.veryl")}
        modules = [page for page in remaining if page in pages]
        for page in modules:
            del remaining[page]
        return Section(title, modules)

    adders = from_source("Adders", "add")
    multiplier_sections = (
        from_source("Combinational", "mul/comb"),
        from_source("Registered", "mul/registered"),
        from_source("Iterative", "mul/iter_mul"),
    )
    primitives = from_source("Primitives", "primitives")
    return (
        adders,
        Section("Multipliers", [], multiplier_sections),
        from_source("Division", "div"),
        from_source("Square Roots", "sqrt"),
        from_source("Fixed Point", "fixed"),
        Section("Floating Point", [], (
            from_source("Combinational", "fp/comb"),
            from_source("Registered", "fp/registered"),
        )),
        from_source("Reductions", "reduce"),
        from_source("DSP", "dsp"),
        primitives,
        Section("Other Modules", list(remaining)),
    )


def render_sections(sections, rows, level, prefix=""):
    parts = []
    for section in sections:
        anchor = prefix + section.anchor
        content = render_sections(section.children, rows, level + 1, anchor + "-")
        if section.modules:
            body = "\n".join(rows[page] for page in section.modules)
            content = f'<table class="table_list"><tbody>\n{body}\n</tbody></table>\n' + content
        if content:
            parts.append(f'<h{level} id="{anchor}">{section.title}</h{level}>\n{content}')
    return "\n".join(parts)


def render_sidebar(sections, *, iframe, prefix=""):
    # The iframe is mdBook's fallback when the sidebar script is disabled.
    target = ' target="_parent"' if iframe else ""

    def link(url, label):
        return f'<a href="{escape(url)}"{target}>{escape(label)}</a>'

    def item(label, children="", expanded=False):
        marker = " expanded" if expanded else ""
        return f'<li class="chapter-item{marker}"><span class="chapter-link-wrapper">{label}</span>{children}</li>'

    groups = []
    for section in sections:
        modules = "".join(item(link(page, Path(page).stem)) for page in section.modules)
        anchor = prefix + section.anchor
        subgroups = render_sidebar(section.children, iframe=iframe, prefix=anchor + "-")
        if modules or subgroups:
            label = link(f"modules.html#{anchor}", section.title)
            label += '<a class="chapter-fold-toggle"><div>❱</div></a>'
            children = f'<ol class="section">{modules}{subgroups}</ol>'
            groups.append(item(label, children, expanded=iframe or bool(subgroups)))
    return "".join(groups)


def module_table(page):
    match = MODULE_TABLE.search(page)
    if match is None:
        raise ValueError("Veryl documentation is missing the expected Modules table")
    table = match.group("table")
    rows = {row[1]: row[0] for row in MODULE_ROW.finditer(table)}
    if not rows or len(rows) != table.count("<tr>"):
        raise ValueError("Veryl documentation has an unexpected Modules table layout")
    return match, rows


def main():
    subprocess.run(["veryl", "doc", "--quiet"], cwd=ROOT, check=True)

    module_index = OUTPUT / "modules.html"
    _, rows = module_table(module_index.read_text(encoding="utf-8"))
    sections = group_modules(rows)
    updates = {}

    for path, level in ((OUTPUT / "index.html", 3), (module_index, 2)):
        page = path.read_text(encoding="utf-8")
        match, page_rows = module_table(page)
        if page_rows.keys() != rows.keys():
            raise ValueError(f"{path.name} has a different public module list")
        updates[path] = page[:match.start("table")] + render_sections(sections, page_rows, level) + page[match.end():]

    for path in (OUTPUT / "toc.html", *OUTPUT.glob("toc-*.js")):
        page = path.read_text(encoding="utf-8")
        match = SIDEBAR_MODULES.search(page)
        if match is None or set(re.findall(r'href="(\w+\.html)"', match["children"])) != rows.keys():
            raise ValueError(f"{path.name} has an unexpected Modules sidebar layout")
        sidebar = '<ol class="section">' + render_sidebar(sections, iframe=path.suffix == ".html") + '</ol>'
        updates[path] = page[:match.start("children")] + sidebar + page[match.end():]

    for path, page in updates.items():
        path.write_text(page, encoding="utf-8")
    print(f"Generated grouped API documentation in {OUTPUT}")


if __name__ == "__main__":
    main()
