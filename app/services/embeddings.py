from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from typing import Protocol, Sequence

import requests


class EmbeddingProvider(Protocol):
    dimensions: int
    provider_id: str
    model_id: str

    def embed(self, text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list[float]: ...


class EmbeddingNotConfigured(RuntimeError):
    pass


class NoEmbeddingProvider:
    """Compatibility provider for callers that explicitly want embeddings disabled."""
    provider_id = "disabled"
    model_id = "none"

    def __init__(self, dimensions: int = 1536):
        self.dimensions = dimensions

    def embed(self, text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list[float]:
        raise EmbeddingNotConfigured("No embedding provider was configured")


class LocalHashEmbeddingProvider:
    """Zero-dependency, deterministic TF-IDF-like feature hashing; lexical, not model-semantic."""

    provider_id = "local"
    model_id = "hashed-tfidf-v1"

    def __init__(self, dimensions: int = 1536):
        if dimensions != 1536:
            raise ValueError("Local vectors must match vector(1536)")
        self.dimensions = dimensions

    def embed(self, text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list[float]:
        tokens = re.findall(r"[\w+#.-]+", text.casefold(), flags=re.UNICODE)
        if not tokens:
            return [0.0] * self.dimensions
        features = tokens + [f"{a} {b}" for a, b in zip(tokens, tokens[1:])]
        counts = Counter(features)
        vector = [0.0] * self.dimensions
        total = len(features)
        for feature, count in counts.items():
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            slot = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] & 1 else -1.0
            tf = 1.0 + math.log(count)
            idf_proxy = 1.0 + math.log(max(total, 1) / count)
            vector[slot] += sign * tf * idf_proxy
        return normalize_vector(vector)


class GeminiEmbeddingProvider:
    provider_id = "gemini"
    model_id = "gemini-embedding-001:1536:retrieval-v1"

    def __init__(self, api_key: str, dimensions: int = 1536, timeout: float = 30.0):
        if not api_key:
            raise EmbeddingNotConfigured("GEMINI_API_KEY is required")
        if dimensions != 1536:
            raise ValueError("Gemini output must be 1536 dimensions for the current database schema")
        self.api_key = api_key
        self.dimensions = dimensions
        self.timeout = timeout

    def embed(self, text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list[float]:
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:embedContent"
        response = requests.post(
            url,
            headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
            json={"model": "models/gemini-embedding-001", "content": {"parts": [{"text": text}]},
                  "taskType": "RETRIEVAL_QUERY" if task_type == "RETRIEVAL_QUERY" else "RETRIEVAL_DOCUMENT",
                  "outputDimensionality": self.dimensions},
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            raise RuntimeError(f"Gemini embedding request failed with HTTP {response.status_code}")
        payload = response.json()
        values = payload.get("embedding", {}).get("values")
        if not isinstance(values, list):
            raise RuntimeError("Gemini returned an invalid embedding response")
        return normalize_vector(validate_embedding(values, self.dimensions))


class HuggingFaceEmbeddingProvider:
    provider_id = "huggingface"
    model_id = "sentence-transformers/all-MiniLM-L6-v2:384:feature-extraction-v1"
    endpoint = "https://router.huggingface.co/hf-inference/models/sentence-transformers/all-MiniLM-L6-v2/pipeline/feature-extraction"

    def __init__(self, token: str, dimensions: int = 1536, timeout: float = 30.0):
        if not token:
            raise EmbeddingNotConfigured("HF_API_TOKEN is required")
        if dimensions != 1536:
            raise ValueError("Hugging Face vectors must be padded to vector(1536)")
        self.token = token
        self.dimensions = dimensions
        self.timeout = timeout

    def embed(self, text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list[float]:
        response = requests.post(self.endpoint, headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
                                 json={"inputs": text, "normalize": True, "truncate": True}, timeout=self.timeout)
        if response.status_code >= 400:
            raise RuntimeError(f"Hugging Face inference failed with HTTP {response.status_code}")
        values = _pool_hf_response(response.json())
        if len(values) != 384:
            raise RuntimeError(f"Expected 384 MiniLM dimensions, got {len(values)}")
        return normalize_vector(values) + [0.0] * (self.dimensions - 384)


def get_embedding_provider(settings) -> EmbeddingProvider:
    """Auto-select only safe, explicitly permitted options; otherwise use local hashing."""
    requested = settings.embedding_provider
    if requested == "local-hash":
        return LocalHashEmbeddingProvider(settings.embedding_dimensions)
    if requested == "gemini":
        if not settings.gemini_api_key:
            raise EmbeddingNotConfigured("GEMINI_API_KEY is required for Gemini embeddings")
        if not settings.allow_free_tier_data_sharing:
            raise EmbeddingNotConfigured("Gemini free-tier data sharing must be explicitly enabled before sending resume text")
        return GeminiEmbeddingProvider(settings.gemini_api_key, settings.embedding_dimensions)
    if requested == "huggingface":
        if not settings.hf_api_token:
            raise EmbeddingNotConfigured("HF_API_TOKEN is required for Hugging Face embeddings")
        if not settings.allow_hf_paid_inference:
            raise EmbeddingNotConfigured("Hugging Face Inference Providers have no included credits for free users; set ALLOW_HF_PAID_INFERENCE only if credits/billing are intentionally enabled")
        return HuggingFaceEmbeddingProvider(settings.hf_api_token, settings.embedding_dimensions)
    if requested == "auto":
        if settings.gemini_api_key and settings.allow_free_tier_data_sharing:
            return GeminiEmbeddingProvider(settings.gemini_api_key, settings.embedding_dimensions)
        if settings.hf_api_token and settings.allow_hf_paid_inference:
            return HuggingFaceEmbeddingProvider(settings.hf_api_token, settings.embedding_dimensions)
    return LocalHashEmbeddingProvider(settings.embedding_dimensions)


def _pool_hf_response(payload) -> list[float]:
    if not isinstance(payload, list) or not payload:
        raise RuntimeError("Hugging Face returned an invalid feature-extraction response")
    while isinstance(payload, list) and len(payload) == 1 and isinstance(payload[0], list):
        payload = payload[0]
    if payload and all(isinstance(value, (int, float)) for value in payload):
        return [float(value) for value in payload]
    if payload and all(isinstance(row, list) and row and all(isinstance(value, (int, float)) for value in row) for row in payload):
        width = len(payload[0])
        if any(len(row) != width for row in payload):
            raise RuntimeError("Hugging Face returned inconsistent token-vector dimensions")
        return [sum(float(row[column]) for row in payload) / len(payload) for column in range(width)]
    raise RuntimeError("Hugging Face returned an unsupported embedding shape")


def normalize_vector(vector: Sequence[float]) -> list[float]:
    values = [float(value) for value in vector]
    if any(not math.isfinite(value) for value in values):
        raise ValueError("Embedding values must be finite")
    norm = math.sqrt(sum(value * value for value in values))
    if norm == 0:
        return values
    return [value / norm for value in values]


def validate_embedding(vector: Sequence[float], dimensions: int) -> list[float]:
    if len(vector) != dimensions:
        raise ValueError(f"Expected an embedding with {dimensions} dimensions, got {len(vector)}")
    return normalize_vector(vector)


def to_pgvector(vector: Sequence[float], dimensions: int) -> str:
    checked = validate_embedding(vector, dimensions)
    return "[" + ",".join(format(value, ".8g") for value in checked) + "]"
