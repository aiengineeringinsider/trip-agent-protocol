"""A Streamlit screen for the travel agent. Run: streamlit run app.py

The agent does not change. agent.run() takes two functions: one shows a step, and
one asks for a yes. This file gives both of them a place on a page.
"""
import asyncio
import atexit
import os
import threading
from datetime import date, timedelta

import streamlit as st

import agent

LAYERS = {
    "load_skill": ("Agent Skills", "orange"), "read_skill_file": ("Agent Skills", "orange"),
    "lodging_cap": ("MCP", "green"), "airport_forecast": ("MCP", "green"),
    "ask_hotel_agent": ("A2A", "blue"), "buy_arrival_report": ("AP2 and x402", "violet"),
    "reminder": ("Our code", "gray"), "note": ("Check", "red")}
EXAMPLE = (f"Plan a work trip. First night {date.today() + timedelta(days=1)}, two nights. "
           "The office is at 500 W 2nd St, Austin, TX. I need wheelchair access.")
PAYMENTS = {"mock": "Mock mode. No money moves.",
            "testnet": "Test money on Base Sepolia."}[os.getenv("PAYMENT_MODE") or "mock"]


class Job:
    """One agent run in its own thread, so the page stays alive."""

    def __init__(self, task):
        self.steps, self.result, self.error = [], None, None
        self.question, self.answer, self.ready = None, False, threading.Event()
        self.loop = asyncio.new_event_loop()
        self.work = self.loop.create_task(agent.run(task, self.approve, self.show))
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        try:
            self.result = self.loop.run_until_complete(self.work)
        except asyncio.CancelledError:
            self.error = "You stopped this run."
        except TimeoutError:
            self.error = f"Stopped after {agent.RUN_SECONDS} seconds."
        except Exception as error:
            self.error = f"{type(error).__name__}: {error}"

    def show(self, name, arguments, text):
        self.steps.append((name, arguments, text))

    def approve(self, question):
        """The agent waits here until a person presses a button."""
        self.answer, self.question = False, question
        self.ready.clear()
        self.ready.wait(timeout=300)             # no answer means no
        self.question = None
        return self.answer

    def reply(self, answer):
        self.answer = answer
        self.ready.set()

    def stop(self):
        self.reply(False)
        self.loop.call_soon_threadsafe(self.work.cancel)


@st.cache_resource(show_spinner="Starting the three servers")
def servers():
    running = agent.start_servers()
    atexit.register(lambda: [server.terminate() for server in running])
    return running


def safe(text):
    """Streamlit reads $...$ as math, so protect the dollar signs."""
    return text.replace("$", r"\$")


def show_steps(steps):
    for number, (name, arguments, text) in enumerate(steps, 1):
        by_code = name.startswith("code: ")
        label, color = LAYERS.get(name.removeprefix("code: "), ("Tool", "gray"))
        with st.container(border=True):
            left, right = st.columns([1, 3])
            left.badge(label, color=color)
            right.markdown(f"**{number}. {name.removeprefix('code: ')}**"
                           + (" (by code, because the model did not do it)" if by_code else ""))
            if arguments:
                right.caption(safe(arguments))
            st.code(" ".join(text.split())[:220], language=None, wrap_lines=True)


@st.fragment(run_every=1.0)
def watch(job):
    if job.question:
        with st.container(border=True):
            st.markdown("**The agent wants to make a payment**")
            st.caption(PAYMENTS)
            st.write(safe(job.question))
            yes, no, _ = st.columns([1, 1, 2])
            yes.button("Approve", type="primary", on_click=job.reply, args=(True,))
            no.button("Decline", on_click=job.reply, args=(False,))
    show_steps(list(job.steps))
    if not job.thread.is_alive():
        st.rerun()
    st.button("Stop", on_click=job.stop)


def show_result(result):
    if "questions" in result:
        st.info("I need one more detail before I start.\n\n"
                + "\n".join(f"- {q}" for q in result["questions"]))
        return
    if result["not_available"]:
        st.warning("Some data is not available. The brief says which.")
    else:
        st.success("Every fact below comes from a tool result.")
    st.markdown(safe(result["brief"]))
    st.caption(f"{result['seconds']} seconds, {result['model_calls']} model calls, "
               f"{result['tokens_in'] + result['tokens_out']} tokens, "
               f"{result['usd']:.4f} USD. Run {result['run']}.")
    st.download_button("Download the brief", result["brief"], "brief.md")


st.set_page_config(page_title="Trip agent", layout="centered")
st.title("Trip agent")
if not os.getenv("SERVICE_TOKEN"):
    st.error("Run python make_wallets.py first.")
    st.stop()
servers()

with st.sidebar:
    st.markdown(f"**Model**  \n{os.environ['LLM_MODEL']}")
    st.markdown(f"**Payments**  \n{PAYMENTS}")
    st.markdown("**Not included**  \nFlights and room prices.")
    st.caption("Hotel data: © OpenStreetMap contributors, ODbL")

job = st.session_state.get("job")
busy = job is not None and job.thread.is_alive()
with st.form("request"):
    task = st.text_area("Your trip", st.session_state.get("last", EXAMPLE),
                        height=110, disabled=busy)
    if st.form_submit_button("Plan the trip", type="primary", disabled=busy):
        st.session_state.last, st.session_state.job = task, Job(task)
        st.rerun()

if busy:
    watch(job)
elif job:
    if job.error:
        st.error(job.error)
    else:
        show_result(job.result)
    if job.steps:
        with st.expander("Steps"):
            show_steps(job.steps)
