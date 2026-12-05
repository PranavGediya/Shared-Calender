import base64
import hashlib
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from oauthlib.oauth2.rfc6749.errors import InvalidClientError, InvalidGrantError
from oauthlib.oauth2.rfc6749.parameters import parse_token_response

from app.google_calendar import SCOPES, create_oauth_flow
from app.main import auth_callback, auth_callback_redirect, auth_login
from app.schemas import OAuthCodeExchange


@pytest.mark.parametrize(
    ("oauth_error", "expected_detail"),
    [
        (
            InvalidGrantError,
            "Google rejected the authorization code. Start a fresh sign-in; if it persists, "
            "verify the OAuth client secret and redirect URI.",
        ),
        (
            InvalidClientError,
            "Google rejected the OAuth client credentials. Verify GOOGLE_CLIENT_ID and "
            "GOOGLE_CLIENT_SECRET in backend/.env.",
        ),
    ],
)
def test_oauth_exchange_errors_are_actionable(oauth_error, expected_detail):
    flow = Mock()
    flow.fetch_token.side_effect = oauth_error()
    with (
        patch("app.main.verify_oauth_state", return_value=True),
        patch("app.main.create_oauth_flow", return_value=flow),
    ):
        with pytest.raises(HTTPException) as raised:
            auth_callback(
                OAuthCodeExchange(
                    code="test-code",
                    state="test-state",
                    code_verifier="v" * 43,
                )
            )

    assert raised.value.status_code == 400
    assert raised.value.detail == expected_detail


def test_oauth_flow_uses_original_pkce_verifier():
    settings = SimpleNamespace(
        google_client_id="client-id",
        google_client_secret="client-secret",
        google_redirect_uri="http://localhost:8000/auth/callback",
    )
    with patch("app.google_calendar.get_settings", return_value=settings):
        flow = create_oauth_flow("signed-state", "v" * 43)

    assert flow.code_verifier == "v" * 43
    assert flow.autogenerate_code_verifier is False


def test_login_returns_verifier_for_authorization_challenge():
    settings = SimpleNamespace(
        google_client_id="client-id",
        google_client_secret="client-secret",
        google_redirect_uri="http://localhost:8000/auth/callback",
    )
    with (
        patch("app.google_calendar.get_settings", return_value=settings),
        patch("app.main.create_oauth_state", return_value="signed-state"),
    ):
        response = auth_login()

    params = parse_qs(urlparse(response["auth_url"]).query)
    verifier = response["code_verifier"]
    expected_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).decode("ascii").rstrip("=")
    assert params["code_challenge"] == [expected_challenge]
    assert params["code_challenge_method"] == ["S256"]


def test_requested_scopes_match_google_token_response():
    granted_scopes = (
        "https://www.googleapis.com/auth/userinfo.profile openid "
        "https://www.googleapis.com/auth/calendar.events "
        "https://www.googleapis.com/auth/userinfo.email"
    )
    token = parse_token_response(
        '{"access_token":"placeholder","token_type":"Bearer","scope":"'
        + granted_scopes
        + '"}',
        scope=SCOPES,
    )

    assert token.scope_changed is False


def test_google_callback_forwards_to_frontend_home():
    with (
        patch("app.main.settings", SimpleNamespace(frontend_origins=("http://frontend.test",))),
        patch("app.main.verify_oauth_state", return_value=True),
    ):
        response = auth_callback_redirect(
            code="one-time-code",
            state="signed-state",
            error=None,
            error_description=None,
        )

    location = urlparse(response.headers["location"])
    assert location.netloc == "frontend.test"
    assert location.path == "/"
    assert parse_qs(location.query) == {
        "code": ["one-time-code"],
        "state": ["signed-state"],
    }
