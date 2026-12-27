"""Skill taxonomy and extraction. Canonical skill -> regex aliases."""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Set

SKILL_ALIASES: Dict[str, List[str]] = {
    # Languages
    "Java": [r"java(?!\s*script)", r"core java", r"j2ee", r"java ?ee"],
    "C": [r"(?-i:(?<![\w+#./-])C(?![\w+#]))", r"embedded c\b", r"\bc programming\b"],
    "C++": [r"c\+\+", r"cpp", r"modern c\+\+"],
    "Python": [r"python"],
    "JavaScript": [r"javascript", r"\bjs\b", r"es6"],
    "TypeScript": [r"typescript"],
    "Go": [r"\bgolang\b", r"\bgo lang\b"],
    "SQL": [r"\bsql\b", r"pl/sql", r"t-sql"],
    "Shell Scripting": [r"shell script", r"\bbash\b", r"unix shell"],
    # Java ecosystem
    "Spring Boot": [r"spring ?boot"],
    "Spring Framework": [r"spring framework", r"spring mvc", r"spring core", r"\bspring\b(?! ?boot)"],
    "Spring Security": [r"spring security"],
    "Hibernate": [r"hibernate"],
    "JPA": [r"\bjpa\b"],
    "Microservices": [r"micro-?services?"],
    "REST APIs": [r"rest(?:ful)? ?(?:api|apis|services|web services)", r"\brest\b"],
    "Maven": [r"maven"],
    "Gradle": [r"gradle"],
    "JUnit": [r"junit", r"mockito"],
    "Kafka": [r"kafka"],
    # Data engineering
    "PySpark": [r"pyspark"],
    "Apache Spark": [r"(?<!py)spark"],
    "Databricks": [r"databricks"],
    "Snowflake": [r"snowflake"],
    "Airflow": [r"airflow"],
    "Azure Data Factory": [r"azure data factory", r"\badf\b"],
    "ETL": [r"\betl\b", r"\belt\b pipelines?"],
    "RabbitMQ": [r"rabbitmq"],
    # Frontend
    "React": [r"react(?:\.js|js)?\b"],
    "Angular": [r"angular"],
    "Node.js": [r"node(?:\.js|js)\b"],
    "HTML/CSS": [r"\bhtml5?\b", r"\bcss3?\b"],
    # Data
    "MySQL": [r"mysql"],
    "PostgreSQL": [r"postgres(?:ql)?"],
    "Oracle": [r"oracle db", r"oracle database", r"\boracle\b"],
    "MongoDB": [r"mongo ?db"],
    "Redis": [r"redis"],
    # Cloud / DevOps
    "AWS": [r"\baws\b", r"amazon web services"],
    "Azure": [r"\bazure\b"],
    "GCP": [r"\bgcp\b", r"google cloud"],
    "Docker": [r"docker"],
    "Kubernetes": [r"kubernetes", r"\bk8s\b"],
    "Jenkins": [r"jenkins"],
    "CI/CD": [r"ci ?/ ?cd", r"continuous integration"],
    "Git": [r"\bgit\b", r"github", r"gitlab", r"bitbucket"],
    "Linux": [r"linux", r"\bunix\b"],
    "Terraform": [r"terraform"],
    # Telecom
    "5G NR": [r"\b5g\b", r"5g nr", r"new radio"],
    "4G LTE": [r"\blte\b", r"\b4g\b"],
    "Layer 2": [r"layer[- ]?2", r"\bl2\b(?! cache)"],
    "PDCP": [r"pdcp"],
    "RLC": [r"\brlc\b"],
    "MAC": [r"\bmac layer\b", r"\bmac\b(?!os|book)"],
    "RRC": [r"\brrc\b"],
    "O-RAN": [r"o-?ran\b", r"open ran"],
    "3GPP": [r"3gpp"],
    "gNB": [r"\bgnb\b", r"\bgnodeb\b"],
    "DPDK": [r"dpdk"],
    "Multithreading": [r"multi-?thread(?:ing|ed)?", r"concurrency"],
    "Socket Programming": [r"socket programming", r"\bsockets?\b"],
    "GDB": [r"\bgdb\b"],
    "Wireshark": [r"wireshark"],
    "Embedded Systems": [r"embedded systems?", r"\brtos\b"],
    # General
    "Data Structures & Algorithms": [r"data structures", r"algorithms", r"\bdsa\b"],
    "OOP": [r"object[- ]oriented", r"\boops?\b"],
    "Design Patterns": [r"design patterns?"],
    "System Design": [r"system design", r"low[- ]level design", r"high[- ]level design"],
    "Agile": [r"agile", r"scrum"],
    "Unit Testing": [r"unit test(?:ing|s)?", r"\btdd\b"],
    "Networking": [r"tcp/ip", r"networking", r"\budp\b"],
}

_COMPILED = {k: [re.compile(p, re.I) for p in v] for k, v in SKILL_ALIASES.items()}

DOMAIN_KEYWORDS = {
    "java_backend": {"Java", "Spring Boot", "Spring Framework", "Microservices", "REST APIs", "Hibernate", "JPA", "Kafka", "SQL"},
    "telecom_l2": {"5G NR", "4G LTE", "Layer 2", "PDCP", "RLC", "MAC", "RRC", "O-RAN", "3GPP", "gNB", "C", "C++", "DPDK", "Multithreading"},
    "cloud": {"AWS", "Azure", "GCP", "Docker", "Kubernetes", "Terraform", "CI/CD", "Linux"},
    "fullstack": {"React", "Angular", "Node.js", "JavaScript", "TypeScript", "HTML/CSS", "Java", "Spring Boot"},
}


def extract_skills(text: str) -> List[str]:
    if not text:
        return []
    found = []
    for skill, patterns in _COMPILED.items():
        if any(p.search(text) for p in patterns):
            found.append(skill)
    return found


def normalize_skill(name: str) -> str:
    """Map a free-text skill to its canonical name if known."""
    name = name.strip()
    for skill, patterns in _COMPILED.items():
        if skill.lower() == name.lower() or any(p.fullmatch(name) for p in patterns):
            return skill
    return name


def canonical_set(skills: Iterable[str]) -> Set[str]:
    return {normalize_skill(s).lower() for s in skills if s and s.strip()}


def detect_domain(skills: Iterable[str]) -> str:
    s = set(skills)
    best, best_n = "general", 0
    for domain, kws in DOMAIN_KEYWORDS.items():
        n = len(s & kws)
        if n > best_n:
            best, best_n = domain, n
    return best
