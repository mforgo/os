"""Pydantic models describing a parsed Postal Owl snapshot.

OWL serves HTML, not JSON, so these models are filled by :mod:`mffkit.owl.parser`.
Dates are normalised to ``YYYY-MM-DDTHH:MM`` (OWL prints local Prague time
without an offset); the original text is kept in ``*_raw`` fields so a future
format change is visible instead of silent.

All models are frozen and ignore unknown fields: a partial page still parses,
and callers treat a missing value as "unknown", not "absent".
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

__all__ = [
    "OwlCoursePage",
    "OwlCourseRef",
    "OwlCourseSnapshot",
    "OwlModel",
    "OwlPost",
    "OwlSnapshot",
    "OwlTopicEntry",
    "OwlTopicPage",
]


class OwlModel(BaseModel):
    """Tolerant, immutable base model for OWL data."""

    model_config = ConfigDict(extra="ignore", frozen=True)


class OwlCourseRef(OwlModel):
    """One course link on the OWL home page."""

    sident: str
    cident: str
    name: str
    semester: str | None = None
    url: str
    is_teacher: bool = False


class OwlTopicEntry(OwlModel):
    """One row of the course-index topics table."""

    tident: str
    title: str
    url: str
    deadline: str | None = None
    deadline_raw: str | None = None
    points: float | None = None
    points_raw: str | None = None
    max_points: float | None = None
    binary: bool = False
    auto_evaluated: bool = False


class OwlCoursePage(OwlModel):
    """Parsed course index (``/c/<sident>/<cident>/``)."""

    sident: str
    cident: str
    name: str
    url: str
    semester: str | None = None
    is_teacher: bool = False
    topics: tuple[OwlTopicEntry, ...] = ()
    total_points: float | None = None
    total_max: float | None = None
    pass_threshold: float | None = None


class OwlPost(OwlModel):
    """One post/comment inside a topic thread."""

    post_key: str
    author: str | None = None
    kind: str | None = None
    posted_at: str | None = None
    posted_at_raw: str | None = None
    points: float | None = None
    points_raw: str | None = None
    comment: str | None = None


class OwlTopicPage(OwlModel):
    """Parsed topic thread (``/c/<sident>/<cident>/<tident>/``)."""

    sident: str
    cident: str
    tident: str
    title: str
    url: str
    deadline: str | None = None
    deadline_raw: str | None = None
    max_points: float | None = None
    posts: tuple[OwlPost, ...] = ()


class OwlCourseSnapshot(OwlModel):
    """A course-index page together with the thread pages fetched for it."""

    course: OwlCoursePage
    topics: tuple[OwlTopicPage, ...] = ()


class OwlSnapshot(OwlModel):
    """Everything fetched in one sync run."""

    courses: tuple[OwlCourseSnapshot, ...] = ()
    fetched_at: str
