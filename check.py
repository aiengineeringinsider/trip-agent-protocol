"""Rules that a model must not decide: what is missing, what may be bought, and
which sentences may not go out."""
import re

import brief

MAX_WORDS = 70
MIN_WORDS = 5
LOOKUPS = ["lodging_cap", "airport_forecast", "ask_hotel_agent"]
# Claims that no tool can support.
NO_SOURCE = {
    r"(within|under|below|inside) (the|your|our) (\w+ )?(limit|budget|cap)"
    r"|affordable|cheap|(good|best|low|great) (price|value|deal|rate)": "nobody checked a price",
    r"\bflights? (is|are|leaves?|arrives?)\b": "nobody checked a flight",
    r"breakfast|parking|\bgym\b|fitness|shuttle|restaurant|amenit|adjacent|next door":
        "no tool has this detail",
    r"storm|warning|\b(safe|clear|good|bad) weather|weather is":
        "the facts have the weather, and the note does not judge it"}
# Claims about one hotel, and the words that must stand on the line of that hotel.
NEEDS_TAG = {r"accessib|\bADA\b|wheelchair": "wheelchair: yes",
             r"\bpool\b": "swimming pool", r"internet|wi-?fi": "internet access"}
SENTENCE = r"(?<!\bSt\.)(?<!\bDr\.)(?<!\bAve\.)(?<=[.!?])\s+(?=[A-Z*])"


def needed(request):
    """The work that this request needs. The model does not get to skip it."""
    names = ["load_skill", *LOOKUPS] if request.is_trip else []
    return names + (["buy_arrival_report"] if request.buy else [])


def may_buy(request, results):
    """The rule in the skill, as code. The user asked, or the forecast is bad."""
    forecast = results.get("airport_forecast")
    if request.buy:
        return True
    if not brief.covers(request, forecast):
        return False
    now = brief.worst(forecast)
    return (now["gust"] >= 25 or now["miles"] < 3
            or any("TS" in code for code in now["weather"]))


def same_place(address, request):
    """Is this the address in the request? A model once searched for "123 Main
    Street", a place that it invented, and once for the city with no street."""
    def words(text):
        return re.findall(r"\w+", text.lower())
    given, wanted = words(address), words(request.address)
    return bool(given) and given[0] == wanted[0] and given[1:3] == wanted[1:3]


def numbers(text):
    """Every number in the text. 184.00 and 184 are the same number."""
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


def hotel_facts(facts):
    """The hotel lines of the brief, nearest first: name, meters, and the full line."""
    rows = re.findall(r"^  - (.+?), (\d+) m, (.*)$", facts, re.MULTILINE)
    return sorted(((name, int(meters), tags) for name, meters, tags in rows),
                  key=lambda row: row[1])


def no_source(sentence, facts, request):
    """The model wrote this sentence. Return why it may not go out, or "" if it may."""
    source, text = f"{facts} {request.text}", sentence.lower()
    if extra := numbers(sentence) - numbers(source):
        return f"the number {min(extra):g} is not in the facts"
    if "http" in text:
        return "a link that is not in the facts"
    names = [name.lower() for name, _, _ in hotel_facts(facts)]
    if (len(sentence.split()) < MIN_WORDS or "wheelchair:" in text
            or text.strip(" .") in names):
        return "this is a name or a copied line, and not advice"
    brand = r"(?:[A-Z][\w&'-]* )+(?:Hotel|Inn|Suites|Resort|Lodge)\b"
    for name in re.findall(brand, sentence):
        core = re.sub(r"^(?:The|Check|Consider|Try|Book|Look|At|Visit) ", "", name)
        if core.lower() not in source.lower():
            return f"{core} is not a hotel in the facts"
    for pattern, reason in NO_SOURCE.items():
        if re.search(pattern, sentence, re.IGNORECASE):
            return reason
    hotels = hotel_facts(facts)
    named = [h for h in hotels if h[0].lower() in text]
    for pattern, tag in NEEDS_TAG.items():
        if re.search(pattern, sentence, re.IGNORECASE) and "not listed" not in text:
            if not named or any(tag not in tags for _, _, tags in named):
                return f'no hotel line supports this: it must say "{tag}"'
    if re.search(r"closest|nearest", text) and named and named[0] != hotels[0]:
        return f"{hotels[0][0]} is closer"
    for meters in re.findall(r"(\d+) ?m(?:eters)?\b", text):
        if named and int(meters) not in [h[1] for h in named]:
            return f"{meters} meters is not the distance of {named[0][0]}"
    return ""


def clean_note(note, facts, request):
    """Keep the sentences that have a source. Return them, and what we removed."""
    kept, removed = [], []
    for sentence in re.split(SENTENCE, " ".join(note.split())):
        reason = no_source(sentence, facts, request)
        if reason:
            removed.append(f'"{sentence}" ({reason})')
        elif sentence and len(" ".join([*kept, sentence]).split()) <= MAX_WORDS:
            kept.append(sentence)
    if kept:                                     # the sentence before it is gone
        kept[0] = re.sub(r"^(?:Next|Then|Also), (\w)", lambda m: m[1].upper(), kept[0])
    return " ".join(kept), removed
