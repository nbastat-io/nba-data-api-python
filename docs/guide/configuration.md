# Configuration

```python
from nbastat import NBAStat

client = NBAStat(
    token="...",             # default: NBASTAT_API_TOKEN
    base_url="...",          # default: NBASTAT_BASE_URL, then https://nbastat.io/api/v1
    timeout=30.0,            # seconds per response
    max_retries=2,           # retries after connection errors, 5xx and short 429s
    max_retry_wait=30.0,     # longest Retry-After the client waits out
)
```

| Argument | Environment variable | Default |
|---|---|---|
| `token` | `NBASTAT_API_TOKEN` | required |
| `base_url` | `NBASTAT_BASE_URL` | `https://nbastat.io/api/v1` |
| `timeout` | | `30.0` |
| `max_retries` | | `2` |
| `max_retry_wait` | | `30.0` |
| `http_client` | | a new `httpx.Client` |

Without a token the constructor raises [`MissingTokenError`][nbastat.errors.MissingTokenError].
Tokens are shown once when you create them in your profile; keep them out of source code and
logs.

## Closing the client

The client holds an HTTP connection pool. Use it as a context manager, or call `close()`:

```python
with NBAStat() as client:
    teams = client.teams.list()
```

## Your own HTTP client

Pass an `httpx.Client` to control proxies, TLS, or transports (for example
`httpx.MockTransport` in tests). The library does not close a client you pass in.

```python
import httpx
from nbastat import NBAStat

client = NBAStat(http_client=httpx.Client(proxy="http://proxy.internal:8080", timeout=10))
```

## Endpoints not wrapped yet

[`client.request(path, params)`][nbastat.client.NBAStat.request] sends a GET to any API path
with the same authentication, retries and errors, and returns the raw JSON body.
