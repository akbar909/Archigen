"""Parse exact room counts assigned to individual building floors."""

from __future__ import annotations

import re
from typing import Dict, Optional


NUMBER_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

STOREY_COUNTS = {"single": 1, "double": 2, "triple": 3, **{
    word: NUMBER_WORDS[word] for word in ("one", "two", "three", "four")
}}
STOREY_UNIT = r"(?:story|stories|storeys?|floors?|levels?)"

ROOM_ALIASES = {
    "master bedroom": "master_bedroom",
    "master bed room": "master_bedroom",
    "guest bedroom": "bedroom",
    "guest bed room": "bedroom",
    "bedroom": "bedroom",
    "bed room": "bedroom",
    "bathroom": "bathroom",
    "bath room": "bathroom",
    "washroom": "bathroom",
    "wash room": "bathroom",
    "washrom": "bathroom",
    "wahroom": "bathroom",
    "toilet": "bathroom",
    "living room": "living_room",
    "family lounge": "living_room",
    "lounge": "living_room",
    "kitchen": "kitchen",
    "dining room": "dining_room",
    "dining area": "dining_room",
    "home office": "home_office",
    "office": "home_office",
    "study": "home_office",
    "garage": "garage",
    "covered parking": "garage",
    "foyer": "foyer",
    "corridor": "corridor",
    "hallway": "corridor",
    "stair lobby": "stair_lobby",
    "laundry": "laundry",
    "balcony": "balcony",
    "terrace": "terrace",
}

COUNT_TOKEN = r"(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|\d+)"
ROOM_TOKEN = "|".join(
    sorted((re.escape(name) + "s?" for name in ROOM_ALIASES), key=len, reverse=True)
)
FLOOR_TOKEN = (
    r"(?:ground(?:\s+(?:floor|level|storey|story))?"
    r"|first(?:\s+(?:floor|level|storey|story))?"
    r"|second(?:\s+(?:floor|level|storey|story))?"
    r"|third(?:\s+(?:floor|level|storey|story))?"
    r"|[0-3](?:st|nd|rd|th)?(?:\s+(?:floor|level|storey|story))?"
    r"|(?:floor|level|storey|story)\s*[0-3])"
)


def floor_level(value: str) -> Optional[int]:
    """Translate a natural-language floor label to the canonical zero-based level."""
    text = re.sub(r"\s+", " ", str(value or "").strip().lower())
    if re.search(r"\bground\b", text):
        return 0
    word_levels = {"first": 1, "second": 2, "third": 3}
    for word, level in word_levels.items():
        if re.search(rf"\b{word}\b", text):
            return level
    match = re.search(r"\b([0-3])(?:st|nd|rd|th)?\b", text)
    return int(match.group(1)) if match else None


def _count(value: str) -> int:
    value = str(value).lower()
    return NUMBER_WORDS.get(value, int(value) if value.isdigit() else 1)


def _room_type(value: str) -> Optional[str]:
    clean = re.sub(r"\s+", " ", value.lower().strip())
    if clean.endswith("s"):
        clean = clean[:-1]
    return ROOM_ALIASES.get(clean)


def _section_room_program(text: str) -> Dict[int, dict]:
    """Read enumerated room lists under explicit floor headings.

    Inline lists end at the first sentence. Multiline lists consume only their
    bullet items, so later circulation/privacy instructions cannot create rooms.
    Attached bathrooms in bedroom descriptions are counted once per bedroom.
    """
    headings = list(re.finditer(
        rf"\b(?P<floor>{FLOOR_TOKEN})\s*"
        rf"(?:[:\u2014\u2013]\s*(?:\*{{1,2}}\s*)?(?:include\s+)?"
        rf"|(?:(?:must|should)\s+)?(?:contains?|includes?|has|have)\s+"
        rf"(?:only\s+)?(?:{COUNT_TOKEN}\s+(?:rooms?|spaces?)\s*:\s*)?)",
        text,
        re.IGNORECASE,
    ))
    result: Dict[int, dict] = {}
    modifiers = r"small|compact|open|shared|family|front|rear|large|main|common|guest|full|dedicated|attached|private|en[ -]?suite"
    room_pattern = re.compile(
        rf"^\s*(?:the\s+)?(?:(?P<count>{COUNT_TOKEN})\s+)?"
        rf"(?P<modifiers>(?:(?:{modifiers})\s+)*)"
        rf"(?P<room>{ROOM_TOKEN})\b(?P<details>.*)",
        re.IGNORECASE,
    )
    item_separator = re.compile(
        rf"\s*(?:,|;|\band\b|&)\s*(?=(?:{COUNT_TOKEN}\s+)?"
        rf"(?:(?:{modifiers})\s+)*(?:{ROOM_TOKEN})\b)",
        re.IGNORECASE,
    )
    bullet = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s+")
    for index, heading in enumerate(headings):
        level = floor_level(heading.group("floor"))
        if level is None:
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        body = text[heading.end():end]
        if body.lstrip().startswith("- ") and "\n" not in body.strip():
            body = re.sub(r"\s+-\s+", "\n- ", body)
        lines = body.splitlines()
        first_line = next((line for line in lines if line.strip()), "")
        items = []
        if bullet.match(first_line):
            for line in lines:
                if not line.strip():
                    continue
                if not bullet.match(line):
                    break
                item = bullet.sub("", line, count=1)
                # An entry directly into a living room describes the access
                # to that room, not an additional enclosed entry space.
                item = re.sub(
                    r"^(?:(?:north|south|east|west)[ -]facing\s+)?entry\s+"
                    r"(?:opens?|leads?|connected)\s+directly\s+(?:to|into)\s+",
                    "", item, flags=re.I,
                )
                if room_pattern.match(item):
                    items.extend(item_separator.split(item))
        else:
            body = re.split(r"(?<!\d)\.(?:\s|$)|[\r\n]", body, maxsplit=1)[0]
            items = item_separator.split(body)
        counts: Dict[str, int] = {}
        implied_attached = explicit_attached = shared_baths = 0
        for clause in items:
            match = room_pattern.match(clause.strip())
            room_type = _room_type(match.group("room")) if match else None
            if not room_type:
                continue
            count = _count(match.group("count") or "one")
            counts[room_type] = counts.get(room_type, 0) + count
            if room_type == "bathroom":
                if re.search(r"\b(?:attached|private|en[ -]?suite)\b", match.group("modifiers"), re.I):
                    explicit_attached += count
                else:
                    shared_baths += count
            elif room_type in {"bedroom", "master_bedroom"}:
                details = re.sub(r"\ben[ -]?suites?\s+(?:omitted|excluded)\b", "", match.group("details"), flags=re.I)
                attached = re.search(
                    rf"(?:(?P<count>{COUNT_TOKEN})\s+(?:with\s+)?)?"
                    r"\b(?:attached\s+(?:bath\s?rooms?|wash\s?rooms?|washroms?|wahrooms?|baths?|toilets?)"
                    r"|en[ -]?suites?(?:\s+(?:bath\s?rooms?|baths?))?)\b",
                    details,
                    re.IGNORECASE,
                )
                if attached:
                    per_bedroom = re.search(r"\b(?:each|every|own)\b", details, re.I)
                    implied_attached += (
                        count if per_bedroom or not attached.group("count")
                        else _count(attached.group("count"))
                    )
        attached_count = max(implied_attached, explicit_attached)
        if attached_count:
            counts["bathroom"] = shared_baths + attached_count
        if counts:
            result[level] = {"counts": counts, "attached_baths": attached_count}
    return result


def _section_room_counts(text: str) -> Dict[int, Dict[str, int]]:
    return {level: program["counts"] for level, program in _section_room_program(text).items()}


def parse_floor_attached_bath_counts(prompt: str) -> Dict[int, int]:
    """Return explicit private-bath counts belonging to each floor's bedrooms."""
    return {
        level: program["attached_baths"]
        for level, program in _section_room_program(str(prompt or "").lower()).items()
        if program["attached_baths"]
    }


def parse_floor_room_counts(prompt: str) -> Dict[int, Dict[str, int]]:
    """Return exact per-floor room counts from independent prompt clauses.

    A later clause may omit the room name (``and 2 on first floor``); in that
    case it inherits the most recently stated room type.
    """
    raw_text = str(prompt or "").lower()
    text = re.sub(r"\s+", " ", raw_text).strip()
    if not text:
        return {}

    clauses = [part.strip() for part in re.split(r"\s*(?:,|;|\band\b|&)\s*", text) if part.strip()]
    result: Dict[int, Dict[str, int]] = {}
    inherited_room: Optional[str] = None

    direct = re.compile(
        rf"(?P<count>{COUNT_TOKEN})\s+(?P<room>{ROOM_TOKEN})\s+"
        rf"(?:in|on|at|to|for)\s+(?:the\s+)?(?P<floor>{FLOOR_TOKEN})\b",
        re.IGNORECASE,
    )
    reverse = re.compile(
        rf"(?P<floor>{FLOOR_TOKEN})\s+(?:has|have|with|to|=|:)\s*"
        rf"(?P<count>{COUNT_TOKEN})\s+(?P<room>{ROOM_TOKEN})\b",
        re.IGNORECASE,
    )
    inherited = re.compile(
        rf"(?P<count>{COUNT_TOKEN})\s+(?:of\s+them\s+)?"
        rf"(?:in|on|at|to|for)\s+(?:the\s+)?(?P<floor>{FLOOR_TOKEN})\b",
        re.IGNORECASE,
    )

    for clause in clauses:
        match = direct.search(clause) or reverse.search(clause)
        room_type = _room_type(match.group("room")) if match else None
        if match and room_type:
            inherited_room = room_type
        elif inherited_room:
            match = inherited.search(clause)
            room_type = inherited_room if match else None
        if not match or not room_type:
            continue
        level = floor_level(match.group("floor"))
        if level is None:
            continue
        result.setdefault(level, {})[room_type] = _count(match.group("count"))

    for level, counts in _section_room_counts(raw_text).items():
        result.setdefault(level, {}).update(counts)

    return result


def aggregate_floor_room_counts(program: Dict[int, Dict[str, int]]) -> Dict[str, int]:
    """Collapse a per-floor program into whole-building room totals."""
    totals: Dict[str, int] = {}
    for counts in program.values():
        for room_type, count in counts.items():
            totals[room_type] = totals.get(room_type, 0) + int(count)
    return totals
