"""Python client for the NBA Stat REST API (https://nbastat.io/developers/api)."""

from ._version import __version__
from .client import DEFAULT_BASE_URL, NBAStat, RateLimit
from .errors import (
    APIConnectionError,
    APIStatusError,
    AuthenticationError,
    InvalidRequestError,
    MissingTokenError,
    NBAStatError,
    NotFoundError,
    RateLimitError,
    ServerError,
)
from .models import *  # noqa: F401,F403
from .models import API_SPEC_VERSION
from .models import __all__ as _models
from .pagination import Page

__all__ = [
    "__version__",
    "API_SPEC_VERSION",
    "DEFAULT_BASE_URL",
    "NBAStat",
    "Page",
    "RateLimit",
    "NBAStatError",
    "APIConnectionError",
    "APIStatusError",
    "AuthenticationError",
    "InvalidRequestError",
    "MissingTokenError",
    "NotFoundError",
    "RateLimitError",
    "ServerError",
    *_models,
]
