from __future__ import annotations

import re
from dataclasses import dataclass


SECTION_PATTERNS = {
    "experience": re.compile(r"^(?:professional\s+)?(?:work\s+)?experience|^employment(?:\s+history)?$", re.I),
    "projects": re.compile(r"^(?:selected\s+|personal\s+)?projects?$", re.I),
    "skills": re.compile(r"^(?:technical\s+)?skills|^technologies$", re.I),
    "education": re.compile(r"^(?:education|academic\s+background)$", re.I),
    "summary": re.compile(r"^(?:professional\s+)?(?:summary|profile|objective)$", re.I),
}


@dataclass(frozen=True, slots=True)
class ResumeChunk:
    section: str
    chunk_index: int
    content: str


def chunk_resume(text: str, max_words: int = 220, overlap_words: int = 35) -> list[ResumeChunk]:
    if max_words < 50 or overlap_words < 0 or overlap_words >= max_words:
        raise ValueError("Require max_words >= 50 and 0 <= overlap_words < max_words")
    sections = _split_sections(text)
    chunks: list[ResumeChunk] = []
    for section, body in sections:
        words = body.split()
        if not words:
            continue
        start = 0
        while start < len(words):
            end = min(start + max_words, len(words))
            content = " ".join(words[start:end]).strip()
            if content:
                chunks.append(ResumeChunk(section, len(chunks), content))
            if end == len(words):
                break
            start = end - overlap_words
    return chunks


def _split_sections(text: str) -> list[tuple[str, str]]:
    output: list[tuple[str, list[str]]] = []
    current = "other"
    output.append((current, []))
    for line in text.splitlines():
        heading = line.strip().rstrip(":")
        found = next((name for name, pattern in SECTION_PATTERNS.items() if pattern.fullmatch(heading)), None)
        if found:
            current = found
            output.append((current, []))
        else:
            output[-1][1].append(line.strip())
    return [(section, "\n".join(lines).strip()) for section, lines in output]
