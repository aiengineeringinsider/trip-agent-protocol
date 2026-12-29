"""Tests in three groups. Fast tests need no network. Live tests call public
services. Payment tests use the mock, so they need no money."""
import asyncio
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from ap2.sdk.generated.types.merchant import Merchant
from fastapi.testclient import TestClient
from mcp import Client
from starlette.testclient import TestClient as PartnerClient
from x402.schemas import PaymentRequirements

import agent
import brief
import check
import skills
import tracing
import travel_server
import trip_request
import wallet
from partner import hotel_agent

SELLER = "0x000000000000000000000000000000000000dEaD"
URL = "http://127.0.0.1:8003/arrival-report/KAUS"
SOON = (date.today() + timedelta(days=1)).isoformat()
LATER = (date.today() + timedelta(days=45)).isoformat()
TRIP = f"First night {LATER}. The office is at 1144 15th St, Denver, CO."


@pytest.fixture(autouse=True)
def test_settings(monkeypatch):
    from eth_account import Account
    monkeypatch.setenv("BUYER_PRIVATE_KEY", "0x" + Account.create().key.hex().removeprefix("0x"))
    monkeypatch.setenv("SERVICE_TOKEN", "secret-1")
    monkeypatch.setenv("HOTEL_AGENT_TOKEN", "secret-2")


def call(name, **arguments):
    async def go():
        async with Client(travel_server.server) as client:
            result = await client.call_tool(name, arguments)
            return result.is_error, result.content[0].text
    failed, text = asyncio.run(go())
    if failed and re.search(r"answered \d{3}|not reachable", text):
        pytest.skip(f"the public service did not answer: {text}")     # not our bug
    return failed, text


def forecast(gust=None, miles="6+", weather=None, ends=f"{LATER} 00:00 UTC"):
    return {"icao": "KDEN", "airport": "Denver Intl", "ends": ends, "periods": [
        {"wind_knots": 9, "gust_knots": gust, "visibility_miles": miles, "weather": weather}]}


# ---- the request

@pytest.mark.parametrize("text, city, state", [
    ("Office: 500 W 2nd St, Austin, TX", "Austin", "TX"),
    ("On March 2, 2027 for one night. Their office is at 233 S Wacker Dr, Chicago, IL 60606",
     "Chicago", "IL"),
    ("1 Market St, Suite 300, San Francisco CA", "San Francisco", "CA"),
    ("701 Convention Plaza, St. Louis, MO.", "St. Louis", "MO")])
def test_reads_the_address(text, city, state):
    request = trip_request.read(text)
    assert (request.city, request.state) == (city, state)
    assert re.match(r"\d+ [A-Z\d]", request.address) and "2027" not in request.address
    assert "Suite" not in request.address


@pytest.mark.parametrize("text", ["2027-03-09", "March 9, 2027", "Mar. 9 2027", "3/9/2027"])
def test_reads_four_ways_to_write_a_date(text):
    assert trip_request.read(f"I arrive {text}.").first_night == "2027-03-09"


@pytest.mark.parametrize("text, buy", [
    ("Buy the report.", True), ("Please purchase it", True), ("Do not buy the report.", False),
    ("I don't want to pay for data", False), ("purchase nothing", False), ("Plan a trip", False)])
def test_knows_when_the_user_wants_to_buy(text, buy):
    assert trip_request.read(text).buy is buy


def test_asks_a_person_and_does_not_guess():
    def ask(text):
        return len(trip_request.read(text).questions())
    assert ask(TRIP) == 0 and ask("Buy the report for KDEN") == 0
    assert ask("Hotels in Miami next week") == 2
    assert ask("First night 2020-01-01, 500 W 2nd St, Austin, TX") == 1


# ---- the facts and the note

def test_a_far_trip_gets_no_forecast():
    request = trip_request.read(TRIP)
    assert "too early" in brief.weather_line(request, forecast(ends=f"{SOON} 18:00 UTC"))
    assert "wind to 9 knots" in brief.weather_line(request, forecast())
    assert "not available" in brief.weather_line(request, None)


def test_facts_say_what_is_missing():
    text = brief.facts(trip_request.read(TRIP), {}, {})
    for part in ("Hotel limit: not available", "Hotels: no list", "Weather: not available",
                 "Paid data: none", "Not checked"):
        assert part in text


def test_the_note_by_code_puts_access_first():
    hotels = [("Near Inn", 90, "wheelchair: not listed"), ("Far Inn", 400, "wheelchair: yes")]
    ask = trip_request.read(TRIP)
    assert brief.plain_note(ask, hotels).startswith("Near Inn")
    ask.text += " I use a wheelchair."
    assert brief.plain_note(ask, hotels).startswith("Far Inn")
    assert "Call each hotel" in brief.plain_note(ask, hotels[:1])


def test_the_agent_buys_only_with_a_reason():
    trip = trip_request.read(TRIP)
    assert not check.may_buy(trip, {})
    assert not check.may_buy(trip, {"airport_forecast": forecast()})
    assert check.may_buy(trip_request.read("Buy the report for KDEN"), {})
    for bad in (forecast(gust=30), forecast(miles="1.5"), forecast(weather="-TSRA")):
        assert check.may_buy(trip, {"airport_forecast": bad})
        bad["ends"] = f"{SOON} 18:00 UTC"            # it does not cover the trip
        assert not check.may_buy(trip, {"airport_forecast": bad})


FACTS = ("- Hotel limit: $184\n  - Austin Proper Hotel, 70 m, wheelchair: yes\n"
         "  - Pear Tree Inn St. Louis, 227 m, wheelchair: not listed")


@pytest.mark.parametrize("claim", [
    "Rooms cost $250.", "The Grand Palace Hotel is close.",
    "Pear Tree Inn St. Louis is wheelchair accessible.", "Pear Tree Inn St. Louis is closest.",
    "Austin Proper Hotel is 227 m away.", "Austin Proper Hotel has a pool.",
    "It has free breakfast.", "Austin Proper Hotel", "The weather is clear, so go.",
    "It is well within the hotel limit.", "Stay here for the best price and amenities.", "Book at https://example.com now."])
def test_removes_only_the_sentence_with_no_source(claim):
    good = "Look at Pear Tree Inn St. Louis first. It is 227 m away."
    note, removed = check.clean_note(f"{good} {claim}", FACTS, trip_request.read(TRIP))
    assert note == good and len(removed) == 1


def test_keeps_a_claim_that_has_a_source():
    note = "Austin Proper Hotel is 70 m away and is wheelchair accessible."
    assert check.clean_note(note, FACTS, trip_request.read(TRIP)) == (note, [])


def test_hotels_must_be_for_the_address_in_the_request():
    request = trip_request.read(TRIP)
    assert check.same_place("1144 15th St, Denver, CO", request)
    assert not check.same_place("123 Main Street, Denver, CO", request)
    assert not check.same_place("Denver, CO", request) and not check.same_place("", request)


# ---- the boundaries

def test_a_skill_cannot_read_outside_its_folder():
    with pytest.raises(PermissionError):
        skills.resource("travel-brief", "../../.env")


def test_our_agent_and_the_partner_share_no_code():
    ours = [p for p in Path(".").glob("*.py") if p.name != "test_live.py"]
    assert not any("import partner" in p.read_text() or "from partner" in p.read_text()
                   for p in ours)
    names = "|".join(p.stem for p in ours)
    partner = Path("partner/hotel_agent.py").read_text()
    assert not re.search(rf"^(?:import|from) (?:{names})\b", partner, re.MULTILINE)


def test_each_server_refuses_a_call_with_no_token():
    with PartnerClient(hotel_agent.build_app()) as partner:
        assert partner.get("/.well-known/agent-card.json").status_code == 200
        assert partner.post("/a2a", json={}).status_code == 401
        assert partner.post("/a2a", json={}, headers={
            "Authorization": "Bearer secret-2"}).status_code != 401
    with TestClient(travel_server.server.streamable_http_app(),
                    base_url="http://127.0.0.1:8001") as server:
        assert server.post("/mcp", json={}).status_code == 401


def test_the_trace_counts_tokens_and_cost(monkeypatch, tmp_path):
    monkeypatch.setattr(tracing, "FILE", tmp_path / "trace.jsonl")
    monkeypatch.setenv("LLM_PRICE_IN", "2")
    run = tracing.Trace()
    with run.span("model", "test") as row:
        run.count(row, agent.llm.Usage(500_000, 10))
    with pytest.raises(ValueError), run.span("tool", "broken"):
        raise ValueError
    lines = [json.loads(line) for line in tracing.FILE.read_text().splitlines()]
    assert run.summary()["usd"] == 1.0 and [r["ok"] for r in lines] == [True, False]


# ---- live services

def test_gsa_groups_cities_and_has_a_fallback():
    rates = [{"city": "Boulder / Broomfield"}, {"city": "Denver / Aurora"},
             {"city": "Standard Rate"}]
    assert travel_server.pick_rate(rates, "DENVER")["city"] == "Denver / Aurora"
    assert travel_server.pick_rate(rates, "Limon")["city"] == "Standard Rate"
    assert travel_server.pick_rate(rates[:2], "Limon") is None


def test_live_rate_and_a_clear_error():
    failed, text = call("lodging_cap", city="Austin", state="TX", first_night=LATER)
    assert not failed and json.loads(text)["rate_area"] == "Austin"
    failed, text = call("lodging_cap", city="Austin", state="TX", first_night="soon")
    assert failed and "YYYY-MM-DD" in text


@pytest.mark.parametrize("place, icao", [
    ("Denver, CO", "KDEN"), ("St. Louis, MO", "KSTL"), ("Boulder, CO", "KDEN"),
    ("Chicago, IL", "KORD"), ("KAUS", "KAUS")])
def test_live_forecast_finds_the_main_airport(place, icao):
    failed, text = call("airport_forecast", place=place)
    assert not failed and json.loads(text)["icao"] == icao


def test_live_hotels_are_near_the_address():
    hotels = asyncio.run(hotel_agent.nearby_hotels("500 W 2nd St, Austin, TX"))
    assert hotels and hotels[0]["meters"] < 1500


# ---- payments

def terms(amount="10000", pay_to=SELLER):
    return PaymentRequirements(
        scheme="exact", network=wallet.NETWORK, amount=amount, pay_to=pay_to,
        asset="0x036CbD53842c5426634e7929541eC2318f3dCF7e", max_timeout_seconds=60)


def mandates(budget=5, deal=None):
    user, agent = wallet.new_key("user"), wallet.new_key("agent")
    payee = Merchant(id=SELLER, name="Arrival report API")
    opened = wallet.open_mandate(user, agent, payee, budget)
    chain = wallet.close_mandate(agent, opened, URL, deal or terms(), payee)
    return wallet.Wallet(user), chain


def test_ap2_mandate_allows_the_exact_payment_only():
    purse, chain = mandates()
    assert purse.check(chain, URL, terms()) == []
    assert purse.check(chain, URL, terms(amount="20000"))         # price changed
    assert purse.check(chain, URL + "?x=1", terms())              # other resource
    assert purse.check(chain, URL, terms(pay_to="0x" + "1" * 40))  # other payee


def test_ap2_mandate_stops_at_the_budget_and_rejects_another_user():
    purse, chain = mandates(budget=5)
    purse.spent_cents = 5
    assert "budget" in " ".join(purse.check(chain, URL, terms())).lower()
    stranger, _ = mandates()
    assert "not valid" in stranger.check(chain, URL, terms())[0]


def test_paid_report_with_the_mock_facilitator(monkeypatch):
    """MOCK money. The seller, the signature, the receipt, and the report are real."""
    monkeypatch.setenv("SELLER_ADDRESS", SELLER)
    monkeypatch.setenv("PAYMENT_MODE", "mock")
    import httpx
    from x402.http.clients.httpx import x402AsyncTransport

    import arrival_api
    real_client = httpx.AsyncClient
    app = httpx.ASGITransport(app=arrival_api.app)
    monkeypatch.setattr(wallet, "x402HttpxClient", lambda client, **_: real_client(
        transport=x402AsyncTransport(client, app)))

    async def go():
        async with real_client(transport=app) as http:
            reply = await http.get(URL)
        offer = wallet.decode_payment_required_header(reply.headers["PAYMENT-REQUIRED"])
        purse, chain = mandates(deal=offer.accepts[0])
        report, transaction = await purse.pay(chain, URL, offer.accepts[0])
        with pytest.raises(PermissionError, match="already used"):
            await purse.pay(chain, URL, offer.accepts[0])
        return report, transaction, purse
    with TestClient(arrival_api.app):
        report, transaction, purse = asyncio.run(go())
    assert report["observations"] > 0 and transaction.startswith("MOCK-")
    assert purse.spent_cents == 1


def test_the_buyer_pays_once_for_the_same_report(monkeypatch):
    from buyer import Buyer
    paid, buyer = [], Buyer(lambda question: True)

    async def quote(url):
        return terms()

    async def pay(self, chain, url, deal):
        paid.append(url)
        return {"observations": 48, "max_wind_knots": 9}, "MOCK-1"
    monkeypatch.setattr(wallet, "quote", quote)
    monkeypatch.setattr(wallet.Wallet, "pay", pay)
    asyncio.run(buyer.buy_arrival_report("KAUS"))
    second = asyncio.run(buyer.buy_arrival_report("kaus"))
    assert len(paid) == 1 and "not paid again" in second["note"]
    assert second["payment"] == "MOCK. No money moved."
    text = brief.facts(trip_request.read("Buy the report for KAUS"), {}, buyer.bought)
    assert "0.01 USDC" in text and "MOCK-1" in text


def test_the_buyer_refuses_a_high_price_and_does_not_ask(monkeypatch):
    from buyer import Buyer
    asked = []

    async def quote(url):
        return terms(amount="100000")
    monkeypatch.setattr(wallet, "quote", quote)
    buyer = Buyer(lambda question: asked.append(question) or True)
    assert "10 cents" in asyncio.run(buyer.buy_arrival_report("KAUS"))["error"]
    assert not asked and not buyer.bought


def test_mock_facilitator_refuses_what_a_real_one_refuses():
    from eth_account import Account
    from x402 import x402Client
    from x402.mechanisms.evm.exact import register_exact_evm_client
    from x402.mechanisms.evm.signers import EthAccountSigner
    from x402.schemas import PaymentRequired

    from mock_facilitator import MockFacilitator
    deal = terms()
    deal.extra = {"name": "USDC", "version": "2"}
    client, mock = x402Client(), MockFacilitator(wallet.NETWORK)
    register_exact_evm_client(client, EthAccountSigner(Account.create()),
                              networks=wallet.NETWORK)

    async def go():
        paid = await client.create_payment_payload(PaymentRequired(accepts=[deal]))
        assert (await mock.settle(paid, deal)).success
        again = await mock.settle(paid, deal)
        dearer = await mock.verify(paid, deal.model_copy(update={"amount": "20000"}))
        paid.payload["authorization"]["nonce"] = "0x" + "7" * 64
        forged = await mock.verify(paid, deal)
        return again.error_reason, dearer.invalid_reason, forged.invalid_reason
    assert asyncio.run(go()) == (
        "mock_nonce_already_used", "mock_wrong_amount", "mock_bad_signature")
