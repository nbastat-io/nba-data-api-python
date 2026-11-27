# Changelog

Each release names the OpenAPI spec version it was generated from. The compatibility table is in the
[README](https://github.com/nbastat-io/nba-data-api-python#compatibility).

## [0.1.1] - 2026-11-26

OpenAPI spec 1.2.0, API base `/api/v1`. No code changes.

### Fixed

- Package metadata declares the license as the SPDX expression `MIT`, so PyPI shows "MIT" instead of the
  full license text.

## [0.1.0] - 2026-11-26

OpenAPI spec 1.2.0, API base `/api/v1`.

### Added

- `NBAStat` client for all 17 v1 endpoints: teams, players, game logs, player movements, injuries, games
  (schedule, scores, box scores, lineups, game injuries) and DraftKings slates and salaries.
- Typed response models generated from the spec; unknown fields are kept on `.raw`.
- `Page` results with `iter_all()` for paginated endpoints.
- Error classes per status (`AuthenticationError`, `NotFoundError`, `InvalidRequestError`, `RateLimitError`,
  `ServerError`, `APIConnectionError`).
- Retries for connection errors, 5xx responses and short rate-limit waits; `client.rate_limit` from the
  `RateLimit-*` headers.
- `API_SPEC_VERSION`, also sent in the `User-Agent` header.
