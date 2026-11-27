# nbastat

Python client for the [NBA Stat REST API](https://nbastat.io/developers/api): teams, players,
game logs, player movements, schedules and scores, box scores, injuries, projected or confirmed
lineups, and DraftKings slates and salaries.

[:fontawesome-brands-github: Source code on GitHub](https://github.com/nbastat-io/nba-data-api-python){ .md-button .md-button--primary }
[:fontawesome-brands-python: Package on PyPI](https://pypi.org/project/nbastat/){ .md-button }
[Report an issue](https://github.com/nbastat-io/nba-data-api-python/issues){ .md-button }

```bash
pip install nbastat
```

It needs Python 3.9 or later. Its only dependency is [httpx](https://www.python-httpx.org/).

## Get a token

Create an API token in your [NBA Stat profile](https://nbastat.io/profile#api-access) and put it
in the environment:

```bash
export NBASTAT_API_TOKEN=your-token
```

## Quick start

```python
from nbastat import NBAStat

with NBAStat() as client:  # reads NBASTAT_API_TOKEN
    lakers = next(team for team in client.teams.list() if team.alias == "LAL")

    games = client.games.list(team_id=lakers.id, season="2026-27", per_page=100)
    for game in games:
        print(game.game_date, game.away_team_alias, "@", game.home_team_alias, game.status)

    box = client.games.boxscore(games[0].id)
    for line in box.players:
        print(line.player_name, line.points, line.rebounds_total, line.assists)
```

## Endpoints

| Python | API |
|---|---|
| [`client.teams.list()`][nbastat.client.Teams.list] | `GET /teams` |
| [`client.teams.get(team_id)`][nbastat.client.Teams.get] | `GET /teams/{team_id}` |
| [`client.teams.game_log(team_id, ...)`][nbastat.client.Teams.game_log] | `GET /teams/{team_id}/game-log` |
| [`client.players.list(...)`][nbastat.client.Players.list] | `GET /players` |
| [`client.players.get(player_id)`][nbastat.client.Players.get] | `GET /players/{player_id}` |
| [`client.players.game_log(player_id, ...)`][nbastat.client.Players.game_log] | `GET /players/{player_id}/game-log` |
| [`client.player_movements.list(...)`][nbastat.client.PlayerMovements.list] | `GET /player-movements` |
| [`client.player_movements.get(movement_id)`][nbastat.client.PlayerMovements.get] | `GET /player-movements/{movement_id}` |
| [`client.injuries.list(...)`][nbastat.client.Injuries.list] | `GET /injuries` |
| [`client.games.list(...)`][nbastat.client.Games.list] | `GET /games` |
| [`client.games.get(game_id)`][nbastat.client.Games.get] | `GET /games/{game_id}` |
| [`client.games.boxscore(game_id)`][nbastat.client.Games.boxscore] | `GET /games/{game_id}/boxscore` |
| [`client.games.lineup(game_id)`][nbastat.client.Games.lineup] | `GET /games/{game_id}/lineup` |
| [`client.games.injuries(game_id)`][nbastat.client.Games.injuries] | `GET /games/{game_id}/injuries` |
| [`client.draftkings.slates(...)`][nbastat.client.DraftKings.slates] | `GET /draftkings/slates` |
| [`client.draftkings.slate(draftgroup_id)`][nbastat.client.DraftKings.slate] | `GET /draftkings/slates/{draftgroup_id}` |
| [`client.draftkings.salaries(draftgroup_id)`][nbastat.client.DraftKings.salaries] | `GET /draftkings/slates/{draftgroup_id}/salaries` |

Query parameters are keyword arguments with the API's names. Dates accept `"YYYY-MM-DD"` strings
or `datetime.date` values. All IDs are NBA Stat internal IDs, except DraftKings' own
`draftgroup_id` and `draftkings_player_id`.

Results are frozen dataclasses with one attribute per API field; see [Models](reference/models.md).
Fields a newer API adds are kept in each result's `raw` dictionary.

Use of the API is subject to the [NBA Stat Terms and Conditions](https://nbastat.io/terms). The
library is released under the MIT License.
