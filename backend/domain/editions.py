"""File immutable notice editions with optimistic revision safety."""
from hashlib import sha256
import json
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from core.errors import DomainError
from domain.terms import Chapter, Reference, Topic

Summary = Annotated[str, StringConstraints(strip_whitespace=True, min_length=12, max_length=1500)]


class NoticeInput(BaseModel):
    code: Reference
    caption: str = Field(min_length=3, max_length=120)


class EditionInput(BaseModel):
    expected_previous: int = Field(ge=0)
    summary: Summary
    topics: set[Topic] = Field(min_length=1)
    mandatory_chapters: set[Chapter] = Field(default_factory=set)


def notice(conn, code, *, lock=False):
    query = "SELECT * FROM notice_files WHERE code=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Notice dossier not found")
    return row


def current_edition(conn, code):
    return conn.execute(
        "SELECT * FROM notice_editions WHERE notice_code=%s ORDER BY edition DESC LIMIT 1", (code,),
    ).fetchone()


def exact_edition(conn, code, edition):
    row = conn.execute(
        "SELECT * FROM notice_editions WHERE notice_code=%s AND edition=%s", (code, edition),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Notice edition not found")
    return row


def working_edition(conn, code, expected):
    notice(conn, code, lock=True)
    latest = current_edition(conn, code)
    if not latest or latest["edition"] != expected:
        raise DomainError(409, "Requested edition is no longer current")
    if conn.execute("SELECT 1 FROM rehearsal_dispatches WHERE notice_code=%s", (code,)).fetchone():
        raise DomainError(409, "This notice has already been attested")
    return latest


def file_notice(conn, body, actor):
    return conn.execute(
        "INSERT INTO notice_files (code,caption,created_by) VALUES (%s,%s,%s) RETURNING *",
        (body.code, body.caption, actor),
    ).fetchone()


def append(conn, code, body, actor):
    notice(conn, code, lock=True)
    active = current_edition(conn, code)
    previous = active["edition"] if active else 0
    if previous != body.expected_previous:
        raise DomainError(409, "Version conflict; load the active notice edition before editing")
    if previous:
        working_edition(conn, code, previous)
    topics = sorted(topic.value for topic in body.topics)
    chapters = sorted(chapter.value for chapter in body.mandatory_chapters)
    digest = sha256(json.dumps([body.summary, topics, chapters], ensure_ascii=False).encode()).hexdigest()
    edition = conn.execute(
        "INSERT INTO notice_editions (notice_code,edition,summary,topics,mandatory_chapters,digest,filed_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (code, previous+1, body.summary, topics, chapters, digest, actor),
    ).fetchone()
    if previous:
        # A revision vacates slots the old draft had not actually collected;
        # received reservations stay behind and keep consuming shift quota.
        from domain.shifts import release_for_new_edition
        release_for_new_edition(conn, code)
    return edition
