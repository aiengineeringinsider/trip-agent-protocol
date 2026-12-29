"""Read the request with code, before any model call. Code can say "I need the
date". A model often guesses one."""
import re
from dataclasses import dataclass
from datetime import date, datetime

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATES = [(r"\b\d{4}-\d{2}-\d{2}\b", ["%Y-%m-%d"]),
         (rf"\b{MONTH} \d{{1,2}},? \d{{4}}\b", ["%b %d %Y"]),
         (r"\b\d{1,2}/\d{1,2}/\d{4}\b", ["%m/%d/%Y"])]
# A house number and a street, then the city and state. The street part may not
# hold a second house number, so the match cannot start in an earlier sentence.
ADDRESS = re.compile(
    r"\b(\d{1,6} (?!(?:for|to|at|in|on|nights?|days?|people)\b)"
    r"(?:(?!\b\d{1,6} [A-Za-z])[^,\n])+(?:, [^,\n]+)?), "
    r"([A-Z][A-Za-z.' -]+?),? ([A-Z]{2})\b")
SUITE = r",? (?:suite|ste|unit|floor|room|apt)\.? ?#?\w+"     # a map does not know these
BUY = r"\b(?:buy|purchase|order|pay for)\b"
REFUSE = (rf"\b(?:not|never|without|no need to|don't|dont)\b[^.!?]{{0,25}}{BUY}"
          rf"|{BUY} (?:nothing|no )")
AIRPORT = re.compile(r"\b[KP][A-Z]{3}\b")


@dataclass
class TripRequest:
    text: str
    address: str = ""
    city: str = ""
    state: str = ""
    first_night: str = ""
    airport: str = ""
    buy: bool = False

    @property
    def is_trip(self):
        """Every request is a trip, unless it only asks to buy a report. When we
        are not sure, we do the full job and not the short one."""
        only_buys = self.buy and self.airport and not (self.first_night or self.address)
        return not only_buys

    def questions(self):
        """What a person must tell us before we start."""
        if not self.is_trip:
            return []
        ask = []
        if not self.address:
            ask.append("What is the full address? Write it like this: "
                       "500 W 2nd St, Austin, TX")
        if not self.first_night:
            ask.append("What is the first night? Write the full date, such as "
                       "2027-01-12.")
        elif date.fromisoformat(self.first_night) < date.today():
            ask.append(f"{self.first_night} is in the past. What is the first night?")
        return ask


def first_date(text):
    found = []
    for pattern, formats in DATES:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            plain = re.sub(r"[.,]", "", match[0])
            plain = re.sub(r"^([A-Za-z]{3})[a-z]*", r"\1", plain)
            for form in formats:
                try:
                    found.append((match.start(), datetime.strptime(plain, form).date()))
                except ValueError:
                    pass
    return min(found)[1].isoformat() if found else ""


def read(text):
    place, airport = ADDRESS.search(text), AIRPORT.search(text)
    street = re.sub(SUITE, "", place[1], flags=re.IGNORECASE) if place else ""
    wants = re.search(BUY, text, re.IGNORECASE) and not re.search(
        REFUSE, text, re.IGNORECASE)
    return TripRequest(
        text=text, first_night=first_date(text), buy=bool(wants),
        airport=airport[0] if airport else "",
        address=f"{street}, {place[2]}, {place[3]}" if place else "",
        city=place[2] if place else "", state=place[3] if place else "")
