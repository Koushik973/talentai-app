ALTER TABLE resumes
  ADD CONSTRAINT resumes_id_owner_unique UNIQUE (id, owner_id);

ALTER TABLE candidate_profiles
  ADD CONSTRAINT candidate_profiles_id_owner_unique UNIQUE (id, owner_id);

ALTER TABLE candidate_profiles
  ADD CONSTRAINT candidate_profiles_resume_owner_fk
  FOREIGN KEY (resume_id, owner_id)
  REFERENCES resumes(id, owner_id)
  ON DELETE CASCADE;

ALTER TABLE resume_chunks
  ADD CONSTRAINT resume_chunks_candidate_owner_fk
  FOREIGN KEY (candidate_id, owner_id)
  REFERENCES candidate_profiles(id, owner_id)
  ON DELETE CASCADE;
