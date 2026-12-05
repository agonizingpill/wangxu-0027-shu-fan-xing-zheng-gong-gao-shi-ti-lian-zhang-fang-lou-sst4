"""Apply durable worker tasks for edition routing."""
from core.errors import DomainError
from domain.chapter_plans import estimate


def run(conn, kind, payload):
    if kind == "infer_chapters":
        return estimate(conn, payload["code"], payload["edition"])
    raise DomainError(422, "Unknown notice routing job")
