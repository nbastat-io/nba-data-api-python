from __future__ import annotations

import datetime as dt
import os
import random
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Type, TypeVar, Union

import httpx

from ._model import Model
from ._version import __version__
from .errors import APIConnectionError, MissingTokenError, RateLimitError, error_for_status
from .models import (
    API_SPEC_VERSION,
    DraftKingsSlate,
    DraftKingsSlateSalaries,
    Game,
    GameBoxscore,
    GameInjuries,
    GameLineup,
    Injury,
    Pagination,
    Player,
    PlayerGameLogEntry,
    PlayerMovement,
    Team,
    TeamGameLogEntry,
)
from .pagination import Page

DEFAULT_BASE_URL = "https://nbastat.io/api/v1"
TOKEN_ENV = "NBASTAT_API_TOKEN"
BASE_URL_ENV = "NBASTAT_BASE_URL"

DateLike = Union[str, dt.date]
M = TypeVar("M", bound=Model)


@dataclass(frozen=True)
class RateLimit:
    """Rate-limit headers from the most recent response."""

    limit: Optional[int]
    remaining: Optional[int]
    reset_seconds: Optional[int]


def _int_header(headers: httpx.Headers, name: str) -> Optional[int]:
    try:
        return int(headers[name])
    except (KeyError, ValueError):
        return None


def _query_value(value: Any) -> Any:
    if isinstance(value, dt.date):  # datetime is a date too
        return value.isoformat()[:10]
    return value


class NBAStat:
    """Client for the NBA Stat REST API.

    >>> from nbastat import NBAStat
    >>> client = NBAStat()  # reads NBASTAT_API_TOKEN
    >>> lakers = next(t for t in client.teams.list() if t.alias == "LAL")
    >>> for game in client.games.list(team_id=lakers.id, season="2026-27").iter_all():
    ...     print(game.game_date, game.away_team_alias, "@", game.home_team_alias)

    Every request uses the token's hourly quota, so `iter_all()` over a large list
    costs one request per page. Pass `per_page=100` to use fewer.

    Requests that fail with a connection error, a 5xx, or a 429 whose wait is at most
    `max_retry_wait` seconds are retried up to `max_retries` times.
    """

    def __init__(
        self,
        token: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: float = 30.0,
        max_retries: int = 2,
        max_retry_wait: float = 30.0,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        token = token or os.environ.get(TOKEN_ENV)
        if not token:
            raise MissingTokenError(
                f"Pass token= or set {TOKEN_ENV}. Create a token in your NBA Stat profile."
            )
        self.base_url = (base_url or os.environ.get(BASE_URL_ENV) or DEFAULT_BASE_URL).rstrip("/")
        self.max_retries = max_retries
        self.max_retry_wait = max_retry_wait
        self.rate_limit: Optional[RateLimit] = None
        self._sleep: Callable[[float], None] = time.sleep
        self._owns_http = http_client is None
        self._http = http_client or httpx.Client(timeout=timeout)
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": f"nbastat-python/{__version__} (api-spec {API_SPEC_VERSION})",
        }

        self.teams = Teams(self)
        self.players = Players(self)
        self.player_movements = PlayerMovements(self)
        self.injuries = Injuries(self)
        self.games = Games(self)
        self.draftkings = DraftKings(self)

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> "NBAStat":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- requests ----------------------------------------------------------

    def request(self, path: str, params: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """GET `path` (relative to the base URL) and return the decoded JSON body.

        Parameters whose value is None are left out; the API rejects unknown or
        empty query keys.
        """
        query = {k: _query_value(v) for k, v in (params or {}).items() if v is not None}
        url = f"{self.base_url}/{path.lstrip('/')}"
        attempt = 0
        while True:
            try:
                response = self._http.get(url, params=query, headers=self._headers)
            except httpx.TransportError as error:
                if attempt < self.max_retries:
                    attempt += 1
                    self._sleep(self._backoff(attempt))
                    continue
                raise APIConnectionError(f"Could not reach {url}: {error}") from error

            self._record_rate_limit(response)
            if response.status_code < 400:
                return response.json()

            error = self._status_error(response)
            wait = self._retry_wait(error, attempt)
            if wait is None:
                raise error
            attempt += 1
            self._sleep(wait)

    def _retry_wait(self, error: Exception, attempt: int) -> Optional[float]:
        if attempt >= self.max_retries:
            return None
        if isinstance(error, RateLimitError):
            wait = error.retry_after if error.retry_after is not None else self._backoff(attempt + 1)
            return wait if wait <= self.max_retry_wait else None
        if getattr(error, "status_code", 0) >= 500:
            return self._backoff(attempt + 1)
        return None

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(8.0, 0.5 * 2 ** (attempt - 1)) + random.uniform(0, 0.25)

    def _record_rate_limit(self, response: httpx.Response) -> None:
        if "RateLimit-Limit" in response.headers:
            self.rate_limit = RateLimit(
                limit=_int_header(response.headers, "RateLimit-Limit"),
                remaining=_int_header(response.headers, "RateLimit-Remaining"),
                reset_seconds=_int_header(response.headers, "RateLimit-Reset"),
            )

    @staticmethod
    def _status_error(response: httpx.Response) -> Exception:
        try:
            body = response.json()
        except ValueError:
            body = {}
        error = body.get("error") if isinstance(body, dict) else None
        error = error if isinstance(error, dict) else {}
        cls = error_for_status(response.status_code)
        kwargs: Dict[str, Any] = {
            "request_id": body.get("request_id") if isinstance(body, dict) else None,
            "details": error.get("details"),
        }
        if cls is RateLimitError:
            kwargs["retry_after"] = _int_header(response.headers, "Retry-After")
        kwargs["request_id"] = kwargs["request_id"] or response.headers.get("X-Request-Id")
        return cls(
            response.status_code,
            error.get("code") or "http_error",
            error.get("message") or response.reason_phrase or "Request failed",
            **kwargs,
        )

    # -- helpers used by the resource classes ------------------------------

    def _get_one(self, model: Type[M], path: str) -> M:
        return model.from_dict(self.request(path)["data"])

    def _get_list(self, model: Type[M], path: str, params: Optional[Mapping[str, Any]] = None) -> List[M]:
        return [model.from_dict(item) for item in self.request(path, params)["data"]]

    def _get_page(self, model: Type[M], path: str, params: Mapping[str, Any]) -> Page[M]:
        body = self.request(path, params)

        def fetch(page: int) -> Page[M]:
            return self._get_page(model, path, {**params, "page": page})

        return Page(
            [model.from_dict(item) for item in body["data"]],
            Pagination.from_dict(body["meta"]),
            body.get("request_id"),
            fetch,
        )


class _Resource:
    def __init__(self, client: NBAStat) -> None:
        self._client = client


class Teams(_Resource):
    def list(self) -> List[Team]:
        """Every NBA team, ordered by full name. Not paginated."""
        return self._client._get_list(Team, "teams")

    def get(self, team_id: int) -> Team:
        return self._client._get_one(Team, f"teams/{int(team_id)}")

    def game_log(
        self,
        team_id: int,
        *,
        season: Optional[str] = None,
        date_from: Optional[DateLike] = None,
        date_to: Optional[DateLike] = None,
        order: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> Page[TeamGameLogEntry]:
        """The team's games with its own box-score totals. Newest first by default."""
        return self._client._get_page(TeamGameLogEntry, f"teams/{int(team_id)}/game-log", {
            "season": season, "date_from": date_from, "date_to": date_to,
            "order": order, "page": page, "per_page": per_page,
        })


class Players(_Resource):
    def list(
        self,
        *,
        q: Optional[str] = None,
        team_id: Optional[int] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> Page[Player]:
        """Players, optionally filtered by part of a name (`q`) or by team."""
        return self._client._get_page(Player, "players", {
            "q": q, "team_id": team_id, "page": page, "per_page": per_page,
        })

    def get(self, player_id: int) -> Player:
        return self._client._get_one(Player, f"players/{int(player_id)}")

    def game_log(
        self,
        player_id: int,
        *,
        season: Optional[str] = None,
        date_from: Optional[DateLike] = None,
        date_to: Optional[DateLike] = None,
        order: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> Page[PlayerGameLogEntry]:
        """The player's box-score line for each game. Newest first by default."""
        return self._client._get_page(PlayerGameLogEntry, f"players/{int(player_id)}/game-log", {
            "season": season, "date_from": date_from, "date_to": date_to,
            "order": order, "page": page, "per_page": per_page,
        })


class PlayerMovements(_Resource):
    def list(
        self,
        *,
        player_id: Optional[int] = None,
        team_id: Optional[int] = None,
        transaction_type: Optional[str] = None,
        date_from: Optional[DateLike] = None,
        date_to: Optional[DateLike] = None,
        order: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> Page[PlayerMovement]:
        """Trades, signings, waivers and other transactions. Newest first by default."""
        return self._client._get_page(PlayerMovement, "player-movements", {
            "player_id": player_id, "team_id": team_id, "transaction_type": transaction_type,
            "date_from": date_from, "date_to": date_to, "order": order,
            "page": page, "per_page": per_page,
        })

    def get(self, movement_id: int) -> PlayerMovement:
        return self._client._get_one(PlayerMovement, f"player-movements/{int(movement_id)}")


class Injuries(_Resource):
    def list(
        self,
        *,
        team_id: Optional[int] = None,
        player_id: Optional[int] = None,
        availability: Optional[str] = None,
        scope: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> Page[Injury]:
        """Injury report entries.

        `availability` is one of Available, Probable, Questionable, Doubtful, Out,
        Unknown. `scope` is "upcoming" (default, future games) or "all".
        """
        return self._client._get_page(Injury, "injuries", {
            "team_id": team_id, "player_id": player_id, "availability": availability,
            "scope": scope, "page": page, "per_page": per_page,
        })


class Games(_Resource):
    def list(
        self,
        *,
        date_from: Optional[DateLike] = None,
        date_to: Optional[DateLike] = None,
        team_id: Optional[int] = None,
        status: Optional[str] = None,
        season: Optional[str] = None,
        order: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> Page[Game]:
        """Schedule and scores. Oldest first by default.

        `status` is one of Final, In Progress, Not Started, Scheduled, Postponed.
        """
        return self._client._get_page(Game, "games", {
            "date_from": date_from, "date_to": date_to, "team_id": team_id,
            "status": status, "season": season, "order": order,
            "page": page, "per_page": per_page,
        })

    def get(self, game_id: int) -> Game:
        return self._client._get_one(Game, f"games/{int(game_id)}")

    def boxscore(self, game_id: int) -> GameBoxscore:
        return self._client._get_one(GameBoxscore, f"games/{int(game_id)}/boxscore")

    def lineup(self, game_id: int) -> GameLineup:
        """Projected or confirmed starting fives."""
        return self._client._get_one(GameLineup, f"games/{int(game_id)}/lineup")

    def injuries(self, game_id: int) -> GameInjuries:
        return self._client._get_one(GameInjuries, f"games/{int(game_id)}/injuries")


class DraftKings(_Resource):
    def slates(
        self,
        *,
        date_from: Optional[DateLike] = None,
        date_to: Optional[DateLike] = None,
        order: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> Page[DraftKingsSlate]:
        """DraftKings NBA Classic slates. Oldest first by default."""
        return self._client._get_page(DraftKingsSlate, "draftkings/slates", {
            "date_from": date_from, "date_to": date_to, "order": order,
            "page": page, "per_page": per_page,
        })

    def slate(self, draftgroup_id: int) -> DraftKingsSlate:
        """`draftgroup_id` is DraftKings' own slate ID, not an NBA Stat ID."""
        return self._client._get_one(DraftKingsSlate, f"draftkings/slates/{int(draftgroup_id)}")

    def salaries(self, draftgroup_id: int) -> DraftKingsSlateSalaries:
        return self._client._get_one(
            DraftKingsSlateSalaries, f"draftkings/slates/{int(draftgroup_id)}/salaries"
        )
