"""Per-run test scenarios, read from the X-Mock-Scenario header.

They only work when the mock is started with test controls on. They are not part of the DOAIA API.

    fail-step=<step_id>   the run fails at that step with STEP_FAILED
    slow=<seconds>        the run takes that much longer, so a sync wait can run out
    timeout               the run fails with EXECUTION_TIMEOUT after 10 simulated minutes

Combine them with commas, for example: fail-step=tidy_welcome,slow=5
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import detail, invalid_request

HEADER = "x-mock-scenario"


@dataclass(frozen=True)
class Scenario:
    fail_step: str | None = None
    slow_seconds: float = 0.0
    timeout: bool = False


def _bad(message: str) -> Exception:
    return invalid_request(
        "The X-Mock-Scenario header is not valid.", [detail("X-Mock-Scenario", message)]
    )


def parse_scenario(header: str | None, step_ids: list[str]) -> Scenario:
    if not header or not header.strip():
        return Scenario()
    fail_step: str | None = None
    slow = 0.0
    timeout = False
    for token in header.split(","):
        name, _, value = token.strip().partition("=")
        if name == "timeout" and not value:
            timeout = True
        elif name == "fail-step" and value:
            if value not in step_ids:
                raise _bad(f"The workflow has no step called '{value}'.")
            fail_step = value
        elif name == "slow" and value:
            try:
                slow = float(value)
            except ValueError:
                raise _bad("slow needs a number of seconds.") from None
            if slow < 0:
                raise _bad("slow can't be negative.")
        else:
            raise _bad(
                f"Unknown scenario '{token.strip()}'. Use fail-step=<id>, slow=<seconds> or timeout."
            )
    return Scenario(fail_step=fail_step, slow_seconds=slow, timeout=timeout)
