import calendar
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def uptime(born, today):
    if born > today:
        raise ValueError("Birth date is in the future")
    months = (today.year - born.year) * 12 + today.month - born.month

    def anniversary(n):
        year, month = divmod(born.month - 1 + n, 12)
        year += born.year
        month += 1
        return date(year, month, min(born.day, calendar.monthrange(year, month)[1]))

    if anniversary(months) > today:
        months -= 1
    days = (today - anniversary(months)).days
    values = (*divmod(months, 12), days)
    return ", ".join(f"{n} {unit}{'' if n == 1 else 's'}"
                     for n, unit in zip(values, ("year", "month", "day")))


if __name__ == "__main__":
    try:
        born = datetime.strptime(os.environ["BIRTH_DATE"], "%d.%m.%Y").date()
    except (KeyError, ValueError):
        raise SystemExit("Set the Actions secret BIRTH_DATE in DD.MM.YYYY format.")
    today = datetime.now(timezone(timedelta(hours=3))).date()
    value = uptime(born, today)
    card = Path(__file__).resolve().parents[1] / "ashot.svg"
    svg = card.read_text(encoding="utf-8")
    svg, count = re.subn(r'(<text id="uptime"[^>]*>)[^<]*(</text>)',
                         lambda m: m[1] + value + m[2], svg)
    if count != 1:
        raise SystemExit("Expected one uptime field.")
    card.write_bytes(svg.encode("utf-8"))
