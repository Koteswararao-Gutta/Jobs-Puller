"""Decide whether a job is in the US from messy location strings."""
from __future__ import annotations

import re

STATES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california", "CO": "colorado",
    "CT": "connecticut", "DE": "delaware", "FL": "florida", "GA": "georgia", "HI": "hawaii", "ID": "idaho",
    "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas", "KY": "kentucky", "LA": "louisiana",
    "ME": "maine", "MD": "maryland", "MA": "massachusetts", "MI": "michigan", "MN": "minnesota",
    "MS": "mississippi", "MO": "missouri", "MT": "montana", "NE": "nebraska", "NV": "nevada",
    "NH": "new hampshire", "NJ": "new jersey", "NM": "new mexico", "NY": "new york", "NC": "north carolina",
    "ND": "north dakota", "OH": "ohio", "OK": "oklahoma", "OR": "oregon", "PA": "pennsylvania",
    "RI": "rhode island", "SC": "south carolina", "SD": "south dakota", "TN": "tennessee", "TX": "texas",
    "UT": "utah", "VT": "vermont", "VA": "virginia", "WA": "washington", "WV": "west virginia",
    "WI": "wisconsin", "WY": "wyoming", "DC": "district of columbia",
}
CITIES = [
    "san francisco", "sf bay", "bay area", "new york", "nyc", "seattle", "austin", "boston", "los angeles",
    "san jose", "palo alto", "mountain view", "sunnyvale", "menlo park", "redwood city", "san mateo",
    "santa clara", "cupertino", "san diego", "chicago", "denver", "boulder", "atlanta", "dallas", "houston",
    "phoenix", "tempe", "scottsdale", "chandler", "miami", "washington dc", "washington, d.c", "arlington",
    "pittsburgh", "philadelphia", "minneapolis", "detroit", "salt lake", "raleigh", "durham", "nashville",
    "charlotte", "columbus", "portland", "irvine", "bellevue", "redmond", "kirkland", "cambridge, ma",
    "jersey city", "plano", "irving", "st. louis", "saint louis", "kansas city", "overland park", "tampa",
]
NON_US = [
    "canada", "toronto", "vancouver", "montreal", "ontario", "british columbia", "quebec", "mexico", "brazil",
    "argentina", "colombia", "chile", "united kingdom", "uk", "england", "london", "scotland", "ireland",
    "dublin", "germany", "berlin", "munich", "france", "paris", "netherlands", "amsterdam", "spain", "madrid",
    "barcelona", "portugal", "lisbon", "italy", "milan", "switzerland", "zurich", "sweden", "stockholm",
    "norway", "denmark", "copenhagen", "finland", "poland", "warsaw", "romania", "czech", "prague", "austria",
    "vienna", "belgium", "israel", "tel aviv", "india", "bangalore", "bengaluru", "hyderabad", "pune",
    "mumbai", "delhi", "gurgaon", "gurugram", "noida", "chennai", "singapore", "japan", "tokyo", "korea",
    "seoul", "china", "beijing", "shanghai", "hong kong", "taiwan", "taipei", "australia", "sydney",
    "melbourne", "new zealand", "philippines", "manila", "vietnam", "indonesia", "malaysia", "thailand",
    "uae", "dubai", "saudi", "egypt", "nigeria", "kenya", "south africa", "emea", "apac", "latam", "europe",
]
_ABBR = re.compile(r"(?:,|\s-|\()\s*(" + "|".join(STATES) + r")\b(?!\.\w)")
_US = re.compile(r"\b(united states|usa|u\.s\.a?\.?|us|america|nationwide)\b", re.I)
_STATE_NAMES = re.compile(r"\b(" + "|".join(STATES.values()) + r")\b", re.I)
_CITIES = re.compile(r"\b(" + "|".join(re.escape(c) for c in CITIES) + r")\b", re.I)
_NON_US = re.compile(r"\b(" + "|".join(re.escape(c) for c in NON_US) + r")\b", re.I)
_REMOTE = re.compile(r"\b(remote|anywhere|distributed|work from home|wfh)\b", re.I)


def classify_one(loc: str) -> str:
    """us | non_us | remote | unknown for one location string."""
    s = loc.strip()
    if not s:
        return "unknown"
    strong_us = bool(_US.search(s) or _STATE_NAMES.search(s) or _CITIES.search(s))
    us = strong_us or bool(_ABBR.search(s))
    non = bool(_NON_US.search(s))
    if us and not non:
        return "us"
    if non:          # "Remote - US or Canada" is US; "Bangalore, IN" is not
        return "us" if strong_us else "non_us"
    return "remote" if _REMOTE.search(s) else "unknown"


def classify(country: str, locations: list[str]) -> str:
    """us | non_us | unknown for the job as a whole. Any US location makes it US."""
    if country.upper() in {"US", "USA"}:
        return "us"
    kinds = {classify_one(x) for x in locations if x}
    if "us" in kinds:
        return "us"
    if country and country.upper() not in {"US", "USA"} and not kinds - {"non_us", "remote", "unknown"}:
        return "non_us" if "remote" not in kinds else "unknown"
    if kinds == {"non_us"}:
        return "non_us"
    return "unknown"


def is_remote(workplace: str, locations: list[str]) -> bool:
    return "remote" in (workplace or "").lower() or any(_REMOTE.search(x or "") for x in locations)
