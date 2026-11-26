"""Keep the client in step with spec/openapi.json."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import fields
from pathlib import Path

import pytest

import nbastat
from nbastat import models

from .conftest import meta, ok

ROOT = Path(__file__).resolve().parent.parent
SPEC = json.loads((ROOT / "spec" / "openapi.json").read_text())

# operationId -> (resource, method). Path parameters are passed positionally.
OPERATIONS = {
    "listTeams": ("teams", "list"),
    "getTeam": ("teams", "get"),
    "getTeamGameLog": ("teams", "game_log"),
    "listPlayers": ("players", "list"),
    "getPlayer": ("players", "get"),
    "getPlayerGameLog": ("players", "game_log"),
    "listPlayerMovements": ("player_movements", "list"),
    "getPlayerMovement": ("player_movements", "get"),
    "listInjuries": ("injuries", "list"),
    "listGames": ("games", "list"),
    "getGame": ("games", "get"),
    "getGameBoxscore": ("games", "boxscore"),
    "getGameLineup": ("games", "lineup"),
    "getGameInjuries": ("games", "injuries"),
    "listDraftKingsSlates": ("draftkings", "slates"),
    "getDraftKingsSlate": ("draftkings", "slate"),
    "getDraftKingsSlateSalaries": ("draftkings", "salaries"),
}


def resolve(parameter):
    if "$ref" in parameter:
        return SPEC["components"]["parameters"][parameter["$ref"].rsplit("/", 1)[-1]]
    return parameter


def operations():
    for path, item in SPEC["paths"].items():
        for verb, operation in item.items():
            if verb == "get":
                yield path, operation


def test_models_are_generated_from_the_current_spec():
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_models.py"), "--check"])
    assert result.returncode == 0, "Run: python scripts/generate_models.py"


def test_every_spec_operation_has_a_client_method():
    assert {op["operationId"] for _, op in operations()} == set(OPERATIONS)


@pytest.mark.parametrize("path,operation", list(operations()), ids=lambda v: v if isinstance(v, str) else "")
def test_method_hits_the_spec_path_with_spec_parameters(client, recorder, path, operation):
    params = [resolve(p) for p in operation.get("parameters", [])]
    path_params = [p["name"] for p in params if p["in"] == "path"]
    query = {p["name"]: p for p in params if p["in"] == "query"}
    paginated = "page" in query

    def sample(param):
        schema = param["schema"]
        if "enum" in schema:
            return schema["enum"][0]
        if schema.get("format") == "date":
            return "2026-11-01"
        if param["name"] == "season":
            return "2026-27"
        if schema.get("type") == "string":
            return "x"
        return 7

    recorder.handler = lambda request: ok([] if paginated or path == "/teams" else {}, meta() if paginated else None)
    resource, method = OPERATIONS[operation["operationId"]]
    getattr(getattr(client, resource), method)(*[11] * len(path_params), **{n: sample(p) for n, p in query.items()})

    request = recorder.requests[-1]
    expected = "/api/v1" + re.sub(r"\{[^}]+\}", "11", path)
    assert request.url.path == expected
    assert set(request.url.params) == set(query)


def test_every_spec_schema_field_is_on_its_model():
    schemas = SPEC["components"]["schemas"]
    for name in models.__all__:
        if name not in schemas:
            continue
        schema = schemas[name]
        expected = set()
        for part in schema.get("allOf", [schema]):
            part = schemas[part["$ref"].rsplit("/", 1)[-1]] if "$ref" in part else part
            expected |= set(part.get("properties", {}))
        assert {f.name for f in fields(getattr(models, name))} == expected, name


def test_public_exports():
    for name in nbastat.__all__:
        assert hasattr(nbastat, name), name
