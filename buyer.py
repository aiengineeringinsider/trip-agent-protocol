"""Layer 5, buyer: ask the person once, then pay inside the mandate."""
import asyncio

from ap2.sdk.generated.types.merchant import Merchant

import wallet

SELLER_URL = "http://127.0.0.1:8003/arrival-report/{icao}"
BUDGET_CENTS = 5


class Buyer:
    """Holds the keys for one run. In production the user's key is on a phone."""

    def __init__(self, approve):
        self.user_key, self.agent_key = wallet.new_key("user"), wallet.new_key("agent")
        self.approve, self.opened, self.wallet = approve, None, None
        self.bought = {}

    async def buy_arrival_report(self, icao):
        url = SELLER_URL.format(icao=icao.upper())
        if url in self.bought:                   # a model can ask twice
            return {**self.bought[url], "note": "bought earlier, not paid again"}
        terms = await wallet.quote(url)
        price = wallet.cents(terms)
        if price > BUDGET_CENTS:                 # do not even ask the person
            return {"error": f"the price is {price} cents and the limit is "
                             f"{BUDGET_CENTS} cents. Not bought."}
        payee = Merchant(id=terms.pay_to, name="Arrival report API")
        if self.opened is None:
            question = (f"Pay {price / 100:.2f} USDC for the {icao.upper()} report? "
                        f"Limit for this run: {BUDGET_CENTS / 100:.2f} USDC. "
                        f"Payee: {payee.name} ({payee.id})")
            if not await asyncio.to_thread(self.approve, question):
                return {"error": "the user said no. Do not ask again."}
            self.opened = wallet.open_mandate(
                self.user_key, self.agent_key, payee, BUDGET_CENTS)
            self.wallet = wallet.Wallet(self.user_key)
        chain = wallet.close_mandate(self.agent_key, self.opened, url, terms, payee)
        report, transaction = await self.wallet.pay(chain, url, terms)
        payment = ("MOCK. No money moved." if transaction.startswith("MOCK")
                   else "Test money on Base Sepolia.")
        self.bought[url] = {"report": report, "payment": payment,
                            "price_usdc": f"{price / 100:.2f}",
                            "transaction": transaction}
        return self.bought[url]
