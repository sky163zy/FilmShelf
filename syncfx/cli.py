"""macOS subprocess entry point. stdout is a stream of UTF-8 JSON events."""
import json
import signal
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syncfx.engine import sync


def emit(event):
    print(json.dumps(event, separators=(',',':')), flush=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--check']:
        from syncfx.parser import SECTIONS
        emit(dict(sections=len(SECTIONS)))
    elif len(sys.argv) == 3 and sys.argv[2] in ('cover','all'):
        stopped = False
        def cancel(*args):
            global stopped
            stopped = True
        signal.signal(signal.SIGTERM, cancel)
        emit(sync(Path(sys.argv[1]), emit, lambda:stopped, sys.argv[2]=='all'))
    else:
        sys.exit(2)
