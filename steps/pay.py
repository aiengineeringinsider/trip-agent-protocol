"""Lab step 7: buy one report with no model. Start arrival_api.py first."""
import asyncio

import wallet
from buyer import Buyer


async def main():
    terms = await wallet.quote("http://127.0.0.1:8003/arrival-report/KAUS")
    print("402 terms:", terms.scheme, terms.network, terms.amount, "to", terms.pay_to)
    buyer = Buyer(lambda question: input(f"\n>>> {question} [y/N] ") == "y")
    try:
        print("PAID:", await buyer.buy_arrival_report("KAUS"))
    except (RuntimeError, PermissionError) as error:
        print("REFUSED:", error)


if __name__ == "__main__":
    asyncio.run(main())
