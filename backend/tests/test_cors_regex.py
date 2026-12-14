"""CORS_ORIGIN_REGEX is allowed on staging only (lane B0-SAFETY)."""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
import textwrap

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core.config import Settings

PREVIEW_REGEX = r"https://av-suite-[a-z0-9-]+-aarogya-virohan\.vercel\.app"
GOOD_ORIGIN = "https://av-suite-crm-git-feature-x-aarogya-virohan.vercel.app"
BAD_ORIGIN = "https://evil.example.com"

BASE = {
    "_env_file": None,
    "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
    "JWT_SECRET_KEY": secrets.token_hex(32),
    "PLATFORM_MFA_KEY": Fernet.generate_key().decode(),
    "SUPABASE_URL": "https://test.invalid",
    "SUPABASE_SECRET_KEY": "test-only",
}


def make(**updates) -> Settings:
    return Settings(**{**BASE, **updates})


def test_regex_accepted_on_staging():
    cfg = make(ENVIRONMENT="staging", CORS_ORIGIN_REGEX=PREVIEW_REGEX)
    assert cfg.CORS_ORIGIN_REGEX == PREVIEW_REGEX
    assert cfg.cors_origin_regex == PREVIEW_REGEX


@pytest.mark.parametrize("environment", ["production", "development", "test", "Production"])
def test_regex_rejected_outside_staging(environment):
    with pytest.raises(ValidationError) as exc:
        make(ENVIRONMENT=environment, CORS_ORIGIN_REGEX=PREVIEW_REGEX)
    assert PREVIEW_REGEX not in str(exc.value)


@pytest.mark.parametrize("environment", ["production", "development", "staging"])
def test_empty_regex_is_default_everywhere(environment):
    cfg = make(ENVIRONMENT=environment)
    assert cfg.CORS_ORIGIN_REGEX == ""
    assert cfg.cors_origin_regex is None


@pytest.mark.parametrize("pattern", [".*", ".+", "https://.*", "(", "[a-"])
def test_catch_all_or_broken_regex_rejected_on_staging(pattern):
    with pytest.raises(ValidationError):
        make(ENVIRONMENT="staging", CORS_ORIGIN_REGEX=pattern)


def test_wildcard_in_cors_origins_is_still_rejected():
    with pytest.raises(ValidationError):
        make(ENVIRONMENT="staging", CORS_ORIGINS="*", CORS_ORIGIN_REGEX=PREVIEW_REGEX)


_PROBE = textwrap.dedent(
    """
    import sys
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    for origin in sys.argv[1:]:
        r = client.options(
            "/health",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )
        print(origin, "|", r.headers.get("access-control-allow-origin"))
    """
)


def _probe(env_updates: dict, origins: list[str]) -> dict[str, str | None]:
    env = {**os.environ, **env_updates}
    env.pop("CORS_ORIGIN_REGEX", None) if "CORS_ORIGIN_REGEX" not in env_updates else None
    out = subprocess.run(
        [sys.executable, "-c", _PROBE, *origins],
        env={**env, "PYTHONPATH": os.getcwd()},
        capture_output=True,
        text=True,
        timeout=120,
        cwd=os.getcwd(),
    )
    assert out.returncode == 0, out.stderr[-2000:]
    result = {}
    for line in out.stdout.splitlines():
        if " | " in line:
            origin, header = line.rsplit(" | ", 1)
            result[origin] = None if header == "None" else header
    return result


def test_staging_app_gives_cors_headers_to_matching_preview_origin():
    result = _probe(
        {"ENVIRONMENT": "staging", "CORS_ORIGIN_REGEX": PREVIEW_REGEX},
        [GOOD_ORIGIN, BAD_ORIGIN],
    )
    assert result[GOOD_ORIGIN] == GOOD_ORIGIN
    assert result[BAD_ORIGIN] is None


def test_app_without_regex_gives_no_cors_headers_to_preview_origin():
    result = _probe({"ENVIRONMENT": "staging"}, [GOOD_ORIGIN])
    assert result[GOOD_ORIGIN] is None


def test_listed_origin_still_works_with_regex_set():
    result = _probe(
        {
            "ENVIRONMENT": "staging",
            "CORS_ORIGINS": "https://staging-crm.example.test",
            "CORS_ORIGIN_REGEX": PREVIEW_REGEX,
        },
        ["https://staging-crm.example.test"],
    )
    assert result["https://staging-crm.example.test"] == "https://staging-crm.example.test"
