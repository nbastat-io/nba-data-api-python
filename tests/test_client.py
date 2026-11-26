from __future__ import annotations

import datetime as dt

import httpx
import pytest

from nbastat import (
    APIConnectionError,
    AuthenticationError,
    Game,
    GameBoxscore,
    InvalidRequestError,
    MissingTokenError,
    NBAStat,
    NotFoundError,
    RateLimitError,
    ServerError,
    Team,
)

from .conftest import error, meta, ok

TEAM = {"id": 14, "name": "Lakers", "full_name": "Los Angeles Lakers", "alias": "LAL", "conference": "West"}
GAME = {"id": 501, "away_team_id": 2, "home_team_id": 14, "status": "Final", "away_score": 101,
        "home_score": 110, "game_date": "2026-11-25", "home_team_alias": "LAL"}


def test_sends_bearer_token_and_user_agent(client, recorder):
    recorder.handler = lambda request: ok([TEAM])
    client.teams.list()
    request = recorder.requests[0]
    assert str(request.url) == "https://nbastat.io/api/v1/teams"
    assert request.headers["Authorization"] == "Bearer test-token"
    assert request.headers["User-Agent"].startswith("nbastat-python/")


def test_token_from_environment(monkeypatch):
    monkeypatch.setenv("NBASTAT_API_TOKEN", "env-token")
    monkeypatch.setenv("NBASTAT_BASE_URL", "http://localhost:8081/api/v1/")
    client = NBAStat()
    assert client._headers["Authorization"] == "Bearer env-token"
    assert client.base_url == "http://localhost:8081/api/v1"


def test_missing_token(monkeypatch):
    monkeypatch.delenv("NBASTAT_API_TOKEN", raising=False)
    with pytest.raises(MissingTokenError):
        NBAStat()


def test_parses_models_and_keeps_unknown_fields(client, recorder):
    recorder.handler = lambda request: ok([{**TEAM, "new_field": 1}])
    [team] = client.teams.list()
    assert isinstance(team, Team)
    assert team.alias == "LAL" and team.conference == "West"
    assert team.raw["new_field"] == 1
    assert not hasattr(team, "new_field")


def test_missing_fields_are_none(client, recorder):
    recorder.handler = lambda request: ok({"id": 1, "name": "Heat"})
    team = client.teams.get(1)
    assert team.full_name is None


def test_query_drops_none_and_formats_dates(client, recorder):
    recorder.handler = lambda request: ok([GAME], meta())
    client.games.list(date_from=dt.date(2026, 11, 1), date_to=dt.datetime(2026, 11, 30, 12), status="Final")
    params = dict(recorder.requests[0].url.params)
    assert params == {"date_from": "2026-11-01", "date_to": "2026-11-30", "status": "Final"}


def test_nested_models(client, recorder):
    recorder.handler = lambda request: ok({"game": GAME, "players": [
        {"game_id": 501, "player_id": 7, "team_id": 14, "starter": 1, "played": 1, "points": 31},
    ]})
    box = client.games.boxscore(501)
    assert isinstance(box, GameBoxscore) and isinstance(box.game, Game)
    assert box.players[0].points == 31
    assert str(recorder.requests[0].url).endswith("/games/501/boxscore")


def test_pagination_walks_every_page(client, recorder):
    def handler(request):
        page = int(request.url.params.get("page", 1))
        return ok([{**GAME, "id": page}], meta(page=page, total_pages=3, per_page=1))

    recorder.handler = handler
    first = client.games.list(team_id=14, per_page=1)
    assert first.has_next and len(first) == 1 and first.total == 3
    assert [game.id for game in first.iter_all()] == [1, 2, 3]
    assert [dict(r.url.params) for r in recorder.requests[1:]] == [
        {"team_id": "14", "per_page": "1", "page": "2"},
        {"team_id": "14", "per_page": "1", "page": "3"},
    ]


@pytest.mark.parametrize("status,code,cls", [
    (401, "invalid_token", AuthenticationError),
    (404, "game_not_found", NotFoundError),
    (422, "invalid_date", InvalidRequestError),
    (429, "rate_limit_exceeded", RateLimitError),
    (500, "server_error", ServerError),
])
def test_error_mapping(client, recorder, status, code, cls):
    client.max_retries = 0
    recorder.handler = lambda request: error(status, code, "bad", details={"parameter": "date_from"})
    with pytest.raises(cls) as raised:
        client.games.get(1)
    assert raised.value.status_code == status
    assert raised.value.code == code
    assert raised.value.request_id == "req-1"
    assert raised.value.details == {"parameter": "date_from"}


def test_non_json_error_body(client, recorder):
    client.max_retries = 0
    recorder.handler = lambda request: httpx.Response(502, text="<html>Bad gateway</html>")
    with pytest.raises(ServerError) as raised:
        client.teams.list()
    assert raised.value.code == "http_error"


def test_retries_short_rate_limit_then_succeeds(client, recorder):
    waits = []
    client._sleep = waits.append
    responses = iter([error(429, "rate_limit_exceeded", headers={"Retry-After": "3"}), ok([TEAM])])
    recorder.handler = lambda request: next(responses)
    assert client.teams.list()[0].id == 14
    assert waits == [3]


def test_long_rate_limit_is_raised_without_waiting(client, recorder):
    waits = []
    client._sleep = waits.append
    recorder.handler = lambda request: error(429, "rate_limit_exceeded", headers={"Retry-After": "1800"})
    with pytest.raises(RateLimitError) as raised:
        client.teams.list()
    assert raised.value.retry_after == 1800
    assert waits == [] and len(recorder.requests) == 1


def test_retries_server_errors_up_to_the_limit(client, recorder):
    recorder.handler = lambda request: error(503, "unavailable")
    with pytest.raises(ServerError):
        client.teams.list()
    assert len(recorder.requests) == 3


def test_does_not_retry_client_errors(client, recorder):
    recorder.handler = lambda request: error(404, "team_not_found")
    with pytest.raises(NotFoundError):
        client.teams.get(99)
    assert len(recorder.requests) == 1


def test_connection_errors(client, recorder):
    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    recorder.handler = handler
    with pytest.raises(APIConnectionError):
        client.teams.list()
    assert len(recorder.requests) == 3


def test_rate_limit_headers(client, recorder):
    recorder.handler = lambda request: ok([TEAM], headers={
        "RateLimit-Limit": "1000", "RateLimit-Remaining": "998", "RateLimit-Reset": "3500",
    })
    client.teams.list()
    assert (client.rate_limit.limit, client.rate_limit.remaining, client.rate_limit.reset_seconds) == (1000, 998, 3500)
