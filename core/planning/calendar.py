"""iCalendar (.ics) export of a weekly plan, in the device's local time."""
from datetime import datetime, timedelta

from core.content import library

PRODID = "-//Eden//Wellness Plan//ES"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace(";", "\;").replace(",", "\\,")


def _fold(line: str) -> list[str]:
    """RFC 5545: lines of at most 75 octets, continued with a leading space."""
    parts, current = [], ""
    for char in line:
        limit = 75 if not parts else 74
        if len((current + char).encode("utf-8")) > limit:
            parts.append(current)
            current = char
        else:
            current += char
    parts.append(current)
    return [parts[0], *(" " + p for p in parts[1:])]


def _local(day: str, minutes: float) -> str:
    """Floating local time: the calendar shows it at the same clock time on any device."""
    moment = datetime.fromisoformat(day) + timedelta(minutes=minutes)
    return moment.strftime("%Y%m%dT%H%M%S")


def week_to_ics(days: list[dict], generated_at: datetime, name: str = "Eden · Mi semana") -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", f"X-WR-CALNAME:{_escape(name)}"]
    stamp = generated_at.strftime("%Y%m%dT%H%M%SZ")
    for day in days:
        for block in day["timeline"]:
            if block["type"] == "free":
                continue
            recipe = library.recipes().get(block.get("recipe_id") or "")
            summary = block["title"] + (f" · {recipe['title']}" if recipe else "")
            source = block.get("source")
            description = ""
            if source and source["id"] in library.sources():
                description = f"{library.sources()[source['id']]['filename']} · página {source['page']}"
            lines += [
                "BEGIN:VEVENT",
                f"UID:{day['date']}-{block['id']}@eden",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{_local(day['date'], block['start'])}",
                f"DTEND:{_local(day['date'], block['end'])}",
                f"SUMMARY:{_escape(summary)}",
                *([f"DESCRIPTION:{_escape(description)}"] if description else []),
                "END:VEVENT",
            ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(folded for line in lines for folded in _fold(line)) + "\r\n"
