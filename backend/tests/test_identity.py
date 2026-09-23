"""Flow F01: identity from the proxy headers, user upsert, role enforcement."""
import pytest
from conftest import TESTER, grant


def test_request_without_identity_is_rejected(client):
    r = client.get("/api/scope-items")
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "NOT_AUTHENTICATED"


def test_non_zennify_account_is_rejected(client):
    r = client.get("/api/me", headers={"X-Dev-User": "intruder@gmail.com"})
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "EMAIL_NOT_ZENNIFY"


def test_iap_prefixed_header_is_accepted(client, conn):
    r = client.get("/api/me", headers={"X-Goog-Authenticated-User-Email": "accounts.google.com:iap-user@zennify.com"})
    assert r.status_code == 200
    assert r.json()["email"] == "iap-user@zennify.com"


def test_sign_in_upserts_the_user_record(client, conn):
    assert client.get("/api/me", headers=TESTER).status_code == 200
    row = conn.execute("SELECT email, is_active FROM auth.app_user WHERE user_id='tester@zennify.com'").fetchone()
    assert row == {"email": "tester@zennify.com", "is_active": True}


def test_roles_are_read_from_user_role(client, conn):
    grant(conn, "steward@zennify.com", "GSIM_STEWARD")
    r = client.get("/api/me", headers={"X-Dev-User": "steward@zennify.com"})
    assert r.json()["roles"] == ["GSIM_STEWARD"]


def test_inactive_user_is_rejected(client, conn):
    conn.execute("INSERT INTO auth.app_user (user_id, email, is_active) VALUES ('gone@zennify.com','gone@zennify.com',false)")
    r = client.get("/api/me", headers={"X-Dev-User": "gone@zennify.com"})
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "USER_INACTIVE"


def test_auth_fails_closed_without_explicit_local_env(monkeypatch):
    """The invariant is not which mode is the default — that changed with
    v1.8.0, from the proxy to this application's own sign-in — it is that an
    unset environment never reaches the development stub. The stub trusts a
    header, so a deployment that fell back to it would trust anybody."""
    from app import config

    monkeypatch.delenv("ESTIMATOR_AUTH_MODE", raising=False)
    monkeypatch.delenv("ESTIMATOR_ENV", raising=False)
    assert config.auth_mode() != "stub"
    assert config.auth_mode() == "oauth"


def test_stub_headers_are_refused_in_iap_mode(client, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_AUTH_MODE", "iap")
    r = client.get("/api/me", headers=TESTER)
    assert r.status_code == 401  # no verified proxy assertion, no identity


def test_data_quality_is_the_administrator_s(client, conn):
    """Data Quality is part of the admin layer, and the admin layer is gated on
    one role. Holding GSIM_STEWARD is not holding ADMIN."""
    assert client.get("/api/data-quality", headers=TESTER).status_code == 403
    grant(conn, "steward.only@zennify.com", "GSIM_STEWARD")
    assert client.get("/api/data-quality", headers={"X-Dev-User": "steward.only@zennify.com"}).status_code == 403
    grant(conn, "admin@zennify.com", "ADMIN")
    r = client.get("/api/data-quality", headers={"X-Dev-User": "admin@zennify.com"})
    assert r.status_code == 200
    assert r.json()["v_blank_estimating_factor"]["count"] == 13


def test_auth_mode_is_trimmed_and_case_folded(monkeypatch):
    """A value pasted with a trailing newline is stored by every tool that
    handles it and then, until v1.21.2, fell past both real branches onto the
    development stub. Every other getter in config.py already strips."""
    from app import config

    for raw, expected in (("oauth ", "oauth"), (" IAP", "iap"), ("Stub", "stub"), ("\toauth\n", "oauth")):
        monkeypatch.setenv("ESTIMATOR_AUTH_MODE", raw)
        assert config.auth_mode() == expected


def test_auth_mode_refuses_a_value_it_does_not_recognise(monkeypatch):
    """Trimming alone would not have closed this: an unrecognised mode used to
    mean the unverified stub, so it is refused rather than guessed at."""
    from app import config

    for raw in ("google", "none", "off", "oauth2"):
        monkeypatch.setenv("ESTIMATOR_AUTH_MODE", raw)
        with pytest.raises(config.ConfigurationError):
            config.auth_mode()


def test_a_blank_auth_mode_falls_back_to_the_safe_default(monkeypatch):
    """os.environ.get returns '' for a set-but-empty variable, which is not the
    same as unset and did not take the default."""
    from app import config

    monkeypatch.setenv("ESTIMATOR_AUTH_MODE", "")
    monkeypatch.setenv("ESTIMATOR_ENV", "production")
    assert config.auth_mode() == "oauth"


def test_the_development_stub_is_refused_outside_a_local_environment(client, monkeypatch):
    """The gate three docstrings promised and none of them implemented. Even
    asked for by name, the stub is not available on a deployed service."""
    monkeypatch.setenv("ESTIMATOR_AUTH_MODE", "stub")
    for environment in ("development", "staging", "production"):
        monkeypatch.setenv("ESTIMATOR_ENV", environment)
        r = client.get("/api/me", headers=TESTER)
        assert r.status_code == 401, f"the stub was honoured with ESTIMATOR_ENV={environment}"


def test_the_development_stub_still_works_locally(client, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_AUTH_MODE", "stub")
    monkeypatch.setenv("ESTIMATOR_ENV", "local")
    assert client.get("/api/me", headers=TESTER).status_code == 200


def test_the_console_does_not_report_a_bypass_as_usable(monkeypatch):
    """console reported `usable` for stub in any environment, which put a green
    tick on the Health screen over an unauthenticated deployment."""
    from app.modules import console

    monkeypatch.setenv("ESTIMATOR_AUTH_MODE", "stub")
    monkeypatch.setenv("ESTIMATOR_ENV", "production")
    mode, usable, why = console._auth_mode_report()
    assert (mode, usable) == ("stub", False)
    assert "local" in why

    monkeypatch.setenv("ESTIMATOR_ENV", "local")
    assert console._auth_mode_report()[:2] == ("stub", True)

    monkeypatch.setenv("ESTIMATOR_AUTH_MODE", "banana")
    mode, usable, why = console._auth_mode_report()
    assert (mode, usable) == ("invalid", False) and "banana" in why
