"""Layer 4, client: send one request to the partner's agent and wait for its answer.

This file knows one address and one token. It imports nothing from the partner."""
import os

import httpx
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import get_data_parts, new_text_message
from a2a.types import Role, SendMessageRequest, TaskState
from dotenv import load_dotenv

load_dotenv()
PARTNER = os.getenv("HOTEL_AGENT_URL") or "http://127.0.0.1:8002"


async def ask_hotel_agent(request):
    message = new_text_message(request, role=Role.ROLE_USER)
    login = {"Authorization": f"Bearer {os.environ['HOTEL_AGENT_TOKEN']}"}
    async with httpx.AsyncClient(timeout=300, headers=login) as http:
        card = await A2ACardResolver(http, PARTNER).get_agent_card()
        client = await create_client(card, ClientConfig(httpx_client=http))
        async for event in client.send_message(SendMessageRequest(message=message)):
            task = event.task
    if task.status.state == TaskState.TASK_STATE_REJECTED:
        return {"error": "no hotels found near this address"}
    if task.status.state != TaskState.TASK_STATE_COMPLETED:
        return {"error": f"hotel agent: {TaskState.Name(task.status.state)}"}
    return get_data_parts(task.artifacts[0].parts)[0]
