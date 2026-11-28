from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from ai.models import Decision
from audit.utils import log as audit_log
from cases.models import Case
from complaints.models import AdminRequest, Complaint
from lands.models import LandParcel

from .test_stage1 import _generate_rsa_keypair, _make_token

User = get_user_model()


@override_settings(
    CLERK_ISSUER="https://clerk.example.dev",
    CLERK_JWKS_URL="https://clerk.example.dev/.well-known/jwks.json",
    CLERK_AUTHORIZED_PARTIES=["http://localhost:5173"],
    STORAGE_BACKEND="local",
    GEMINI_API_KEY="",
    TYPESAFE_API_KEY="",
)
class Stage7AdminToolsSeedTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.private_key, cls.public_key = _generate_rsa_keypair()

    def setUp(self):
        self.jwk_patcher = patch(
            "accounts.authentication.PyJWKClient.get_signing_key_from_jwt",
            return_value=SimpleNamespace(key=self.public_key),
        )
        self.jwk_patcher.start()
        self.client = APIClient()

        self.user = User.objects.create_user(
            clerk_user_id="user_s7",
            email="user_s7@example.com",
            role=User.Role.USER,
        )
        self.admin = User.objects.create_user(
            clerk_user_id="admin_s7",
            email="admin_s7@example.com",
            role=User.Role.ADMIN,
        )
        self.user_token = _make_token(self.private_key, sub="user_s7")
        self.admin_token = _make_token(self.private_key, sub="admin_s7")

    def tearDown(self):
        self.jwk_patcher.stop()

    def test_admin_queue_audit_and_stats_endpoints(self):
        c_low = Case.objects.create(
            applicant=self.user,
            status=Case.Status.AI_REVIEWED,
            claimed_survey_number="1/1",
            claimed_village="V1",
            claimed_tehsil="T1",
            claimed_district="D1",
            claimed_state="S1",
            claimed_owner_name="Owner One",
        )
        c_high = Case.objects.create(
            applicant=self.user,
            status=Case.Status.UNDER_REVIEW,
            claimed_survey_number="2/2",
            claimed_village="V2",
            claimed_tehsil="T2",
            claimed_district="D2",
            claimed_state="S2",
            claimed_owner_name="Owner Two",
        )
        Decision.objects.create(case=c_low, version=1, score=45.0, recommendation=Decision.Recommendation.RECOMMEND_REJECT)
        Decision.objects.create(case=c_high, version=1, score=92.0, recommendation=Decision.Recommendation.RECOMMEND_APPROVE)
        audit_log(actor=self.admin, action="TEST_AUDIT", entity=c_low)

        # USER gets 403 on all admin endpoints
        for url in ("/api/admin/queue/", "/api/admin/audit/", "/api/admin/stats/"):
            self.assertEqual(
                self.client.get(url, HTTP_AUTHORIZATION=f"Bearer {self.user_token}").status_code,
                403,
            )

        # Queue sorted by score ascending puts c_low (45.0) first
        q_resp = self.client.get("/api/admin/queue/?sort=score", HTTP_AUTHORIZATION=f"Bearer {self.admin_token}")
        self.assertEqual(q_resp.status_code, 200)
        results = q_resp.json()["results"]
        self.assertEqual(results[0]["id"], str(c_low.id))
        self.assertEqual(results[0]["latest_score"], 45.0)

        # Audit log filter
        a_resp = self.client.get("/api/admin/audit/?action=TEST_AUDIT", HTTP_AUTHORIZATION=f"Bearer {self.admin_token}")
        self.assertEqual(a_resp.status_code, 200)
        self.assertEqual(a_resp.json()["count"], 1)

        # Stats
        s_resp = self.client.get("/api/admin/stats/", HTTP_AUTHORIZATION=f"Bearer {self.admin_token}")
        self.assertEqual(s_resp.status_code, 200)
        stats = s_resp.json()
        self.assertEqual(stats["counts_by_status"]["AI_REVIEWED"], 1)
        self.assertEqual(stats["counts_by_status"]["UNDER_REVIEW"], 1)
        self.assertAlmostEqual(stats["average_ai_score"], 68.5, places=1)

    def test_seed_demo_is_idempotent(self):
        call_command("seed_demo")
        call_command("seed_demo")

        self.assertEqual(Case.objects.filter(reference_no__startswith="LR-2026-00010").count(), 5)
        self.assertEqual(LandParcel.objects.filter(survey_number="500/1").count(), 1)
        self.assertGreaterEqual(Complaint.objects.count(), 1)
        self.assertGreaterEqual(AdminRequest.objects.count(), 1)
