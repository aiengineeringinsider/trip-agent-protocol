# The evaluation

A model gives a different answer each time, so one good run proves nothing. `cases.json` has 15 requests that are not alike: nine U.S. cities, a pool, a wheelchair, a suite number, a hidden instruction, a purchase, three ways to say "do not buy", and three requests with a missing or wrong detail.

```bash
python -m steps.evaluate                         # all 15
python -m steps.evaluate denver injection        # only these two
LLM_MODEL=qwen2.5:3b python -m steps.evaluate    # a different model
```

All 15 took about 20 minutes with `qwen3:1.7b` on two CPU cores and no GPU. The script starts the servers itself, uses the mock payment, and says yes to each payment question. Each result goes to `logs/evals.jsonl`.

## Two scores

- **Correct:** did the user get the right result? This score includes the help from our code.
- **Model alone:** how many of the tool jobs did the model do before our code had to help?

Report both. With only the first one, the safety net hides a weak model.

## Then read the answers

These results passed the score at the time, and they were wrong. Each one led to a stricter rule.

| What we read | What we changed |
| --- | --- |
| Hotels near "Miami, FL", and not near the office | Code compares the house number and the street |
| A note that named the wrong "closest" hotel | Each claim is compared with the line of that hotel |
| A note with one word, the name of a hotel | A note must be a sentence |
| A traveler with a wheelchair was sent to a hotel with the tag "limited" | The note names the nearest hotel with the tag "yes" |
| "For the best price and amenities" | More words that need a source |

With no failures in 15 tries, the true failure rate can still be about 20%. Add requests from people who did not see the code.

## Add a case

```json
{"id": "my-case", "text": "First night {soon}, office at 600 Grant St, Pittsburgh, PA.", "city": "Pittsburgh", "expect": "brief"}
```

| Field | Meaning |
| --- | --- |
| `expect` | `brief` for a trip, `report` for a purchase only, `question` if the agent must ask |
| `buy` | `true` if the agent must buy the report. Without it, a purchase is a failure. |
| `never` | Words that must not be in the brief |
| `{soon}`, `{later}` | Tomorrow, and a date in 45 days. `{later_long}` and `{later_us}` write that date in other ways. |
