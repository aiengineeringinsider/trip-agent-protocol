"""Lab step 4: call the MCP server with no model. Start travel_server.py first."""
import asyncio
import sys

from mcp import Client

from tools import SERVER, Token


async def main(place, first_night):
    city, state = place.split(", ")
    async with Client(SERVER, auth=Token()) as client:
        for tool in (await client.list_tools()).tools:
            print("tool:", tool.name, list(tool.input_schema["properties"]))
        for name, arguments in [
                ("lodging_cap", {"city": city, "state": state,
                                 "first_night": first_night}),
                ("lodging_cap", {"city": city, "state": state,
                                 "first_night": "tomorrow"}),
                ("airport_forecast", {"place": place}),
                ("airport_forecast", {"place": city})]:
            result = await client.call_tool(name, arguments)
            text = " ".join(result.content[0].text.split())
            print(f"\n{name} {arguments}\n  error={result.is_error} {text[:150]}")


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
