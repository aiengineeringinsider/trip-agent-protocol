# One check for each part

Each file tests one part alone, so you know which layer is broken. Run them from the project folder. If a check needs a server, start that server in a second terminal first.

| Command | What it shows | Start first |
| --- | --- | --- |
| `python -m steps.model` | Your model can call a tool | nothing |
| `python skills.py` | A skill loads in three stages | nothing |
| `python -m steps.mcp_call "Denver, CO" 2027-02-09` | Two MCP tools, and two errors that a model can repair | `python travel_server.py` |
| `python stateless.py` | Two servers answer the same request with no session | nothing |
| `python -m steps.hotels "three hotels near 1144 15th St, Denver, CO"` | The A2A card, a task, and its result | `python partner/hotel_agent.py` |
| `python -m steps.mandate` | One payment is allowed, and five are refused | nothing |
| `python -m steps.pay` | One paid report, after your yes | `python arrival_api.py` |
| `python -m steps.wire` | The real messages of A2A, x402, and AP2 | all three servers |

## The same protocols in a graph

`orchestrate.py` uses LangGraph. It stops at the question, saves its state in a file, and continues in a new process.

```bash
pip install -r requirements-orchestration.txt
python travel_server.py                          # terminal 1
python arrival_api.py                            # terminal 2
python -m steps.orchestrate start "Denver, CO"   # terminal 3
python -m steps.orchestrate yes                  # terminal 3, or "no"
```

## Measure

| Command | What it does |
| --- | --- |
| `python -m steps.evaluate` | Sends 15 requests through the real agent and scores them. See [evals](../evals/README.md). |
| `python -m steps.report` | Reads `logs/trace.jsonl`: calls, failures, time, and tokens |
