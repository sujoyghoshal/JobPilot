from __future__ import annotations

import re
from typing import Iterable, Optional

CITY_ALIASES = {
    "Bengaluru": ["bengaluru", "bangalore", "blr"],
    "Hyderabad": ["hyderabad", "secunderabad"],
    "Kolkata": ["kolkata", "calcutta", "salt lake", "new town, kolkata"],
    "Gurgaon": ["gurgaon", "gurugram"],
    "Noida": ["noida", "greater noida"],
    "Delhi NCR": ["delhi", "new delhi", "ncr", "delhi ncr", "faridabad", "ghaziabad"],
    "Pune": ["pune"],
    "Chennai": ["chennai", "madras"],
    "Mumbai": ["mumbai", "bombay", "navi mumbai", "thane"],
    "Ahmedabad": ["ahmedabad", "gandhinagar"],
    "Kochi": ["kochi", "cochin"],
    "Thiruvananthapuram": ["thiruvananthapuram", "trivandrum"],
    "Coimbatore": ["coimbatore"],
    "Jaipur": ["jaipur"],
    "Chandigarh": ["chandigarh", "mohali"],
    "Indore": ["indore"],
    "Bhubaneswar": ["bhubaneswar"],
    "Mysuru": ["mysore", "mysuru"],
    "Visakhapatnam": ["visakhapatnam", "vizag"],
    "Nagpur": ["nagpur"],
    "Lucknow": ["lucknow"],
}
NCR = {"Gurgaon", "Noida", "Delhi NCR"}
_NON_INDIA = re.compile(
    r"\b(usa|united states|u\.s\.|uk|united kingdom|london|germany|berlin|canada|toronto|singapore|australia|"
    r"sydney|dubai|uae|netherlands|amsterdam|ireland|dublin|france|paris|poland|spain|japan|tokyo|"
    r"new york|san francisco|seattle|austin|remote - us|remote, us|emea|latam|philippines|vietnam|malaysia|"
    r"ksa|saudi|mea|qatar|egypt|israel|kenya|nigeria|south africa|brazil|mexico|argentina|indonesia|thailand|"
    r"korea|china|taiwan|hong kong|new zealand|italy|sweden|switzerland|denmark|norway|finland|belgium|portugal|"
    r"czech|romania|ukraine|turkey|costa rica|colombia|chile|peru|us|usa|uk|eu|europe|americas|north america)\b",
    re.I,
)


# "Boston, MA" / "Irving, TX (Hybrid)": US state codes after a comma (case-sensitive on purpose).
_US_STATE = re.compile(r",\s*(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|"
                       r"NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b")


def cities_in(text: Optional[str]) -> set:
    if not text:
        return set()
    low = text.lower()
    return {city for city, aliases in CITY_ALIASES.items() if any(re.search(rf"\b{re.escape(a)}\b", low) for a in aliases)}


def is_india(location: Optional[str]) -> Optional[bool]:
    """True / False, or None if the location is unknown."""
    if not location or not location.strip():
        return None
    # "Remote (UK shift)" = working hours, not a country
    location = re.sub(r"\b(UK|US|USA|EU|Europe|European|Australian?|Canada|night|day|general|rotational)\s+(shift|time\s*zone|hours)\b",
                      " ", location, flags=re.I)
    if re.search(r"(?i:\bindia\b)|\bIN\b", location) or cities_in(location):
        return True
    if _NON_INDIA.search(location) or _US_STATE.search(location):
        return False
    if re.search(r"\bremote\b|anywhere|worldwide", location, re.I):
        return None
    return False


def is_remote(location: Optional[str]) -> bool:
    return bool(location and re.search(r"\bremote\b|work from home|\bwfh\b", location, re.I))


def matches_preferred(location: Optional[str], preferred: Iterable[str]) -> bool:
    job_cities = cities_in(location)
    pref_cities = set()
    for p in preferred:
        pref_cities |= cities_in(p) or {p}
    if pref_cities & NCR:
        pref_cities |= NCR
    return bool(job_cities & pref_cities)
