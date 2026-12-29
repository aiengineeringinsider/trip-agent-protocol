"""Layer 5, seller: an API that charges 0.01 USDC per report through x402.

The report is computed from live METAR observations. PAYMENT_MODE in .env sets
who checks the payment: our local mock, or the public x402.org facilitator on
Base Sepolia, a test network. The report is real in both modes.
"""
import os
from collections import Counter

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from x402 import x402ResourceServer
from x402.http import FacilitatorConfig, HTTPFacilitatorClient, PaymentOption
from x402.http.middleware.fastapi import PaymentMiddlewareASGI
from x402.http.types import RouteConfig
from x402.mechanisms.evm.exact import ExactEvmServerScheme

from mock_facilitator import MockFacilitator

load_dotenv()
NETWORK = "eip155:84532"                          # Base Sepolia
SELLER = os.getenv("SELLER_ADDRESS") or exit("Run make_wallets.py first.")
METAR = "https://aviationweather.gov/api/data/metar"

AGENT = {"User-Agent": "aiei-trip-agent/1.0"}

MODE = os.getenv("PAYMENT_MODE") or "mock"
if MODE == "mock":                                # local, no money moves
    facilitator = MockFacilitator(NETWORK)
elif MODE == "testnet":                           # free test money, real settlement
    facilitator = HTTPFacilitatorClient(
        FacilitatorConfig(url="https://x402.org/facilitator"))
else:
    exit("PAYMENT_MODE must be mock or testnet.")
payments = x402ResourceServer(facilitator)
payments.register(NETWORK, ExactEvmServerScheme())

app = FastAPI()
app.add_middleware(PaymentMiddlewareASGI, server=payments, routes={
    "GET /arrival-report/*": RouteConfig(
        accepts=PaymentOption(scheme="exact", pay_to=SELLER,
                              price="$0.01", network=NETWORK),
        description="Observed arrival conditions, last 48 hours",
        mime_type="application/json")})


@app.get("/arrival-report/{icao}")
async def arrival_report(icao: str):
    async with httpx.AsyncClient(timeout=40, headers=AGENT) as http:
        reply = await http.get(METAR, params={
            "ids": icao.upper(), "format": "json", "hours": 48})
        reply.raise_for_status()
        rows = reply.json() if reply.content else []
    if not rows:
        raise HTTPException(404, "no observations for this airport")
    categories = Counter(r.get("fltCat") or "unknown" for r in rows)
    winds = [r["wspd"] for r in rows if isinstance(r.get("wspd"), int)]
    gusts = [r["wgst"] for r in rows if r.get("wgst")]
    return {"airport": rows[0]["name"], "observations": len(rows),
            "newest": rows[0]["reportTime"], "oldest": rows[-1]["reportTime"],
            "flight_categories": dict(categories),
            "max_wind_knots": max(winds, default=None),
            "max_gust_knots": max(gusts, default=None),
            "source": "aviationweather.gov METAR"}


if __name__ == "__main__":
    uvicorn.run(app, port=8003, log_level="warning")
