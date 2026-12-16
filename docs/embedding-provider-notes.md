# Embedding provider notes (checked 2026-12-14)

This note records provider facts verified against official documentation while implementing Phase 3. Pricing and terms can change; re-check these sources before production use.

## Local zero-key default

`LocalHashEmbeddingProvider` is a pure-Python deterministic hashed TF-IDF-like vectorizer with 1536 dimensions. It has no external API, token, model download, or billing requirement. It is useful for deterministic ingestion and exercising pgvector in tests, but it is **lexical** feature hashing, not a semantic language model. It should not be described as equivalent in quality to transformer embeddings.

## Gemini Developer API

The official `gemini-embedding-001` docs support `output_dimensionality` and recommend 768, 1536, or 3072. The Neon column stays at `vector(1536)`, and this project requests 1536 to avoid a schema mismatch. The API docs identify `RETRIEVAL_DOCUMENT` and `RETRIEVAL_QUERY` task types for retrieval.

- Embedding docs: https://ai.google.dev/gemini-api/docs/embeddings
- Current pricing: https://ai.google.dev/gemini-api/docs/pricing

The pricing page lists Gemini Embedding `gemini-embedding-001` input as free of charge on the Free Tier. It also states Free-tier submitted content may be used to improve Google products, unlike the paid tier. Since resumes include personal information, the adapter refuses to transmit content unless `ALLOW_FREE_TIER_DATA_SHARING=true` is deliberately set. No key or resume was sent during implementation.

## Hugging Face Inference Providers

The official pricing page states Free users have no included Inference Provider credits and can use providers by purchasing credits or upgrading; it is therefore **not guaranteed zero-cost** for this project's free-only requirement. The provider remains optional and is blocked unless `ALLOW_HF_PAID_INFERENCE=true` is explicitly enabled.

- Pricing: https://huggingface.co/docs/inference-providers/en/pricing
- Feature extraction: https://huggingface.co/docs/inference-providers/en/tasks/feature-extraction
- MiniLM model card: https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2

The model card identifies `sentence-transformers/all-MiniLM-L6-v2` as a 384-dimensional sentence-embedding model. Its outputs are padded with zeros to fit the existing 1536-dimensional database column; provider/model metadata prevents comparisons across incompatible embedding spaces.

## Safety rules in this implementation

- Provider selection never installs `torch` or `sentence-transformers`; remote requests use `requests` only.
- With no permitted provider credentials, the local hash provider is used automatically.
- Gemini free-tier calls require the explicit data-sharing flag.
- Hugging Face inference calls require an explicit non-free/credits-enabled flag.
- RAG searches filter to the same provider and model identifier used to encode chunks.
