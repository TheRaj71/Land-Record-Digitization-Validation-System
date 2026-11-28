import time
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from audit.models import AuditLog

User = get_user_model()


def _generate_rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    return private_key, public_key


def _make_token(private_key, sub="user_clerk_1", iss="https://clerk.example.dev", azp="http://localhost:5173", exp_offset=300, **extra):
    now = int(time.time())
    payload = {
        "sub": sub,
        "iss": iss,
        "azp": azp,
        "nbf": now - 10,
        "exp": now + exp_offset,
        **extra,
    }
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": "test-kid"})


@override_settings(
    CLERK_ISSUER="https://clerk.example.dev",
    CLERK_JWKS_URL="https://clerk.example.dev/.well-known/jwks.json",
    CLERK_AUTHORIZED_PARTIES=["http://localhost:5173"],
    BOOTSTRAP_ADMIN_EMAILS=["admin@example.com"],
)
class Stage1AuthTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.private_key, cls.public_key = _generate_rsa_keypair()
        cls.other_private_key, _ = _generate_rsa_keypair()

    def setUp(self):
        self.client = APIClient()
        self.jwk_patcher = patch(
            "accounts.authentication.PyJWKClient.get_signing_key_from_jwt",
            return_value=SimpleNamespace(key=self.public_key),
        )
        self.jwk_patcher.start()

    def tearDown(self):
        self.jwk_patcher.stop()

    def test_missing_token_returns_401(self):
        response = self.client.get("/api/me/")
        self.assertEqual(response.status_code, 401)

    def test_valid_jwt_provisions_user_and_returns_me(self):
        token = _make_token(
            self.private_key,
            sub="user_100",
            email="citizen@example.com",
            email_verified=True,
            name="Citizen One",
        )
        response = self.client.get("/api/me/", HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["email"], "citizen@example.com")
        self.assertEqual(data["role"], "USER")
        self.assertEqual(data["full_name"], "Citizen One")

    def test_bootstrap_admin_email_verified_becomes_admin(self):
        token = _make_token(
            self.private_key,
            sub="user_admin_1",
            email="admin@example.com",
            email_verified=True,
            name="Admin One",
        )
        response = self.client.get("/api/me/", HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"], "ADMIN")

    def test_expired_wrong_issuer_wrong_azp_and_forged_tokens_return_401(self):
        expired = _make_token(self.private_key, exp_offset=-60, email="a@example.com")
        wrong_iss = _make_token(self.private_key, iss="https://evil.example.com", email="a@example.com")
        wrong_azp = _make_token(self.private_key, azp="https://evil-app.com", email="a@example.com")
        forged = _make_token(self.other_private_key, email="a@example.com")

        for bad_token in (expired, wrong_iss, wrong_azp, forged):
            resp = self.client.get("/api/me/", HTTP_AUTHORIZATION=f"Bearer {bad_token}")
            self.assertEqual(resp.status_code, 401)

    def test_user_forbidden_on_admin_endpoints(self):
        token = _make_token(
            self.private_key,
            sub="user_regular",
            email="regular@example.com",
            email_verified=True,
        )
        resp = self.client.get("/api/admin/users/", HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(resp.status_code, 403)

    def test_admin_can_promote_and_cannot_demote_last_admin(self):
        admin = User.objects.create_user(
            clerk_user_id="admin_1",
            email="admin@example.com",
            role=User.Role.ADMIN,
        )
        citizen = User.objects.create_user(
            clerk_user_id="citizen_1",
            email="citizen@example.com",
            role=User.Role.USER,
        )
        admin_token = _make_token(self.private_key, sub="admin_1")

        # Cannot demote last remaining admin
        demote_self = self.client.patch(
            f"/api/admin/users/{admin.id}/role/",
            {"role": "USER"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {admin_token}",
        )
        self.assertEqual(demote_self.status_code, 400)

        # Promote citizen to ADMIN
        promote = self.client.patch(
            f"/api/admin/users/{citizen.id}/role/",
            {"role": "ADMIN"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {admin_token}",
        )
        self.assertEqual(promote.status_code, 200)
        self.assertEqual(promote.json()["role"], "ADMIN")
        self.assertTrue(AuditLog.objects.filter(action="ROLE_CHANGE", entity_id=str(citizen.id)).exists())

    def test_deactivated_user_rejected(self):
        admin = User.objects.create_user(
            clerk_user_id="admin_2",
            email="admin2@example.com",
            role=User.Role.ADMIN,
        )
        citizen = User.objects.create_user(
            clerk_user_id="citizen_2",
            email="citizen2@example.com",
            role=User.Role.USER,
        )
        admin_token = _make_token(self.private_key, sub="admin_2")
        citizen_token = _make_token(self.private_key, sub="citizen_2")

        resp = self.client.patch(
            f"/api/admin/users/{citizen.id}/active/",
            {"is_active": False},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {admin_token}",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="USER_ACTIVE_CHANGE", entity_id=str(citizen.id)).exists())

        me_resp = self.client.get("/api/me/", HTTP_AUTHORIZATION=f"Bearer {citizen_token}")
        self.assertEqual(me_resp.status_code, 401)
