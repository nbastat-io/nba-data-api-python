# Errors and retries

Every exception inherits from [`NBAStatError`][nbastat.errors.NBAStatError]. Errors the API
returns inherit from [`APIStatusError`][nbastat.errors.APIStatusError] and carry its `code`,
`message`, `request_id` and `details`.

| Exception | When |
|---|---|
| [`AuthenticationError`][nbastat.errors.AuthenticationError] | 401: missing, invalid or revoked token, or API access suspended |
| [`NotFoundError`][nbastat.errors.NotFoundError] | 404: the record or endpoint does not exist |
| [`InvalidRequestError`][nbastat.errors.InvalidRequestError] | 422 or 405: a parameter was rejected; see `details` |
| [`RateLimitError`][nbastat.errors.RateLimitError] | 429: the hourly limit is used up; see `retry_after` |
| [`ServerError`][nbastat.errors.ServerError] | 5xx |
| [`APIConnectionError`][nbastat.errors.APIConnectionError] | no response: DNS, TLS, timeout, or reset |
| [`MissingTokenError`][nbastat.errors.MissingTokenError] | no token passed and `NBASTAT_API_TOKEN` unset |

```python
from nbastat import NBAStat, InvalidRequestError, NotFoundError, RateLimitError

try:
    client.games.list(date_from="26/11/2026")
except InvalidRequestError as error:
    print(error.code, error.message, error.details)
except RateLimitError as error:
    print("try again in", error.retry_after, "seconds")
```

Quote `request_id` when you report a problem; it identifies the request in NBA Stat's logs.

## Retries

All endpoints are read-only `GET`s, so retrying is safe. The client retries:

- connection errors and 5xx responses, with exponential backoff;
- 429 responses whose `Retry-After` is at most `max_retry_wait` seconds.

It retries at most `max_retries` times (default 2). `NBAStat(max_retries=0)` turns retries off.
Other 4xx errors are raised at once.
