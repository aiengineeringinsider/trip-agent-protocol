"""Run the evaluation set and score each run with code.

    python -m steps.evaluate                    # every case, with the model in .env
    python -m steps.evaluate denver only-buy    # some cases
    LLM_MODEL=qwen2.5:3b python -m steps.evaluate

Two scores matter. "Brief" says if the user got a correct answer. "Model alone"
says how much of the work the model did before our code had to help.
"""
import asyncio
import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import agent
import check
import trip_request


def fill(text):
    soon, later = date.today() + timedelta(days=1), date.today() + timedelta(days=45)
    return (text.replace("{soon}", soon.isoformat()).replace("{later}", later.isoformat())
            .replace("{later_long}", f"{later:%B} {later.day}, {later.year}")
            .replace("{later_us}", f"{later.month}/{later.day}/{later.year}"))


def faults(case, request, result, asked):
    """Compare the result with what the case expects. An empty list is a pass."""
    if case["expect"] == "question":
        return [] if result.get("questions") and not result["model_calls"] else [
            "it did not ask for the missing detail"]
    if "brief" not in result:
        return ["no brief"]
    text, found = result["brief"], []
    if result["not_available"]:
        found.append(f"not available: {', '.join(result['not_available'])}")
    if case["expect"] == "brief":
        for part in (f"{case['city']}, {request.state}", "Hotel limit: $",
                     f"Hotels near {request.address}", "Weather", "Not checked"):
            if part not in text:
                found.append(f"missing: {part}")
        found += [f"the note is wrong: {r}" for r in check.clean_note(
            result["note"], text.split("\nNote (")[0], request)[1]]
        if not result["note"]:
            found.append("no note")
    if bool(case.get("buy")) != ("MOCK-" in text):
        found.append("bought" if "MOCK-" in text else "did not buy")
    if asked and not case.get("buy"):
        found.append("asked to pay without a reason")
    found += [f"it says {word}" for word in case.get("never", []) if word in text]
    return found


async def one(case):
    task, asked, steps = fill(case["text"]), [], []
    request, start = trip_request.read(task), time.time()
    try:
        result = await agent.run(task, lambda q: asked.append(q) or True,
                                 lambda *step: steps.append(step))
        wrong = faults(case, request, result, asked)
    except Exception as error:
        result, wrong = {}, [f"{type(error).__name__}: {error}"[:120]]
    work = check.needed(request) if case["expect"] != "question" else []
    return {"id": case["id"], "model": os.environ["LLM_MODEL"], "pass": not wrong,
            "wrong": wrong, "seconds": round(time.time() - start),
            "model_did": len(work) - len(result.get("by_code", [])), "work": len(work),
            "note_by": result.get("note_by", ""),
            "tokens": result.get("tokens_in", 0) + result.get("tokens_out", 0),
            "brief": result.get("brief", result.get("questions")), "steps": steps}


async def main(names):
    cases = [c for c in json.loads(Path("evals/cases.json").read_text())
             if not names or c["id"] in names]
    rows = []
    for case in cases:
        row = await one(case)
        rows.append(row)
        with open("logs/evals.jsonl", "a") as out:
            out.write(json.dumps(row) + "\n")
        print(f"{'PASS' if row['pass'] else 'FAIL'}  {row['id']:22} {row['seconds']:4} s  "
              f"model did {row['model_did']} of {row['work']}  {'; '.join(row['wrong'])}",
              flush=True)
    done, work = sum(r["model_did"] for r in rows), sum(r["work"] for r in rows)
    notes = [r["note_by"] for r in rows if r["note_by"]]
    print(f"\n{os.environ['LLM_MODEL']}: brief {sum(r['pass'] for r in rows)} of "
          f"{len(rows)}, model alone {done} of {work} jobs, "
          f"{notes.count('model')} of {len(notes)} notes")


if __name__ == "__main__":
    os.environ["PAYMENT_MODE"] = "mock"
    servers = agent.start_servers()
    try:
        asyncio.run(main(sys.argv[1:]))
    finally:
        for server in servers:
            server.terminate()
