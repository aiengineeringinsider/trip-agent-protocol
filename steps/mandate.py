"""Lab step 6: sign a mandate, then attack it. No network and no money."""
import textwrap

from ap2.sdk.generated.types.merchant import Merchant
from x402.schemas import PaymentRequirements

import wallet

URL = "http://127.0.0.1:8003/arrival-report/KAUS"
SELLER = "0x" + "1" * 40


def terms(amount="10000", pay_to=SELLER):
    return PaymentRequirements(
        scheme="exact", network=wallet.NETWORK, amount=amount, pay_to=pay_to,
        asset="0x036CbD53842c5426634e7929541eC2318f3dCF7e", max_timeout_seconds=60)


def main():
    user, agent = wallet.new_key("user"), wallet.new_key("agent")
    payee = Merchant(id=SELLER, name="Arrival report API")
    opened = wallet.open_mandate(user, agent, payee, budget_cents=5)
    chain = wallet.close_mandate(agent, opened, URL, terms(), payee)
    purse = wallet.Wallet(user)

    def show(label, problems):
        reason = textwrap.shorten("".join(problems[:1]), 66, placeholder=" ...")
        print(f"{label:22}", f"refused: {reason}" if problems else "allowed")

    show("the exact payment", purse.check(chain, URL, terms()))
    show("a higher price", purse.check(chain, URL, terms(amount="20000")))
    show("a different payee", purse.check(chain, URL, terms(pay_to="0x" + "2" * 40)))
    show("a different user", wallet.Wallet(wallet.new_key("user")).check(chain, URL, terms()))
    purse.spent_cents = 5
    show("budget already spent", purse.check(chain, URL, terms()))
    thief = wallet.new_key("thief")
    stolen = wallet.close_mandate(thief, opened, URL, terms(), payee)
    show("a stolen open mandate", wallet.Wallet(user).check(stolen, URL, terms()))


if __name__ == "__main__":
    main()
