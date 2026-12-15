"""Replay slot batches with delayed paper fills."""

import gzip
import json
import sys
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from strategy import create_strategy

SOL = 1_000_000_000
INITIAL_CASH = 10 * SOL
TX_FEE = 105_000
BPS = 10_000
AFTER_CURVE_FEE = 9_875
LATENCY_SLOTS = 2
KIT = 'u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815-kit'
DEFAULT_DIR = Path(__file__).resolve().parents[3] / 'kits' / KIT / KIT / 'dataset' / 'events'
RESERVES = ('virtual_token_reserves', 'virtual_quote_reserves',
            'real_token_reserves', 'real_quote_reserves')
FIELDS = ('event', 'mint', 'slot', 'is_buy', 'sol_amount', *RESERVES)


class FakeState:
    def __init__(self):
        self.hello = {
            'capital_lamports': str(INITIAL_CASH),
            'caps': {'max_open_positions': 5, 'max_order_bps_of_real_reserve': 100,
                     'max_orders_per_batch': 16},
            'fees': {'base_fee_lamports': '5000', 'priority_fee_lamports': '100000',
                     'curve_fee_bps': 125},
        }
        self.slot = -1
        self.cash = INITIAL_CASH
        self.curves = {}
        self.positions = {}
        self.pending = {}

    def pending_buys(self):
        for order_id in sorted(self.pending):
            order = self.pending[order_id].order
            if order['side'] == 'buy':
                yield order

    def free_cash_lamports(self):
        return self.cash - sum(int(order['quote_lamports']) for order in self.pending_buys())

    def tx_fee_lamports(self):
        return TX_FEE

    def max_buy_lamports(self, mint):
        curve = self.curves.get(mint)
        if curve is None or curve.complete:
            return 0
        return curve.real_quote_reserves * 100 // BPS

    def committed_position_count(self):
        return len(set(self.positions) | {order['mint'] for order in self.pending_buys()})

    def apply_events(self, events):
        for event in events:
            mint = event['mint']
            kind = event['event']
            if mint not in self.curves or kind == 'CreateEvent':
                self.curves[mint] = SimpleNamespace(
                    created_slot=int(event['slot']), trades=0, complete=False,
                    **dict.fromkeys(RESERVES, 0))
            curve = self.curves[mint]
            if kind == 'CompleteEvent':
                curve.complete = True
                continue
            for field in RESERVES:
                value = event.get(field, 0) if kind == 'CreateEvent' else event[field]
                setattr(curve, field, int(value))
            if kind == 'TradeEvent':
                curve.trades += 1

    def equity(self):
        total = self.cash
        for mint in sorted(self.positions):
            curve = self.curves[mint]
            if curve.virtual_token_reserves > 0:
                tokens = self.positions[mint].token_amount
                total += tokens * curve.virtual_quote_reserves // curve.virtual_token_reserves
        return total

    def settle(self, order):
        mint = order['mint']
        curve = self.curves.get(mint)
        if curve is None or curve.complete:
            return False
        vt, vq = curve.virtual_token_reserves, curve.virtual_quote_reserves
        if vt <= 0 or vq <= 0:
            return False
        holding = self.positions.get(mint)
        if order['side'] == 'buy':
            quote = int(order['quote_lamports'])
            effective = quote * AFTER_CURVE_FEE
            tokens = vt * effective // (vq * BPS + effective)
            if (quote > self.cash or quote > self.max_buy_lamports(mint)
                    or tokens <= 0 or tokens > curve.real_token_reserves
                    or (holding is None and len(self.positions) >= 5)):
                return False
            self.cash -= quote
            if holding is None:
                holding = self.positions[mint] = SimpleNamespace(token_amount=0, cost_lamports=0)
            holding.token_amount += tokens
            holding.cost_lamports += quote
            curve.virtual_token_reserves -= tokens
            curve.real_token_reserves -= tokens
            net_quote = effective // BPS
            curve.virtual_quote_reserves += net_quote
            curve.real_quote_reserves += net_quote
        else:
            tokens = int(order['token_amount'])
            gross = vq * tokens // (vt + tokens)
            if holding is None or tokens > holding.token_amount or gross > curve.real_quote_reserves:
                return False
            self.cash += gross * AFTER_CURVE_FEE // BPS
            holding.cost_lamports -= holding.cost_lamports * tokens // holding.token_amount
            holding.token_amount -= tokens
            if holding.token_amount == 0:
                del self.positions[mint]
            curve.virtual_token_reserves += tokens
            curve.real_token_reserves += tokens
            curve.virtual_quote_reserves -= gross
            curve.real_quote_reserves -= gross
        return True


def load_batches(directory):
    events = []
    for path in sorted(Path(directory).glob('part-*.ndjson.gz')):
        with gzip.open(path, 'rt', encoding='utf-8') as stream:
            for line in stream:
                record = json.loads(line)
                if record.get('event') in ('CreateEvent', 'TradeEvent', 'CompleteEvent'):
                    event = {key: record[key] for key in FIELDS if key in record}
                    event['slot'] = int(event['slot'])
                    events.append(event)
    if not events:
        raise SystemExit(f'No replay events found in {directory}')
    slot_key = itemgetter('slot')
    events.sort(key=slot_key)
    for slot, group in groupby(events, key=slot_key):
        yield slot, list(group)


def backtest(directory):
    state = FakeState()
    strategy = create_strategy()
    strategy.on_hello(state)
    bought, sold, traded = set(), set(), set()
    fills = rejected = sent = flattened = 0
    peak_equity = INITIAL_CASH
    max_drawdown = 0.0
    for seq, (slot, events) in enumerate(load_batches(directory)):
        state.slot = slot
        state.apply_events(events)
        for order_id in sorted(state.pending):
            pending = state.pending[order_id]
            if pending.decided_slot + LATENCY_SLOTS > slot:
                continue
            del state.pending[order_id]
            order = pending.order
            if not state.settle(order):
                rejected += 1
                continue
            mint = order['mint']
            if order['side'] == 'sell':
                sold.add(mint)
            elif int(order['quote_lamports']) >= 10_000_000:
                bought.add(mint)
            fills += 1
            traded.add(mint)

        orders = strategy.on_batch(state, {'seq': seq, 'slot': slot, 'events': events})
        if len(orders) > state.hello['caps']['max_orders_per_batch']:
            raise ValueError(f'Order cap exceeded at slot {slot}')
        for order in orders:
            sent += 1
            state.cash -= TX_FEE
            state.pending[sent] = SimpleNamespace(order=order, decided_slot=slot)
        equity = state.equity()
        peak_equity = max(peak_equity, equity)
        max_drawdown = max(max_drawdown, (peak_equity - equity) / peak_equity)

    rejected += len(state.pending)
    state.pending.clear()
    for mint in sorted(state.positions):
        holding = state.positions.pop(mint)
        curve = state.curves[mint]
        if curve.virtual_token_reserves > 0:
            state.cash += (holding.token_amount * curve.virtual_quote_reserves * AFTER_CURVE_FEE
                           // (curve.virtual_token_reserves * BPS))
        sold.add(mint)
        flattened += 1
    max_drawdown = max(max_drawdown, (peak_equity - state.cash) / peak_equity)
    strategy.on_done(state, {'final_equity_lamports': state.cash})
    pnl = state.cash - INITIAL_CASH
    print(f'Net PnL: {pnl / SOL:.9f} SOL ({pnl} lamports)')
    print(f'Round-trip coins: {len(bought & sold)}')
    print(f'Fills: {fills} (excluding {flattened} flattenings)')
    print(f'Distinct mints: {len(traded)}')
    print(f'Max drawdown: {max_drawdown:.6%}')
    print(f'Final equity: {state.cash / SOL:.9f} SOL ({state.cash} lamports)')
    print(f'Orders sent: {sent}, rejected/expired: {rejected}')


if __name__ == '__main__':
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR
    if not directory.is_dir():
        raise SystemExit(f'Dataset directory does not exist: {directory}')
    backtest(directory)
