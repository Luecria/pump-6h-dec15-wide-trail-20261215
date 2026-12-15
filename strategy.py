"""Wide-Trail Re-entry Sprint."""

MAX_AGE_SLOTS = 500
MAX_ENTRIES_PER_MINT = 2
MIN_TRADES = 10
CREATE_PRICE_MULTIPLIER = 1.04
MOMENTUM_MULTIPLIER = 1.03
MOMENTUM_LOOKBACK = 11
MIN_POINTS_ABOVE_BASE = 5
RANGE_LOOKBACK = 24
MAX_RANGE_RATIO = 0.42
HISTORY_LIMIT = 64
TAPE_LIMIT = 64
FLOW_WINDOW_SLOTS = 12
MIN_BUYS = 4
MIN_NET_BUY_LAMPORTS = 18_000_000_000
BUY_LAMPORTS = 130_000_000
MIN_BUY_LAMPORTS = 10_000_000
RESERVE_CAP_BPS = 100
CASH_BUFFER_LAMPORTS = 600_000_000
MAX_OPEN_POSITIONS = 5
TAKE_PROFIT_MULTIPLIER = 1.40
STOP_LOSS_MULTIPLIER = 0.87
TRAILING_STOP_MULTIPLIER = 0.88
MAX_HELD_BATCHES = 60
SLIPPAGE_BPS = 500
BPS = 10_000


def _price(quote, tokens):
    tokens = int(tokens)
    return int(quote) / tokens if tokens else 0.0


class Strategy:
    def __init__(self):
        self.on_hello(None)

    def on_hello(self, state, hello=None):
        self.created_slots = {}
        self.create_prices = {}
        self.history = {}
        self.tape = {}
        self.entry_counts = {}
        self.peaks = {}
        self.held_batches = {}

    def on_done(self, state, done=None):
        pass

    def _record(self, events):
        touched = set()
        for event in events:
            mint = event['mint']
            if event['event'] not in ('CreateEvent', 'TradeEvent'):
                continue
            price = _price(event['virtual_quote_reserves'], event['virtual_token_reserves'])
            slot = int(event['slot'])
            if event['event'] == 'CreateEvent':
                self.created_slots[mint] = slot
                self.create_prices[mint] = price
            else:
                touched.add(mint)
                history = self.history.setdefault(mint, [])
                history.append(price)
                del history[:-HISTORY_LIMIT]
                tape = self.tape.setdefault(mint, [])
                tape.append((slot, event['is_buy'], int(event['sol_amount'])))
                del tape[:-TAPE_LIMIT]
        return touched

    def _signal(self, mint, curve, slot):
        price = _price(curve.virtual_quote_reserves, curve.virtual_token_reserves)
        history = self.history.get(mint, [])
        create_price = self.create_prices.get(mint) or (history[0] if history else 0)
        if price <= 0 or create_price <= 0 or len(history) < MOMENTUM_LOOKBACK:
            return False
        baseline = history[-MOMENTUM_LOOKBACK]
        if (price < CREATE_PRICE_MULTIPLIER * create_price
                or price < MOMENTUM_MULTIPLIER * baseline
                or sum(point > baseline for point in history[-10:]) < MIN_POINTS_ABOVE_BASE):
            return False
        window = history[-RANGE_LOOKBACK:]
        if (max(window) - min(window)) / price > MAX_RANGE_RATIO:
            return False
        tape = [trade for trade in self.tape.get(mint, []) if trade[0] > slot - FLOW_WINDOW_SLOTS]
        return (bool(tape) and tape[-1][1]
                and sum(buy for _, buy, _ in tape) >= MIN_BUYS
                and sum(amount if buy else -amount for _, buy, amount in tape) >= MIN_NET_BUY_LAMPORTS)

    def on_batch(self, state, batch):
        touched = self._record(batch['events'])
        pending_buys, pending_sells = set(), set()
        for order_id in sorted(state.pending):
            order = state.pending[order_id].order
            if order['side'] == 'buy':
                pending_buys.add(order['mint'])
            elif order['side'] == 'sell':
                pending_sells.add(order['mint'])
        for tracking in (self.held_batches, self.peaks):
            for mint in sorted(tracking.keys() - state.positions.keys()):
                del tracking[mint]

        orders = []
        caps = state.hello['caps']
        order_cap = int(caps['max_orders_per_batch'])
        for mint in sorted(state.positions):
            holding = state.positions[mint]
            if holding.token_amount <= 0:
                continue
            held = self.held_batches.get(mint, 0) + 1
            self.held_batches[mint] = held
            curve = state.curves.get(mint)
            if curve is None:
                continue
            price = _price(curve.virtual_quote_reserves, curve.virtual_token_reserves)
            entry = holding.cost_lamports / holding.token_amount
            peak = max(self.peaks.get(mint) or price, price)
            self.peaks[mint] = peak
            if curve.complete or mint in pending_sells or price <= 0 or len(orders) >= order_cap:
                continue
            if (price >= TAKE_PROFIT_MULTIPLIER * entry or price <= STOP_LOSS_MULTIPLIER * entry
                    or price <= TRAILING_STOP_MULTIPLIER * peak or held >= MAX_HELD_BATCHES):
                orders.append({'side': 'sell', 'mint': mint, 'token_amount': holding.token_amount,
                               'max_slippage_bps': SLIPPAGE_BPS})

        tx_fee = state.tx_fee_lamports()
        free_cash = state.free_cash_lamports() - len(orders) * tx_fee
        committed = state.committed_position_count()
        position_cap = min(MAX_OPEN_POSITIONS, int(caps['max_open_positions']))
        for mint in sorted(touched):
            if len(orders) >= order_cap or committed >= position_cap:
                break
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            created = self.created_slots.get(mint)
            if created is None or state.slot - created > MAX_AGE_SLOTS:
                continue
            if (self.entry_counts.get(mint, 0) >= MAX_ENTRIES_PER_MINT or mint in state.positions
                    or mint in pending_buys or mint in pending_sells or curve.trades < MIN_TRADES):
                continue
            if not self._signal(mint, curve, state.slot):
                continue
            amount = min(BUY_LAMPORTS, int(state.max_buy_lamports(mint)),
                         curve.real_quote_reserves * RESERVE_CAP_BPS // BPS)
            if amount < MIN_BUY_LAMPORTS or free_cash - amount - tx_fee < CASH_BUFFER_LAMPORTS:
                continue
            orders.append({'side': 'buy', 'mint': mint, 'quote_lamports': amount,
                           'max_slippage_bps': SLIPPAGE_BPS})
            self.entry_counts[mint] = self.entry_counts.get(mint, 0) + 1
            committed += 1
            free_cash -= amount + tx_fee
        return orders


def create_strategy():
    return Strategy()


_strategy = create_strategy()


def on_hello(state, hello=None):
    return _strategy.on_hello(state, hello)


def on_batch(state, batch):
    return _strategy.on_batch(state, batch)


def on_done(state, done=None):
    return _strategy.on_done(state, done)
