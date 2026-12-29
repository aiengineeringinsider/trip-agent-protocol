# Trip agent

**An AI agent that plans a U.S. work trip, and asks before it spends money.**

One working project that uses six open standards together: AGENTS.md, Agent Skills, MCP, A2A, AP2, and x402. The model is real, the data is live, and the payment is a mock until you change one line.

![The agent stops and asks a person before it pays](docs/approve.png)

Companion code for *The Agent Protocol Interview Notes* by [AI Engineering Insider](https://aiengineeringinsider.substack.com/subscribe).

## Contents

- [What it does](#what-it-does)
- [Quick start](#quick-start)
- [How it works](#how-it-works)
- [The six standards](#the-six-standards)
- [Project layout](#project-layout)
- [Settings](#settings)
- [Payments](#payments)
- [Tests and evaluation](#tests-and-evaluation)
- [Is it ready for production?](#is-it-ready-for-production)
- [Troubleshooting](#troubleshooting)
- [Data and policies](#data-and-policies)

## What it does

You write a request in plain English:

> Plan a work trip. First night 2027-02-09, three nights. The office is at 1144 15th St, Denver, CO. I need wheelchair access.

You get a brief like this one, from a real run:

```text
# Denver, CO: first night February 9, 2027

- Hotel limit: $170 per night in February, before tax (GSA per diem, area: Denver / Aurora).
- Hotels near 1144 15th St, Denver, CO. Compare the live price with the limit:
  - the Curtis Denver - a DoubleTree by Hilton Hotel, 152 m, wheelchair: yes, internet access
  - Residence Inn Denver City Center, 492 m, wheelchair: not listed
  - Sonesta Denver Downtown, 715 m, wheelchair: not listed
- Weather: too early. The forecast for Denver Intl (KDEN) ends 2026-12-31 00:00 UTC, before your trip. Check it again the day before.
- Paid data: none.
- Not checked: flights and room prices.

Note (written by model): The first hotel to check is the Curtis Denver ...
```

- It works for U.S. street addresses.
- If the address or the date is missing, it asks you and calls no model.
- If you ask for the paid airport report, it stops and waits for your yes.

## Quick start

You need Python 3.11 or later, git, and [Ollama](https://ollama.com) or an API key for a hosted model.

```bash
python3 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt        # needs git, for the official AP2 SDK
cp .env.example .env                   # Windows: copy .env.example .env
python make_wallets.py                 # two TEST wallets and two service tokens
ollama pull qwen3:1.7b
```

Open `.env` and put your email in `CONTACT_EMAIL`. The map service asks for it.

Check that your model can call a tool. Most problems start here.

```bash
python -m steps.model                  # you want to see PASS
```

Then plan a trip. Use a date in the future.

```bash
python agent.py "Plan a work trip. First night 2027-02-09, three nights. The office is at 1144 15th St, Denver, CO."
```

Or use the screen:

```bash
pip install -r requirements-ui.txt
streamlit run app.py                   # opens http://127.0.0.1:8501
```

`agent.py` and `app.py` start the three servers for you. On a machine with two CPU cores and no GPU, a trip took one to five minutes.

## How it works

```mermaid
flowchart LR
    U[You] -->|request| R[trip_request.py<br/>reads address and date]
    R -->|something is missing| U
    R --> A[agent.py<br/>model chooses tools]
    A <--> T[tools.py<br/>one gate for every call]
    T <-->|MCP| M[travel_server.py<br/>GSA rates, forecast]
    T <-->|A2A| H[partner/hotel_agent.py<br/>OpenStreetMap]
    T --> B[buyer.py<br/>asks a person]
    B <-->|AP2 mandate, x402| S[arrival_api.py<br/>paid report]
    A --> F[brief.py writes facts<br/>check.py checks the note]
    F -->|brief| U
```

The idea is to give each job to the part that does it well.

| Job | Who does it |
| --- | --- |
| Read the address and the date | Code |
| Choose the tools | The model. If it stops early, code reminds it, and then does the missing step. |
| Write each fact in the brief | Code, from tool results |
| Write one to three sentences of advice | The model. Code removes each sentence that has no source. |
| Allow a payment | A person, before the first payment of a run. One run can spend 5 cents at most. |

## The six standards

| Standard | Question it answers | Where to look |
| --- | --- | --- |
| [AGENTS.md](https://agents.md) | What are the rules of this repository? | `AGENTS.md` |
| [Agent Skills](https://agentskills.io) | How do we do this kind of task? | `skills/`, `skills.py` |
| [MCP](https://modelcontextprotocol.io) (2026-07-28) | Which tools and data can the agent use? | `travel_server.py` |
| [A2A](https://a2a-protocol.org) (1.0) | How does it ask an agent that we do not own? | `partner/`, `hotel_client.py` |
| [AP2](https://github.com/google-agentic-commerce/AP2) (0.2) | Can the agent prove that a person said yes? | `wallet.py`, `buyer.py` |
| [x402](https://github.com/x402-foundation/x402) (v2) | How does the money move inside HTTP? | `arrival_api.py`, `wallet.py` |

## Project layout

```text
trip-agent/
├── agent.py               the loop, and the start of the three servers
├── app.py                 the same agent with a Streamlit screen
├── trip_request.py        reads the request, and asks if something is missing
├── tools.py               the only place where a tool runs
├── brief.py, check.py     write the facts, and remove claims with no source
├── llm.py                 the only file that talks to the model
├── travel_server.py       MCP server: hotel limit and airport forecast
├── hotel_client.py        our side of the A2A call
├── partner/               the partner's A2A agent. It shares no code with us.
├── wallet.py, buyer.py    the mandate, the question to you, the payment
├── arrival_api.py         an API that charges one cent for a report
├── mock_facilitator.py    checks a payment, and moves no money
├── tracing.py             one log line for each model call and tool call
├── stateless.py           one MCP request to two servers, with no session
├── AGENTS.md              rules for coding agents
├── skills/, skills.py     our travel procedure, and its loader
├── make_wallets.py        makes the test wallets and the tokens
├── steps/                 one small check for each part
├── evals/                 15 requests that score the model
└── test_live.py           51 tests
```

More detail: [the partner's agent](partner/README.md), [the step checks](steps/README.md), [the evaluation](evals/README.md).

## Settings

All settings are in `.env`. The file [.env.example](.env.example) explains each one.

| Setting | Default | What it does |
| --- | --- | --- |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Ollama, `qwen3:1.7b` | Any API with OpenAI-style chat and tool calls |
| `LLM_REASONING_EFFORT` | `none` | Stops long private reasoning, which is slow on a small computer |
| `CONTACT_EMAIL` | empty | Sent to the map service, as its policy asks |
| `GSA_API_KEY` | `DEMO_KEY` | Allows only a few calls. Get a [free key](https://api.data.gov/signup). |
| `PAYMENT_MODE` | `mock` | `mock` or `testnet` |
| `BUYER_PRIVATE_KEY`, `SELLER_ADDRESS` | made for you | Test wallets only |
| `SERVICE_TOKEN`, `HOTEL_AGENT_TOKEN` | made for you | One login token for each server |
| `LLM_PRICE_IN`, `LLM_PRICE_OUT` | empty | USD for one million tokens, to show the cost of a run |
| `PARTNER_MODEL` | same as `LLM_MODEL` | A different model for the partner's agent |
| `RUN_SECONDS` | `1200` | The longest time for one run |

## Payments

**Mock (default).** A local class checks the network, payee, amount, time, nonce, and the real signature. No money moves. Each receipt starts with `MOCK`.

**Test network.** Set `PAYMENT_MODE=testnet`. The report then costs 0.01 test USDC on Base Sepolia, through the public x402.org facilitator. Get free test USDC at [faucet.circle.com](https://faucet.circle.com) for the buyer address that `make_wallets.py` printed. You do not need ETH.

Before any payment, code checks the price (5 cents at most), the payee, the budget, and the signed mandate. A purchase is never repeated after an error.

> [!WARNING]
> Use a wallet that holds test money only. Never put a key that holds real money in `.env`, and never commit that file.

## Tests and evaluation

```bash
python -m pytest -q                    # 51 tests of the rules
python -m steps.evaluate               # 15 requests through the real model
python -m steps.report                 # time, failures, and tokens for each call
```

Some tests call live services. If a service does not answer, the test says `skipped` and gives the reason.

Our results on December 29, 2026:

| Model | Requests | Correct by score | Tool jobs the model did alone |
| --- | --- | --- | --- |
| `qwen3:1.7b` | 15 | 15 | 46 of 46 |
| `qwen2.5:3b` | 6 | 6 | 17 of 22 |

A score is not the whole truth. We read every brief too, and found bad advice in runs that passed. We fixed two of those errors after this run, so they have a test and not a new score. [Read more](evals/README.md).

## Is it ready for production?

No. It is a complete example with real controls, and these parts are still for learning:

| Topic | Here | In production |
| --- | --- | --- |
| Login | One shared token for each server. The web page has none. | OAuth, with one scope for each tool |
| Keys | In `.env`. The user's key and the agent's key are in one process. | A secrets service. The user's key stays on the user's device. |
| Payment memory | In the process. A restart forgets it. | A database row, written before the payment |
| Order of the steps | The model chooses | A fixed graph, because the steps are known. See `steps/orchestrate.py`. |
| Evaluation | 15 requests | Many more, and samples from real use |

We did not test a hosted model, and we did not complete a payment on the test network. Flights and room prices are not included, and the brief says so.

## Troubleshooting

| You see | Do this |
| --- | --- |
| `FAIL: no tool call` | Your model does not support tools. Choose a different one. |
| `Run python make_wallets.py first.` | Run it. It fills in the tokens and the test wallets. |
| `api.gsa.gov answered 429` | `DEMO_KEY` is used up. Get a free key and set `GSA_API_KEY`. |
| `address already in use` | Stop the server that still runs in another terminal. |
| `TASK_STATE_FAILED` from the hotel agent | Read `logs/hotel_agent.log`, wait a minute, and try again. |
| The model forgets the start of the task | Set `OLLAMA_CONTEXT_LENGTH=8192` before you start Ollama. |
| The run is killed | Set `OLLAMA_NUM_PARALLEL=1` and `OLLAMA_MAX_LOADED_MODELS=1`. |

To look inside a run, open `run.json` for every message and `logs/trace.jsonl` for the time of each call.

## Data and policies

- **Hotels:** © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright). Volunteers add the wheelchair tags, so call the hotel before you book.
- **Map search:** the public Nominatim service. Read its [usage policy](https://operations.osmfoundation.org/policies/nominatim/) first. Stay at one request a second for your whole app, and keep the cache. For more than personal use, run your own server or buy a service.
- **Hotel limits:** [GSA per diem rates](https://open.gsa.gov/api/perdiem/), the official limits for U.S. federal travel.
- **Weather:** [aviationweather.gov](https://aviationweather.gov/data/api/), from the National Weather Service.
# trip-agent-protocol
