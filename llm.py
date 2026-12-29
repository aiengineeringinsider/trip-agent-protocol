"""One place that talks to the model. It works with any OpenAI-style API."""
import os
from typing import NamedTuple

from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()


class Usage(NamedTuple):
    sent: int
    written: int


async def chat(messages, tools=None):
    """Send one request. Return the message and the token counts."""
    options = {}
    if tools:
        options["tools"] = tools
    if effort := os.getenv("LLM_REASONING_EFFORT"):
        options["reasoning_effort"] = effort
    async with AsyncOpenAI(base_url=os.environ["LLM_BASE_URL"],
                           api_key=os.environ["LLM_API_KEY"],
                           timeout=300, max_retries=2) as client:
        reply = await client.chat.completions.create(
            model=os.environ["LLM_MODEL"], messages=messages, **options)
    usage = Usage(reply.usage.prompt_tokens, reply.usage.completion_tokens)
    return reply.choices[0].message, usage


def tool(name, description, /, **properties):
    """Describe a tool in the format that the chat API expects."""
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "required": list(properties), "properties": {
            key: {"type": "string", "description": text}
            for key, text in properties.items()}}}}
