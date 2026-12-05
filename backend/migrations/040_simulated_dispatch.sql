CREATE TABLE rehearsal_dispatches (
    notice_code text PRIMARY KEY REFERENCES notice_files(code),
    edition integer NOT NULL,
    plan_id bigint NOT NULL,
    envelope_ref text NOT NULL UNIQUE,
    stamp_manifest jsonb NOT NULL CHECK (jsonb_typeof(stamp_manifest)='array'),
    attested_by text NOT NULL REFERENCES users(username),
    attested_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (notice_code,edition,plan_id) REFERENCES chapter_plans(notice_code,edition,id)
);
