"""The only place where a tool runs. Each rule about a call lives here."""
import asyncio
import json
import os

import httpx2
from mcp import Client

import check
import llm
import skills
from buyer import Buyer
from hotel_client import ask_hotel_agent

SERVER = os.getenv("TRAVEL_SERVER_URL") or "http://127.0.0.1:8001/mcp"
SECONDS = {"lodging_cap": 60, "airport_forecast": 60, "ask_hotel_agent": 300,
           "buy_arrival_report": 420}            # time for a person to answer
LOCAL = [
    llm.tool("load_skill", "Read the full instructions of one skill.",
             skill_name="such as travel-brief"),
    llm.tool("read_skill_file", "Read one extra file that a skill names.",
             skill_name="such as travel-brief", path="such as references/x.md"),
    llm.tool("ask_hotel_agent",
             "Ask a separate hotel agent for real hotels near an address. No prices.",
             request="full street address, city, state, and the needs of the user"),
    llm.tool("buy_arrival_report",
             "Buy a report of observed conditions at an airport. Costs money. "
             "The user must approve.", icao="airport code, such as KDEN"),
]


class Token(httpx2.Auth):
    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {os.environ['SERVICE_TOKEN']}"
        yield request


class Toolbox:
    """Runs tools for one request, and remembers each good result."""

    def __init__(self, request, approve, trace):
        self.request, self.trace = request, trace
        self.buyer = Buyer(approve)
        self.results, self.errors = {}, {}

    async def __aenter__(self):
        self.mcp = await Client(SERVER, auth=Token()).__aenter__()
        self.remote = {t.name: t for t in (await self.mcp.list_tools()).tools}
        self.tools = LOCAL + [{"type": "function", "function": {
            "name": t.name, "description": t.description,
            "parameters": t.input_schema}} for t in self.remote.values()]
        self.fields = {t["function"]["name"]: set(
            t["function"]["parameters"]["properties"]) for t in self.tools}
        return self

    async def __aexit__(self, *error):
        await self.mcp.__aexit__(*error)

    async def call(self, name, arguments):
        """Run one tool. The answer is always text that a model can read."""
        fields = self.fields.get(name, set())
        if name not in self.fields:
            result = {"error": f"no tool named {name}"}
        elif missing := fields - set(arguments):
            result = {"error": f"wrong arguments. {name} also needs: "
                               f"{', '.join(sorted(missing))}"}
        else:                                    # ignore fields that we did not ask for
            result = await self.guarded(name, {k: arguments[k] for k in fields})
        if isinstance(result, dict) and ("error" in result or "skipped" in result):
            self.errors[name] = result
        else:
            self.results[name] = result
        return result if isinstance(result, str) else json.dumps(result)

    async def guarded(self, name, arguments):
        """A time limit for each call, and one more try for a lookup only."""
        for attempt in (1, 2):
            with self.trace.span("tool", name) as row:
                try:
                    async with asyncio.timeout(SECONDS.get(name, 10)):
                        result = await self.run(name, arguments)
                except Exception as error:       # the model reads the failure
                    result = {"error": f"{type(error).__name__}: {error}"[:300]}
                row["ok"] = not (isinstance(result, dict) and "error" in result)
            again = not row["ok"] and any(word in result["error"] for word in (
                "not reachable", "answered 5", "TimeoutError"))
            if name not in ("lodging_cap", "airport_forecast") or not again:
                return result                    # never repeat a payment
        return result

    async def run(self, name, arguments):
        if name in self.remote:
            reply = await self.mcp.call_tool(name, arguments)
            text = "\n".join(c.text for c in reply.content if c.type == "text")
            return {"error": text} if reply.is_error else json.loads(text)
        if name == "load_skill":
            return skills.instructions(arguments["skill_name"])
        if name == "read_skill_file":
            return skills.resource(arguments["skill_name"], arguments["path"])
        if name == "ask_hotel_agent":
            answer = await ask_hotel_agent(arguments["request"])
            if "error" in answer or check.same_place(answer["address"], self.request):
                return answer
            return {"error": "wrong arguments. Use this address in the call: "
                             f"{self.request.address}"}
        icao = arguments["icao"].upper()
        return await self.buy(f"K{icao}" if len(icao) == 3 else icao)    # SEA is KSEA

    async def buy(self, icao):
        forecast = self.results.get("airport_forecast", {})
        if not check.may_buy(self.request, self.results):
            return {"skipped": "Not bought. The user did not ask for it, and no "
                               "forecast for this trip calls for it."}
        if icao not in (self.request.airport, forecast.get("icao")):
            return {"error": f"{icao} is not the airport of this trip. Call "
                             "airport_forecast first and use its icao."}
        return await self.buyer.buy_arrival_report(icao)

    async def fallback(self, name):
        """The model did not do this work, so code does it with the request."""
        ask = self.request
        city = f"{ask.city}, {ask.state}"
        forecast = self.results.get("airport_forecast", {})
        arguments = {
            "load_skill": {"skill_name": "travel-brief"},
            "lodging_cap": {"city": ask.city, "state": ask.state,
                            "first_night": ask.first_night},
            "airport_forecast": {"place": ask.airport or city},
            "ask_hotel_agent": {"request": f"Hotels near {ask.address}. {ask.text}"},
            "buy_arrival_report": {"icao": ask.airport or forecast.get("icao", "")},
        }[name]
        return arguments, await self.call(name, arguments)
