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
    """The `RateLimit-*` headers of the most recent response. Read it from `client.rate_limit`."""

    limit: Optional[int]
    """Requests allowed in the rolling window."""
    remaining: Optional[int]
    """Requests left in the current window."""
    reset_seconds: Optional[int]
    """Seconds until the window resets."""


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

    Endpoints are grouped by resource: `teams`, `players`, `player_movements`, `injuries`,
    `games` and `draftkings`. Use the client as a context manager, or call `close()`, to
    release its connections.

    Every request counts against the token's hourly limit, including each page that
    `Page.iter_all()` fetches, so pass `per_page=100` when walking a long list.
    Requests that fail with a connection error, a 5xx, or a 429 whose wait is at most
    `max_retry_wait` seconds are retried up to `max_retries` times.

    Args:
        token: API token from your NBA Stat profile. Defaults to the `NBASTAT_API_TOKEN`
            environment variable.
        base_url: API base URL. Defaults to `NBASTAT_BASE_URL`, then `https://nbastat.io/api/v1`.
        timeout: Seconds to wait for each response.
        max_retries: Retries after a connection error, 5xx, or short 429. `0` turns retries off.
        max_retry_wait: Longest `Retry-After`, in seconds, the client waits out on a 429
            before raising `RateLimitError` instead.
        http_client: An `httpx.Client` to send requests with, e.g. for proxies or tests.
            The client does not close one you pass in.

    Raises:
        MissingTokenError: No token was passed and `NBASTAT_API_TOKEN` is not set.

    Attributes:
        teams (Teams): Teams and team game logs.
        players (Players): Players and player game logs.
        player_movements (PlayerMovements): Signings, trades, waivers and other transactions.
        injuries (Injuries): Injury report entries.
        games (Games): Schedule, scores, box scores, lineups and game injuries.
        draftkings (DraftKings): DraftKings slates and salaries.
        rate_limit (RateLimit | None): Rate-limit headers from the most recent response.

    Example:
        ```python
        from nbastat import NBAStat

        with NBAStat() as client:
            lakers = next(t for t in client.teams.list() if t.alias == "LAL")
            for game in client.games.list(team_id=lakers.id, season="2026-27", per_page=100):
                print(game.game_date, game.away_team_alias, "@", game.home_team_alias)
        ```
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
        """Close the HTTP connections, unless you passed your own `http_client`."""
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> "NBAStat":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- requests ----------------------------------------------------------

    def request(self, path: str, params: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """Send a GET request to any API path and return the decoded JSON body.

        Use this for an endpoint this version of the library does not wrap yet. The resource
        methods are built on it.

        Args:
            path: Path relative to the base URL, e.g. `"games/501"`.
            params: Query parameters. Parameters set to `None` are left out, because the API
                rejects unknown or empty query keys. Dates are sent as `YYYY-MM-DD`.

        Returns:
            The JSON body: `{"data": ..., "request_id": ...}`, plus `"meta"` on paginated lists.

        Raises:
            APIStatusError: The API answered with an error (a subclass per status).
            APIConnectionError: No response after all retries.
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
    """Teams and team game logs. Available as `client.teams`."""

    def list(self) -> List[Team]:
        """List every NBA team, ordered by full name.

        This endpoint is not paginated: it returns all 30 teams in one request.

        Returns:
            All teams.

        Example:
            ```python
            lakers = next(team for team in client.teams.list() if team.alias == "LAL")
            ```
        """
        return self._client._get_list(Team, "teams")

    def get(self, team_id: int) -> Team:
        """Get one team.

        Args:
            team_id: NBA Stat internal team ID.

        Returns:
            The team.

        Raises:
            NotFoundError: No team has this ID.
        """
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
        """List a team's completed games with its box-score totals.

        Args:
            team_id: NBA Stat internal team ID.
            season: Only this season, e.g. `"2026-27"`.
            date_from: Only games on or after this date (`"YYYY-MM-DD"` or a `date`).
            date_to: Only games on or before this date. Cannot be earlier than `date_from`.
            order: `"desc"` (default, newest first) or `"asc"`.
            page: Page to return, starting at 1.
            per_page: Records per page, 1 to 100 (default 25).

        Returns:
            One page of game-log entries. Use `iter_all()` to walk every page.

        Raises:
            NotFoundError: No team has this ID.
            InvalidRequestError: A parameter was rejected.
        """
        return self._client._get_page(TeamGameLogEntry, f"teams/{int(team_id)}/game-log", {
            "season": season, "date_from": date_from, "date_to": date_to,
            "order": order, "page": page, "per_page": per_page,
        })


class Players(_Resource):
    """Players and player game logs. Available as `client.players`."""

    def list(
        self,
        *,
        q: Optional[str] = None,
        team_id: Optional[int] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> Page[Player]:
        """List players, optionally searching by name or filtering by team.

        Args:
            q: Part of a player's name, display name, first name, or last name (up to 100 characters).
            team_id: Only players currently on this team (NBA Stat internal team ID).
            page: Page to return, starting at 1.
            per_page: Records per page, 1 to 100 (default 25).

        Returns:
            One page of players.

        Raises:
            InvalidRequestError: A parameter was rejected.

        Example:
            ```python
            player = client.players.list(q="LeBron")[0]
            ```
        """
        return self._client._get_page(Player, "players", {
            "q": q, "team_id": team_id, "page": page, "per_page": per_page,
        })

    def get(self, player_id: int) -> Player:
        """Get one player.

        Args:
            player_id: NBA Stat internal player ID.

        Returns:
            The player.

        Raises:
            NotFoundError: No player has this ID.
        """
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
        """List a player's box-score line for each game, with the game's result.

        Args:
            player_id: NBA Stat internal player ID.
            season: Only this season, e.g. `"2026-27"`.
            date_from: Only games on or after this date (`"YYYY-MM-DD"` or a `date`).
            date_to: Only games on or before this date. Cannot be earlier than `date_from`.
            order: `"desc"` (default, newest first) or `"asc"`.
            page: Page to return, starting at 1.
            per_page: Records per page, 1 to 100 (default 25).

        Returns:
            One page of game-log entries.

        Raises:
            NotFoundError: No player has this ID.
            InvalidRequestError: A parameter was rejected.
        """
        return self._client._get_page(PlayerGameLogEntry, f"players/{int(player_id)}/game-log", {
            "season": season, "date_from": date_from, "date_to": date_to,
            "order": order, "page": page, "per_page": per_page,
        })


class PlayerMovements(_Resource):
    """Signings, trades, waivers and other transactions. Available as `client.player_movements`."""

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
        """List transactions.

        Args:
            player_id: Only transactions for this player.
            team_id: Only transactions involving this team.
            transaction_type: Exact type, e.g. `"Signing"`, `"Trade"`, `"Waive"`.
            date_from: Only transactions on or after this date (`"YYYY-MM-DD"` or a `date`).
            date_to: Only transactions on or before this date.
            order: `"desc"` (default, newest first) or `"asc"`.
            page: Page to return, starting at 1.
            per_page: Records per page, 1 to 100 (default 25).

        Returns:
            One page of transactions.

        Raises:
            InvalidRequestError: A parameter was rejected.
        """
        return self._client._get_page(PlayerMovement, "player-movements", {
            "player_id": player_id, "team_id": team_id, "transaction_type": transaction_type,
            "date_from": date_from, "date_to": date_to, "order": order,
            "page": page, "per_page": per_page,
        })

    def get(self, movement_id: int) -> PlayerMovement:
        """Get one transaction.

        Args:
            movement_id: NBA Stat internal transaction ID.

        Returns:
            The transaction.

        Raises:
            NotFoundError: No transaction has this ID.
        """
        return self._client._get_one(PlayerMovement, f"player-movements/{int(movement_id)}")


class Injuries(_Resource):
    """Injury report entries. Available as `client.injuries`."""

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
        """List injury report entries, ordered by tip-off time.

        Args:
            team_id: Only this team's players.
            player_id: Only this player.
            availability: Only this estimate: `"Available"`, `"Probable"`, `"Questionable"`,
                `"Doubtful"`, `"Out"`, or `"Unknown"`.
            scope: `"upcoming"` (default) for games that have not started, or `"all"` to include
                past games.
            page: Page to return, starting at 1.
            per_page: Records per page, 1 to 100 (default 25).

        Returns:
            One page of injury entries.

        Raises:
            InvalidRequestError: A parameter was rejected.
        """
        return self._client._get_page(Injury, "injuries", {
            "team_id": team_id, "player_id": player_id, "availability": availability,
            "scope": scope, "page": page, "per_page": per_page,
        })


class Games(_Resource):
    """Schedule, scores, box scores, lineups and game injuries. Available as `client.games`."""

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
        """List games with their scores.

        Args:
            date_from: Only games on or after this date (`"YYYY-MM-DD"` or a `date`).
            date_to: Only games on or before this date.
            team_id: Only games this team plays, home or away.
            status: Only games with this status: `"Final"`, `"In Progress"`, `"Not Started"`,
                `"Scheduled"`, or `"Postponed"`.
            season: Only this season, e.g. `"2026-27"`.
            order: `"asc"` (default, earliest first) or `"desc"`.
            page: Page to return, starting at 1.
            per_page: Records per page, 1 to 100 (default 25).

        Returns:
            One page of games.

        Raises:
            InvalidRequestError: A parameter was rejected.

        Example:
            ```python
            tonight = client.games.list(date_from="2026-11-26", date_to="2026-11-26")
            ```
        """
        return self._client._get_page(Game, "games", {
            "date_from": date_from, "date_to": date_to, "team_id": team_id,
            "status": status, "season": season, "order": order,
            "page": page, "per_page": per_page,
        })

    def get(self, game_id: int) -> Game:
        """Get one game.

        Args:
            game_id: NBA Stat internal game ID.

        Returns:
            The game.

        Raises:
            NotFoundError: No game has this ID.
        """
        return self._client._get_one(Game, f"games/{int(game_id)}")

    def boxscore(self, game_id: int) -> GameBoxscore:
        """Get a game's box score.

        Args:
            game_id: NBA Stat internal game ID.

        Returns:
            The game and every player's line, starters first. `players` is empty before tip-off.

        Raises:
            NotFoundError: No game has this ID.
        """
        return self._client._get_one(GameBoxscore, f"games/{int(game_id)}/boxscore")

    def lineup(self, game_id: int) -> GameLineup:
        """Get a game's projected or confirmed starting fives.

        Args:
            game_id: NBA Stat internal game ID.

        Returns:
            The game and its starters. Each player's `type` says whether it is projected or confirmed.

        Raises:
            NotFoundError: No game has this ID.
        """
        return self._client._get_one(GameLineup, f"games/{int(game_id)}/lineup")

    def injuries(self, game_id: int) -> GameInjuries:
        """Get the injury report entries for one game.

        Args:
            game_id: NBA Stat internal game ID.

        Returns:
            The game and its injury entries.

        Raises:
            NotFoundError: No game has this ID.
        """
        return self._client._get_one(GameInjuries, f"games/{int(game_id)}/injuries")


class DraftKings(_Resource):
    """DraftKings NBA Classic slates and salaries. Available as `client.draftkings`."""

    def slates(
        self,
        *,
        date_from: Optional[DateLike] = None,
        date_to: Optional[DateLike] = None,
        order: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
    ) -> Page[DraftKingsSlate]:
        """List DraftKings NBA Classic slates.

        Args:
            date_from: Only slates on or after this date (`"YYYY-MM-DD"` or a `date`).
            date_to: Only slates on or before this date.
            order: `"asc"` (default, earliest first) or `"desc"`.
            page: Page to return, starting at 1.
            per_page: Records per page, 1 to 100 (default 25).

        Returns:
            One page of slates.

        Raises:
            InvalidRequestError: A parameter was rejected.
        """
        return self._client._get_page(DraftKingsSlate, "draftkings/slates", {
            "date_from": date_from, "date_to": date_to, "order": order,
            "page": page, "per_page": per_page,
        })

    def slate(self, draftgroup_id: int) -> DraftKingsSlate:
        """Get one slate.

        Args:
            draftgroup_id: DraftKings' own slate ID (`draftGroupId`), not an NBA Stat ID.

        Returns:
            The slate.

        Raises:
            NotFoundError: No slate has this ID.
        """
        return self._client._get_one(DraftKingsSlate, f"draftkings/slates/{int(draftgroup_id)}")

    def salaries(self, draftgroup_id: int) -> DraftKingsSlateSalaries:
        """Get every player's salary on a slate.

        Args:
            draftgroup_id: DraftKings' own slate ID (`draftGroupId`), not an NBA Stat ID.

        Returns:
            The slate and its salaries, highest first. `player_id` is set when the DraftKings
            player has been matched to an NBA Stat player.

        Raises:
            NotFoundError: No slate has this ID.
        """
        return self._client._get_one(
            DraftKingsSlateSalaries, f"draftkings/slates/{int(draftgroup_id)}/salaries"
        )
