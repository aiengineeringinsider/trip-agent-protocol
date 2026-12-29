"""Print the real messages of each protocol. Start all three servers first."""
import asyncio
import json
import os

import httpx
from ap2.sdk.generated.types.merchant import Merchant
from jwcrypto.common import base64url_decode
from x402.http.utils import decode_payment_required_header

import wallet

URL = "http://127.0.0.1:8003/arrival-report/KAUS"
HEADERS = {"A2A-Version": "1.0",
           "Authorization": f"Bearer {os.environ['HOTEL_AGENT_TOKEN']}"}


def show(title, data):
    print(f"\n== {title}\n{json.dumps(data, indent=2)}")


def jwt_body(token):
    return json.loads(base64url_decode(token.split(".")[1]))


async def main():
    show("A2A agent card", httpx.get(
        "http://127.0.0.1:8002/.well-known/agent-card.json").json())
    request = {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {
        "message": {"messageId": "m-1", "role": "ROLE_USER", "parts": [
            {"text": "Hotels near 500 W 2nd St, Austin, TX"}]}}}
    show("A2A request", request)
    show("A2A answer", httpx.post("http://127.0.0.1:8002/a2a", json=request,
                                  headers=HEADERS, timeout=600).json())
    offer = decode_payment_required_header(
        httpx.get(URL).headers["PAYMENT-REQUIRED"])
    show("x402 PAYMENT-REQUIRED", offer.model_dump(by_alias=True, exclude_none=True))
    terms = offer.accepts[0]
    user, agent = wallet.new_key("user"), wallet.new_key("agent")
    payee = Merchant(id=terms.pay_to, name="Arrival report API")
    chain = wallet.close_mandate(
        agent, wallet.open_mandate(user, agent, payee, 5), URL, terms, payee)
    for part in chain.split("~"):
        if part.count(".") == 2:
            show("AP2 signed token, body", jwt_body(part))
        elif part:
            show("AP2 disclosure", json.loads(base64url_decode(part)))


if __name__ == "__main__":
    asyncio.run(main())
