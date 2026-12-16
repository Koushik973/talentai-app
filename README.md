# TalentAI

TalentAI parses, scores, and searches resumes using Flask, Neon Postgres/pgvector, and a responsive Jinja dashboard. The Neon database is provisioned in AWS Singapore (`aws-ap-southeast-1`), and `vercel.json` targets `sin1`. Phases 3 and 4 implement authentication, durable processing jobs, RBAC APIs, RAG search, CSV export, and the candidate/HR dashboard. Deployment remains a separate Phase 5 task.

## Implemented capabilities

- Accept PDF, DOCX, and TXT resumes up to 20 MiB. The original bytes are stored in Neon `resume_files` (`BYTEA`).
- Create durable `resume_jobs` rows and process resumes through a protected internal webhook. Local development uses a background thread. Production should dispatch jobs through an asynchronous relay or queue.
- Extract candidate fields and the curated 24-skill set, calculate weighted four-pillar scores, split text into sections, and persist provider-versioned 1536-dimensional vectors.
- Use JWT cookies with bcrypt passwords, HttpOnly access cookies, double-submit CSRF protection on authenticated mutations, and roles `USER` and `HR_ADMIN`.
- Scope candidate resume lists and vector retrieval to the authenticated owner. Restrict admin-wide search and CSV export to `HR_ADMIN`. Resume downloads are authenticated and owner/admin checked.
- Return extractive RAG matches with candidate, section, confidence, and citation metadata. The response does not invent candidate facts.
- Provide a Tailwind/Jinja dashboard with candidate uploads, processing status, scores, skills, recommendations, private RAG search, HR KPIs, filters, candidate details, downloads, and CSV export.
- Prefix PostHog events with `talentai_` and include `app=talentai`. Resume contents and binaries are not analytics properties. Sentry is optional.

## Free-tier and privacy behavior

Cloudflare R2 is intentionally omitted. No payment method or billing setup was added. Neon `BYTEA` keeps storage in the existing database, but files consume database storage and backups.

The default embedding provider is a deterministic, pure-Python feature-hashing vectorizer. It runs without keys, external calls, `torch`, or `sentence-transformers`. It is lexical rather than transformer-level semantic embedding. The vector column remains `vector(1536)`; RAG only compares embeddings with the same provider and model version.

Optional Gemini HTTP embeddings are disabled unless `GEMINI_API_KEY` and `ALLOW_FREE_TIER_DATA_SHARING=true` are both set. Gemini documentation lists Free Tier embeddings at no charge, but also states submitted Free Tier content may be used to improve Google products. Review [provider and privacy notes](docs/embedding-provider-notes.md) before enabling it.

Hugging Face Inference Providers are gated by `ALLOW_HF_PAID_INFERENCE=true`. Current official pricing docs say free users have no included inference credits, so this is not a guaranteed free path. Both remote adapters use lightweight HTTP and add no large ML packages.

## Setup

1. Use Python 3.11 or later and create a virtual environment.
2. Install dependencies with `pip install -e '.[test]'` or `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env`. Set `DATABASE_URL`, a random `JWT_SECRET`, and `INTERNAL_WEBHOOK_SECRET` locally. Never commit `.env` or put credentials in source files.
4. Apply migrations `001_initial_schema.sql`, `002_owner_integrity.sql`, and `003_jobs_and_embedding_models.sql` to the TalentAI database if they have not already been applied.
5. Provision the initial administrator once with `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` (12+ characters), and `flask --app 'app:create_app()' bootstrap-admin`. Registration always creates `USER` accounts and cannot grant HR privileges.
6. Run `pytest -q`, then start local development with `flask --app 'app:create_app()' run`.

## Event dispatch in production

Uploads are committed to Neon with `PENDING` status before dispatch. Configure `EVENT_DISPATCH_URL` to an asynchronous relay or queue handler and share `INTERNAL_WEBHOOK_SECRET` with it. The relay should promptly deliver `POST /api/events/process-resume` with JSON `{"job_id":"…"}` and the matching `X-Internal-Webhook-Secret` header. Do not point it directly at the processing endpoint if the upload request must return before parsing and embedding finishes. In serverless production without an event relay, jobs remain durable as `PENDING`; the app does not rely on a serverless background thread.

Use HTTPS in production. `JWT_SECRET`, database credentials, admin bootstrap credentials, webhook secrets, analytics tokens, and provider API keys belong in the deployment secret manager. Vercel deployment and live credentials have not been configured in this phase.
