"""Layer 5, buyer: a wallet that pays only against a valid AP2 mandate.

The model never sees a key. It can ask for a report. The user signs an open
mandate (budget and payee), the agent closes it for one payment, and the
wallet checks the full chain before it signs the x402 payment.
"""
import hashlib
import json
import os
import time
import warnings

import httpx
from ap2.sdk.constraints import MandateContext
from ap2.sdk.generated.open_payment_mandate import (
    AgentRecurrence, AllowedPayees, AmountRange, Budget, OpenPaymentMandate)
from ap2.sdk.generated.payment_mandate import PaymentMandate
from ap2.sdk.generated.types.amount import Amount
from ap2.sdk.generated.types.merchant import Merchant
from ap2.sdk.generated.types.payment_instrument import PaymentInstrument
from ap2.sdk.mandate import MandateClient
from ap2.sdk.payment_mandate_chain import PaymentMandateChain
from cryptography.hazmat.primitives.asymmetric import ec
from dotenv import load_dotenv
from eth_account import Account
from jwcrypto.jwk import JWK
from x402 import x402Client
from x402.http.clients.httpx import x402HttpxClient
from x402.http.utils import (
    decode_payment_required_header, decode_payment_response_header)
from x402.mechanisms.evm.exact import register_exact_evm_client
from x402.mechanisms.evm.signers import EthAccountSigner

load_dotenv()
NETWORK = "eip155:84532"
MANDATES = MandateClient()


# AP2 uses a budget together with a repeat rule. This version of the SDK cannot
# write its own enum to JSON, so we pass plain text and hide the type warning.
warnings.filterwarnings("ignore", "Pydantic serializer warnings")
REPEAT = AgentRecurrence.model_construct(frequency="ON_DEMAND", max_occurrences=5)


def new_key(name):
    key = json.loads(JWK.from_pyca(ec.generate_private_key(ec.SECP256R1())).export())
    return JWK(**{**key, "kid": name})


async def quote(url):
    """Ask for the resource without paying. Return the x402 terms."""
    async with httpx.AsyncClient(timeout=60) as http:
        reply = await http.get(url)
    if reply.status_code != 402:
        raise RuntimeError(f"expected 402, got {reply.status_code}")
    offer = decode_payment_required_header(reply.headers["PAYMENT-REQUIRED"])
    return next(o for o in offer.accepts if o.network == NETWORK)


def cents(terms):
    """USDC has 6 decimals. Round up, so a limit is never too generous."""
    return -(-int(terms.amount) // 10_000)


def payment_id(url, terms):
    text = f"{url}|{terms.network}|{terms.asset}|{terms.pay_to}|{terms.amount}"
    return hashlib.sha256(text.encode()).hexdigest()


def open_mandate(user_key, agent_key, payee, budget_cents, seconds=900):
    """The user signs this once: who can be paid, and how much in total."""
    now = int(time.time())
    return MANDATES.create(issuer_key=user_key, payloads=[OpenPaymentMandate(
        constraints=[AllowedPayees(allowed=[payee]),
                     AmountRange(currency="USD", min=0, max=budget_cents),
                     Budget(currency="USD", max=budget_cents / 100),
                     REPEAT],
        cnf={"jwk": json.loads(agent_key.export_public())},
        iat=now, exp=now + seconds)])


def close_mandate(agent_key, opened, url, terms, payee):
    """The agent signs this for one exact payment."""
    now, deal = int(time.time()), payment_id(url, terms)
    return MANDATES.present(
        holder_key=agent_key, mandate_token=opened, nonce=deal, aud="wallet",
        payloads=[PaymentMandate(
            transaction_id=deal, payee=payee,
            payment_amount=Amount(amount=cents(terms), currency="USD"),
            payment_instrument=PaymentInstrument(id="usdc-base-sepolia", type="x402"),
            iat=now, exp=now + 300)])


class Wallet:
    def __init__(self, user_public_key):
        self.user_public_key = user_public_key
        self.spent_cents, self.payments, self.used = 0, 0, set()
        self.account = Account.from_key(os.environ["BUYER_PRIVATE_KEY"])

    def check(self, chain, url, terms):
        """Return a list of problems. An empty list means we may pay."""
        deal = payment_id(url, terms)
        digest = hashlib.sha256(chain.encode()).hexdigest()
        if digest in self.used:
            return ["this mandate was already used"]
        try:
            claims = MANDATES.verify(
                token=chain, key_or_provider=lambda _: self.user_public_key,
                expected_aud="wallet", expected_nonce=deal)
        except Exception as error:               # any doubt means no payment
            return [f"mandate is not valid: {error}"]
        parsed = PaymentMandateChain.parse(claims)
        problems = parsed.verify(
            expected_transaction_id=deal,
            mandate_context=MandateContext(total_amount=self.spent_cents,
                                           total_uses=self.payments))
        closed = parsed.closed_mandate
        if closed.payee.id != terms.pay_to:
            problems.append("the mandate names a different payee")
        if closed.payment_amount.amount != cents(terms):
            problems.append("the mandate names a different amount")
        return problems

    async def pay(self, chain, url, terms):
        if problems := self.check(chain, url, terms):
            raise PermissionError("; ".join(problems))
        self.used.add(hashlib.sha256(chain.encode()).hexdigest())
        client = x402Client()
        register_exact_evm_client(client, EthAccountSigner(self.account),
                                  networks=NETWORK)
        client.set_spend_controls(
            {"max_amount_per_payment": f"${cents(terms) / 100:.2f}"})
        client.register_policy(lambda _, offers: [
            o for o in offers if o.pay_to == terms.pay_to
            and o.get_amount() == terms.amount])
        async with x402HttpxClient(client, timeout=120) as http:
            reply = await http.get(url)
        if reply.status_code == 402:
            reason = decode_payment_required_header(
                reply.headers["PAYMENT-REQUIRED"]).error
            raise RuntimeError(f"the payment was refused: {reason}")
        reply.raise_for_status()
        receipt = decode_payment_response_header(reply.headers["PAYMENT-RESPONSE"])
        self.spent_cents += cents(terms)
        self.payments += 1
        return reply.json(), receipt.transaction
