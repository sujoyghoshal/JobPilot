"""Parse uploaded master resumes (PDF / DOCX / TXT) into editable structured JSON.

Parsing is heuristic. The structured JSON is shown in the Resume Manager so you can correct it;
generated resumes are built only from this structure, so nothing outside it can appear."""
from __future__ import annotations

import io
import re
from typing import Any, Dict, List

from .skills import extract_skills
from .text import clean_text

SECTION_ALIASES = {
    "summary": ["summary", "professional summary", "profile", "objective", "career objective", "about me"],
    "skills": ["skills", "technical skills", "core competencies", "technologies", "tech stack", "key skills"],
    "experience": ["experience", "work experience", "professional experience", "employment history", "work history"],
    "projects": ["projects", "key projects", "academic projects", "personal projects"],
    "education": ["education", "academic qualifications", "qualifications", "academics"],
    "certifications": ["certifications", "certificates", "courses", "licenses"],
    "achievements": ["achievements", "awards", "accomplishments", "honors"],
}
_HEADER_LOOKUP = {alias: key for key, aliases in SECTION_ALIASES.items() for alias in aliases}
_BULLET = re.compile(r"^\s*(?:[•●▪◦\-\*–]|\d+\.)\s*")
_DATE_RANGE = re.compile(
    r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{4}|\d{1,2}/\d{4}|\d{4})\s*(?:-|–|to)\s*"
    r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{4}|\d{1,2}/\d{4}|\d{4}|present|current|till date|now)",
    re.I,
)


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return clean_text("\n".join((p.extract_text() or "") for p in reader.pages), max_chars=60_000)
    if name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        lines = [p.text for p in d.paragraphs]
        for table in d.tables:
            for row in table.rows:
                lines.append(" | ".join(c.text for c in row.cells))
        return clean_text("\n".join(lines), max_chars=60_000)
    if name.endswith((".txt", ".md")):
        return clean_text(data.decode("utf-8", errors="replace"), max_chars=60_000)
    raise ValueError("Unsupported file type. Upload PDF, DOCX or TXT.")


def _header_key(line: str):
    norm = re.sub(r"[^a-z ]", "", line.lower()).strip()
    if len(norm) > 40:
        return None
    return _HEADER_LOOKUP.get(norm)


def _split_sections(text: str) -> Dict[str, List[str]]:
    sections: Dict[str, List[str]] = {"header": []}
    current = "header"
    for line in text.splitlines():
        if not line.strip():
            continue
        key = _header_key(line)
        if key:
            current = key
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line.strip())
    return sections


def _parse_skills(lines: List[str]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for line in lines:
        line = _BULLET.sub("", line)
        if ":" in line:
            cat, vals = line.split(":", 1)
            items = [v.strip() for v in re.split(r"(?:,|\||;)(?![^()]*\))", vals) if v.strip()]
            if items:
                out.setdefault(cat.strip(), []).extend(items)
        else:
            items = [v.strip() for v in re.split(r"(?:,|\||;)(?![^()]*\))", line) if v.strip()]
            label = _split_label(items[0]) if len(items) > 1 else None
            if label:
                cat, first = label
                out.setdefault(cat, []).extend([first] + items[1:])
            else:
                out.setdefault("Technical Skills", []).extend(items)
    return out


_STOP = {"and", "&", "of", "for", "with", "the"}


def _split_label(chunk: str):
    """'Databases MySQL' → ('Databases', 'MySQL'); 'Cloud and CI/CD AWS (EC2' → ('Cloud and CI/CD', 'AWS (EC2').
    Labels without a colon (bold in the PDF) are 1–4 words; the first skill starts with a capital."""
    words = chunk.split()
    candidates = []
    for n in range(1, min(4, len(words) - 1) + 1):
        prefix, rest = words[:n], words[n:]
        first = rest[0]
        if prefix[-1].lower() in _STOP or not (first[:1].isupper() or first[:1].isdigit()):
            continue
        all_caps = first.replace("/", "").replace("+", "").isupper()
        candidates.append((all_caps, n, " ".join(prefix), " ".join(rest)))
    if not candidates:
        return None
    candidates.sort(key=lambda c: (c[0], c[1]))  # prefer a Title-case first skill, then the shortest label
    _, _, cat, first = candidates[0]
    return cat, first


_TITLE_WORDS = re.compile(r"\b(engineer|developer|intern|analyst|associate|consultant|programmer|architect|lead|manager|"
                          r"trainee|specialist|scientist|administrator|sde|member of technical staff)\b", re.I)


def _parse_experience(lines: List[str]) -> List[Dict[str, Any]]:
    """Handles both layouts:
         'Title | Company   Jun 2023 - Present'            (title first)
         'Company, City   Jun 2025 – Present' + 'Title'     (company first, title on next line)"""
    roles: List[Dict[str, Any]] = []
    current: Dict[str, Any] = {}
    for line in lines:
        is_bullet = bool(_BULLET.match(line))
        m = _DATE_RANGE.search(line)
        if m and not is_bullet:
            if current:
                roles.append(current)
            head = line[: m.start()].strip(" |,-–·")
            parts = [p.strip() for p in re.split(r"\||,| - | – | at |·", head) if p.strip()]
            current = {"title": "", "company": "", "start": m.group(1), "end": m.group(2), "location": "",
                       "bullets": [], "_parts": parts}
            if parts and _TITLE_WORDS.search(parts[0]):          # title first
                current["title"] = parts[0]
                current["company"] = parts[1] if len(parts) > 1 else ""
                current["location"] = ", ".join(parts[2:])
            else:                                                 # company first; title may follow
                current["company"] = parts[0] if parts else head
                current["location"] = ", ".join(parts[1:])
        elif is_bullet and current:
            current["bullets"].append(_BULLET.sub("", line))
        elif current and not current["bullets"] and not current["title"]:
            current["title"] = line
        elif current and not current["bullets"] and not current["company"]:
            current["company"] = line
        elif current:
            if current["bullets"]:
                current["bullets"][-1] += " " + line  # wrapped bullet line
            else:
                current["bullets"].append(line)
        else:
            current = {"title": line, "company": "", "start": "", "end": "", "location": "", "bullets": []}
    if current:
        roles.append(current)
    for r in roles:
        r.pop("_parts", None)
    return roles


def _looks_like_project_header(line: str) -> bool:
    return bool(re.search(r"—|–| \| |\(", line)) or (len(line) < 60 and not line.rstrip().endswith((".", ",")))


def _parse_projects(lines: List[str]) -> List[Dict[str, Any]]:
    projects: List[Dict[str, Any]] = []
    for line in lines:
        is_bullet = bool(_BULLET.match(line))
        if is_bullet and projects:
            projects[-1]["bullets"].append(_BULLET.sub("", line))
        elif projects and projects[-1]["bullets"] and not is_bullet and not _looks_like_project_header(line):
            projects[-1]["bullets"][-1] += " " + line  # wrapped bullet line
        else:
            name = _BULLET.sub("", line)
            tech: List[str] = []
            m = re.search(r"\(([^)]+)\)|\|\s*(.+)$", name)
            if m:
                tech = [t.strip() for t in re.split(r",|/", m.group(1) or m.group(2)) if t.strip()]
                name = name[: m.start()].strip(" |-–") or name
            name = re.sub(r"\s+(GitHub|Live|Demo|Link)(\s+(Personal|Live|Demo))?\s*$", "", name).strip()
            projects.append({"name": name, "tech": tech, "bullets": []})
    return projects


def parse_resume(text: str) -> Dict[str, Any]:
    sec = _split_sections(text)
    header = sec.get("header", [])
    contact_line = " ".join(header[:6])
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", contact_line)
    phone = re.search(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}", contact_line)
    skills = _parse_skills(sec.get("skills", []))
    if not skills:
        detected = extract_skills(text)
        if detected:
            skills = {"Technical Skills": detected}
    return {
        "name": header[0] if header else "",
        "contact": {"email": email.group(0) if email else "", "phone": phone.group(0) if phone else "",
                    "links": re.findall(r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com)/[\w\-/]+", contact_line)},
        "summary": " ".join(_BULLET.sub("", l) for l in sec.get("summary", [])),
        "skills": skills,
        "experience": _parse_experience(sec.get("experience", [])),
        "projects": _parse_projects(sec.get("projects", [])),
        "education": [_BULLET.sub("", l) for l in sec.get("education", [])],
        "certifications": [_BULLET.sub("", l) for l in sec.get("certifications", [])],
        "achievements": [_BULLET.sub("", l) for l in sec.get("achievements", [])],
    }


def all_resume_skills(structured: Dict[str, Any]) -> List[str]:
    """Every skill the resume legitimately claims: skills section + skills detected in experience/projects."""
    claimed: List[str] = []
    for items in (structured.get("skills") or {}).values():
        claimed.extend(items)
    body = []
    for role in structured.get("experience", []):
        body.extend(role.get("bullets", []))
    for p in structured.get("projects", []):
        body.extend(p.get("bullets", []))
        claimed.extend(p.get("tech", []))
    body.append(structured.get("summary", ""))
    claimed.extend(extract_skills(" ".join(claimed) + "\n" + "\n".join(body)))
    seen, out = set(), []
    for s in claimed:
        k = s.strip().lower()
        if k and k not in seen:
            seen.add(k)
            out.append(s.strip())
    return out
