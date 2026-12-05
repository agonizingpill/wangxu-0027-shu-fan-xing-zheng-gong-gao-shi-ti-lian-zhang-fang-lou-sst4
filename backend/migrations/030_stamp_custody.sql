CREATE TABLE stamp_dies (
    serial text PRIMARY KEY,
    chapter text NOT NULL,
    custodian text NOT NULL REFERENCES users(username),
    retired_at timestamptz
);
CREATE UNIQUE INDEX one_active_die_per_chapter ON stamp_dies(chapter) WHERE retired_at IS NULL;

CREATE TABLE stamp_impressions (
    notice_code text NOT NULL,
    edition integer NOT NULL,
    chapter text NOT NULL,
    serial text NOT NULL REFERENCES stamp_dies(serial),
    slip_ref text NOT NULL UNIQUE,
    impressed_by text NOT NULL REFERENCES users(username),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (notice_code,edition,chapter),
    FOREIGN KEY (notice_code, edition) REFERENCES notice_editions(notice_code, edition)
);
