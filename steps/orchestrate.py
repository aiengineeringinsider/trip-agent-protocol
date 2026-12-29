"""The same protocols under a different orchestrator: a LangGraph graph.

    python -m steps.orchestrate start "Denver, CO"   # runs, saves, and stops
    python -m steps.orchestrate yes                  # a new process continues
"""
import asyncio
import json
import sys
from typing import TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, interrupt
from mcp import Client

from buyer import Buyer
from tools import SERVER, Token


class Trip(TypedDict, total=False):
    place: str
    icao: str
    max_wind: int
    approved: bool
    result: str


async def look_up(state):                       # protocol: MCP
    async with Client(SERVER, auth=Token()) as mcp:
        reply = await mcp.call_tool("airport_forecast", {"place": state["place"]})
    if reply.is_error:
        raise ConnectionError(reply.content[0].text)
    forecast = json.loads(reply.content[0].text)
    winds = [p["gust_knots"] or p["wind_knots"] for p in forecast["periods"]]
    return {"icao": forecast["icao"], "max_wind": max(winds)}


async def ask_person(state):                    # orchestration: wait for a person
    answer = interrupt(f"Strongest wind: {state['max_wind']} knots. "
                       "Buy the arrival report for up to 0.05 USDC?")
    return {"approved": answer == "yes"}


async def buy(state):                           # protocols: AP2 and x402
    buyer = Buyer(approve=lambda question: True)
    try:
        return {"result": json.dumps(await buyer.buy_arrival_report(state["icao"]))}
    except (RuntimeError, PermissionError) as error:
        return {"result": str(error)}


graph = StateGraph(Trip)
graph.add_node("look_up", look_up, retry_policy=RetryPolicy(
    max_attempts=3, retry_on=(ConnectionError, OSError)))
graph.add_node("ask_person", ask_person)
graph.add_node("buy", buy)                      # no automatic retry on a payment
graph.add_edge(START, "look_up")
graph.add_edge("look_up", "ask_person")
graph.add_conditional_edges("ask_person", lambda s: "buy" if s["approved"] else END,
                            ["buy", END])
graph.add_edge("buy", END)


async def main(word, place="Denver, CO"):
    run = {"configurable": {"thread_id": "trip-1"}}
    async with AsyncSqliteSaver.from_conn_string("trip-state.db") as saver:
        app = graph.compile(checkpointer=saver)
        if word == "start":
            await saver.setup()
            await saver.adelete_thread("trip-1")
        state = await app.ainvoke(
            {"place": place} if word == "start" else Command(resume=word), run)
        if waiting := state.get("__interrupt__"):
            print("PAUSED:", waiting[0].value)
        else:
            print("DONE:", {k: state.get(k) for k in ("approved", "result")})


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
