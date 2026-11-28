import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from ai.extract import extract_document_fields, normalize_area_value
from ai.models import ExtractedField, FieldRevision
from audit.models import AuditLog
from cases.models import Case
from documents import storage
from documents.models import Document

from .test_stage1 import _generate_rsa_keypair, _make_token

User = get_user_model()


@override_settings(
    CLERK_ISSUER="https://clerk.example.dev",
    CLERK_JWKS_URL="https://clerk.example.dev/.well-known/jwks.json",
    CLERK_AUTHORIZED_PARTIES=["http://localhost:5173"],
    STORAGE_BACKEND="local",
    SARVAM_API_KEY="test-sarvam-key",
    GEMINI_API_KEY="",
    TYPESAFE_API_KEY="",
)
class Stage4ExtractReviewTests(TestCase):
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
        self.user = User.objects.create_user(
            clerk_user_id="user_s4",
            email="user_s4@example.com",
            role=User.Role.USER,
        )
        self.admin = User.objects.create_user(
            clerk_user_id="admin_s4",
            email="admin_s4@example.com",
            role=User.Role.ADMIN,
        )
        self.user_token = _make_token(self.private_key, sub="user_s4")
        self.admin_token = _make_token(self.private_key, sub="admin_s4")

        self.case = Case.objects.create(
            applicant=self.user,
            status=Case.Status.AI_REVIEWED,
            claimed_survey_number="123/4",
            claimed_village="Kharadi",
            claimed_tehsil="Haveli",
            claimed_district="Pune",
            claimed_state="Maharashtra",
            claimed_owner_name="Ramesh Patil",
        )
        storage.put("cases/s4/id.pdf", b"%PDF-1.4 id", "application/pdf")
        self.id_doc = Document.objects.create(
            case=self.case,
            uploaded_by=self.user,
            doc_type_ai=Document.DocType.ID_PROOF,
            file_key="cases/s4/id.pdf",
            file_name="aadhaar.pdf",
            mime_type="application/pdf",
            size_bytes=11,
            sha256="idhash",
            ocr_status=Document.OcrStatus.DONE,
            ocr_text="Government of India Name: Ramesh Patil DOB: 1985-04-12 Aadhaar: 1234 5678 9012",
            ocr_pages=[{"page": 1, "text": "Government of India Name: Ramesh Patil DOB: 1985-04-12 Aadhaar: 1234 5678 9012", "avg_confidence": 0.9}],
        )

    def tearDown(self):
        self.jwk_patcher.stop()
        self.media_override.disable()
        self.temp_dir.cleanup()

    @patch("ai.extract._run_sarvam_doc_extract")
    def test_extract_masks_id_last4_caps_hallucinated_snippet_and_creates_missing(self, mock_extract):
        mock_extract.return_value = {
            "result": {
                "id_type": "AADHAAR",
                "holder_name": "Ramesh Patil",
                "date_of_birth": "12/04/1985",
                "id_last4": "1234 5678 9012",
                "unexpected_llm_key": "should-be-dropped",
            },
            "annotations": {
                "id_type": {"confidence": 0.95, "page": 1, "snippet": "Government of India"},
                "holder_name": {"confidence": 0.95, "page": 1, "snippet": "COMPLETELY HALLUCINATED SNIPPET XYZ"},
                "id_last4": {"confidence": 0.98, "page": 1, "snippet": "1234 5678 9012"},
            },
            "source_map": {},
        }

        fields = extract_document_fields(self.id_doc)
        by_key = {f.key: f for f in fields}

        self.assertNotIn("unexpected_llm_key", by_key)
        self.assertEqual(by_key["id_last4"].current_value, "9012")
        self.assertEqual(len(by_key["id_last4"].current_value), 4)
        self.assertEqual(by_key["date_of_birth"].current_value, "1985-04-12")
        # Hallucinated snippet must cap confidence at 0.5
        self.assertLessEqual(by_key["holder_name"].confidence, 0.5)
        # Missing address must still create a MISSING row
        self.assertEqual(by_key["address"].status, ExtractedField.Status.MISSING)
        self.assertIsNone(by_key["address"].current_value)

    @patch("ai.extract._run_sarvam_doc_extract")
    def test_admin_review_edit_confirm_revert_and_search(self, mock_extract):
        mock_extract.return_value = {
            "result": {
                "id_type": "AADHAAR",
                "holder_name": "Ramesh Patl",
                "id_last4": "9012",
            },
            "annotations": {
                "id_type": {"confidence": 0.95, "page": 1, "snippet": "Government of India"},
                "holder_name": {"confidence": 0.65, "page": 1, "snippet": "Name: Ramesh Patil"},
                "id_last4": {"confidence": 0.92, "page": 1, "snippet": "9012"},
            },
            "source_map": {},
        }
        extract_document_fields(self.id_doc)

        # Review endpoint returns signed URL + low-confidence fields first
        review_resp = self.client.get(
            f"/api/admin/cases/{self.case.id}/review/",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(review_resp.status_code, 200)
        doc_data = review_resp.json()["documents"][0]
        self.assertIn("signed_url", doc_data)
        confidences = [f["confidence"] for f in doc_data["fields"]]
        self.assertEqual(confidences, sorted(confidences))

        holder_field = ExtractedField.objects.get(document=self.id_doc, key="holder_name")

        # Edit requires reason >= 3 chars
        bad_edit = self.client.patch(
            f"/api/admin/fields/{holder_field.id}/",
            {"value": "Ramesh Patil", "reason": "ok"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(bad_edit.status_code, 400)

        # Valid edit keeps ai_value intact and records FieldRevision + AuditLog
        edit_resp = self.client.patch(
            f"/api/admin/fields/{holder_field.id}/",
            {"value": "Ramesh Patil", "reason": "OCR typo fixed"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(edit_resp.status_code, 200)
        holder_field.refresh_from_db()
        self.assertEqual(holder_field.ai_value, "Ramesh Patl")
        self.assertEqual(holder_field.current_value, "Ramesh Patil")
        self.assertEqual(holder_field.status, ExtractedField.Status.EDITED)
        self.assertEqual(FieldRevision.objects.filter(extracted_field=holder_field).count(), 1)
        self.assertTrue(AuditLog.objects.filter(action="FIELD_EDIT", entity_id=str(holder_field.id)).exists())

        # Search by extracted field value or survey number finds case
        search_resp = self.client.get(
            "/api/cases/?search=9012",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(search_resp.status_code, 200)
        self.assertEqual(search_resp.json()["count"], 1)

        # Confirm and revert
        id_field = ExtractedField.objects.get(document=self.id_doc, key="id_type")
        conf_resp = self.client.post(
            f"/api/admin/fields/{id_field.id}/confirm/",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(conf_resp.status_code, 200)
        self.assertEqual(conf_resp.json()["status"], ExtractedField.Status.CONFIRMED)

        rev_resp = self.client.post(
            f"/api/admin/fields/{holder_field.id}/revert/",
            {"reason": "Undo manual edit"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(rev_resp.status_code, 200)
        self.assertEqual(rev_resp.json()["current_value"], "Ramesh Patl")
        self.assertEqual(FieldRevision.objects.filter(extracted_field=holder_field).count(), 2)

        # History endpoint returns revisions and audit logs
        hist_resp = self.client.get(
            f"/api/admin/cases/{self.case.id}/history/",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(hist_resp.status_code, 200)
        self.assertGreaterEqual(len(hist_resp.json()["field_revisions"]), 2)
        self.assertGreaterEqual(len(hist_resp.json()["audit_logs"]), 3)

    def test_area_normalisation_compound_and_bigha(self):
        compound, ok = normalize_area_value("2 acre 10 guntha")
        self.assertTrue(ok)
        self.assertAlmostEqual(compound["area_sqm"], round(2 * 4046.8564 + 10 * 101.17, 4), places=2)

        bigha, ok2 = normalize_area_value("3 bigha")
        self.assertTrue(ok2)
        self.assertIsNone(bigha["area_sqm"])
        self.assertTrue(bigha.get("needs_manual_conversion"))
