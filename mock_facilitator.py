"""A MOCK payment service for tests. No blockchain, and no money moves.

It checks what a real facilitator checks before it settles: network, token,
payee, amount, time window, nonce, and the payer's real signature. It cannot
check the balance. Each receipt starts with MOCK, so nobody takes it for a payment.
"""
import time

from eth_account import Account
from eth_account.messages import encode_typed_data
from x402.mechanisms.evm.types import ExactEIP3009Payload
from x402.schemas import (
    SettleResponse, SupportedKind, SupportedResponse, VerifyResponse)

UINT = ("value", "validAfter", "validBefore")
FIELDS = [{"name": n, "type": t} for n, t in [
    ("from", "address"), ("to", "address"), ("value", "uint256"),
    ("validAfter", "uint256"), ("validBefore", "uint256"), ("nonce", "bytes32")]]


class MockFacilitator:
    def __init__(self, network):
        self.network, self.used = network, set()

    def get_supported(self):
        return SupportedResponse(kinds=[SupportedKind(
            x402_version=2, scheme="exact", network=self.network)])

    def problem(self, payload, terms):
        signed = ExactEIP3009Payload.from_dict(payload.payload)
        message = signed.to_dict()["authorization"]
        if (terms.network, payload.accepted.network) != (self.network, self.network):
            return "mock_wrong_network"
        if message["to"].lower() != terms.pay_to.lower():
            return "mock_wrong_payee"
        if int(message["value"]) != int(terms.amount):
            return "mock_wrong_amount"
        if not int(message["validAfter"]) <= time.time() < int(message["validBefore"]):
            return "mock_wrong_time"
        if (message["from"], message["nonce"]) in self.used:
            return "mock_nonce_already_used"
        domain = {"name": terms.extra["name"], "version": terms.extra["version"],
                  "chainId": int(terms.network.split(":")[1]),
                  "verifyingContract": terms.asset}
        typed = encode_typed_data(
            domain, {"TransferWithAuthorization": FIELDS},
            {**message, **{key: int(message[key]) for key in UINT}})
        if Account.recover_message(typed, signature=signed.signature) != message["from"]:
            return "mock_bad_signature"
        return None

    async def verify(self, payload, terms):
        reason = self.problem(payload, terms)
        return VerifyResponse(is_valid=reason is None, invalid_reason=reason,
                              payer=payload.payload["authorization"]["from"])

    async def settle(self, payload, terms):
        reason = self.problem(payload, terms)
        message = payload.payload["authorization"]
        if reason is None:
            self.used.add((message["from"], message["nonce"]))
        return SettleResponse(
            success=reason is None, error_reason=reason, network=terms.network,
            payer=message["from"],
            transaction="" if reason else f"MOCK-{message['nonce'][2:18]}")
