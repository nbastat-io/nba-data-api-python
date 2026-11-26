"""Release bookkeeping: the README table and the changelog must cover the current versions."""

from __future__ import annotations

import json
import re
from pathlib import Path

import nbastat

ROOT = Path(__file__).resolve().parent.parent


def compatibility_rows():
    section = (ROOT / "README.md").read_text().split("## Compatibility", 1)[1].split("\n## ", 1)[0]
    rows = {}
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and re.fullmatch(r"\d+\.\d+\.x", cells[0]):
            rows[cells[0]] = cells[1]
    return rows


def test_spec_version_matches_the_vendored_spec():
    spec = json.loads((ROOT / "spec" / "openapi.json").read_text())
    assert nbastat.API_SPEC_VERSION == spec["info"]["version"]


def test_readme_compatibility_table_has_the_current_release():
    major, minor = nbastat.__version__.split(".")[:2]
    series = f"{major}.{minor}.x"
    rows = compatibility_rows()
    assert series in rows, f"Add a '{series}' row to the README compatibility table"
    assert rows[series] == nbastat.API_SPEC_VERSION, (
        f"README says {series} targets spec {rows[series]}, but the package was generated from "
        f"{nbastat.API_SPEC_VERSION}"
    )


def test_changelog_has_the_current_release_and_its_spec_version():
    changelog = (ROOT / "CHANGELOG.md").read_text()
    match = re.search(rf"^## \[{re.escape(nbastat.__version__)}\].*?(?=^## \[|\Z)", changelog, re.M | re.S)
    assert match, f"Add a '## [{nbastat.__version__}]' entry to CHANGELOG.md"
    assert f"OpenAPI spec {nbastat.API_SPEC_VERSION}" in match.group(0)


def test_user_agent_names_both_versions():
    client = nbastat.NBAStat("t")
    assert client._headers["User-Agent"] == (
        f"nbastat-python/{nbastat.__version__} (api-spec {nbastat.API_SPEC_VERSION})"
    )
