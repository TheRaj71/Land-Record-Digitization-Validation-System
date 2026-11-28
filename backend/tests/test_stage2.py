import hashlib
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from audit.models import AuditLog
from cases.models import Case
from cases.services import InvalidTransitionError, transition
from documents.models import Document

from .test_stage1 import _generate_rsa_keypair, _make_token

User = get_user_model()

VALID_PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
VALID_PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"


@override_settings(
    CLERK_ISSUER="https://clerk.example.dev",
    CLERK_JWKS_URL="https://clerk.example.dev/.well-known/jwks.json",
    CLERK_AUTHORIZED_PARTIES=["http://localhost:5173"],
    STORAGE_BACKEND="local",
)
class Stage2CasesDocumentsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.private_key, cls.public_key = _generate_rsa_keypair()

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.media_override = override_settings(MEDIA_ROOT=self.temp_dir.name)
        self.media_override.enable()

        self.jwk_patcher = patch(
            "accounts.authentication.PyJWKClient.get_signing_key_from_jwt",
            return_value=SimpleNamespace(key=self.public_key),
        )
        self.jwk_patcher.start()

        self.client = APIClient()
        self.owner = User.objects.create_user(
            clerk_user_id="owner_1",
            email="owner@example.com",
            role=User.Role.USER,
        )
        self.other_user = User.objects.create_user(
            clerk_user_id="other_1",
            email="other@example.com",
            role=User.Role.USER,
        )
        self.admin = User.objects.create_user(
            clerk_user_id="admin_1",
            email="admin@example.com",
            role=User.Role.ADMIN,
        )
        self.owner_token = _make_token(self.private_key, sub="owner_1")
        self.other_token = _make_token(self.private_key, sub="other_1")
        self.admin_token = _make_token(self.private_key, sub="admin_1")

    def tearDown(self):
        self.jwk_patcher.stop()
        self.media_override.disable()
        self.temp_dir.cleanup()

    def _create_case_payload(self):
        return {
            "claimed_survey_number": "123/4",
            "claimed_village": "Kharadi",
            "claimed_tehsil": "Haveli",
            "claimed_district": "Pune",
            "claimed_state": "Maharashtra",
            "claimed_area_value": "2.5000",
            "claimed_area_unit": "ACRE",
            "claimed_owner_name": "Ramesh Patil",
        }

    def test_user_creates_case_uploads_2_files_and_submits(self):
        create_resp = self.client.post(
            "/api/cases/",
            self._create_case_payload(),
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.owner_token}",
        )
        self.assertEqual(create_resp.status_code, 201)
        case_id = create_resp.json()["id"]
        self.assertTrue(create_resp.json()["reference_no"].startswith("LR-"))

        # Upload PDF and PNG
        pdf_file = SimpleUploadedFile("deed.pdf", VALID_PDF_BYTES, content_type="application/pdf")
        png_file = SimpleUploadedFile("map.png", VALID_PNG_BYTES, content_type="image/png")

        up1 = self.client.post(
            f"/api/cases/{case_id}/documents/",
            {"file": pdf_file, "doc_type_user": "SALE_DEED"},
            format="multipart",
            HTTP_AUTHORIZATION=f"Bearer {self.owner_token}",
        )
        self.assertEqual(up1.status_code, 201)
        self.assertEqual(up1.json()["sha256"], hashlib.sha256(VALID_PDF_BYTES).hexdigest())

        up2 = self.client.post(
            f"/api/cases/{case_id}/documents/",
            {"file": png_file, "doc_type_user": "SITE_MAP"},
            format="multipart",
            HTTP_AUTHORIZATION=f"Bearer {self.owner_token}",
        )
        self.assertEqual(up2.status_code, 201)

        # Submit
        with patch("cases.views.launch_pipeline_async") as mock_launch:
            sub_resp = self.client.post(
                f"/api/cases/{case_id}/submit/",
                HTTP_AUTHORIZATION=f"Bearer {self.owner_token}",
            )
        self.assertEqual(sub_resp.status_code, 200)
        self.assertEqual(sub_resp.json()["status"], "SUBMITTED")
        mock_launch.assert_called_once()
        self.assertTrue(AuditLog.objects.filter(action="CASE_STATUS_CHANGE", entity_id=case_id).exists())

    def test_magic_byte_validation_rejects_fake_pdf(self):
        case = Case.objects.create(applicant=self.owner, **self._create_case_payload())
        fake_pdf = SimpleUploadedFile("fake.pdf", b"not actually a pdf", content_type="application/pdf")

        resp = self.client.post(
            f"/api/cases/{case.id}/documents/",
            {"file": fake_pdf},
            format="multipart",
            HTTP_AUTHORIZATION=f"Bearer {self.owner_token}",
        )
        self.assertEqual(resp.status_code, 400)

    def test_object_level_permissions_block_other_user_allow_admin(self):
        case = Case.objects.create(applicant=self.owner, **self._create_case_payload())
        pdf_file = SimpleUploadedFile("deed.pdf", VALID_PDF_BYTES, content_type="application/pdf")
        up = self.client.post(
            f"/api/cases/{case.id}/documents/",
            {"file": pdf_file},
            format="multipart",
            HTTP_AUTHORIZATION=f"Bearer {self.owner_token}",
        )
        doc_id = up.json()["id"]

        # Other user cannot read case, upload, get URL, or delete
        self.assertEqual(
            self.client.get(f"/api/cases/{case.id}/", HTTP_AUTHORIZATION=f"Bearer {self.other_token}").status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/documents/{doc_id}/url/", HTTP_AUTHORIZATION=f"Bearer {self.other_token}").status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f"/api/documents/{doc_id}/", HTTP_AUTHORIZATION=f"Bearer {self.other_token}").status_code,
            403,
        )

        # Admin can read case, get signed URL (audit logged), and set doc_type_final
        self.assertEqual(
            self.client.get(f"/api/cases/{case.id}/", HTTP_AUTHORIZATION=f"Bearer {self.admin_token}").status_code,
            200,
        )
        url_resp = self.client.get(
            f"/api/documents/{doc_id}/url/",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(url_resp.status_code, 200)
        self.assertEqual(url_resp.json()["expires_in"], 300)
        self.assertTrue(AuditLog.objects.filter(action="DOCUMENT_SIGNED_URL", entity_id=doc_id).exists())

        patch_doc = self.client.patch(
            f"/api/documents/{doc_id}/",
            {"doc_type_final": "SALE_DEED"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(patch_doc.status_code, 200)
        self.assertEqual(patch_doc.json()["doc_type_final"], "SALE_DEED")

    def test_status_machine_rejects_illegal_transitions(self):
        case = Case.objects.create(applicant=self.owner, **self._create_case_payload())
        with self.assertRaises(InvalidTransitionError):
            transition(case, Case.Status.APPROVED, actor=self.admin)

        transition(case, Case.Status.SUBMITTED, actor=self.owner)
        with self.assertRaises(InvalidTransitionError):
            transition(case, Case.Status.APPROVED, actor=self.admin)
