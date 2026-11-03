"""Fixture-based tests for the Postal Owl HTML parsers.

OWL serves server-rendered HTML with omitted optional end tags, so these
tests pin the parser against captured page structures rather than a live
instance (no OWL credentials exist in CI either).  The fixtures live in
``tests/fixtures/owl/`` and mirror the real templates: home → semester
headings with course links, a course index table, and a topic thread with
teacher posts, an automaton verdict and awarded points.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from mffkit.owl.parser import (
    logged_in_user,
    parse_course_page,
    parse_home,
    parse_login_form,
    parse_topic_page,
)

FIXTURES = Path(__file__).parent / "fixtures" / "owl"
BASE = "https://owl.mff.cuni.cz"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


# -- login ----------------------------------------------------------------


def test_logged_in_user_reads_headuser() -> None:
    assert logged_in_user(fixture("home.html")) == "Jan Novák"


def test_logged_in_user_is_none_on_login_page() -> None:
    assert logged_in_user(fixture("login.html")) is None


def test_login_form_extracts_action_csrf_and_next() -> None:
    form = parse_login_form(fixture("login.html"))
    assert form is not None
    assert form.action == "/acct/login/?next=/"
    assert form.csrf_token == "key-csrf-token"
    assert form.next == "/"


def test_login_form_is_none_without_key_input() -> None:
    assert parse_login_form("<html><body>No form here</body></html>") is None


# -- home -----------------------------------------------------------------


def test_parse_home_returns_courses_with_semester() -> None:
    courses = parse_home(fixture("home.html"), base_url=BASE)
    assert len(courses) == 3

    first = courses[0]
    assert (first.sident, first.cident) == ("zs2526", "ads2-td")
    assert first.name == "Algoritmy a datové struktury 2"
    assert first.semester == "Winter semester 2025/2026"
    assert first.url == f"{BASE}/c/zs2526/ads2-td/"
    assert first.is_teacher is False

    teacher = courses[1]
    assert (teacher.sident, teacher.cident) == ("zs2526", "nprg062")
    assert teacher.is_teacher is True

    # A static-clone link (``<semester>/<course>/index.htm``) still maps to idents.
    static = courses[2]
    assert (static.sident, static.cident) == ("ls2425", "dm-mk")
    assert static.semester == "Summer semester 2024/2025"


def test_parse_home_ignores_duplicate_and_non_course_links() -> None:
    html = """
    <h2>ZS</h2>
    <ul>
      <li><a href="/c/zs/a/">A</a></li>
      <li><a href="/c/zs/a/">A again</a></li>
      <li><a href="/acct/login/">Login</a></li>
    </ul>
    """
    courses = parse_home(html, base_url=BASE)
    assert [(c.sident, c.cident, c.name) for c in courses] == [("zs", "a", "A")]


# -- course index ---------------------------------------------------------


def test_parse_course_page_topics_and_totals() -> None:
    page = parse_course_page(
        fixture("course.html"), sident="zs2526", cident="ads2-td", base_url=BASE
    )
    assert page.name == "Algoritmy a datové struktury 2"
    assert page.total_points == 9.5
    assert page.total_max == 11.0
    assert page.pass_threshold == 15.0
    assert [topic.tident for topic in page.topics] == ["hw1", "hw2", "hw3"]

    hw1 = page.topics[0]
    assert hw1.title == "Homework 1"
    assert hw1.points == 9.5
    assert hw1.points_raw == "9.5"
    assert hw1.max_points == 10.0
    assert hw1.deadline == "2025-10-10T23:59"
    assert hw1.deadline_raw == "2025-10-10 23:59 (in 2 days)"
    assert hw1.binary is False


def test_course_page_normalises_binary_and_auto_evaluated_rows() -> None:
    page = parse_course_page(
        fixture("course.html"), sident="zs2526", cident="ads2-td", base_url=BASE
    )
    binary = page.topics[1]
    assert binary.binary is True
    assert binary.points == 1.0
    assert binary.deadline is None

    auto = page.topics[2]
    assert auto.auto_evaluated is True
    # ``⚖`` means "awaiting manual grading" — unknown, not zero.
    assert auto.points is None
    assert auto.max_points == 5.0


def test_course_page_without_topics_table_is_tolerated() -> None:
    page = parse_course_page(
        "<html><body><h2>Empty</h2></body></html>",
        sident="zs",
        cident="none",
        base_url=BASE,
    )
    assert page.name == "Empty"
    assert page.topics == ()
    assert page.total_points is None
    assert page.total_max is None
    assert page.pass_threshold is None


# -- topic thread ---------------------------------------------------------


def test_parse_topic_page_headers_and_points() -> None:
    page = parse_topic_page(
        fixture("topic.html"), sident="zs2526", cident="ads2-td", tident="hw1", base_url=BASE
    )
    assert page.title == "Homework 1"
    assert page.deadline == "2025-10-10T23:59"
    assert page.max_points == 10.0
    assert [post.post_key for post in page.posts] == ["101", "102", "103"]

    own = page.posts[0]
    assert own.author == "Jan Novák"
    assert own.kind == "student"
    assert own.posted_at == "2025-10-01T12:00"
    assert own.points == 9.5
    assert own.comment == "My solution\nwith two lines <tag>"

    teacher = page.posts[1]
    assert teacher.author == "Martin Mareš"
    assert teacher.kind == "teacher"
    assert teacher.points == 10.0
    assert "clarity" in (teacher.comment or "")

    automaton = page.posts[2]
    assert automaton.kind == "automaton"
    assert automaton.points == 1.0
    assert automaton.points_raw == "Accepted"


def test_topic_page_rejects_posts_without_headers() -> None:
    html = '<div class="post"><div class="pbody"><pre>stray</pre></div></div>'
    page = parse_topic_page(html, sident="zs", cident="c", tident="t", base_url=BASE)
    assert page.posts == ()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Points: 4", 4.0),
        ("Points: 4,5", 4.5),
        ("Accepted", 1.0),
        ("Rejected", 0.0),
        ("", None),
    ],
)
def test_post_points_variants(raw: str, expected: float | None) -> None:
    html = (
        '<div class="post" id="p1"><p class="phdr">A — 2025-01-01 10:00</p>'
        f'<p class="points">{raw}</p></div>'
    )
    page = parse_topic_page(html, sident="zs", cident="c", tident="t", base_url=BASE)
    assert page.posts[0].points == expected
