"""Open LinkedIn searches in the user's own Chrome (a normal browser tab the USER reads).

JobPilot does not read, scroll or click anything on LinkedIn. You browse the tabs yourself and use the
"Send hiring posts to JobPilot" bookmark to import the posts you want."""
from __future__ import annotations

import subprocess
import sys
from typing import List
from urllib.parse import quote

INDIA_GEO = "102713980"
DEFAULT_POST_QUERIES = [
    "hiring java developer resume email",
    "hiring software engineer share resume email",
    "hiring backend developer spring boot email cv",
]
DEFAULT_JOB_QUERY = "java developer OR software engineer OR backend developer"


def search_urls(post_queries: List[str] = None, job_query: str = None) -> List[str]:
    urls = [f"https://www.linkedin.com/search/results/content/?keywords={quote(q)}"
            f"&datePosted=%22past-24h%22&sortBy=%22date_posted%22" for q in (post_queries or DEFAULT_POST_QUERIES)]
    # Jobs: India, past 24 h, Entry level + Associate, newest first
    urls.append(f"https://www.linkedin.com/jobs/search/?keywords={quote(job_query or DEFAULT_JOB_QUERY)}"
                f"&geoId={INDIA_GEO}&f_TPR=r86400&f_E=2%2C3&sortBy=DD")
    return urls


def open_in_chrome(urls: List[str]) -> str:
    if sys.platform != "darwin":
        raise RuntimeError("Opening Chrome tabs is supported on macOS only")
    r = subprocess.run(["open", "-na", "Google Chrome", "--args", "--new-window", *urls], capture_output=True, text=True, timeout=20)
    if r.returncode != 0:  # Chrome not installed → default browser
        r = subprocess.run(["open", *urls], capture_output=True, text=True, timeout=20)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or "Could not open the browser")
        return "default browser"
    return "Google Chrome"
