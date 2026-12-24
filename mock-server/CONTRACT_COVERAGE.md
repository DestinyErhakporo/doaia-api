# Contract coverage

Every response the OpenAPI file documents has at least one test that makes the mock produce it and
checks the status, the body and the documented headers against the contract.

This file is generated. Run `python scripts/contract_coverage.py` after the contract or the cases
change. A test fails if the file is out of date.

| Operation | Method and path | Documented codes | Covered |
| --- | --- | --- | --- |
| `listWorkflows` | `GET /v1/workflows` | 200, 400, 401, 429, 500, 503 | 6 of 6 |
| `createWorkflow` | `POST /v1/workflows` | 201, 400, 401, 413, 422, 429, 500, 503 | 8 of 8 |
| `getWorkflow` | `GET /v1/workflows/{workflow_id}` | 200, 401, 404, 429, 500, 503 | 6 of 6 |
| `updateWorkflow` | `PATCH /v1/workflows/{workflow_id}` | 200, 400, 401, 403, 404, 409, 413, 422, 429, 500, 503 | 11 of 11 |
| `archiveWorkflow` | `DELETE /v1/workflows/{workflow_id}` | 204, 401, 403, 404, 429, 500, 503 | 7 of 7 |
| `createRun` | `POST /v1/workflows/{workflow_id}/runs` | 200, 202, 400, 401, 404, 409, 413, 422, 429, 500, 503 | 11 of 11 |
| `listWorkflowRuns` | `GET /v1/workflows/{workflow_id}/runs` | 200, 400, 401, 404, 429, 500, 503 | 7 of 7 |
| `listRuns` | `GET /v1/runs` | 200, 400, 401, 429, 500, 503 | 6 of 6 |
| `getRun` | `GET /v1/runs/{run_id}` | 200, 401, 404, 429, 500, 503 | 6 of 6 |
| `getRunResults` | `GET /v1/runs/{run_id}/results` | 200, 401, 404, 409, 429, 500, 503 | 7 of 7 |
| `cancelRun` | `POST /v1/runs/{run_id}/cancel` | 202, 401, 404, 409, 429, 500, 503 | 7 of 7 |
| `retryRun` | `POST /v1/runs/{run_id}/retry` | 202, 401, 404, 409, 429, 500, 503 | 7 of 7 |

89 of 89 documented responses are covered by 104 cases.

Nothing is left out on purpose.
