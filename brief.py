"""Write the facts of the brief with code. A model never copies a number."""
import re
from datetime import date


def money(value):
    return f"${value:,.0f}" if float(value).is_integer() else f"${value:,.2f}"


def covers(request, forecast):
    """A forecast is about one day long. A trip is often weeks away."""
    return bool(forecast) and (not request.first_night
                               or request.first_night <= forecast["ends"][:10])


def worst(forecast):
    """The strongest wind and the lowest visibility in the forecast."""
    periods = forecast["periods"]

    def miles(period):
        text = "".join(c for c in str(period["visibility_miles"]) if c in "0123456789.")
        return float(text or 10)
    return {"wind": max(p["wind_knots"] or 0 for p in periods),
            "gust": max(p["gust_knots"] or 0 for p in periods),
            "miles": min(miles(p) for p in periods),
            "weather": sorted({p["weather"] for p in periods if p["weather"]})}


def weather_line(request, forecast):
    if not forecast:
        return "Weather: not available. The forecast tool gave no answer."
    where = f"{forecast['airport']} ({forecast['icao']})"
    if not covers(request, forecast):
        return (f"Weather: too early. The forecast for {where} ends {forecast['ends']}, "
                "before your trip. Check it again the day before.")
    now = worst(forecast)
    gusts = f", gusts to {now['gust']}" if now["gust"] else ""
    codes = f" Weather codes: {', '.join(now['weather'])}." if now["weather"] else ""
    return (f"Weather at {where}: wind to {now['wind']} knots{gusts}, visibility "
            f"{now['miles']:g} miles or more.{codes} The forecast ends {forecast['ends']}.")


TAGS = {"swimming_pool": ("swimming pool", "pool"),
        "internet_access": ("internet access", "internet")}


def hotel_lines(request, answer):
    if not answer:
        return ["Hotels: no list available. The hotel agent gave no usable answer."]
    lines = [f"Hotels near {request.address}. Compare the live price with the limit:"]
    for hotel in sorted(answer["hotels"], key=lambda h: h["meters"]):
        tags = hotel["tags"]
        line = (f"  - {hotel['name']}, {hotel['meters']:.0f} m, wheelchair: "
                f"{tags.get('wheelchair', 'not listed')}")
        for tag, (label, asked) in TAGS.items():
            if tags.get(tag) not in (None, "no"):
                line += f", {label}"
            elif asked in request.text.lower():      # the user asked for this
                line += f", {asked}: not listed"
        lines.append(line)
    return lines


def facts(request, results, bought):
    lines = []
    if request.is_trip:
        cap = results.get("lodging_cap")
        lines.append(f"Hotel limit: {money(cap['usd_per_night'])} per night in "
                     f"{cap['month']}, before tax (GSA per diem, area: {cap['rate_area']})."
                     if cap else "Hotel limit: not available. The GSA tool gave no rate.")
        lines += hotel_lines(request, results.get("ask_hotel_agent"))
        lines.append(weather_line(request, results.get("airport_forecast")))
    paid = [f"Paid data: arrival report for {url.rsplit('/', 1)[1]}, "
            f"{item['price_usdc']} USDC. {item['payment']} Receipt "
            f"{item['transaction']}. Observed in the last 48 hours: wind to "
            f"{item['report']['max_wind_knots']} knots in "
            f"{item['report']['observations']} reports."
            for url, item in bought.items()]
    lines += paid or ["Paid data: none."]
    if request.is_trip:
        lines.append("Not checked: flights and room prices.")
    return "\n".join(line if line.startswith("  ") else f"- {line}" for line in lines)


def plain_note(request, hotels):
    """The note that code writes when the model has no advice with a source."""
    if not hotels:
        return "Search for a hotel yourself, and compare its live price with the limit."
    end = "Compare its live price with the limit."
    if re.search("wheelchair|accessib", request.text, re.IGNORECASE):
        for name, _, tags in hotels:
            if "wheelchair: yes" in tags:
                return f"{name} is the closest hotel here with a wheelchair tag. {end}"
        return "No hotel here has a wheelchair tag. Call each hotel before you book."
    return f"{hotels[0][0]} is the closest hotel here. {end}"


def title(request):
    if not request.is_trip:
        return "# Airport report"
    day = date.fromisoformat(request.first_night)
    return f"# {request.city}, {request.state}: first night {day:%B} {day.day}, {day.year}"
