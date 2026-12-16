from __future__ import annotations

import re
from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class ScoreReport:
    impact: float
    brevity: float
    style: float
    soft_skills: float
    overall: float
    feedback: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        result["feedback"] = list(self.feedback)
        return result


_METRIC_PATTERNS = (
    re.compile(r"\b\d+(?:\.\d+)?\s*%"),
    re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?\s?(?:k|m|b|thousand|million|billion)?\b", re.I),
    re.compile(r"\b\d[\d,]*(?:\.\d+)?\s?\+?\s?(?:k|m|b|users?|customers?|requests?|records?|employees?|team members?|servers?|transactions?)\b", re.I),
)
_ACTION_VERBS = {"architected", "reduced", "scaled", "spearheaded", "built", "improved", "launched", "automated", "optimized", "delivered", "increased", "led"}
_SECTIONS = {
    "contact": ("email", "phone", "linkedin", "contact"),
    "summary": ("summary", "professional summary", "profile", "objective"),
    "experience": ("experience", "employment", "work history", "professional experience"),
    "projects": ("projects", "selected projects", "personal projects"),
    "education": ("education", "academic"),
    "skills": ("skills", "technical skills", "technologies"),
}
_SOFT_SKILL_GROUPS = (
    ("leadership", "led", "leadership", "spearheaded", "managed", "mentored", "coached"),
    ("collaboration", "cross-functional", "collaborated", "partnered", "stakeholders", "teamwork"),
    ("mentorship", "mentored", "coached", "onboarded", "trained"),
    ("communication", "presented", "communicated", "documented", "facilitated", "negotiated"),
)


def score_resume(text: str) -> ScoreReport:
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    normalized = text.lower()
    words = re.findall(r"\b[\w+#./-]+\b", text)
    word_count = len(words)
    impact = _impact_score(text, normalized)
    brevity = _brevity_score(word_count)
    style = _style_score(text, normalized)
    soft = _soft_skills_score(normalized)
    overall = round(impact * 0.35 + brevity * 0.20 + style * 0.25 + soft * 0.20, 2)
    feedback = _feedback(text, word_count, impact, style, soft)
    return ScoreReport(impact, brevity, style, soft, overall, tuple(feedback))


def _impact_score(text: str, normalized: str) -> float:
    metrics = sum(len(pattern.findall(text)) for pattern in _METRIC_PATTERNS)
    verbs = sum(1 for verb in _ACTION_VERBS if re.search(rf"\b{verb}\b", normalized))
    return round(min(100.0, 15.0 + min(metrics, 5) * 12.0 + min(verbs, 6) * 8.0), 2)


def _brevity_score(word_count: int) -> float:
    if word_count < 150:
        return round(max(0.0, 35.0 + word_count * 0.2), 2)
    if word_count <= 400:
        return round(65.0 + (word_count - 150) * (35.0 / 250.0), 2)
    if word_count <= 900:
        return 100.0
    if word_count <= 1200:
        return round(100.0 - (word_count - 900) * (30.0 / 300.0), 2)
    return round(max(25.0, 70.0 - (word_count - 1200) * 0.08), 2)


def _style_score(text: str, normalized: str) -> float:
    present = 0
    for aliases in _SECTIONS.values():
        if any(re.search(rf"(?im)^\s*{re.escape(alias)}\s*:?\s*$", text) for alias in aliases):
            present += 1
    section_score = present / len(_SECTIONS) * 72.0
    lines = [line for line in text.splitlines() if line.strip()]
    bullet_ratio = sum(bool(re.match(r"\s*(?:[-*•]|\d+[.)])\s+", line)) for line in lines) / max(len(lines), 1)
    bullet_score = min(14.0, bullet_ratio * 70.0)
    pronoun_count = len(re.findall(r"\b(?:I|me|my|mine|we|our|ours)\b", text, re.I))
    pronoun_penalty = min(14.0, pronoun_count * 3.5)
    return round(max(0.0, min(100.0, section_score + bullet_score + 14.0 - pronoun_penalty)), 2)


def _soft_skills_score(normalized: str) -> float:
    evidenced = sum(any(re.search(rf"\b{re.escape(term)}\b", normalized) for term in group[1:]) for group in _SOFT_SKILL_GROUPS)
    return round(evidenced / len(_SOFT_SKILL_GROUPS) * 100.0, 2)


def _feedback(text: str, word_count: int, impact: float, style: float, soft: float) -> list[str]:
    tips: list[str] = []
    if word_count < 150:
        tips.append("Add concrete accomplishments and enough role detail; the resume is unusually sparse.")
    elif word_count > 1200:
        tips.append("Trim repeated or low-relevance content to improve scanability.")
    if impact < 55:
        tips.append("Quantify outcomes with percentages, revenue or cost impact, and scale wherever possible.")
    if style < 65:
        tips.append("Add clear Contact, Summary, Experience, Projects, Education, and Skills sections, using concise bullets.")
    if re.search(r"\b(?:I|me|my|mine|we|our|ours)\b", text, re.I):
        tips.append("Rewrite first-person statements as direct accomplishment bullets.")
    if soft < 50:
        tips.append("Include specific evidence of leadership, cross-functional collaboration, mentorship, and communication.")
    if not tips:
        tips.append("Keep the resume tailored to each role and preserve evidence-backed, measurable accomplishments.")
    return tips
