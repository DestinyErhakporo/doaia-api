# doaia-mock

A local mock server for the fictional DOAIA API. It follows the v1 contract in `openapi/openapi.yaml` so the Python SDK has something to talk to.

It keeps everything in memory, calls nothing outside your machine, and forgets its state when it stops. It is a test tool, not a service, and it is not published anywhere.

Status: skeleton. The server arrives in the next phases.
