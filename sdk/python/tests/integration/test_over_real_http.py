"""The SDK against the mock server running as a real process, over a real local connection.

These are the only tests that open a socket. They use the real clock, so the run in the last test
takes about three seconds. They exist to catch what the in-process tests can't: the web layer,
real headers and a real connection.
"""

import socket
import subprocess
import sys
import time
from collections.abc import Iterator

import httpx
import pytest

from doaia import (
    AuthenticationError,
    DoaiaClient,
    DoaiaConnectionError,
    NotFoundError,
    RunWithResult,
    ai_generate,
    data_transform,
    ref,
)

KEY = "local_test_key"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def mock_url() -> Iterator[str]:
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    process = subprocess.Popen(
        [sys.executable, "-m", "doaia_mock", "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 20
        while True:
            if process.poll() is not None:
                pytest.fail(f"The mock server exited early with code {process.returncode}.")
            try:
                httpx.get(url, timeout=1.0)  # any answer, even a 401, means it is up
                break
            except httpx.TransportError:
                if time.monotonic() > deadline:
                    pytest.fail("The mock server did not start within 20 seconds.")
                time.sleep(0.2)
        yield url
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@pytest.fixture
def client(mock_url: str) -> Iterator[DoaiaClient]:
    with DoaiaClient(KEY, base_url=mock_url) as connected:
        yield connected


def test_a_sync_run_of_a_predefined_workflow(client: DoaiaClient) -> None:
    run = client.runs.create("wf_trim_text", input={"text": "  hello  "}, mode="sync")
    assert isinstance(run, RunWithResult) and run.status == "succeeded"
    assert run.result == {"text": "hello"}
    assert client.runs.results(run.id).result == {"text": "hello"}


def test_a_custom_workflow_from_creation_to_archive(client: DoaiaClient) -> None:
    workflow = client.workflows.create(
        name="Shout it",
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
        steps=[
            ai_generate("draft", prompt=ref("input.text")),
            data_transform("loud", value=ref("steps.draft.output.text"), operation="uppercase"),
        ],
        outputs={"shout": ref("steps.loud.output.value")},
    )
    run = client.runs.create(workflow.id, input={"text": "hi"}, mode="sync")
    assert isinstance(run, RunWithResult) and run.result == {"shout": "[MOCK] HI"}
    client.workflows.archive(workflow.id)
    assert client.workflows.get(workflow.id).status == "archived"


def test_errors_arrive_as_the_right_exceptions(mock_url: str) -> None:
    with (
        DoaiaClient("not-the-key", base_url=mock_url) as stranger,
        pytest.raises(AuthenticationError),
    ):
        stranger.workflows.list()
    with DoaiaClient(KEY, base_url=mock_url) as client, pytest.raises(NotFoundError) as caught:
        client.runs.get("run_missing")
    assert caught.value.status == 404 and (caught.value.request_id or "").startswith("req_")


def test_a_server_that_is_not_there_is_a_connection_error() -> None:
    nobody_home = f"http://127.0.0.1:{free_port()}"
    with (
        DoaiaClient(KEY, base_url=nobody_home, max_retries=0) as client,
        pytest.raises(DoaiaConnectionError),
    ):
        client.workflows.list()


def test_an_async_run_finishes_on_the_real_clock(client: DoaiaClient) -> None:
    run = client.runs.create("wf_trim_text", input={"text": " wait for me "})
    assert run.status == "queued"
    finished = client.runs.wait(run.id, timeout=30, poll_interval=0.5)
    assert finished.status == "succeeded" and finished.completed_at is not None
    assert (finished.completed_at - finished.created_at).total_seconds() >= 1
    assert client.runs.results(run.id).result == {"text": "wait for me"}
