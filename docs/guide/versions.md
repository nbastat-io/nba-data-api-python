# Versions

Each release is generated from one version of the API's
[OpenAPI spec](https://nbastat.io/api/v1/openapi.json).

```python
import nbastat

nbastat.__version__        # package version, e.g. "0.1.1"
nbastat.API_SPEC_VERSION   # spec version it was built from, e.g. "1.2.0"
```

Both are also sent in the `User-Agent` header.

--8<-- "README.md:compat"

The [changelog](../changelog.md) lists what changed in each release.
