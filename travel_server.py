"""Layer 3: an MCP server over two live U.S. government APIs."""
import gzip
import hmac
import json
import math
import os
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError

load_dotenv()
GSA = "https://api.gsa.gov/travel/perdiem/v2/rates/city/{city}/state/{state}/year/{year}"
TAF = "https://aviationweather.gov/api/data/taf"
STATIONS = "https://aviationweather.gov/data/cache/stations.cache.json.gz"
AGENT = {"User-Agent": "aiei-trip-agent/2.0"}
RATES, AIRPORTS = Path("gsa_cache.json"), Path("airports_cache.json")


class OneToken:
    """Accept one shared token. In production, verify tokens from your login service."""

    async def verify_token(self, token):
        good = os.environ["SERVICE_TOKEN"]
        if hmac.compare_digest(token, good):
            return AccessToken(token=token, client_id="trip-agent", scopes=["travel"])


server = MCPServer(
    "travel-data", version="2.0.0", token_verifier=OneToken(),
    auth=AuthSettings(issuer_url="http://127.0.0.1:8001", required_scopes=["travel"],
                      resource_server_url="http://127.0.0.1:8001/mcp",
                      validate_token_resource=False))


async def _get(url, **params):
    try:
        async with httpx.AsyncClient(timeout=30, headers=AGENT) as http:
            reply = await http.get(url, params=params)
            reply.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise ToolError(f"{error.request.url.host} answered "
                        f"{error.response.status_code}") from error
    except httpx.TransportError as error:
        raise ToolError(f"{error.request.url.host} is not reachable") from error
    return reply


def plain(name):
    """'St. Louis' and 'ST LOUIS' are the same place."""
    return " ".join(re.sub(r"[.'’-]", " ", name).lower().split())


def pick_rate(rates, city):
    """GSA groups some cities: 'Denver / Aurora'. It also returns other areas in the
    state, so match the name and never take the first row."""
    for rate in rates:
        names = [plain(part) for part in rate["city"].split("/")]
        if plain(city) in names or f"{plain(city)} city" in names:
            return rate
    named = {plain(rate["city"]): rate for rate in rates}
    return named.get("standard rate") or named.get("district of columbia")


@server.tool()
async def lodging_cap(city: str, state: str, first_night: str) -> dict[str, Any]:
    """Official GSA nightly hotel limit in USD, before tax.

    state is two letters, such as TX. first_night is YYYY-MM-DD.
    """
    try:
        night = date.fromisoformat(first_night)
    except ValueError:
        raise ToolError("wrong arguments: first_night must be YYYY-MM-DD") from None
    year = night.year + (night.month >= 10)      # GSA uses fiscal years
    url = GSA.format(city=plain(city), state=state.upper(), year=year)
    # DEMO_KEY allows few calls an hour, and a rate is fixed for the year.
    cache = json.loads(RATES.read_text()) if RATES.exists() else {}
    if url not in cache:
        reply = await _get(url, api_key=os.getenv("GSA_API_KEY") or "DEMO_KEY")
        cache[url] = reply.json()
        RATES.write_text(json.dumps(cache))
    rate = pick_rate([r for group in cache[url].get("rates", [])
                      for r in group["rate"]], city)
    if rate is None:
        raise ToolError(f"GSA has no rate for {city}, {state} in fiscal year {year}")
    month = next(m for m in rate["months"]["month"] if m["number"] == night.month)
    return {"usd_per_night": month["value"], "month": month["long"],
            "fiscal_year": year, "rate_area": rate["city"],
            "meals_usd_per_day": rate["meals"], "source": "GSA per diem"}


async def airports():
    """The station list from aviationweather.gov, kept for one day."""
    if not AIRPORTS.exists() or time.time() - AIRPORTS.stat().st_mtime > 86400:
        rows = json.loads(gzip.decompress((await _get(STATIONS)).content))
        AIRPORTS.write_text(json.dumps(
            [{"icao": r["icaoId"], "name": r["site"], "state": r["state"],
              "lat": r["lat"], "lon": r["lon"], "rank": r["priority"] or 0,
              "taf": "TAF" in (r["siteType"] or []) and bool(r["icaoId"])}
             for r in rows if r["country"] == "US" or r["state"]]))
    return json.loads(AIRPORTS.read_text())


def km(a, b):
    x = math.radians(b["lon"] - a["lon"]) * math.cos(math.radians(a["lat"]))
    return 6371 * math.hypot(x, math.radians(b["lat"] - a["lat"]))


def main_airport(stations, city, state):
    """The main airport with a forecast: first by name, then within 80 km."""
    here = [s for s in stations if s["state"] == state.upper()
            and re.search(rf"\b{re.escape(plain(city))}\b", plain(s["name"].replace("/", " ")))]
    named = [s for s in here if s["taf"]]
    near = [s for s in stations if s["taf"] and here and km(here[0], s) < 80]
    options = named or near
    return min(options, key=lambda s: s["rank"]) if options else None


@server.tool()
async def airport_forecast(place: str) -> dict[str, Any]:
    """Current terminal forecast (TAF) for the main airport of a city, about 24 to
    30 hours.

    place is a city and state, such as "Denver, CO", or an airport code such as KDEN.
    """
    icao = place.strip().upper()
    if not re.fullmatch(r"[KP][A-Z]{3}", icao):
        city, _, state = place.rpartition(",")
        if not city or len(state.strip()) != 2:
            raise ToolError('wrong arguments: place must look like "Denver, CO"')
        airport = main_airport(await airports(), city, state.strip())
        if airport is None:
            raise ToolError(f"no airport found for {place}")
        icao = airport["icao"]
    reply = await _get(TAF, ids=icao, format="json")
    data = reply.json() if reply.content else []
    if not data:
        raise ToolError(f"no forecast for {icao}")

    def utc(seconds):
        return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    taf = data[0]
    periods = [{"from": utc(p["timeFrom"]), "to": utc(p["timeTo"]),
                "wind_knots": p["wspd"], "gust_knots": p["wgst"],
                "visibility_miles": p["visib"], "weather": p["wxString"]}
               for p in taf["fcsts"]]
    return {"icao": icao, "airport": taf["name"], "ends": utc(taf["validTimeTo"]),
            "periods": periods, "source": "aviationweather.gov"}


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8001
    server.run("streamable-http", port=port)
