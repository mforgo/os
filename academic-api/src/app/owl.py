"""OWL snapshot persistence and read model for grades.db.

The Postal Owl integration is read-only: a sync fetches HTML snapshots and
upserts them here. OWL courses are keyed by ``(sident, cident)`` because OWL
uses its own semester/course idents rather than SIS codes; the tables are
deliberately separate from ``courses``/``assignments`` so the Study overview
is not affected by this integration.

Transactional contract: :func:`upsert_snapshot` writes the whole snapshot and
the completed ``owl_sync_runs`` row in one transaction. A failure rolls the
snapshot back; callers should record the failure with
:func:`record_failed_run` (a separate transaction) for an honest status.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

__all__ = ["overview", "record_failed_run", "upsert_snapshot"]

_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _checksum(payload: object) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _row_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def _upsert_course(
    conn: sqlite3.Connection, course: Any, *, synced_at: str
) -> int:
    checksum = _checksum(course.model_dump(mode="json"))
    existing = conn.execute(
        "SELECT id FROM owl_courses WHERE sident = ? AND cident = ?",
        (course.sident, course.cident),
    ).fetchone()
    if existing is not None:
        course_id = int(existing["id"])
        conn.execute(
            "UPDATE owl_courses SET name = ?, semester = COALESCE(?, semester), "
            "url = COALESCE(?, url), is_teacher = ?, "
            "total_points = COALESCE(?, total_points), "
            "total_max = COALESCE(?, total_max), "
            "pass_threshold = COALESCE(?, pass_threshold), "
            "source = 'owl', checksum = ?, synced_at = ?, "
            "updated_at = " + _SQL_NOW + " WHERE id = ?",
            (
                course.name,
                course.semester,
                course.url,
                int(course.is_teacher),
                course.total_points,
                course.total_max,
                course.pass_threshold,
                checksum,
                synced_at,
                course_id,
            ),
        )
        return course_id

    cursor = conn.execute(
        "INSERT INTO owl_courses (sident, cident, name, semester, url, is_teacher, "
        "total_points, total_max, pass_threshold, source, checksum, synced_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'owl', ?, ?)",
        (
            course.sident,
            course.cident,
            course.name,
            course.semester,
            course.url,
            int(course.is_teacher),
            course.total_points,
            course.total_max,
            course.pass_threshold,
            checksum,
            synced_at,
        ),
    )
    last_id = cursor.lastrowid
    if last_id is None:
        raise sqlite3.DatabaseError("owl_courses insert returned no row id")
    return int(last_id)


def _upsert_topic(
    conn: sqlite3.Connection,
    course_id: int,
    entry: Any,
    detail: Any | None,
    *,
    position: int,
    synced_at: str,
) -> int:
    title = detail.title if detail is not None and detail.title else entry.title
    deadline = (
        detail.deadline
        if detail is not None and detail.deadline is not None
        else entry.deadline
    )
    deadline_raw = (
        detail.deadline_raw
        if detail is not None and detail.deadline_raw is not None
        else entry.deadline_raw
    )
    max_points = (
        detail.max_points
        if detail is not None and detail.max_points is not None
        else entry.max_points
    )
    checksum = _checksum(
        {
            "entry": entry.model_dump(mode="json"),
            "detail": detail.model_dump(mode="json") if detail is not None else None,
        }
    )
    existing = conn.execute(
        "SELECT id FROM owl_topics WHERE course_id = ? AND tident = ?",
        (course_id, entry.tident),
    ).fetchone()
    if existing is not None:
        topic_id = int(existing["id"])
        conn.execute(
            "UPDATE owl_topics SET title = ?, url = COALESCE(?, url), "
            "deadline = COALESCE(?, deadline), "
            "deadline_raw = COALESCE(?, deadline_raw), "
            "points = COALESCE(?, points), points_raw = COALESCE(?, points_raw), "
            "max_points = COALESCE(?, max_points), binary = ?, position = ?, "
            "checksum = ?, synced_at = ?, updated_at = " + _SQL_NOW + " "
            "WHERE id = ?",
            (
                title,
                entry.url,
                deadline,
                deadline_raw,
                entry.points,
                entry.points_raw,
                max_points,
                int(entry.binary),
                position,
                checksum,
                synced_at,
                topic_id,
            ),
        )
        return topic_id

    cursor = conn.execute(
        "INSERT INTO owl_topics (course_id, tident, title, url, deadline, "
        "deadline_raw, points, points_raw, max_points, binary, position, "
        "checksum, synced_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            course_id,
            entry.tident,
            title,
            entry.url,
            deadline,
            deadline_raw,
            entry.points,
            entry.points_raw,
            max_points,
            int(entry.binary),
            position,
            checksum,
            synced_at,
        ),
    )
    last_id = cursor.lastrowid
    if last_id is None:
        raise sqlite3.DatabaseError("owl_topics insert returned no row id")
    return int(last_id)


def _upsert_post(
    conn: sqlite3.Connection, topic_id: int, post: Any, *, synced_at: str
) -> None:
    checksum = _checksum(post.model_dump(mode="json"))
    existing = conn.execute(
        "SELECT id FROM owl_posts WHERE topic_id = ? AND post_key = ?",
        (topic_id, post.post_key),
    ).fetchone()
    if existing is not None:
        conn.execute(
            "UPDATE owl_posts SET author = COALESCE(?, author), "
            "kind = COALESCE(?, kind), posted_at = COALESCE(?, posted_at), "
            "posted_at_raw = COALESCE(?, posted_at_raw), "
            "points = COALESCE(?, points), points_raw = COALESCE(?, points_raw), "
            "comment = COALESCE(?, comment), checksum = ?, synced_at = ?, "
            "updated_at = " + _SQL_NOW + " WHERE id = ?",
            (
                post.author,
                post.kind,
                post.posted_at,
                post.posted_at_raw,
                post.points,
                post.points_raw,
                post.comment,
                checksum,
                synced_at,
                int(existing["id"]),
            ),
        )
        return
    conn.execute(
        "INSERT INTO owl_posts (topic_id, post_key, author, kind, posted_at, "
        "posted_at_raw, points, points_raw, comment, checksum, synced_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            topic_id,
            post.post_key,
            post.author,
            post.kind,
            post.posted_at,
            post.posted_at_raw,
            post.points,
            post.points_raw,
            post.comment,
            checksum,
            synced_at,
        ),
    )


def upsert_snapshot(
    conn: sqlite3.Connection, snapshot: Any, *, started_at: str | None = None
) -> dict[str, int]:
    """Upsert a parsed OWL snapshot and record a completed sync run."""
    started = started_at or _utc_now()
    synced_at = _utc_now()
    counts = {"courses": 0, "topics": 0, "posts": 0}

    with conn:
        for course_snapshot in snapshot.courses:
            course = course_snapshot.course
            course_id = _upsert_course(conn, course, synced_at=synced_at)
            counts["courses"] += 1

            details = {
                topic.tident: topic
                for topic in getattr(course_snapshot, "topics", ())
            }
            for position, entry in enumerate(course.topics):
                detail = details.get(entry.tident)
                topic_id = _upsert_topic(
                    conn,
                    course_id,
                    entry,
                    detail,
                    position=position,
                    synced_at=synced_at,
                )
                counts["topics"] += 1
                if detail is not None:
                    for post in detail.posts:
                        _upsert_post(conn, topic_id, post, synced_at=synced_at)
                        counts["posts"] += 1

        conn.execute(
            "INSERT INTO owl_sync_runs (started_at, finished_at, status, "
            "courses, topics, posts) VALUES (?, ?, 'ok', ?, ?, ?)",
            (
                started,
                _utc_now(),
                counts["courses"],
                counts["topics"],
                counts["posts"],
            ),
        )
    return counts


def record_failed_run(
    conn: sqlite3.Connection, started_at: str, error: str
) -> None:
    """Record a failed sync attempt (best-effort, separate transaction)."""
    with conn:
        conn.execute(
            "INSERT INTO owl_sync_runs (started_at, finished_at, status, error) "
            "VALUES (?, ?, 'failed', ?)",
            (started_at, _utc_now(), error[:2000]),
        )


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    """Read the stored OWL snapshot as nested courses → topics → posts."""
    latest = conn.execute(
        "SELECT * FROM owl_sync_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    last_ok = conn.execute(
        "SELECT finished_at FROM owl_sync_runs WHERE status = 'ok' "
        "ORDER BY id DESC LIMIT 1"
    ).fetchone()

    course_rows = conn.execute(
        "SELECT * FROM owl_courses ORDER BY semester DESC, name, id"
    ).fetchall()
    topic_rows = conn.execute(
        "SELECT * FROM owl_topics ORDER BY course_id, position, id"
    ).fetchall()
    post_rows = conn.execute(
        "SELECT * FROM owl_posts ORDER BY topic_id, posted_at, id"
    ).fetchall()

    posts_by_topic: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in post_rows:
        item = _row_dict(row)
        posts_by_topic[int(item["topic_id"])].append(item)

    topics_by_course: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in topic_rows:
        item = _row_dict(row)
        item["binary"] = bool(item["binary"])
        item["posts"] = posts_by_topic.get(int(item["id"]), [])
        topics_by_course[int(item["course_id"])].append(item)

    courses: list[dict[str, Any]] = []
    for row in course_rows:
        item = _row_dict(row)
        item["is_teacher"] = bool(item["is_teacher"])
        item["topics"] = topics_by_course.get(int(item["id"]), [])
        courses.append(item)

    counts = {
        "courses": len(courses),
        "topics": len(topic_rows),
        "posts": len(post_rows),
    }

    last_synced = last_ok["finished_at"] if last_ok is not None else None
    last_run = None
    if latest is not None:
        last_run = {
            "status": latest["status"],
            "started_at": latest["started_at"],
            "finished_at": latest["finished_at"],
            "courses": latest["courses"],
            "topics": latest["topics"],
            "posts": latest["posts"],
            "error": latest["error"],
        }

    return {
        "last_synced": last_synced,
        "last_run": last_run,
        "counts": counts,
        "courses": courses,
    }
