# doaia

A Python client for the fictional DOAIA API. It only talks to the local mock server in this repository. No live DOAIA service exists, and this package isn't published anywhere.

Status: in progress. The client covers all 12 operations, retries the requests that are safe to repeat, waits for runs to finish and pages through lists. Tests run the SDK against the mock server, in process and over a real local connection. The docs come next.

## Try it

Start the mock server in one terminal:

```bash
python -m doaia_mock --port 8000
```

Then, in another:

```python
from doaia import DoaiaClient

client = DoaiaClient(api_key="local_test_key", base_url="http://127.0.0.1:8000")
run = client.runs.create("wf_trim_text", input={"text": "  hello  "}, mode="sync")
print(run.status)
print(client.runs.results(run.id).result)
```

Without a `base_url`, the client points at the placeholder host `https://api.example.com`, which doesn't exist.
