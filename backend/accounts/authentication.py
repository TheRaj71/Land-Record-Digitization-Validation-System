from functools import lru_cache
import logging

import jwt
from jwt import PyJWKClient
import requests
from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import User

logger = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def _get_jwk_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url, cache_keys=True)


def fetch_clerk_user(clerk_user_id: str) -> dict:
    """Fetch user profile from Clerk Backend API when claims are absent in JWT."""
    secret_key = getattr(settings, "CLERK_SECRET_KEY", "")
    if not secret_key:
        raise AuthenticationFailed("Clerk secret key is not configured.")

    resp = requests.get(
        f"https://api.clerk.com/v1/users/{clerk_user_id}",
        headers={"Authorization": f"Bearer {secret_key}"},
        timeout=10,
    )
    if resp.status_code != 200:
        logger.warning("Clerk user lookup failed for %s with status %s", clerk_user_id, resp.status_code)
        raise AuthenticationFailed("Unable to retrieve user profile from Clerk.")

    data = resp.json()
    email_addresses = data.get("email_addresses") or []
    primary_id = data.get("primary_email_address_id")
    primary_email_obj = next(
        (item for item in email_addresses if item.get("id") == primary_id),
        email_addresses[0] if email_addresses else None,
    )
    email = (primary_email_obj or {}).get("email_address", "")
    verification = (primary_email_obj or {}).get("verification") or {}
    email_verified = verification.get("status") == "verified"

    first_name = data.get("first_name") or ""
    last_name = data.get("last_name") or ""
    full_name = f"{first_name} {last_name}".strip()

    return {
        "email": email,
        "email_verified": email_verified,
        "full_name": full_name,
    }


class ClerkJWTAuthentication(BaseAuthentication):
    """DRF authentication class that verifies Clerk RS256 session JWTs."""

    keyword = "Bearer"

    def authenticate_header(self, request) -> str:
        return self.keyword

    def authenticate(self, request):
        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        if not auth_header:
            return None

        parts = auth_header.split()
        if len(parts) != 2 or parts[0] != self.keyword:
            raise AuthenticationFailed("Invalid Authorization header format.")

        token = parts[1]
        payload = self._verify_token(token)

        clerk_user_id = payload.get("sub")
        if not clerk_user_id:
            raise AuthenticationFailed("Token is missing subject claim.")

        user = self._get_or_create_user(clerk_user_id, payload)
        if not user.is_active:
            raise AuthenticationFailed("User account is deactivated.")

        return (user, payload)

    def _verify_token(self, token: str) -> dict:
        jwks_url = getattr(settings, "CLERK_JWKS_URL", "")
        issuer = getattr(settings, "CLERK_ISSUER", "")
        if not jwks_url or not issuer:
            raise AuthenticationFailed("Clerk authentication is not configured.")

        try:
            jwk_client = _get_jwk_client(jwks_url)
            signing_key = jwk_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                issuer=issuer,
                options={"require": ["exp", "nbf", "iss", "sub"]},
            )
        except jwt.PyJWTError as exc:
            raise AuthenticationFailed(f"Invalid or expired token: {exc}") from exc

        authorized_parties = getattr(settings, "CLERK_AUTHORIZED_PARTIES", [])
        if authorized_parties:
            azp = payload.get("azp")
            if not azp or azp not in authorized_parties:
                raise AuthenticationFailed("Token authorized party is not allowed.")

        return payload

    def _get_or_create_user(self, clerk_user_id: str, payload: dict) -> User:
        user = User.objects.filter(clerk_user_id=clerk_user_id).first()
        if user is not None:
            return user

        email = payload.get("email") or ""
        email_verified = bool(payload.get("email_verified", False))
        full_name = payload.get("name") or payload.get("full_name") or ""

        if not email:
            profile = fetch_clerk_user(clerk_user_id)
            email = profile["email"]
            email_verified = profile["email_verified"]
            if not full_name:
                full_name = profile["full_name"]

        if not email:
            raise AuthenticationFailed("User email could not be determined.")

        bootstrap_emails = {
            e.lower() for e in getattr(settings, "BOOTSTRAP_ADMIN_EMAILS", [])
        }
        role = (
            User.Role.ADMIN
            if email_verified and email.lower() in bootstrap_emails
            else User.Role.USER
        )

        return User.objects.create_user(
            clerk_user_id=clerk_user_id,
            email=email,
            full_name=full_name,
            role=role,
        )
