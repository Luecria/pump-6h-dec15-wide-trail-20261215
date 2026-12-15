import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / 'vendor')]

import makefun_bot
import strategy


if __name__ == '__main__':
    makefun_bot.run(strategy.on_batch, on_hello=strategy.on_hello, on_done=strategy.on_done)
