"""Clean Pump.fun 6H paper bot: momentum entries, fast exits, rotate for round trips.

Deterministic. Buys a fresh coin only after real trades lift its curve price
>=4% above first sight; sells all at +25%, -18%, or after 500 slots.
Stake 0.04 SOL, at most 5 open, to clear >=20 round trips of >=0.01 SOL.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot

STAKE = 40_000_000
first_price = {}
bought_slot = {}
done_mints = set()


def price(curve):
    if curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def on_batch(state, batch):
    caps = state.hello["caps"]
    orders = []
    slot = batch["slot"]
    # exits first
    pending_sells = {p.order["mint"] for p in state.pending.values() if p.order["side"] == "sell"}
    for mint in sorted(state.positions):
        if mint in pending_sells:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        holding = state.positions[mint]
        if holding.token_amount <= 0 or holding.cost_lamports <= 0:
            continue
        p = price(curve)
        if p is None:
            continue
        value = p * holding.token_amount
        age = slot - bought_slot.get(mint, slot)
        if value >= holding.cost_lamports * 1.25 or value <= holding.cost_lamports * 0.82 or age >= 500:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount, "max_slippage_bps": 10000})
            done_mints.add(mint)
    # entries
    slots = caps["max_open_positions"] - state.committed_position_count()
    free = state.free_cash_lamports()
    tx = state.tx_fee_lamports()
    for e in batch["events"]:
        mint = e["mint"]
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        p = price(curve)
        if p is None:
            continue
        if mint not in first_price:
            first_price[mint] = p
            continue
        if mint in done_mints or mint in state.positions or mint in bought_slot:
            continue
        if curve.trades < 3 or p < first_price[mint] * 1.04:
            continue
        if slots <= 0 or len(orders) >= caps["max_orders_per_batch"]:
            break
        cap = state.max_buy_lamports(mint)
        amount = min(STAKE, cap)
        if amount < 10_000_000 or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": 10000})
        bought_slot[mint] = slot
        free -= amount + tx
        slots -= 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
