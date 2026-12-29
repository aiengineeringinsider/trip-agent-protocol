"""Lab step 5: talk to the hotel agent over A2A. Start partner/hotel_agent.py first."""
import asyncio
import sys

import httpx

from hotel_client import ask_hotel_agent


async def main(request):
    card = httpx.get("http://127.0.0.1:8002/.well-known/agent-card.json").json()
    print("card:", card["name"], "|", card["skills"][0]["id"])
    answer = await ask_hotel_agent(request)
    if "error" in answer:
        raise SystemExit(f"FAIL: {answer['error']}")
    print(f"chose {len(answer['hotels'])} of {answer['considered']:.0f} hotels")
    for hotel in answer["hotels"]:
        print(f"  {hotel['meters']:.0f} m  {hotel['name']}  {hotel['tags']}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
