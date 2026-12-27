"""Short subject codes for the catalog (ENG, MATH ...): the usual ones for Pakistani schools, otherwise made from the name."""
from __future__ import annotations

import re

KNOWN = {
    "english": "ENG", "urdu": "URD", "mathematics": "MATH", "maths": "MATH", "math": "MATH", "islamiyat": "ISL", "islamic studies": "ISL",
    "pakistan studies": "PST", "social studies": "SST", "general science": "GSC", "science": "SCI", "general knowledge": "GK",
    "computer": "CS", "computer science": "CS", "physics": "PHY", "chemistry": "CHEM", "biology": "BIO", "nazra": "NAZ",
    "nazra quran": "NAZ", "quran": "QUR", "arabic": "ARB", "drawing": "ART", "art": "ART", "economics": "ECO", "accounting": "ACC",
    "principles of accounting": "ACC", "business": "BUS", "statistics": "STAT", "civics": "CIV", "history": "HIS", "geography": "GEO",
    "home economics": "HEC", "physical education": "PE", "translation of the holy quran": "TQ", "tarjuma tul quran": "TQ",
}


def make_code(name: str, taken: set[str]) -> str:
    n = re.sub(r"\s+", " ", (name or "").strip().lower())
    base = KNOWN.get(n)
    if not base:
        words = [w for w in re.split(r"[^a-z0-9]+", n) if w and w not in ("and", "of", "the", "for")]
        base = (words[0][:4] if len(words) == 1 else "".join(w[0] for w in words[:4])) if words else "SUB"
        base = base.upper()
    code, i = base, 2
    while code in taken:
        code, i = f"{base}{i}", i + 1
    return code
