# nbastat

Python client for the [NBA Stat REST API](https://nbastat.io/developers/api): teams, players,
game logs, player movements, schedules and scores, box scores, injuries, projected or confirmed
lineups, and DraftKings slates and salaries.

```bash
pip install nbastat
```

Requires Python 3.9+. The only dependency is `httpx`.

**Documentation:** https://nbastat-io.github.io/nba-data-api-python/ (guide and full API reference)
**Source code:** https://github.com/nbastat-io/nba-data-api-python

## Get a token

Create an API token in your [NBA Stat profile](https://nbastat.io/profile), then either pass it
to the client or set it in the environment:

```bash
export NBASTAT_API_TOKEN=your-token
```

## Quick start

```python
from nbastat import NBAStat

with NBAStat() as client:  # or NBAStat(token="...")
    teams = client.teams.list()
    lakers = next(team for team in teams if team.alias == "LAL")

    # Tonight's games
    for game in client.games.list(date_from="2026-11-26", date_to="2026-11-26"):
        print(game.away_team_alias, game.away_score, "@", game.home_team_alias, game.home_score, game.status)

    # A player's game log
    player = client.players.list(q="LeBron")[0]
    for line in client.players.game_log(player.id, season="2026-27", per_page=10):
        print(line.game_date, line.points, line.rebounds_total, line.assists)
```

Dates accept `"YYYY-MM-DD"` strings or `datetime.date` objects. IDs are NBA Stat internal IDs.

## Endpoints

| Method | API |
|---|---|
| `client.teams.list()` | `GET /teams` |
| `client.teams.get(team_id)` | `GET /teams/{team_id}` |
| `client.teams.game_log(team_id, season=, date_from=, date_to=, order=)` | `GET /teams/{team_id}/game-log` |
| `client.players.list(q=, team_id=)` | `GET /players` |
| `client.players.get(player_id)` | `GET /players/{player_id}` |
| `client.players.game_log(player_id, season=, date_from=, date_to=, order=)` | `GET /players/{player_id}/game-log` |
| `client.player_movements.list(player_id=, team_id=, transaction_type=, date_from=, date_to=, order=)` | `GET /player-movements` |
| `client.player_movements.get(movement_id)` | `GET /player-movements/{movement_id}` |
| `client.injuries.list(team_id=, player_id=, availability=, scope=)` | `GET /injuries` |
| `client.games.list(date_from=, date_to=, team_id=, status=, season=, order=)` | `GET /games` |
| `client.games.get(game_id)` | `GET /games/{game_id}` |
| `client.games.boxscore(game_id)` | `GET /games/{game_id}/boxscore` |
| `client.games.lineup(game_id)` | `GET /games/{game_id}/lineup` |
| `client.games.injuries(game_id)` | `GET /games/{game_id}/injuries` |
| `client.draftkings.slates(date_from=, date_to=, order=)` | `GET /draftkings/slates` |
| `client.draftkings.slate(draftgroup_id)` | `GET /draftkings/slates/{draftgroup_id}` |
| `client.draftkings.salaries(draftgroup_id)` | `GET /draftkings/slates/{draftgroup_id}/salaries` |

Every list method except `teams.list()` also takes `page=` and `per_page=` (1–100, default 25).

## Results

Results are frozen dataclasses (`Team`, `Player`, `Game`, `BoxscorePlayer`, ...) with the
fields from the API's OpenAPI spec. Fields a newer API adds are not lost: `model.raw` is the
full JSON object.

Paginated endpoints return a `Page`. Iterating it yields that page's items; `iter_all()` keeps
fetching the following pages:

```python
page = client.player_movements.list(transaction_type="Trade", per_page=100)
print(page.total, "trades over", page.total_pages, "pages")
trades = list(page.iter_all())
```

Each page is one request against your hourly quota, so prefer `per_page=100` when walking a
whole list.

## Errors and rate limits

```python
from nbastat import NBAStat, NotFoundError, RateLimitError, InvalidRequestError

try:
    client.games.get(999999999)
except NotFoundError as error:
    print(error.code, error.message, error.request_id)
```

| Exception | When |
|---|---|
| `AuthenticationError` | 401: missing, invalid or revoked token, or access suspended |
| `NotFoundError` | 404 |
| `InvalidRequestError` | 422 / 405: a parameter was rejected (`error.details`) |
| `RateLimitError` | 429: hourly limit reached (`error.retry_after` seconds) |
| `ServerError` | 5xx |
| `APIConnectionError` | no response (DNS, timeout, reset) |

All of them inherit from `NBAStatError`; the HTTP ones from `APIStatusError`.

Connection errors and 5xx responses are retried twice with backoff. A 429 is retried only when
the wait is at most `max_retry_wait` seconds (default 30); otherwise it is raised. Both are
configurable: `NBAStat(max_retries=0)` turns retries off.

After each request, `client.rate_limit` holds the latest `RateLimit-*` headers:

```python
client.teams.list()
print(client.rate_limit.remaining, "requests left, resets in", client.rate_limit.reset_seconds, "s")
```

## Configuration

| Argument | Environment | Default |
|---|---|---|
| `token` | `NBASTAT_API_TOKEN` | required |
| `base_url` | `NBASTAT_BASE_URL` | `https://nbastat.io/api/v1` |
| `timeout` | | 30 seconds |
| `max_retries` | | 2 |
| `max_retry_wait` | | 30 seconds |
| `http_client` | | a new `httpx.Client` |

Use of the API is subject to the [NBA Stat Terms and Conditions](https://nbastat.io/terms).

## Compatibility

Each release is generated from one version of the API's OpenAPI spec. In code, `nbastat.API_SPEC_VERSION` gives
that spec version and `nbastat.__version__` the package version. Both are also sent in the `User-Agent` header.

<!-- --8<-- [start:compat] -->
| nbastat | OpenAPI spec | API base | Notes |
|---|---|---|---|
| 0.1.x | 1.2.0 | `/api/v1` | First release: all 17 v1 endpoints |

Versioning rules:

- New endpoints or fields in the spec (a minor spec version, e.g. 1.2 → 1.3) ship in a new minor package version.
- Older packages keep working against newer minor spec versions. Fields they do not know are ignored, and still
  available on `.raw`.
- A breaking API change gets a new base path (`/api/v2`) and a new major package version.

<!-- --8<-- [end:compat] -->

See [CHANGELOG.md](CHANGELOG.md) for what changed in each release.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

`spec/openapi.json` is a copy of the API's spec (`https://nbastat.io/api/v1/openapi.json`).
`src/nbastat/models.py` is generated from it; after updating the spec, run
`python scripts/generate_models.py`. The tests fail if the models are stale or if an endpoint in
the spec has no client method.

## License

The library is released under the [MIT License](LICENSE). Use of the NBA Stat API itself is governed by the
[NBA Stat Terms and Conditions](https://nbastat.io/terms).
