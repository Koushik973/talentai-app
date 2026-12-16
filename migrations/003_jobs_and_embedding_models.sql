ALTER TABLE resumes DROP CONSTRAINT resumes_processing_status_check;
UPDATE resumes SET processing_status = CASE processing_status WHEN 'uploaded' THEN 'PENDING' WHEN 'queued' THEN 'PENDING' WHEN 'processing' THEN 'PROCESSING' WHEN 'parsed' THEN 'COMPLETED' WHEN 'failed' THEN 'FAILED' ELSE processing_status END;
ALTER TABLE resumes ALTER COLUMN processing_status SET DEFAULT 'PENDING';
ALTER TABLE resumes ADD CONSTRAINT resumes_processing_status_check CHECK (processing_status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED'));

CREATE TABLE resume_jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  resume_id uuid NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
  status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')),
  attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz,
  finished_at timestamptz
);
CREATE INDEX idx_resume_jobs_status_created ON resume_jobs(status, created_at);

ALTER TABLE resume_chunks ADD COLUMN embedding_provider text NOT NULL DEFAULT 'local';
ALTER TABLE resume_chunks ADD COLUMN embedding_model text NOT NULL DEFAULT 'hashed-tfidf-v1';
CREATE INDEX idx_resume_chunks_model_owner ON resume_chunks(embedding_provider, embedding_model, owner_id);
