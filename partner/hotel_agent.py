"""Layer 4: the partner's agent. It has its own folder, its own model calls, and its
own token. It imports nothing from our agent, and our agent imports nothing from it.
Think of it as a service that another company runs."""
import asyncio
import hmac
import json
import math
import os
import re
from pathlib import Path

import httpx
import uvicorn
from a2a.helpers import new_data_part, new_task_from_user_message
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import (
    AgentCapabilities, AgentCard, AgentInterface, AgentSkill,
    HTTPAuthSecurityScheme, SecurityRequirement, SecurityScheme, StringList)
from dotenv import load_dotenv
from openai import AsyncOpenAI, OpenAIError
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

load_dotenv()
URL = "http://127.0.0.1:8002"
OSM = "https://nominatim.openstreetmap.org/search"
CACHE = Path(__file__).parent / "osm_cache.json"

CARD = AgentCard(
    name="Hotel agent",
    description="Finds real hotels near a U.S. address. Data from OpenStreetMap.",
    version="1.0.0",
    supported_interfaces=[AgentInterface(
        url=f"{URL}/a2a", protocol_binding="JSONRPC", protocol_version="1.0")],
    capabilities=AgentCapabilities(streaming=False),
    default_input_modes=["text/plain"],
    default_output_modes=["application/json"],
    skills=[AgentSkill(
        id="find-hotels", name="Find hotels", tags=["hotel", "travel"],
        description="Send a plain request with an address and any needs. "
                    "Returns up to three hotels. It has no prices.")],
    security_schemes={"token": SecurityScheme(
        http_auth_security_scheme=HTTPAuthSecurityScheme(scheme="bearer"))},
    security_requirements=[SecurityRequirement(schemes={"token": StringList(list=[])})],
)


async def osm(**params):
    """Search OpenStreetMap. Its policy asks for three things: one request a
    second, a contact, and a cache for repeated searches."""
    key = json.dumps(params, sort_keys=True)
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    if key in cache:
        return cache[key]
    contact = os.getenv("CONTACT_EMAIL") or "no-contact-set"
    headers = {"User-Agent": f"aiei-hotel-agent/2.0 ({contact})"}
    async with httpx.AsyncClient(timeout=20, headers=headers) as http:
        for attempt in range(3):
            await asyncio.sleep(1.1 + 2 * attempt)
            try:
                reply = await http.get(OSM, params={"format": "jsonv2", **params})
                reply.raise_for_status()
                cache[key] = reply.json()
                CACHE.write_text(json.dumps(cache))
                return cache[key]
            except httpx.HTTPError:
                if attempt == 2:
                    raise


def meters(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return round(12742000 * math.asin(math.sqrt(h)))


async def nearby_hotels(address):
    """Find the address, then every named hotel within about 2 km."""
    address = re.sub(r",? (suite|ste|unit|floor|room)\.? ?#?\w+", "", address,
                     flags=re.IGNORECASE)        # a map does not know a suite
    places = await osm(q=address, limit=1, countrycodes="us")
    if not places:
        return []
    here = float(places[0]["lat"]), float(places[0]["lon"])
    d = 0.02
    box = f"{here[1] - d},{here[0] + d},{here[1] + d},{here[0] - d}"
    found = await osm(q="hotel", viewbox=box, bounded=1, limit=20, extratags=1)
    hotels = [{"id": f"{h['osm_type']}/{h['osm_id']}", "name": h["name"],
               "meters": meters(here, (float(h["lat"]), float(h["lon"]))),
               "tags": {k: v for k, v in (h.get("extratags") or {}).items()
                        if k in ("wheelchair", "internet_access", "stars",
                                 "swimming_pool", "website")}}
              for h in found if h["type"] == "hotel" and h["name"]]
    return sorted(hotels, key=lambda h: h["meters"])


async def ask_json(system, user):
    """The partner can use a different model. PARTNER_MODEL selects it."""
    effort = os.getenv("LLM_REASONING_EFFORT")
    async with AsyncOpenAI(base_url=os.environ["LLM_BASE_URL"], timeout=200,
                           api_key=os.environ["LLM_API_KEY"]) as client:
        reply = await client.chat.completions.create(
            model=os.getenv("PARTNER_MODEL") or os.environ["LLM_MODEL"],
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            **({"reasoning_effort": effort} if effort else {}))
    text = reply.choices[0].message.content
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


async def find(request):
    wanted = await ask_json(
        'Copy the street address or place from the request, with city and '
        'state. Reply with JSON only: {"address": "..."}', request)
    hotels = await nearby_hotels(wanted["address"])
    if not hotels:
        return None
    choice = await ask_json(
        "Choose up to three hotels that fit the request. Prefer short "
        'distances. Reply with JSON only: {"ids": ["..."], "reason": "..."}',
        f"Request: {request}\nHotels: {json.dumps(hotels)}")
    by_id = {h["id"]: h for h in hotels}
    picked = [by_id[i] for i in choice["ids"] if i in by_id][:3]
    picked += [h for h in hotels if h not in picked][:3 - len(picked)]     # always three
    # The model can choose a hotel. It cannot invent one.
    return {"address": wanted["address"], "considered": len(hotels),
            "hotels": picked, "reason": choice.get("reason", ""),
            "source": "OpenStreetMap contributors"}


class HotelExecutor(AgentExecutor):
    async def execute(self, context, event_queue):
        task = new_task_from_user_message(context.message)
        await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)
        await updater.start_work()
        try:
            result = await find(context.get_user_input())
        except (httpx.HTTPError, OpenAIError, ValueError, KeyError) as error:
            print(f"hotel agent: {type(error).__name__}: {error}")
            await updater.failed()
            return
        if result is None:
            await updater.reject()
            return
        await updater.add_artifact([new_data_part(result)], name="hotels")
        await updater.complete()

    async def cancel(self, context, event_queue):
        raise NotImplementedError("this task cannot be canceled")


async def need_token(request, call_next):
    """The card is public. The work needs a token."""
    given = request.headers.get("authorization", "").removeprefix("Bearer ")
    if request.url.path == "/a2a" and not hmac.compare_digest(
            given, os.environ["HOTEL_AGENT_TOKEN"]):
        return JSONResponse({"error": "login needed"}, 401,
                            {"WWW-Authenticate": "Bearer"})
    return await call_next(request)


def build_app():
    handler = DefaultRequestHandler(
        agent_executor=HotelExecutor(), task_store=InMemoryTaskStore(),
        agent_card=CARD)
    app = Starlette(routes=[*create_agent_card_routes(CARD),
                            *create_jsonrpc_routes(handler, "/a2a")])
    app.add_middleware(BaseHTTPMiddleware, dispatch=need_token)
    return app


if __name__ == "__main__":
    uvicorn.run(build_app(), port=8002, log_level="warning")
