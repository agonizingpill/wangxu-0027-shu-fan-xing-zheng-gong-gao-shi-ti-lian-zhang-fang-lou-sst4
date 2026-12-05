"""Keep synthetic historical chapter chains with an inspectable feature set."""
from hashlib import sha256
import json

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.terms import Chapter, Reference, Topic


class PrecedentInput(BaseModel):
    code: Reference
    topics: set[Topic] = Field(min_length=1)
    chapters: set[Chapter] = Field(min_length=1)


def add_precedent(conn, body):
    topics = sorted(item.value for item in body.topics)
    chapters = sorted(item.value for item in body.chapters)
    return conn.execute(
        "INSERT INTO approval_precedents (code,topics,chapters) VALUES (%s,%s,%s) RETURNING *",
        (body.code, topics, chapters),
    ).fetchone()


def snapshot(conn):
    rows = conn.execute("SELECT * FROM approval_precedents ORDER BY code").fetchall()
    if len(rows) < 6:
        raise DomainError(409, "Six verified approval precedents are needed")
    return rows, sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
