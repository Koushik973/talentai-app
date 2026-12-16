from __future__ import annotations

import re
from dataclasses import dataclass

import phonenumbers
import sentry_sdk

SKILLS = (
    "Python", "Java", "JavaScript", "TypeScript", "C++", "SQL", "PostgreSQL", "MongoDB",
    "Flask", "Django", "React", "Node.js", "AWS", "Docker", "Kubernetes", "Git", "Linux",
    "Machine Learning", "TensorFlow", "PyTorch", "NLP", "REST API", "GraphQL", "CI/CD",
)

# Practical RFC 5322-compatible mailbox/domain subset. Intentionally rejects quoted local parts.
_EMAIL = re.compile(
    r"(?<![A-Z0-9.!#$%&'*+/=?^_`{|}~-])"
    r"[A-Z0-9](?:[A-Z0-9.!#$%&'*+/=?^_`{|}~-]{0,62}[A-Z0-9])?"
    r"@(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,63}"
    r"(?![A-Z0-9_-])",
    re.IGNORECASE,
)
_PHONE_CANDIDATE = re.compile(r"(?<!\w)(?:\+|00)?[\d(][\d\s()./-]{6,22}\d(?!\w)")
_HEADER_EXCLUSIONS = re.compile(
    r"^(resume|curriculum vitae|cv|profile|contact|summary|experience|education|skills)$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class CandidateFields:
    name: str | None
    email: str | None
    phone: str | None
    technical_skills: tuple[str, ...]


def extract_candidate_fields(text: str, default_region: str = "IN") -> CandidateFields:
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    try:
        return CandidateFields(
            name=extract_name(text),
            email=extract_email(text),
            phone=extract_phone(text, default_region),
            technical_skills=extract_skills(text),
        )
    except Exception as exc:
        sentry_sdk.capture_exception(exc)
        raise


def extract_email(text: str) -> str | None:
    match = _EMAIL.search(text)
    return match.group(0).rstrip(".,;:") if match else None


def extract_phone(text: str, default_region: str = "IN") -> str | None:
    for match in _PHONE_CANDIDATE.finditer(text):
        candidate = match.group(0).strip()
        if sum(ch.isdigit() for ch in candidate) < 7:
            continue
        normalized = candidate.replace("00", "+", 1) if candidate.startswith("00") else candidate
        try:
            parsed = phonenumbers.parse(normalized, default_region)
        except phonenumbers.NumberParseException:
            continue
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    return None


def extract_skills(text: str) -> tuple[str, ...]:
    found: list[str] = []
    for skill in SKILLS:
        pattern = re.compile(rf"(?<![\w+#]){re.escape(skill)}(?![\w+#])", re.IGNORECASE)
        if pattern.search(text):
            found.append(skill)
    return tuple(found)


def extract_name(text: str) -> str | None:
    lines = [re.sub(r"\s+", " ", line).strip(" \t|,;") for line in text.splitlines()]
    for line in lines[:12]:
        if not line or len(line) > 80 or _HEADER_EXCLUSIONS.match(line):
            continue
        if _EMAIL.search(line) or _PHONE_CANDIDATE.search(line) or "@" in line:
            continue
        if re.search(r"\d", line) or len(line.split()) not in (2, 3, 4):
            continue
        words = line.split()
        if all(re.fullmatch(r"[A-Za-z][A-Za-z.'’-]*", word) for word in words):
            return " ".join(word[0].upper() + word[1:] for word in words)
    return None
