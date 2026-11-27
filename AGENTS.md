# Agent notes

This repo is `nbastat`, the Python client library for the NBA Stat public REST API (`https://nbastat.io/api/v1`). The API itself is served by the PHP site in `/Users/lhe/Documents/projects/nbastat-site` (`api/v1/index.php`, spec `openapi.json`). The data behind it is collected by the admin app in `/Users/lhe/Documents/projects/nbastatsv2`.

Do not commit unless asked. Never commit API tokens.

## GitHub account: push as nbastat-io

This repo belongs to the `nbastat-io` GitHub account. This machine has two SSH keys, mapped in `~/.ssh/config`:

| Host in the remote URL | Key | GitHub account |
|---|---|---|
| `github.com` | `~/.ssh/id_ed25519` | `goal1860` (personal; no write access here) |
| `github-nbastat` | `~/.ssh/id_ed25519_nbastat` | `nbastat-io` |

The remote must stay `git@github-nbastat:nbastat-io/nba-data-api-python.git`. With `git@github.com:...` the push fails with `Permission to nbastat-io/nba-data-api-python.git denied to goal1860`; fix it with `git remote set-url origin git@github-nbastat:nbastat-io/nba-data-api-python.git`. `ssh -T git@github-nbastat` should answer `Hi nbastat-io!`. The same applies to any other repo under `nbastat-io/`.

The key only controls who can push. The commit author comes from git's `user.name`/`user.email`, and this machine has no global git identity, so without a repo setting git falls back to the macOS account name and a `@Liangs-MacBook-Pro.local` address, which shows a personal name on GitHub. This repo sets its own identity in `.git/config`: `nbastat-io <admin@nbastat.io>`. Check it with `git config user.email` before committing; in a fresh clone set it with `git config user.name nbastat-io && git config user.email admin@nbastat.io`. `nbastat-io` must be the only author: do not add `Co-Authored-By` lines (no AI co-author) to commits here. History was rewritten on 2026-11-26 to fix earlier commits. The `gh` CLI is not installed; GitHub website actions go through the Chrome profile signed in as `nbastat-io`.

## Develop

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q
.venv/bin/ruff check .
```

The system Python is 3.9; the package supports 3.9+, so keep `from __future__ import annotations` and `typing.Optional`/`List` (no `X | None` at runtime, no `slots=True` dataclasses).

## Keeping up with the API

- `spec/openapi.json` is a copy of `nbastat-site/openapi.json`. When the API changes, copy it again and run `python scripts/generate_models.py`.
- `src/nbastat/models.py` is generated. Do not edit it by hand.
- `tests/test_spec.py` fails when the models are stale, when a spec operation has no client method (add it to `client.py` and to `OPERATIONS` in the test), or when a method sends a query parameter the spec does not list. The API rejects unknown query keys, so this check matters.
- Bump `src/nbastat/_version.py` for a release.

The library is MIT-licensed (`LICENSE`, copyright NBA Stat). Use of the API itself is governed by https://nbastat.io/terms.

## Docs

The documentation site (MkDocs Material + mkdocstrings) is built from `docs/` and the docstrings, and published to GitHub Pages at https://nbastat-io.github.io/nba-data-api-python/ by `.github/workflows/docs.yml` on every push to `main`. Pull requests only build it.

- Build locally: `.venv/bin/pip install -e '.[docs]'` then `NO_MKDOCS_2_WARNING=1 .venv/bin/mkdocs build --strict` (or `mkdocs serve`). `--strict` fails on broken links and cross-references; keep it passing.
- Docstrings are Google style (`Args:`, `Returns:`, `Raises:`, `Example:`). Every public method needs one.
- Model and field descriptions live in `scripts/field_docs.py` (a description in the OpenAPI spec wins). The generator refuses to write `models.py` if a model or field has no description, so a new API field must be described there before regenerating.
- `docs/guide/versions.md` pulls the compatibility table from README.md between the `--8<-- [start:compat]` / `[end:compat]` markers; `docs/changelog.md` includes CHANGELOG.md. Keep links in those two files absolute or README-relative-safe.
- MkDocs 2.0 breaks the plugin system, so the `docs` extra pins `mkdocs<2`.
- The nbastat.io API page links to this site from its "Client libraries" section; it does not repeat Python usage.

## CI and releases

- `.github/workflows/ci.yml` runs ruff and pytest on Python 3.9–3.14, then builds the sdist and wheel and runs `twine check`. It is pinned to `ubuntu-24.04` because `ubuntu-latest` (26.04) has no Python 3.9.
- `.github/workflows/publish.yml` runs when a GitHub release is published. It reruns CI, checks the release tag equals `v` + `src/nbastat/_version.py`, and uploads to PyPI with trusted publishing (no token in GitHub; job environment `pypi`).
- To release: bump `_version.py`; update the README "Compatibility" table (one row per `major.minor.x` series, with the spec version from `API_SPEC_VERSION`) and add a `CHANGELOG.md` entry that names `OpenAPI spec X.Y.Z` and the release date; commit and push; then create a GitHub release with tag `vX.Y.Z` on `main`. `tests/test_versions.py` fails if the table row or changelog entry is missing or names a different spec version.
- `API_SPEC_VERSION` is generated into `models.py` from the spec's `info.version`; never set it by hand.
