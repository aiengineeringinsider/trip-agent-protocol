# The partner's hotel agent

Think of this folder as a service that a different company runs. It speaks A2A 1.0, it makes its own model calls, and it has its own token. It imports nothing from our agent, and our agent imports nothing from it. A test checks both directions.

## Run it alone

From the project folder:

```bash
python partner/hotel_agent.py                 # terminal 1, port 8002
python -m steps.hotels "three hotels near 1144 15th St, Denver, CO"     # terminal 2
```

The card is public: <http://127.0.0.1:8002/.well-known/agent-card.json>. The work at `/a2a` needs the header `Authorization: Bearer <HOTEL_AGENT_TOKEN>`. Without it, you get 401.

## What happens to a request

1. The model reads the address from the text.
2. Code finds the address on OpenStreetMap, and then up to 20 hotel results in a box around it. The box reaches about 2 km from the address.
3. The model chooses from the list. It returns IDs only, and code drops each ID that was not in the list. So it can choose a hotel, but it cannot invent one.
4. Code adds the nearest hotels if the model chose fewer than three.

| Result | Task state |
| --- | --- |
| Hotels found | `Completed`, with one artifact named `hotels` |
| No hotels near the address | `Rejected` |
| The map or the model did not answer | `Failed`. The reason is in the log and not in the answer. |

It has no prices. A tag that is missing means "not listed", and not "no".

## Change it

- `PARTNER_MODEL` in `.env` gives this agent a different model.
- `HOTEL_AGENT_URL` in `.env` tells our side where the agent is, if you move it.
- The search waits before each request and saves each answer in `osm_cache.json`. The map service's policy asks for both, so keep them.
