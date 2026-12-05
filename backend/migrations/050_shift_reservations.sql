CREATE TABLE stamp_shifts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    label text NOT NULL UNIQUE CHECK (length(btrim(label)) >= 3 AND length(label) <= 60),
    quotas jsonb NOT NULL CHECK (jsonb_typeof(quotas) = 'object'),
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    created_by text NOT NULL REFERENCES users(username),
    closed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE shift_reservations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shift_id bigint NOT NULL REFERENCES stamp_shifts(id),
    notice_code text NOT NULL REFERENCES notice_files(code),
    edition integer NOT NULL CHECK (edition > 0),
    chapter text NOT NULL,
    status text NOT NULL CHECK (status IN ('held', 'received', 'rejected', 'released')),
    reason text,
    slip_ref text,
    serial text REFERENCES stamp_dies(serial),
    received_by text REFERENCES users(username),
    received_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (notice_code, edition) REFERENCES notice_editions(notice_code, edition),
    CHECK (
        (status = 'rejected') = (reason IS NOT NULL)
        OR status IN ('received', 'released')
    ),
    CHECK (
        (status <> 'received')
        OR (slip_ref IS NOT NULL AND serial IS NOT NULL AND received_by IS NOT NULL AND received_at IS NOT NULL)
    )
);

-- One open (held) slot per notice edition and chapter; received history stays intact.
CREATE UNIQUE INDEX one_held_slot_per_edition_chapter
    ON shift_reservations(notice_code, edition, chapter)
    WHERE status = 'held';
CREATE INDEX reservations_by_shift ON shift_reservations(shift_id);
CREATE INDEX reservations_by_edition ON shift_reservations(notice_code, edition);
