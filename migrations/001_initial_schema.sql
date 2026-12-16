CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email varchar(320) NOT NULL UNIQUE,
  password_hash text NOT NULL,
  role text NOT NULL DEFAULT 'USER' CHECK (role IN ('USER', 'CANDIDATE', 'HR_ADMIN')),
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE resumes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  original_filename text NOT NULL,
  content_type text NOT NULL CHECK (content_type IN ('application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'text/plain')),
  file_size_bytes bigint NOT NULL CHECK (file_size_bytes > 0 AND file_size_bytes <= 20971520),
  raw_text text,
  processing_status text NOT NULL DEFAULT 'uploaded' CHECK (processing_status IN ('uploaded', 'queued', 'processing', 'parsed', 'failed')),
  processing_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE resume_files (
  resume_id uuid PRIMARY KEY REFERENCES resumes(id) ON DELETE CASCADE,
  file_data bytea NOT NULL,
  content_type text NOT NULL CHECK (content_type IN ('application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'text/plain')),
  file_size_bytes bigint NOT NULL CHECK (file_size_bytes > 0 AND file_size_bytes <= 20971520),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT resume_file_size_matches CHECK (octet_length(file_data) = file_size_bytes)
);

CREATE TABLE candidate_profiles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  resume_id uuid NOT NULL UNIQUE REFERENCES resumes(id) ON DELETE CASCADE,
  full_name text,
  email varchar(320),
  phone text,
  technical_skills text[] NOT NULL DEFAULT '{}',
  impact_score numeric(5,2) CHECK (impact_score BETWEEN 0 AND 100),
  brevity_score numeric(5,2) CHECK (brevity_score BETWEEN 0 AND 100),
  style_score numeric(5,2) CHECK (style_score BETWEEN 0 AND 100),
  soft_skills_score numeric(5,2) CHECK (soft_skills_score BETWEEN 0 AND 100),
  overall_score numeric(5,2) CHECK (overall_score BETWEEN 0 AND 100),
  improvement_feedback jsonb NOT NULL DEFAULT '[]'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE resume_chunks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  candidate_id uuid NOT NULL REFERENCES candidate_profiles(id) ON DELETE CASCADE,
  owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  section text NOT NULL CHECK (section IN ('experience', 'projects', 'skills', 'education', 'summary', 'other')),
  chunk_index integer NOT NULL CHECK (chunk_index >= 0),
  content text NOT NULL,
  embedding vector(1536),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (candidate_id, chunk_index)
);

CREATE INDEX idx_resumes_owner_created ON resumes(owner_id, created_at DESC);
CREATE INDEX idx_resumes_status ON resumes(processing_status);
CREATE INDEX idx_candidate_profiles_owner ON candidate_profiles(owner_id);
CREATE INDEX idx_candidate_profiles_score ON candidate_profiles(overall_score DESC);
CREATE INDEX idx_candidate_profiles_skills ON candidate_profiles USING gin(technical_skills);
CREATE INDEX idx_resume_chunks_owner_candidate ON resume_chunks(owner_id, candidate_id);
CREATE INDEX idx_resume_chunks_embedding ON resume_chunks USING hnsw (embedding vector_cosine_ops);
