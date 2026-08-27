"""HTML parsers for sdamgia.ru.

CONTENT PARSER (parse_problem) is a from-scratch fix of the bugs in the
`oge-sdamgia-api` library (whose get_problem() reads pbody[0] as condition
and pbody[1] as solution, losing the real question on applied tasks 1-5).
The fixes (all verified against math-oge.sdamgia.ru):

1. SCOPE to `div.prob_maindiv` via BeautifulSoup, never char-slices — the
   page lists the main problem THEN dozens of analogs, each with their own
   question/solution; a slice bleeds them in.
2. Solution div = element id "sol<N>" (or class containing 'solution') — its
   markup is invalid HTML with BOTH class="solution" and class="pbody";
   BeautifulSoup keeps only one class, so class-only detection breaks.
3. Images are RELATIVE (`/get_file?id=...`) or absolute (formula SVGs on
   oge.sdamgia.ru); both are captured and made absolute.
4. TABLES render as aligned rows (one row per line) instead of run-together
   text.
5. Block-aware spacing: sdamgia's HTML is malformed (`<p>` nests inside
   `<p>`), so a bare get_text() glues sentences together ("...пруда.Лесная").
6. scenario (first pbody) and condition_html (lossless source) are kept for
   downstream assembly / re-rendering.
7. Images carry a kind: 'figure' (get_file) vs 'formula' (SVG) vs 'other'.

DISCOVERY PARSERS (parse_catalog / parse_variant / parse_variant_list /
parse_search_results) are ported from the MIT-licensed `oge-sdamgia-api`
(princeofscale fork) — that layer was verified solid and is reused with
attribution.
"""

from __future__ import annotations

import html as html_mod
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

from .models import (
    Catalog,
    Category,
    ExamType,
    Image,
    Problem,
    ProblemRef,
    Subject,
    Topic,
    Variant,
    VariantInfo,
)

MAX_CONDITION_LEN = 6000  # sanity ceiling; catches analog-bleed

_BLOCK_TAGS = {
    "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "table", "center", "blockquote", "section",
}


def clean(text: str) -> str:
    """Normalize one text segment: unescape entities, drop soft hyphens and
    NBSP, collapse horizontal whitespace. Does NOT touch newlines."""
    text = html_mod.unescape(text)
    text = text.replace("\u00ad", "")
    text = text.replace("\xa0", " ")
    return re.sub(r"[ \t]+", " ", text).strip()


def _img_kind(url: str) -> str:
    if "get_file" in url:
        return "figure"
    if "/formula/" in url:
        return "formula"
    return "other"


def _render_table(table) -> str:
    """Render a <table> as aligned plain-text rows, one row per line."""
    rows = []
    for tr in table.find_all("tr"):
        cells = [clean(td.get_text()) for td in tr.find_all(["td", "th"])]
        rows.append(cells)
    if not rows:
        return ""
    ncols = max(len(r) for r in rows)
    widths = [0] * ncols
    for r in rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], len(c))
    lines = []
    for r in rows:
        padded = [c.ljust(widths[i]) for i, c in enumerate(r)]
        lines.append(" | ".join(padded).rstrip())
    return "\n".join(lines)


def _render_blocks(node, out: list):
    """Recursively render element children into `out`, inserting a newline at
    block boundaries (p/div/br/table rows...). Required because sdamgia's HTML
    nests `<p>` inside `<p>`, and get_text() would glue them with no space."""
    for child in node.children:
        if isinstance(child, NavigableString):
            t = clean(str(child))
            if t:
                out.append(t)
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name
        if name == "table":
            out.append(_render_table(child))
            out.append("\n")
        elif name == "br":
            out.append("\n")
        elif name == "img":
            continue  # captured separately
        elif name in _BLOCK_TAGS:
            out.append("\n")
            _render_blocks(child, out)
            out.append("\n")
        else:
            _render_blocks(child, out)  # inline span/b/i/...: no boundary


def _render_pbody(pbody) -> str:
    """Block-aware, table-aware text render of one pbody. Intentional line
    breaks (paragraphs, table rows) are preserved."""
    node = BeautifulSoup(str(pbody), "html.parser")
    out: list[str] = []
    _render_blocks(node, out)
    lines = [ln.strip() for ln in "".join(out).split("\n")]
    return "\n".join(ln for ln in lines if ln)


def _pbody_html_abs(pbody, base_url: str) -> str:
    """Lossless HTML of one element, image URLs made absolute."""
    node = BeautifulSoup(str(pbody), "html.parser")
    for img in node.find_all("img"):
        src = img.get("src", "")
        if src:
            img["src"] = urljoin(base_url, src)
    return str(node)


def _dedupe_images(images: list[Image]) -> list[Image]:
    seen: set[str] = set()
    out: list[Image] = []
    for im in images:
        if im.url not in seen:
            seen.add(im.url)
            out.append(im)
    return out


def _extract_images(element, base_url: str) -> list[Image]:
    images = []
    for img in element.find_all("img"):
        src = img.get("src", "")
        if src:
            u = urljoin(base_url, src)
            images.append(Image(url=u, kind=_img_kind(u)))
    return images


# ---------------------------------------------------------------------------
# CONTENT
# ---------------------------------------------------------------------------
def parse_problem(html: str, problem_id: str, base_url: str) -> Problem:
    """Parse ONE problem page into a Problem (fixed parser)."""
    soup = BeautifulSoup(html, "html.parser")
    block = soup.find("div", {"class": "prob_maindiv"})
    if block is None:
        raise ValueError("prob_maindiv not found")

    # topic (task number) from "Тип N" in prob_nums
    topic = ""
    pn = block.find("span", {"class": "prob_nums"})
    if pn:
        m = re.search(r"Тип\s*(\d+)", pn.get_text())
        if m:
            topic = m.group(1)

    # condition = ALL non-solution pbodys (scenario + question for applied tasks)
    parts: list[str] = []
    htmls: list[str] = []
    images: list[Image] = []
    scenario = ""
    for pbody in block.find_all("div", {"class": "pbody"}):
        classes = pbody.get("class") or []
        div_id = pbody.get("id") or ""
        if "solution" in classes or div_id.startswith("sol"):
            continue
        images.extend(_extract_images(pbody, base_url))
        txt = _render_pbody(pbody)
        if not txt:
            continue
        if not scenario:
            scenario = txt
        parts.append(txt)
        htmls.append(_pbody_html_abs(pbody, base_url))

    # solution = div with id="sol<N>" (or class containing 'solution')
    solution = ""
    solution_html = ""
    solution_images: list[Image] = []
    for div in block.find_all("div"):
        classes = div.get("class") or []
        div_id = div.get("id") or ""
        if "solution" in classes or div_id.startswith("sol"):
            solution = clean(div.get_text())
            solution_html = _pbody_html_abs(div, base_url)
            solution_images = _extract_images(div, base_url)
            break

    # answer from hidden div
    answer = ""
    adiv = block.find("div", {"class": "answer"})
    if adiv:
        answer = clean(adiv.get_text().replace("Ответ:", ""))

    # analogs from div.minor inside prob_maindiv
    analogs: list[str] = []
    minor = block.find("div", {"class": "minor"})
    if minor:
        for a in minor.find_all("a", href=True):
            m = re.search(r"/problem\?id=(\d+)", a["href"])
            if m:
                analogs.append(m.group(1))
    analogs = list(dict.fromkeys(analogs))

    return Problem(
        id=problem_id,
        url=f"{base_url}/problem?id={problem_id}",
        topic=topic,
        scenario=scenario,
        condition="\n".join(parts),
        condition_html="\n".join(htmls),
        answer=answer,
        solution=solution,
        solution_html=solution_html,
        analogs=analogs,
        images=_dedupe_images(images),
        solution_images=_dedupe_images(solution_images),
    )


def validate(p: Problem) -> list[str]:
    """Return a list of validation issues (empty = OK)."""
    issues: list[str] = []
    if not p.condition:
        issues.append("condition empty")
    elif len(p.condition) > MAX_CONDITION_LEN:
        issues.append(
            f"condition suspiciously long ({len(p.condition)} chars) — analog bleed?"
        )
    if p.topic and not re.fullmatch(r"\d+", p.topic):
        issues.append(f"topic not numeric: {p.topic!r}")
    # Part 2 problems (tasks 20-25) have no short answer — only require for 1-19
    if not p.answer and (not p.topic or int(p.topic) <= 19):
        issues.append("answer empty")
    bad = [im.url for im in p.images if not im.url.startswith("http")]
    if bad:
        issues.append(f"relative image urls: {bad[:3]}")
    # figures present in the source HTML must have been captured
    if p.condition_html and "get_file" in p.condition_html and not any(
        im.kind == "figure" for im in p.images
    ):
        issues.append("figures in HTML but none captured in images")
    return issues


# ---------------------------------------------------------------------------
# DISCOVERY — ported from the MIT `oge-sdamgia-api` (princeofscale fork)
# ---------------------------------------------------------------------------
def parse_catalog(html: str, subject: Subject, exam_type: ExamType) -> Catalog:
    soup = BeautifulSoup(html, "html.parser")
    topics: list[Topic] = []

    all_categories = soup.find_all("div", {"class": "cat_category"})
    top_level_categories = [
        c for c in all_categories if not c.get("data-id") and isinstance(c, Tag)
    ]

    for topic_div in top_level_categories:
        if not isinstance(topic_div, Tag):
            continue
        topic_name_elem = topic_div.find("b", {"class": "cat_name"})
        if not topic_name_elem or not isinstance(topic_name_elem, Tag):
            continue
        topic_text = topic_name_elem.get_text(strip=True)

        topic_id = ""
        topic_name = topic_text
        if ". " in topic_text:
            parts = topic_text.split(". ", 1)
            topic_id = parts[0].strip()
            if topic_id.startswith("Задания "):
                topic_id = topic_id.replace("Задания ", "")
            topic_name = parts[1] if len(parts) > 1 else topic_text

        categories: list[Category] = []
        children_div = topic_div.find("div", {"class": "cat_children"})
        if children_div and isinstance(children_div, Tag):
            for cat_div in children_div.find_all("div", {"class": "cat_category"}):
                if not isinstance(cat_div, Tag):
                    continue
                cat_id = cat_div.get("data-id", "")
                cat_name_elem = cat_div.find("a", {"class": "cat_name"})
                if cat_name_elem and isinstance(cat_name_elem, Tag):
                    cat_name = cat_name_elem.get_text(strip=True)
                    if cat_id:
                        categories.append(Category(id=str(cat_id), name=cat_name))

        if topic_id or topic_name:
            topics.append(Topic(id=topic_id, name=topic_name, categories=categories))

    return Catalog(topics=topics, subject=subject, exam_type=exam_type)


def parse_search_results(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    problem_ids: list[str] = []
    for prob_num in soup.find_all("span", {"class": "prob_nums"}):
        if isinstance(prob_num, Tag):
            text = prob_num.get_text(strip=True)
            match = re.search(r"(\d+)\s*$", text)
            if match:
                problem_ids.append(match.group(1))
    return problem_ids


def parse_category_problems(html: str) -> list[str]:
    return parse_search_results(html)


def parse_variant(html: str, variant_id: str, base_url: str,
                  subject: Subject, exam_type: ExamType) -> Variant:
    soup = BeautifulSoup(html, "html.parser")
    problems: list[ProblemRef] = []

    prob_list = soup.find("div", {"class": "prob_list"})
    if prob_list:
        prob_nums = prob_list.find_all("div", {"class": "prob_num"})
        for prob_num in prob_nums:
            if not isinstance(prob_num, Tag):
                continue
            num_text = prob_num.get_text(strip=True)
            try:
                number = int(num_text)
            except ValueError:
                continue
            prob_view = prob_num.find_next_sibling("div", {"class": "prob_view"})
            if prob_view:
                links = prob_view.find_all("a", href=True)
                for link in links:
                    href = str(link.get("href", ""))
                    match = re.search(r"problem\?id=(\d+)", href)
                    if match:
                        problem_id = match.group(1)
                        problems.append(
                            ProblemRef(id=problem_id, number=number,
                                       url=f"{base_url}/problem?id={problem_id}")
                        )
                        break

    return Variant(id=variant_id, url=f"{base_url}/test?id={variant_id}",
                   problems=problems, subject=subject, exam_type=exam_type)


def parse_variant_list(html: str, base_url: str) -> list[VariantInfo]:
    soup = BeautifulSoup(html, "html.parser")
    variants: list[VariantInfo] = []

    grid = soup.find("div", {"class": "OurVariants-Grid"})
    if grid and isinstance(grid, Tag):
        for link in grid.find_all("a", href=True):
            href = str(link.get("href", ""))
            match = re.search(r"test\?id=(\d+)", href)
            if match:
                variant_id = match.group(1)
                variants.append(VariantInfo(id=variant_id,
                                            url=f"{base_url}/test?id={variant_id}",
                                            title=link.get_text(strip=True)))

    if not variants:
        for link in soup.find_all("a", href=True):
            href = str(link.get("href", ""))
            if "test?id=" in href:
                match = re.search(r"test\?id=(\d+)", href)
                if match:
                    variant_id = match.group(1)
                    if not any(v.id == variant_id for v in variants):
                        variants.append(
                            VariantInfo(id=variant_id,
                                        url=f"{base_url}/test?id={variant_id}",
                                        title=link.get_text(strip=True)))

    return variants
