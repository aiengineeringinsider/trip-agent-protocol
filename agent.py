"""The travel agent. The model selects the steps, and code guards them. Usage:

    python agent.py "Plan a trip. The office is at 500 W 2nd St, Austin, TX ..."
"""
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

import brief
import check
import llm
import skills
import trip_request
from tools import Toolbox
from tracing import Trace

MAX_STEPS = 12                 # model calls while it collects data
MAX_REMINDERS = 3              # then code does the missing work
MAX_NOTES = 2                  # drafts of the note
RUN_SECONDS = int(os.getenv("RUN_SECONDS") or 1200)


def system_prompt():
    listing = "\n".join(f"- {n}: {d}" for n, d in skills.catalog().items())
    return ("You are a work travel agent. Use tools for every fact.\n"
            f"Skills you can load:\n{listing}\n"
            "Load the skill that fits before you do anything else.")


async def ask_model(messages, trace, tools=None):
    with trace.span("model", os.environ["LLM_MODEL"]) as row:
        message, usage = await llm.chat(messages, tools)
        trace.count(row, usage)
    messages.append(message.model_dump(exclude_none=True))
    return message


async def collect(box, messages, trace, show):
    """Part 1: the model calls tools until the needed work is done."""
    reminders = 0
    for _ in range(MAX_STEPS):
        message = await ask_model(messages, trace, box.tools)
        for request in message.tool_calls or []:
            name, raw = request.function.name, request.function.arguments
            try:
                text = await box.call(name, json.loads(raw or "{}"))
            except ValueError:
                text = '{"error": "the arguments are not valid JSON"}'
            show(name, raw, text)
            messages.append({"role": "tool", "tool_call_id": request.id, "content": text})
        missing = [n for n in check.needed(box.request) if n not in box.results]
        if message.tool_calls and missing:
            continue
        if not missing or "said no" in str(box.errors.get(missing[0])):
            return
        if reminders == MAX_REMINDERS:
            return
        reminders += 1
        text = ("Call load_skill with skill_name travel-brief first." if "load_skill" in missing
                else f"You still have to call: {', '.join(missing)}.")
        show("reminder", "", text)
        messages.append({"role": "user", "content": text})


async def finish_work(box, show):
    """Part 2: code does what the model did not do. Free lookups need no yes, and
    a purchase still asks the person."""
    done = []
    for name in check.needed(box.request):
        if name in box.results or "said no" in str(box.errors.get(name)):
            continue
        arguments, text = await box.fallback(name)
        show(f"code: {name}", json.dumps(arguments), text)
        done.append(name)
    return done


async def write_note(facts, box, messages, trace, show):
    """Part 3: the model writes a short note, and code removes each sentence with no
    source. If no advice is left, code writes the note."""
    rules = skills.resource("travel-brief", "references/note-format.md")
    messages.append({"role": "user", "content":
                     f"These facts are final:\n{facts}\n\n{rules}\nWrite the note only."})
    hotels = check.hotel_facts(facts)
    for _ in range(MAX_NOTES):
        draft = (await ask_model(messages, trace)).content or ""
        note, removed = check.clean_note(draft, facts, box.request)
        show("note", draft, f"removed: {'; '.join(removed)}" if removed else "kept as it is")
        if any(name in note for name, _, _ in hotels):
            return note, "model"
        messages.append({"role": "user", "content":
                         "Write it again in full sentences. Name one hotel from the "
                         "facts, and give a reason that is on its own line."})
    return brief.plain_note(box.request, hotels), "code"


async def run(task, approve, show):
    """Return the brief, or the questions that a person must answer first."""
    request, trace = trip_request.read(task), Trace()
    if questions := request.questions():
        return {"questions": questions, **trace.summary()}
    messages = [{"role": "system", "content": system_prompt()},
                {"role": "user", "content": task}]
    async with asyncio.timeout(RUN_SECONDS), Toolbox(request, approve, trace) as box:
        await collect(box, messages, trace, show)
        by_code = await finish_work(box, show)
        facts = brief.facts(request, box.results, box.buyer.bought)
        note, author = "", ""
        if request.is_trip:
            note, author = await write_note(facts, box, messages, trace, show)
    text = f"{brief.title(request)}\n\n{facts}\n"
    if request.is_trip:
        text += f"\nNote (written by {author}): {note}\n"
    result = {"brief": text, "note": note, "note_by": author, "by_code": by_code,
              "not_available": [n for n in check.needed(request) if n not in box.results],
              **trace.summary()}
    Path("run.json").write_text(json.dumps({"result": result, "messages": messages}, indent=2))
    return result


SERVERS = {"travel_server.py": 8001, "partner/hotel_agent.py": 8002, "arrival_api.py": 8003}


def start_servers():
    Path("logs").mkdir(exist_ok=True)
    running = []
    for file in SERVERS:
        log = open(f"logs/{Path(file).stem}.log", "w")
        running.append(subprocess.Popen([sys.executable, "-u", file], stdout=log,
                                        stderr=subprocess.STDOUT))
    for (file, port), process in zip(SERVERS.items(), running):
        for _ in range(150):
            if process.poll() is not None:
                raise SystemExit(f"{file} stopped. Read logs/{Path(file).stem}.log.")
            try:
                httpx.get(f"http://127.0.0.1:{port}/", timeout=2)
                break
            except httpx.TransportError:
                time.sleep(0.2)
    return running


def ask_user(question):
    return input(f"\n>>> {question}\n>>> Approve? [y/N] ").strip().lower() == "y"


def print_step(name, arguments, text):
    print(f"[{name}] {arguments}\n    {' '.join(text.split())[:150]}", flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    if not os.getenv("SERVICE_TOKEN"):
        raise SystemExit("Run python make_wallets.py first.")
    servers = start_servers()
    try:
        result = asyncio.run(run(sys.argv[1], ask_user, print_step))
    finally:
        for server in servers:
            server.terminate()
    for question in result.get("questions", []):
        print("I need one more detail:", question)
    if "brief" in result:
        print("\n" + result["brief"])
    print({k: v for k, v in result.items() if k not in ("brief", "note", "questions")})
