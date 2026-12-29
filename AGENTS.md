# Trip agent

## Setup
- Python 3.11 or later, and git
- `pip install -r requirements.txt`
- Copy `.env.example` to `.env`, then run `python make_wallets.py`

## Run and test
- Run the agent: `python agent.py "Plan a work trip to ..."`
- Run the tests before you finish a change: `python -m pytest -q`
- After a change to a prompt, a skill, or a tool, also run `python -m steps.evaluate`
- The tests call live services. Do not replace those calls with mocks.

## Style
- Money is an integer in cents. Never use a float for money.
- A server lives in its own file and must start on its own.
- `partner/` is another company. It imports nothing from us, and we import nothing from it.
- Every tool call goes through `Toolbox.call` in `tools.py`. Do not call a tool from anywhere else.
- Code writes every fact in a brief. The model writes only the note.

## Limits
- Do not raise `BUDGET_CENTS` to make a test pass.
- Do not change the network in `wallet.py` from Base Sepolia.
- Do not remove the word MOCK from a mock receipt.
- Never repeat a payment after an error. Lookups can run again.
- Do not print or log a private key or a token. Do not commit `.env`.
