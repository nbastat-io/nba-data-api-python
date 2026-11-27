# Pagination and rate limits

## Pages

Every list method except `teams.list()` returns a [`Page`][nbastat.pagination.Page]. Iterating a
page yields only its own items:

```python
page = client.games.list(season="2026-27", status="Final")
print(page.page, "of", page.total_pages, "-", page.total, "games")
for game in page:
    ...
```

`iter_all()` yields this page's items, then fetches each following page as the loop reaches it:

```python
all_trades = list(client.player_movements.list(transaction_type="Trade", per_page=100).iter_all())
```

Use `page=` to start somewhere else, and `next_page()` to step one page at a time.

## The hourly limit

Each token's account has a limit of authenticated requests in a rolling 60-minute window. The
[API documentation](https://nbastat.io/developers/api#rate-limits) gives the current number.
Every page is one request, so:

- Pass `per_page=100` (the maximum) before walking a long list.
- Filter on the server (`season`, `date_from`, `team_id`, ...) instead of fetching everything.
- Retries count as requests too.

After each call, [`client.rate_limit`][nbastat.client.RateLimit] holds the latest headers:

```python
client.teams.list()
print(client.rate_limit.remaining, "left; resets in", client.rate_limit.reset_seconds, "s")
```

When the limit is used up the API answers `429`. The client waits and retries only if
`Retry-After` is at most `max_retry_wait` seconds (default 30); otherwise it raises
[`RateLimitError`][nbastat.errors.RateLimitError] with `retry_after` set.
