from __future__ import annotations

from typing import Any, Dict, Optional


class NBAStatError(Exception):
    """Base class for every error this library raises."""


class APIConnectionError(NBAStatError):
    """The request never got a response (DNS, TLS, timeout, connection reset)."""


class APIStatusError(NBAStatError):
    """The API answered with an error status.

    Quote `request_id` when reporting a problem.

    Attributes:
        status_code (int): HTTP status code.
        code (str): Machine-readable error code from the API, e.g. `invalid_parameter`.
            `http_error` when the response had no JSON error body.
        message (str): Human-readable message from the API.
        request_id (str | None): The API's ID for the request.
        details (dict | None): Extra detail, such as which parameter was rejected.
    """

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        request_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(f"{status_code} {code}: {message}")
        self.status_code = status_code
        self.code = code
        self.message = message
        self.request_id = request_id
        self.details = details


class AuthenticationError(APIStatusError):
    """401: the token is missing, invalid, revoked, or API access is suspended."""


class NotFoundError(APIStatusError):
    """404: the endpoint or the requested record does not exist."""


class InvalidRequestError(APIStatusError):
    """422 (or 405): a parameter was rejected. See `details` for which one."""


class RateLimitError(APIStatusError):
    """429: the account's rolling hourly request limit is used up.

    Attributes:
        retry_after (float | None): Seconds until the API accepts requests again, from the
            `Retry-After` header.
    """

    def __init__(self, *args: Any, retry_after: Optional[float] = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.retry_after = retry_after


class ServerError(APIStatusError):
    """5xx: something failed on the NBA Stat side."""


class MissingTokenError(NBAStatError):
    """No API token was passed and NBASTAT_API_TOKEN is not set."""


def error_for_status(status_code: int) -> type:
    """Return the exception class for an HTTP error status."""
    if status_code == 401:
        return AuthenticationError
    if status_code == 404:
        return NotFoundError
    if status_code in (405, 422):
        return InvalidRequestError
    if status_code == 429:
        return RateLimitError
    if status_code >= 500:
        return ServerError
    return APIStatusError
