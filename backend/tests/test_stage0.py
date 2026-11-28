import uuid

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from audit.models import AuditLog
from audit.utils import log as audit_log

User = get_user_model()


class Stage0FoundationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_health_endpoint_returns_200(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_custom_user_uses_uuid_and_unusable_password(self):
        user = User.objects.create_user(
            clerk_user_id="user_test_123",
            email="citizen@example.com",
            full_name="Test Citizen",
        )
        self.assertIsInstance(user.id, uuid.UUID)
        self.assertEqual(user.role, User.Role.USER)
        self.assertFalse(user.has_usable_password())

    def test_audit_log_helper_records_entry(self):
        user = User.objects.create_user(
            clerk_user_id="user_audit_123",
            email="audit@example.com",
        )
        entry = audit_log(
            actor=user,
            action="TEST_ACTION",
            entity=user,
            details={"note": "stage0"},
            ip="127.0.0.1",
        )
        self.assertEqual(AuditLog.objects.count(), 1)
        self.assertEqual(entry.entity_type, "User")
        self.assertEqual(entry.entity_id, str(user.id))
        self.assertEqual(entry.details, {"note": "stage0"})
