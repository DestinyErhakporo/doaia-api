# doaia-mock

A local mock of the fictional DOAIA API. It follows the v1 contract in `openapi/openapi.yaml`, so the Python SDK has something real to talk to. It's a test tool, not a service: it keeps everything in memory, calls nothing outside your machine, and forgets its state when it stops. It isn't published anywhere.

## Status

The workflow endpoints work: list, create, get, update and archive. The run endpoints are the next phase, so `/v1/runs` paths answer 404 for now.

## Run it

```bash
pip install -e mock-server
python -m doaia_mock --port 8000
```

It listens on 127.0.0.1 only. The local test token is `local_test_key`. Any other token, or none, gets a 401.

## How it's built

All the behavior lives in `MockApi`, which takes a plain request and returns a plain response. It doesn't know about any web framework, so the tests call it directly. `app.py` is a thin FastAPI layer that passes real HTTP requests to it.

Time comes from a clock that the mock is given. Tests use a fake clock they move by hand, so nothing waits on real time.

## Test controls

These exist only for testing and are not part of the DOAIA API. They are off unless you start the mock with `--test-controls`.

- `POST /__mock/reset` clears everything and restores the three predefined workflows.
- `POST /__mock/clock/advance` with `{"seconds": 60}` moves a fake clock forward. Start the mock with `--fake-clock` to use this.
- `POST /__mock/scenario` with `{"kind": "rate-limit", "count": 2}` makes the next two requests fail. The kinds are `rate-limit`, `server-error` and `unavailable`. The rate-limit numbers are test values, not real limits.

## Open questions

C12: the contract doesn't say which status a `name` or `description` over its length limit gets. The mock returns 422, because the content failed validation. This needs a decision, and then a line in the contract.
