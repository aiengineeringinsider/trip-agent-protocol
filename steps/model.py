"""Lab step 1: does your model answer, and can it call a tool?"""
import asyncio

import llm

GATE = llm.tool("get_gate", "Look up the gate of a flight.",
                flight="flight number")


async def main():
    message, usage = await llm.chat(
        [{"role": "user", "content": "Which gate does flight AA100 use?"}], [GATE])
    if not message.tool_calls:
        raise SystemExit(f"FAIL: no tool call. The model said: {message.content}")
    call = message.tool_calls[0].function
    print(f"PASS: {call.name} {call.arguments} ({sum(usage)} tokens)")


if __name__ == "__main__":
    asyncio.run(main())
