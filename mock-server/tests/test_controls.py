from doaia_mock.clock import FakeClock

from .helpers import call, error_code, make_api, onboarding


def test_controls_are_off_by_default() -> None:
    response = call(make_api(), "POST", "/__mock/reset")
    assert response.status == 404 and error_code(response) == "RESOURCE_NOT_FOUND"


def test_reset_restores_the_seed_data() -> None:
    api = make_api(enable_test_controls=True)
    call(api, "POST", "/v1/workflows", onboarding())
    assert call(api, "POST", "/__mock/reset").status == 200
    assert len(call(api, "GET", "/v1/workflows").body["data"]) == 3


def test_fake_clock_can_be_moved() -> None:
    clock = FakeClock()
    api = make_api(clock=clock, enable_test_controls=True)
    before = clock.now()
    response = call(api, "POST", "/__mock/clock/advance", {"seconds": 90})
    assert response.status == 200 and (clock.now() - before).total_seconds() == 90


def test_clock_advance_needs_a_valid_number() -> None:
    api = make_api(enable_test_controls=True)
    assert call(api, "POST", "/__mock/clock/advance", {"seconds": -1}).status == 400
    assert call(api, "POST", "/__mock/clock/advance", {}).status == 400


def test_timestamps_follow_the_clock() -> None:
    clock = FakeClock()
    api = make_api(clock=clock, enable_test_controls=True)
    first = call(api, "POST", "/v1/workflows", onboarding()).body
    call(api, "POST", "/__mock/clock/advance", {"seconds": 3600})
    updated = call(api, "PATCH", f"/v1/workflows/{first['id']}", {"name": "later"}).body
    assert first["created_at"] == "2026-01-02T00:00:00Z"
    assert (
        updated["updated_at"] == "2026-01-02T01:00:00Z"
        and updated["created_at"] == first["created_at"]
    )


def test_rate_limit_scenario_sends_the_documented_headers() -> None:
    api = make_api(enable_test_controls=True)
    assert call(api, "POST", "/__mock/scenario", {"kind": "rate-limit", "count": 2}).status == 200
    for _ in range(2):
        response = call(api, "GET", "/v1/workflows")
        assert response.status == 429 and error_code(response) == "RATE_LIMITED"
        assert response.headers["Retry-After"] == "1"
        assert {"X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset"} <= set(
            response.headers
        )
    assert call(api, "GET", "/v1/workflows").status == 200


def test_server_error_scenarios() -> None:
    api = make_api(enable_test_controls=True)
    call(api, "POST", "/__mock/scenario", {"kind": "server-error", "count": 1})
    call(api, "POST", "/__mock/scenario", {"kind": "unavailable", "count": 1})
    assert [call(api, "GET", "/v1/workflows").status for _ in range(3)] == [500, 503, 200]


def test_unknown_scenario_is_400() -> None:
    api = make_api(enable_test_controls=True)
    assert call(api, "POST", "/__mock/scenario", {"kind": "meteor", "count": 1}).status == 400


def test_arm_failures_works_without_http_controls() -> None:
    api = make_api()
    api.arm_failures("unavailable", 1)
    assert call(api, "GET", "/v1/workflows").status == 503
