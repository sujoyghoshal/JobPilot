"""Classify recruiter replies. Rules first (transparent); LLM only to break ties when available."""
from __future__ import annotations

import re
from typing import Tuple

from . import llm
from .text import fence_untrusted

CATEGORIES = ["offer_received", "rejected", "interview_invitation", "assessment_invitation",
              "follow_up_required", "recruiter_response", "application_acknowledgment"]

RULES = [
    ("offer_received", re.compile(r"\b(offer letter|pleased to offer|extend(?:ing)? an offer|job offer|letter of intent)\b", re.I)),
    ("rejected", re.compile(r"\b(unfortunately|regret to inform|not (?:be )?moving forward|decided to (?:move|proceed) with other|"
                            r"not shortlisted|position has been filled|will not be proceeding|not selected)\b", re.I)),
    ("interview_invitation", re.compile(r"\b(interview|schedule a (?:call|discussion)|technical round|hr round|"
                                        r"meet the team|calendar invite|zoom|google meet|teams meeting)\b", re.I)),
    ("assessment_invitation", re.compile(r"\b(assessment|coding (?:test|challenge|round)|online test|hackerrank|"
                                         r"codility|hackerearth|take[- ]home|aptitude test|mettl)\b", re.I)),
    ("follow_up_required", re.compile(r"\b(please (?:share|send|provide|confirm)|kindly (?:share|send|provide|confirm)|"
                                      r"current ctc|expected ctc|notice period\?|updated (?:resume|cv)|availability)\b", re.I)),
    ("application_acknowledgment", re.compile(r"\b(received your application|thank you for (?:applying|your application|your interest)|"
                                              r"application (?:has been )?received|we will review)\b", re.I)),
]

STATUS_FOR_CATEGORY = {
    "offer_received": "offer",
    "rejected": "rejected",
    "interview_invitation": "interview",
    "assessment_invitation": "assessment",
    "follow_up_required": "follow_up_required",
    "recruiter_response": "recruiter_response",
    "application_acknowledgment": "acknowledged",
}
# Higher rank wins; an application never moves backwards (e.g. interview → acknowledged).
STATUS_RANK = {"not_applied": 0, "emailed": 1, "no_response": 1, "applied": 1, "acknowledged": 2, "recruiter_response": 3, "follow_up_required": 3,
               "assessment": 4, "interview": 5, "rejected": 6, "offer": 7, "withdrawn": 8}


def classify(subject: str, body: str, use_llm: bool = True) -> Tuple[str, float]:
    text = f"{subject}\n{body}"
    hits = [cat for cat, rx in RULES if rx.search(text)]
    if len(hits) == 1:
        return hits[0], 0.85
    if len(hits) > 1:
        if use_llm:
            res = llm.generate_json(
                "Classify this recruiter email into exactly one category from "
                f"{CATEGORIES}. Respond as JSON {{\"category\": ..., \"confidence\": 0-1}}.\n"
                + fence_untrusted(text[:4000], "EMAIL"))
            if isinstance(res, dict) and res.get("category") in CATEGORIES:
                return res["category"], float(res.get("confidence", 0.7))
        return hits[0], 0.6  # rule order encodes priority
    return "recruiter_response", 0.5


def next_status(current: str, category: str) -> str:
    new = STATUS_FOR_CATEGORY.get(category, "recruiter_response")
    return new if STATUS_RANK.get(new, 0) >= STATUS_RANK.get(current, 0) else current
