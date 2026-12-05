CREATE TABLE approval_precedents (
    code text PRIMARY KEY,
    topics text[] NOT NULL CHECK (cardinality(topics)>0),
    chapters text[] NOT NULL CHECK (cardinality(chapters)>0)
);
CREATE TABLE chapter_plans (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    notice_code text NOT NULL,
    edition integer NOT NULL,
    required text[] NOT NULL CHECK (cardinality(required)>0),
    neighbors jsonb NOT NULL CHECK (jsonb_typeof(neighbors)='array'),
    training_digest text NOT NULL CHECK (length(training_digest)=64),
    scores jsonb NOT NULL CHECK (jsonb_typeof(scores)='object'),
    FOREIGN KEY (notice_code, edition) REFERENCES notice_editions(notice_code, edition),
    UNIQUE (notice_code, edition, id)
);
