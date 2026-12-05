CREATE TABLE notice_files (
    code text PRIMARY KEY,
    caption text NOT NULL,
    created_by text NOT NULL
);
CREATE TABLE notice_editions (
    notice_code text NOT NULL REFERENCES notice_files(code),
    edition integer NOT NULL CHECK (edition>0),
    summary text NOT NULL,
    topics text[] NOT NULL CHECK (cardinality(topics)>0),
    mandatory_chapters text[] NOT NULL,
    digest text NOT NULL CHECK (length(digest)=64),
    filed_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (notice_code, edition),
    UNIQUE (notice_code, digest)
);
