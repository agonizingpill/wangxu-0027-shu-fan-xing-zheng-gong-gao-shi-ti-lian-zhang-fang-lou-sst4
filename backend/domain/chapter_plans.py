"""Persist route suggestions against the exact edition that was analyzed."""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from core.jobs import enqueue
from domain.chain_model import infer
from domain.editions import working_edition
from domain.precedents import snapshot
from domain.terms import Chapter


def request_plan(conn, code, edition):
    working_edition(conn, code, edition)
    return enqueue(conn, "infer_chapters", {"code": code, "edition": edition})


def plan(conn, code, edition, plan_id):
    row = conn.execute(
        "SELECT * FROM chapter_plans WHERE notice_code=%s AND edition=%s AND id=%s", (code, edition, plan_id),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Chapter plan not found for this notice edition")
    return row


def estimate(conn, code, edition):
    current = working_edition(conn, code, edition)
    rows, digest = snapshot(conn)
    scores, neighbors = infer(current["topics"], rows)
    required = sorted({Chapter.REGISTRY.value, *current["mandatory_chapters"],
                       *(chapter for chapter, score in scores.items() if score >= .55)})
    return conn.execute(
        "INSERT INTO chapter_plans (notice_code,edition,required,neighbors,training_digest,scores) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (code, edition, required, Jsonb(neighbors), digest, Jsonb(scores)),
    ).fetchone()
