"""Tolerant HTML parsing for the Postal Owl (``owl.mff.cuni.cz``).

OWL renders plain Jinja templates without a student-facing JSON API, so the
only personal read path is the web UI.  This module turns the three pages we
care about into the models in :mod:`mffkit.owl.models`:

* the home page (semester → course links),
* a course index (topics, deadlines, points, maximum),
* a topic thread (posts, authors, comments, awarded points).

A tiny DOM is built on the standard library's :class:`html.parser.HTMLParser`.
It intentionally implements HTML's common optional-end-tag rules (``<p>``,
``<li>``, ``<tr>``, ``<td>``…): OWL templates omit closing tags, and a strict
tree would nest the whole page inside the first paragraph.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Iterator
from urllib.parse import unquote, urljoin, urlparse

from .models import (
    OwlCoursePage,
    OwlCourseRef,
    OwlPost,
    OwlTopicEntry,
    OwlTopicPage,
)

__all__ = [
    "LoginForm",
    "logged_in_user",
    "parse_course_page",
    "parse_home",
    "parse_html",
    "parse_login_form",
    "parse_topic_page",
]

_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

#: Tags that implicitly close an open element (HTML optional-end-tag rules).
_IMPLIED_END: dict[str, frozenset[str]] = {
    "p": frozenset(
        {
            "p",
            "div",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "ul",
            "ol",
            "table",
            "pre",
            "form",
            "section",
            "article",
            "nav",
            "header",
            "footer",
            "blockquote",
            "hr",
        }
    ),
    "li": frozenset({"li"}),
    "dt": frozenset({"dt", "dd"}),
    "dd": frozenset({"dt", "dd"}),
    "tr": frozenset({"tr"}),
    "td": frozenset({"td", "th", "tr"}),
    "th": frozenset({"td", "th", "tr"}),
    "option": frozenset({"option", "optgroup"}),
    "thead": frozenset({"tbody", "tfoot"}),
    "tbody": frozenset({"tbody", "tfoot"}),
}


class _Node:
    """Minimal element node with parent links and descendant search."""

    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(
        self,
        tag: str,
        attrs: dict[str, str] | None = None,
        parent: _Node | None = None,
    ) -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.children: list[_Node | str] = []
        self.parent = parent

    def text(self) -> str:
        parts: list[str] = []
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                parts.append(child.text())
        return "".join(parts)

    def normalized_text(self) -> str:
        return re.sub(r"\s+", " ", self.text()).strip()

    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def iter(self) -> Iterator[_Node]:
        yield self
        for child in self.children:
            if isinstance(child, _Node):
                yield from child.iter()

    def find_all(
        self,
        tag: str | None = None,
        *,
        cls: str | None = None,
        id: str | None = None,
        name: str | None = None,
    ) -> list[_Node]:
        found: list[_Node] = []
        for node in self.iter():
            if node is self:
                continue
            if tag is not None and node.tag != tag:
                continue
            if cls is not None and cls not in node.classes():
                continue
            if id is not None and node.attrs.get("id") != id:
                continue
            if name is not None and node.attrs.get("name") != name:
                continue
            found.append(node)
        return found

    def find(
        self,
        tag: str | None = None,
        *,
        cls: str | None = None,
        id: str | None = None,
        name: str | None = None,
    ) -> _Node | None:
        for node in self.iter():
            if node is self:
                continue
            if tag is not None and node.tag != tag:
                continue
            if cls is not None and cls not in node.classes():
                continue
            if id is not None and node.attrs.get("id") != id:
                continue
            if name is not None and node.attrs.get("name") != name:
                continue
            return node
        return None


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#document")
        self._stack: list[_Node] = [self.root]

    def _autoclose(self, tag: str) -> None:
        while len(self._stack) > 1:
            open_tag = self._stack[-1].tag
            closing = _IMPLIED_END.get(open_tag)
            if closing is None or tag not in closing:
                break
            self._stack.pop()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        self._autoclose(tag)
        node = _Node(
            tag,
            {key.lower(): (value or "") for key, value in attrs},
            parent=self._stack[-1],
        )
        self._stack[-1].children.append(node)
        if tag not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        self._autoclose(tag)
        node = _Node(
            tag,
            {key.lower(): (value or "") for key, value in attrs},
            parent=self._stack[-1],
        )
        self._stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == tag:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)


def parse_html(html: str) -> _Node:
    """Parse an HTML document into the tiny DOM used by the page parsers."""
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root


@dataclass(frozen=True, slots=True)
class LoginForm:
    """The access-key login form found on OWL's login page."""

    action: str
    csrf_token: str
    next: str | None = None


def logged_in_user(html: str) -> str | None:
    """Name from ``#headuser``, or ``None`` when the page is unauthenticated."""
    doc = parse_html(html)
    header = doc.find(id="headuser")
    if header is None:
        return None
    text = header.normalized_text()
    if not text or text.lower().startswith("nobody logged in"):
        return None
    link = header.find("a")
    if link is not None:
        name = link.normalized_text()
        if name:
            return name
    return text or None


def parse_login_form(html: str) -> LoginForm | None:
    """Extract the access-key form (action, CSRF token, ``next`` target)."""
    doc = parse_html(html)
    key_input = doc.find("input", name="key")
    if key_input is None:
        return None
    form = _ancestor(key_input, {"form"})
    if form is None:
        return None
    csrf = form.find("input", name="csrf_token")
    if csrf is None or not csrf.attrs.get("value"):
        return None
    next_input = form.find("input", name="next")
    return LoginForm(
        action=form.attrs.get("action") or "?",
        csrf_token=csrf.attrs["value"],
        next=next_input.attrs.get("value") if next_input is not None else None,
    )


def _ancestor(node: _Node, tags: set[str]) -> _Node | None:
    current = node.parent
    while current is not None:
        if current.tag in tags:
            return current
        current = current.parent
    return None


def _absolute(base_url: str, href: str) -> str:
    return urljoin(base_url.rstrip("/") + "/", href)


def _segment_path(href: str) -> list[str]:
    """Path segments of a course/topic href, with ``index.htm`` stripped."""
    path = urlparse(href).path
    parts = [unquote(part) for part in path.split("/") if part]
    if parts and parts[-1].lower() in {"index.htm", "index.html"}:
        parts = parts[:-1]
    if "c" in parts:
        index = parts.index("c")
        return parts[index + 1 :]
    # A static OWL clone uses <semester>/<course>/<topic>/index.htm instead.
    if len(parts) >= 2 and re.fullmatch(r"(?:zs|ls)\d{4}", parts[0]):
        return parts
    return []


def _course_key(href: str) -> tuple[str, str] | None:
    parts = _segment_path(href)
    if len(parts) < 2 or not parts[0] or not parts[1]:
        return None
    return parts[0], parts[1]


def _topic_key(href: str) -> tuple[str, str, str] | None:
    parts = _segment_path(href)
    if len(parts) < 3 or not all(parts[:3]):
        return None
    return parts[0], parts[1], parts[2]


def parse_home(html: str, *, base_url: str) -> tuple[OwlCourseRef, ...]:
    """Parse the home page into semester-annotated course references."""
    doc = parse_html(html)
    courses: list[OwlCourseRef] = []
    seen: set[tuple[str, str]] = set()
    semester: str | None = None
    for node in doc.iter():
        if node.tag == "h2":
            semester = node.normalized_text() or None
            continue
        if node.tag != "a":
            continue
        href = node.attrs.get("href", "")
        key = _course_key(href)
        if key is None or key in seen:
            continue
        name = node.normalized_text()
        if not name:
            continue
        item = _ancestor(node, {"li"})
        is_teacher = False
        if item is not None:
            is_teacher = any(
                "/teacher" in link.attrs.get("href", "")
                for link in item.iter()
                if link.tag == "a"
            )
        seen.add(key)
        courses.append(
            OwlCourseRef(
                sident=key[0],
                cident=key[1],
                name=name,
                semester=semester,
                url=_absolute(base_url, href),
                is_teacher=is_teacher,
            )
        )
    return tuple(courses)


_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")
_DATETIME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})")


def _float(text: str | None) -> float | None:
    if text is None:
        return None
    match = _NUMBER_RE.search(text)
    if match is None:
        return None
    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return None


def _datetime(text: str | None) -> str | None:
    if not text:
        return None
    match = _DATETIME_RE.search(text)
    if match is None:
        return None
    return f"{match.group(1)}T{match.group(2)}"


def _points(raw: str | None, *, binary: bool) -> float | None:
    if raw is None:
        return None
    value = raw.strip()
    if not value:
        return None
    if binary:
        if "✔" in value:
            return 1.0
        if "✘" in value:
            return 0.0
    if value == "⚖":
        return None
    return _float(value)


def parse_course_page(
    html: str, *, sident: str, cident: str, base_url: str
) -> OwlCoursePage:
    """Parse a course index page (topics table + totals)."""
    doc = parse_html(html)
    name_node = doc.find("h2")
    name = name_node.normalized_text() if name_node is not None else f"{sident}/{cident}"

    topics: list[OwlTopicEntry] = []
    seen: set[str] = set()
    for table in doc.find_all("table"):
        if "topics" not in table.classes():
            continue
        for row in table.find_all("tr"):
            cells = [
                child
                for child in row.children
                if isinstance(child, _Node) and child.tag in {"td", "th"}
            ]
            if len(cells) < 4 or cells[0].tag != "td":
                continue
            link = cells[0].find("a")
            if link is None:
                continue
            key = _topic_key(link.attrs.get("href", ""))
            if key is None or key[2] in seen:
                continue
            seen.add(key[2])
            classes = cells[2].classes()
            binary = "pts-binary" in classes
            points_raw = cells[2].normalized_text() or None
            max_raw = cells[3].normalized_text() or None
            deadline_raw = cells[1].normalized_text() or None
            topics.append(
                OwlTopicEntry(
                    tident=key[2],
                    title=link.normalized_text() or key[2],
                    url=_absolute(base_url, link.attrs.get("href", "")),
                    deadline=_datetime(deadline_raw),
                    deadline_raw=deadline_raw,
                    points=_points(points_raw, binary=binary),
                    points_raw=points_raw,
                    max_points=_float(max_raw),
                    binary=binary,
                    auto_evaluated="pauto" in classes,
                )
            )

    total_points: float | None = None
    total_max: float | None = None
    total_node = doc.find(id="totalpoints")
    if total_node is not None:
        match = re.search(
            r"Total number of points:\s*(-?\d+(?:[.,]\d+)?)\s*out of\s*"
            r"(-?\d+(?:[.,]\d+)?)",
            total_node.normalized_text(),
        )
        if match is not None:
            total_points = _float(match.group(1))
            total_max = _float(match.group(2))

    pass_threshold: float | None = None
    threshold_node = doc.find(id="totalthresh")
    if threshold_node is not None:
        text = threshold_node.normalized_text()
        match = re.search(r"\((-?\d+(?:[.,]\d+)?)\)", text) or re.search(
            r"get\s+(-?\d+(?:[.,]\d+)?)\s+points", text
        )
        if match is not None:
            pass_threshold = _float(match.group(1))

    return OwlCoursePage(
        sident=sident,
        cident=cident,
        name=name,
        url=_absolute(base_url, f"/c/{sident}/{cident}/"),
        topics=tuple(topics),
        total_points=total_points,
        total_max=total_max,
        pass_threshold=pass_threshold,
    )


_DASH = "—–-"
_HEADER_RE = re.compile(
    rf"^(?P<author>.*?)\s+[{_DASH}]\s+(?:modified\s+)?"
    rf"(?P<date>\d{{4}}-\d{{2}}-\d{{2}}\s+\d{{2}}:\d{{2}})"
)


def _post_header(text: str) -> tuple[str | None, str | None, str | None]:
    """Split a post header into ``(author, posted_at, posted_at_raw)``."""
    match = _HEADER_RE.match(text)
    if match is not None:
        author = match.group("author").strip() or None
        raw = match.group("date")
        return author, _datetime(raw), raw
    author = re.split(rf"\s+[{_DASH}]\s+", text, maxsplit=1)[0].strip() or None
    return author, None, None


def _post_points(raw: str | None) -> float | None:
    if not raw:
        return None
    match = re.search(r"Points:\s*(-?\d+(?:[.,]\d+)?)", raw)
    if match is not None:
        return _float(match.group(1))
    if re.search(r"\bAccepted\b", raw):
        return 1.0
    if re.search(r"\bRejected\b", raw):
        return 0.0
    return None


def parse_topic_page(
    html: str, *, sident: str, cident: str, tident: str, base_url: str
) -> OwlTopicPage:
    """Parse a topic thread page (posts, comments and awarded points)."""
    doc = parse_html(html)
    title_node = doc.find("h3")
    title = title_node.normalized_text() if title_node is not None else tident

    deadline: str | None = None
    deadline_raw: str | None = None
    max_points: float | None = None
    for bold in doc.find_all("b"):
        text = bold.normalized_text()
        if text.startswith("Deadline:"):
            deadline_raw = text[len("Deadline:") :].strip() or None
            deadline = _datetime(deadline_raw)
        elif text.startswith("Max points:"):
            max_points = _float(text[len("Max points:") :])

    posts: list[OwlPost] = []
    for div in doc.find_all("div"):
        classes = div.classes()
        if "post" not in classes:
            continue
        header = div.find("p", cls="phdr")
        if header is None:
            continue
        author, posted_at, posted_at_raw = _post_header(header.normalized_text())

        body = div.find("div", cls="pbody")
        comment: str | None = None
        if body is not None:
            pre = body.find("pre")
            comment = (pre.text() if pre is not None else body.text()).strip() or None

        points_node = div.find("p", cls="points")
        points_raw = points_node.normalized_text() if points_node is not None else None
        points = _post_points(points_raw)

        post_id = div.attrs.get("id", "")
        match = re.fullmatch(r"p(\d+)", post_id)
        if match is not None:
            post_key = match.group(1)
        else:
            digest = hashlib.sha1(
                f"{author}|{posted_at_raw}|{(comment or '')[:200]}".encode("utf-8")
            ).hexdigest()[:16]
            post_key = f"h-{digest}"

        if "pteacher" in classes:
            kind = "teacher"
        elif "pall" in classes:
            kind = "global"
        elif author == "Automat":
            kind = "automaton"
        else:
            kind = "student"

        posts.append(
            OwlPost(
                post_key=post_key,
                author=author,
                kind=kind,
                posted_at=posted_at,
                posted_at_raw=posted_at_raw,
                points=points,
                points_raw=points_raw,
                comment=comment,
            )
        )

    return OwlTopicPage(
        sident=sident,
        cident=cident,
        tident=tident,
        title=title,
        url=_absolute(base_url, f"/c/{sident}/{cident}/{tident}/"),
        deadline=deadline,
        deadline_raw=deadline_raw,
        max_points=max_points,
        posts=tuple(posts),
    )
