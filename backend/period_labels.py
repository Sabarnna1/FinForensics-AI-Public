"""Read disclosed dates without deriving an exact interval from a fiscal-year label."""

import re
from datetime import datetime


DATE_TOKEN = (r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|"
              r"\d{1,2}(?:st|nd|rd|th)?[ -]+[A-Za-z]{3,9}[ ,\-]+\d{4}|"
              r"[A-Za-z]{3,9}[ -]+\d{1,2}(?:st|nd|rd|th)?(?:,\s*|\s+)\d{4})")
ANNUAL_END = r"(?:for the )?(?:financial |fiscal )?year ended\s+"
INTERVAL = re.compile(rf"(?:for the (?:financial |fiscal )?(?:year|period) )?(?:from )?"
                      rf"(?P<start>{DATE_TOKEN})\s*(?:to|through|[-–—])\s*(?P<end>{DATE_TOKEN})", re.I)
HEADING_END = re.compile(rf"{ANNUAL_END}(?P<end>{DATE_TOKEN})", re.I)
INTERIM = re.compile(r"\b(?:quarter(?:ly)?|interim|half[ -]year|(?:three|six|nine|3|6|9) months)\b", re.I)


def disclosed_date(text):
    clean = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", text, flags=re.I)
    clean = re.sub(r"\bSept\b", "Sep", clean, flags=re.I)
    clean = re.sub(r"\s+", " ", clean).replace(",", " ")
    clean = " ".join(clean.split())
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d-%B-%Y",
                "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y"):
        try:
            return datetime.strptime(clean, fmt).date()
        except ValueError:
            pass
    raise ValueError("Invalid calendar date in reporting metadata")


def disclosed_period(text):
    """Return only dates explicitly stated in a single, attributable period label."""
    if INTERIM.search(text):
        raise ValueError("Use an annual statement period, rather than an interim or quarterly period")
    if interval := INTERVAL.fullmatch(text):
        start, end = disclosed_date(interval["start"]), disclosed_date(interval["end"])
        if start > end:
            raise ValueError("Fiscal start is after the fiscal end in the source label")
        return start, end
    if heading := HEADING_END.fullmatch(text):
        return None, disclosed_date(heading["end"])
    if re.fullmatch(DATE_TOKEN, text, re.I):
        return None, disclosed_date(text)
    return None, None
