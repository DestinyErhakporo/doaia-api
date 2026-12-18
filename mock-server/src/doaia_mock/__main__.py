"""Run the mock on your own machine: python -m doaia_mock --port 8000"""

from __future__ import annotations

import argparse

from .api import MockApi
from .clock import Clock, FakeClock, SystemClock


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m doaia_mock",
        description="Local mock of the fictional DOAIA API. It listens on 127.0.0.1 only.",
    )
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (default 8000).")
    parser.add_argument(
        "--test-controls",
        action="store_true",
        help="Enable the /__mock/ test endpoints. They are not part of the DOAIA API.",
    )
    parser.add_argument(
        "--fake-clock",
        action="store_true",
        help="Use a clock that only moves when asked, through the test controls.",
    )
    args = parser.parse_args(argv)

    import uvicorn

    from .app import create_app

    clock: Clock = FakeClock() if args.fake_clock else SystemClock()
    api = MockApi(clock=clock, enable_test_controls=args.test_controls)
    uvicorn.run(create_app(api), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
