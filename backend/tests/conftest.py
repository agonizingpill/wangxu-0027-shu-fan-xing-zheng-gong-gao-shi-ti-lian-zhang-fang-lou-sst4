"""Integration fixtures backed by a local PostgreSQL cluster.

The database connection comes from DATABASE_URL; tests truncate and rebuild the
domain rows they need instead of mocking the persistence layer.
"""
import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

os.environ.setdefault("PROJECT_ID", "wangxu-test")
os.environ.setdefault("JWT_SECRET", "local-demo-change-this-jwt-key-at-deployment")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault(
    "DATABASE_URL", "postgresql://wangxu@/wangxu?host=/tmp&port=18106",
)

from core.bootstrap import migrate  # noqa: E402
from core.db import transaction  # noqa: E402
from core.passwords import encode_password  # noqa: E402
from domain.seed import seed  # noqa: E402

DOMAIN_TABLES = [
    "rehearsal_dispatches",
    "shift_reservations",
    "stamp_impressions",
    "stamp_shifts",
    "chapter_plans",
    "notice_editions",
    "notice_files",
    "stamp_dies",
    "approval_precedents",
]


@pytest.fixture(scope="session", autouse=True)
def _schema():
    migrate()


@pytest.fixture()
def clean_db():
    with transaction() as conn:
        for table in DOMAIN_TABLES:
            conn.execute(f"TRUNCATE TABLE {table} RESTART IDENTITY CASCADE")
        conn.execute("DELETE FROM users")
        conn.execute(
            "INSERT INTO users(username,password,role) VALUES "
            "('admin', %s, 'admin'), ('operator', %s, 'operator'), ('viewer', %s, 'viewer')",
            (encode_password("admin-pw"), encode_password("op-pw"), encode_password("view-pw")),
        )
        seed(conn)
    yield
    with transaction() as conn:
        for table in DOMAIN_TABLES:
            conn.execute(f"TRUNCATE TABLE {table} RESTART IDENTITY CASCADE")
