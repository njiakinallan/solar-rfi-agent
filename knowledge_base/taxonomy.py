"""Solar tracker engineering taxonomy used for categorisation and terminology detection."""
from __future__ import annotations

import re
from collections import Counter

CATEGORIES: dict[str, list[str]] = {
    "Foundations & Piles": [
        "pile", "piles", "embedment", "refusal", "pull-out", "pullout", "pull test", "pre-drill",
        "predrill", "pre-drilling", "foundation", "driven", "ground screw", "helical", "reveal",
        "geotechnical", "soil", "rock", "concrete", "backfill",
    ],
    "Torque Tube & Driveline": [
        "torque tube", "driveline", "splice", "coupling", "tube", "drive shaft",
    ],
    "Module Mounting & Clearance": [
        "module", "modules", "clamp", "clamps", "module frame", "clearance", "rail", "purlin",
        "pv panel", "panel", "clamping zone",
    ],
    "Bearings & Hardware": [
        "bearing", "bearings", "bushing", "fastener", "fasteners", "bolt", "bolts", "nut", "washer",
        "torque value", "preload", "hardware", "grade 8.8", "grade",
    ],
    "Tracker Drive & Controls": [
        "slew drive", "motor", "actuator", "gearbox", "controller", "tcu", "ncu", "inclinometer",
        "firmware", "backtracking", "drive",
    ],
    "Wind, Stow & Dampers": [
        "wind", "stow", "damper", "dampers", "gust", "flutter", "hail", "stow angle", "wind speed",
    ],
    "Tolerances & Alignment": [
        "tolerance", "tolerances", "plumb", "out of plumb", "out-of-plumb", "alignment", "twist",
        "deviation", "elevation", "north-south", "east-west", "straightness", "misalignment", "twist", "twisted", "rotated",
        "top of pile", "location",
    ],
    "Site Grading & Slope": [
        "slope", "north-south slope", "east-west slope", "grade", "grading", "terrain", "undulation", "topography", "erosion", "flood",
    ],
    "Electrical & Grounding": [
        "grounding", "bonding", "bonding jumper", "cable", "wire", "conductor", "string",
        "harness", "combiner", "lightning", "earthing", "cable management",
    ],
    "Corrosion & Coatings": [
        "galvanized", "galvanizing", "galvanising", "corrosion", "coating", "zinc", "zinc-rich",
        "touch-up", "rust", "white rust", "wet storage stain", "scratch", "scratches",
    ],
    "Shipping, Storage & Handling": [
        "storage", "stored", "shipping", "handling", "delivery", "dunnage", "crate", "laydown",
    ],
    "Field Modifications & Repairs": [
        "field modification", "modify", "modification", "drill", "drilling", "cut", "cutting",
        "weld", "welding", "hole", "holes", "repair", "substitute", "substitution", "bent", "damaged",
    ],
}

# Questions touching these terms require structural / engineering judgement.
SAFETY_CRITICAL_TERMS: list[str] = [
    "structural", "load", "loads", "capacity", "embedment", "pull-out", "pullout", "uplift",
    "lateral", "wind", "seismic", "snow", "deflection", "weld", "welding", "cut", "cutting",
    "drill", "drilling", "field modification", "modify", "crack", "cracked", "failure", "refusal",
    "overstress", "bending", "buckling", "foundation", "substitute", "substitution", "reduce",
    "reduction", "out of plumb", "out-of-plumb", "exceed", "exceeds", "exceeding", "slope",
    "damaged", "bent", "stow",
]

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "is", "are", "was", "were", "be",
    "been", "it", "this", "that", "these", "those", "with", "as", "at", "by", "from", "we", "our",
    "you", "your", "can", "could", "should", "would", "will", "may", "might", "please", "have",
    "has", "had", "do", "does", "did", "any", "what", "which", "who", "whom", "how", "why", "when",
    "where", "there", "their", "they", "them", "if", "not", "no", "yes", "but", "so", "than",
    "then", "about", "into", "per", "also", "all", "each", "rfi", "rfis", "question", "regarding",
    "concerning", "previously", "answered", "based", "help", "me", "draft", "response", "respond",
    "contractor", "contractors", "i", "us", "between", "within", "such", "being", "its", "more",
    "less", "some", "other", "only", "provide", "confirm", "acceptable", "allowed", "allowable",
}

# Component nouns say *what* is affected, not *what the issue is*; they weigh less when classifying.
COMPONENT_TERMS = {"pile", "piles", "tube", "torque tube", "module", "modules", "panel", "bearing", "bearings",
                   "bolt", "bolts", "rail", "drive", "fastener", "fasteners", "hardware"}

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-\.]*[a-z0-9]|[a-z0-9]")


def stem(word: str) -> str:
    """Very light suffix stripping so 'drilling'/'drill' and 'reduced'/'reduce' match."""
    for suffix in ("ing", "ed", "es", "s", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word[-len(suffix) - 1].isdigit():
            return word[: -len(suffix)]
    return word


def tokenize(text: str) -> list[str]:
    return [stem(t) for t in _TOKEN_RE.findall((text or "").lower()) if t not in STOPWORDS]


def _contains(text_lower: str, term: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text_lower) is not None


def classify(text: str) -> tuple[str, list[tuple[str, float]]]:
    """Return (best category, ranked (category, score) list) for ``text``.

    Multi-word terms score higher than single words because they are more specific.
    """
    lower = (text or "").lower()
    scores: Counter[str] = Counter()  # float weights
    for category, terms in CATEGORIES.items():
        for term in terms:
            if _contains(lower, term):
                if term in COMPONENT_TERMS:
                    scores[category] += 0.5
                else:
                    scores[category] += 2 if " " in term else 1
    if not scores:
        return "General", []
    ranked = scores.most_common()
    return ranked[0][0], ranked


def find_terms(text: str) -> list[str]:
    """Engineering terms from the taxonomy that appear in ``text`` (most specific first)."""
    lower = (text or "").lower()
    found: list[str] = []
    all_terms = sorted({t for terms in CATEGORIES.values() for t in terms}, key=len, reverse=True)
    for term in all_terms:
        if _contains(lower, term) and not any(term in f for f in found):
            found.append(term)
    return found


def safety_terms(text: str) -> list[str]:
    lower = (text or "").lower()
    return [t for t in SAFETY_CRITICAL_TERMS if _contains(lower, t)]
