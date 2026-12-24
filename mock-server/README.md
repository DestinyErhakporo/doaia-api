# doaia-mock

A local mock of the fictional DOAIA API. It follows the v1 contract in `openapi/openapi.yaml`, so the Python SDK has something real to talk to. It's a test tool, not a service: it keeps everything in memory, calls nothing outside your machine, and forgets its state when it stops. It isn't published anywhere.

## Status

All 12 endpoints work: workflows (list, create, get, update, archive) and runs (start, list, get, results, cancel, retry).

## Run it

```bash
pip install -e mock-server
python -m doaia_mock --port 8000
```

It listens on 127.0.0.1 only. The local test token is `local_test_key`. Any other token, or none, gets a 401.

## How runs behave

Nothing runs for real, and nothing waits. When a run is created the mock works out what every step would produce and how long it would take, then answers every later request from the clock.

| Time since the run was created | Status |
| --- | --- |
| under 1 second | `queued` |
| then 1 second per step | `running` |
| after the last step | `succeeded`, or `failed` if a step failed |

Simulated AI text always starts with `[mock]`. A step that reads an optional input field that wasn't sent fails with `STEP_FAILED`.

A synchronous run doesn't actually wait. The mock decides whether the run fits inside the wait, answers 200 or 202, and treats that one run as having moved forward by that much time. The shared clock stays where it is.

Cancelling takes effect one second after the request. If the run would have finished before then, it finishes normally. A run can be retried once, and only while it is `failed`.

Runs, results and idempotency keys follow the retention rules in the contract: 30 days for runs and results, 24 hours for keys, measured on the mock's clock.

## Test controls

These exist only for testing and are not part of the DOAIA API. They are off unless you start the mock with `--test-controls`.

- `POST /__mock/reset` clears everything and restores the three predefined workflows.
- `POST /__mock/clock/advance` with `{"seconds": 60}` moves a fake clock forward. Start the mock with `--fake-clock` to use this.
- `POST /__mock/scenario` with `{"kind": "rate-limit", "count": 2}` makes the next two requests fail. The kinds are `rate-limit`, `server-error` and `unavailable`. The rate-limit numbers are test values, not real limits. The kind `idempotency-in-progress` makes the next run request that carries an `Idempotency-Key` answer as if the first request were still being processed.
- The `X-Mock-Scenario` header on a request that starts or retries a run shapes that run. Use `fail-step=<step_id>`, `slow=<seconds>` or `timeout`, and combine them with commas.

## Contract tests

`tests/contract/` checks the mock against `openapi/openapi.yaml`. There is a case for every response the contract documents. Each case makes the mock produce that response, then checks the status code, the body against the schema and the documented headers. `CONTRACT_COVERAGE.md` lists what is covered.

That file is generated. Run `python scripts/contract_coverage.py` after the contract or the cases change. A test fails if the file is out of date.

These tests show that the mock follows the contract. They say nothing about how a real DOAIA service would behave, because there isn't one.

## How it's built

All the behavior lives in `MockApi`, which takes a plain request and returns a plain response. It doesn't know about any web framework, so the tests call it directly. `app.py` is a thin FastAPI layer that passes real HTTP requests to it.

Time comes from a clock the mock is given. Tests use a fake clock they move by hand, so nothing waits on real time.

## Open questions

C6: the contract doesn't say what happens when a run's result is over 1 MB, so the mock doesn't simulate it.
