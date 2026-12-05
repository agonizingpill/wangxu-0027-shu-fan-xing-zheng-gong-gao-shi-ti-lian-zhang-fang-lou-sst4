"""Populate South Ward's rehearsal stamp dies and historical route exemplars."""
PRECEDENTS = [
    (["premises", "pedestrian"], ["registry", "operations", "accessibility"]),
    (["premises", "pedestrian", "expiry"], ["registry", "operations", "accessibility"]),
    (["pedestrian", "access"], ["registry", "accessibility", "operations"]),
    (["premises", "access"], ["registry", "operations", "accessibility"]),
    (["exhibit", "expiry"], ["registry", "archive"]),
    (["exhibit", "funding"], ["registry", "archive", "finance"]),
    (["funding", "premises"], ["registry", "finance"]),
    (["expiry", "funding"], ["registry", "finance"]),
]


def seed(conn):
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO approval_precedents (code,topics,chapters) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            [(f"SW-{index:02}", topics, chapters) for index, (topics, chapters) in enumerate(PRECEDENTS, 1)],
        )
        cursor.executemany(
            "INSERT INTO stamp_dies (serial,chapter,custodian) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            [("DIE-SW-R", "registry", "operator"), ("DIE-SW-A", "accessibility", "admin"),
             ("DIE-SW-O", "operations", "operator"), ("DIE-SW-X", "archive", "admin"),
             ("DIE-SW-F", "finance", "admin")],
        )
