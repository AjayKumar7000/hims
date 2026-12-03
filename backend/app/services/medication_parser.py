"""Best-effort extraction of medication rows from OCR text.

The doctor always confirms or corrects each row; this only saves typing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

FORMS = r"(?:tab|tabs|tablet|cap|caps|capsule|inj|injection|syp|syrup|susp|drops?|oint|ointment|cream|gel|neb|nebulisation|nebulization|inh|inhaler|sachet|pwd|powder|lotion|spray|iv|infusion)"
FREQ = r"(?:od|bd|bid|tds|tid|qid|qds|hs|sos|prn|stat|q\d+h|q\.?\d+\s?h(?:rs?)?|once daily|twice daily|thrice daily|daily|weekly|at night|morning|1-0-1|1-1-1|0-0-1|1-0-0|0-1-0|1-1-0|0-1-1|\d-\d-\d(?:-\d)?)"
ROUTE = r"(?:po|oral|orally|iv|im|sc|s/c|sl|topical|inh|neb|pr|nasal|ocular|local)"
DOSE = r"(\d+(?:\.\d+)?\s?(?:mg|mcg|µg|g|gm|ml|iu|units?|%|meq))"
DURATION = r"((?:x|for|×)\s*\d+\s*(?:days?|d|weeks?|wks?|months?|m)\b|\d+\s*(?:days?|weeks?|months?)\b|to continue|continue|lifelong)"

_line_start = re.compile(rf"^\s*(?:\d+[.)]\s*|[-•*]\s*)?(?P<form>{FORMS})\.?\s+(?P<rest>.+)$", re.I)
_dose = re.compile(DOSE, re.I)
_freq = re.compile(rf"\b{FREQ}\b", re.I)
_route = re.compile(rf"\b{ROUTE}\b", re.I)
_duration = re.compile(DURATION, re.I)


@dataclass
class ParsedMed:
    drug: str
    dose: str = ""
    route: str = ""
    frequency: str = ""
    duration: str = ""
    notes: str = ""


def parse(text: str, limit: int = 50) -> list[ParsedMed]:
    meds: list[ParsedMed] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _line_start.match(line)
        if not m:
            # Lines like "Paracetamol 500 mg TDS" without a form prefix
            if not (_dose.search(line) and _freq.search(line)):
                continue
            form, rest = "", line
        else:
            form, rest = m.group("form"), m.group("rest")
        dose = _dose.search(rest)
        freq = _freq.search(rest)
        route = _route.search(rest)
        dur = _duration.search(rest)
        cut = min([x.start() for x in (dose, freq, route, dur) if x] or [len(rest)])
        name = rest[:cut].strip(" -:,.")
        if not name or len(name) > 80:
            continue
        drug = f"{form.capitalize()}. {name}" if form else name
        if route is None and form.lower() in {"tab", "tabs", "tablet", "cap", "caps", "capsule", "syp", "syrup"}:
            route_txt = "PO"
        else:
            route_txt = route.group(0).upper() if route else ""
        meds.append(ParsedMed(
            drug=drug[:200], dose=dose.group(1) if dose else "", route=route_txt,
            frequency=freq.group(0).upper() if freq else "", duration=dur.group(0).strip() if dur else "",
        ))
        if len(meds) >= limit:
            break
    return meds
