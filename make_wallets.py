"""Create two Base Sepolia TEST wallets and two service tokens in .env."""
import secrets
from pathlib import Path

from dotenv import dotenv_values, set_key
from eth_account import Account

ENV = Path(__file__).parent / ".env"

if __name__ == "__main__":
    ENV.touch(mode=0o600)
    values = dotenv_values(ENV)
    if not values.get("BUYER_PRIVATE_KEY"):
        set_key(ENV, "BUYER_PRIVATE_KEY", "0x" + Account.create().key.hex().removeprefix("0x"))
    if not values.get("SELLER_ADDRESS"):
        set_key(ENV, "SELLER_ADDRESS", Account.create().address)
    for name in ("SERVICE_TOKEN", "HOTEL_AGENT_TOKEN"):
        if not values.get(name):
            set_key(ENV, name, secrets.token_urlsafe(32))
    buyer = Account.from_key(dotenv_values(ENV)["BUYER_PRIVATE_KEY"]).address
    print(f"Buyer address: {buyer}")
    print("Get free test USDC for this address at https://faucet.circle.com")
    print("Choose USDC and Base Sepolia. You do not need ETH.")
