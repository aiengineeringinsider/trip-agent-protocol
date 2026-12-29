"""One line for each model call and tool call. It answers three questions after a
run: what was slow, what failed, and what did it cost?"""
import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

FILE = Path("logs/trace.jsonl")


class Trace:
    def __init__(self):
        self.run, self.start = uuid.uuid4().hex[:8], time.time()
        self.sent = self.written = self.calls = 0

    @contextmanager
    def span(self, kind, name):
        row = {"run": self.run, "kind": kind, "name": name, "ok": True}
        start = time.perf_counter()
        try:
            yield row
        except BaseException as error:
            row.update(ok=False, error=type(error).__name__)
            raise
        finally:
            row["ms"] = round((time.perf_counter() - start) * 1000)
            FILE.parent.mkdir(exist_ok=True)
            with FILE.open("a") as out:
                out.write(json.dumps(row) + "\n")

    def count(self, row, usage):
        row.update(sent=usage.sent, written=usage.written)
        self.sent, self.written = self.sent + usage.sent, self.written + usage.written
        self.calls += 1

    def cost(self):
        """Prices are USD for one million tokens. A local model costs 0 here."""
        price_in = float(os.getenv("LLM_PRICE_IN") or 0)
        price_out = float(os.getenv("LLM_PRICE_OUT") or 0)
        return (self.sent * price_in + self.written * price_out) / 1_000_000

    def summary(self):
        return {"run": self.run, "seconds": round(time.time() - self.start),
                "model_calls": self.calls, "tokens_in": self.sent,
                "tokens_out": self.written, "usd": round(self.cost(), 5)}
