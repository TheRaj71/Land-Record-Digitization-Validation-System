import io
import json
import tempfile
import zipfile
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from ai.models import AIRun
from ai.ocr import ocr_document
from ai.pipeline import run_pipeline
from cases.models import Case
from documents import storage
from documents.models import Document

from .test_stage1 import _generate_rsa_keypair, _make_token

User = get_user_model()


def _make_sarvam_zip(pages: list[dict]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("page_1.json", json.dumps({"pages": pages}))
    return buf.getvalue()


@override_settings(
    CLERK_ISSUER="https://clerk.example.dev",
    CLERK_JWKS_URL="https://clerk.example.dev/.well-known/jwks.json",
    CLERK_AUTHORIZED_PARTIES=["http://localhost:5173"],
    STORAGE_BACKEND="local",
    SARVAM_API_KEY="test-sarvam-key",
    GEMINI_API_KEY="",
)
class Stage3OcrClassifyTests(TestCase):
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
            clerk_user_id="user_s3",
            email="user_s3@example.com",
            role=User.Role.USER,
        )
        self.admin = User.objects.create_user(
            clerk_user_id="admin_s3",
            email="admin_s3@example.com",
            role=User.Role.ADMIN,
        )
        self.user_token = _make_token(self.private_key, sub="user_s3")
        self.admin_token = _make_token(self.private_key, sub="admin_s3")

        self.case = Case.objects.create(
            applicant=self.user,
            status=Case.Status.SUBMITTED,
            claimed_survey_number="123/4",
            claimed_village="Kharadi",
            claimed_tehsil="Haveli",
            claimed_district="Pune",
            claimed_state="Maharashtra",
            claimed_owner_name="Ramesh Patil",
        )
        storage.put("cases/test/deed.pdf", b"%PDF-1.4 sample", "application/pdf")
        self.doc = Document.objects.create(
            case=self.case,
            uploaded_by=self.user,
            file_key="cases/test/deed.pdf",
            file_name="deed.pdf",
            mime_type="application/pdf",
            size_bytes=15,
            sha256="abc123",
        )

    def tearDown(self):
        self.jwk_patcher.stop()
        self.media_override.disable()
        self.temp_dir.cleanup()

    @patch("ai.extract._run_sarvam_doc_extract")
    @patch("ai.classify._run_sarvam_doc_classify")
    @patch("ai.ocr._run_sarvam_ocr")
    def test_pipeline_runs_ocr_and_classify_and_logs_ai_runs(self, mock_ocr, mock_classify, mock_extract):
        mock_ocr.return_value = [
            {"page": 1, "text": "Sale Deed Survey No 123/4 Village Kharadi Pune Maharashtra", "avg_confidence": 0.92}
        ]
        mock_classify.return_value = {
            "doc_type": "SALE_DEED",
            "confidence": 0.95,
            "reason": "Mentions Sale Deed.",
            "raw": {"type": "SALE_DEED"},
        }
        mock_extract.return_value = {
            "result": {"survey_number": "123/4", "village": "Kharadi"},
            "annotations": {"survey_number": {"confidence": 0.95, "page": 1, "snippet": "Survey No 123/4"}},
            "source_map": {},
        }

        updated_case = run_pipeline(self.case.id, actor=self.user)
        self.doc.refresh_from_db()

        self.assertEqual(updated_case.status, Case.Status.AI_REVIEWED)
        self.assertEqual(updated_case.pipeline_status, Case.PipelineStatus.DONE)
        self.assertEqual(self.doc.ocr_status, Document.OcrStatus.DONE)
        self.assertEqual(self.doc.doc_type_ai, Document.DocType.SALE_DEED)
        self.assertEqual(AIRun.objects.filter(case=self.case, status=AIRun.Status.OK).count(), 3)

    @patch("ai.ocr.time.sleep", return_value=None)
    @patch("ai.ocr._run_gemini_ocr")
    @patch("ai.ocr._run_sarvam_ocr", side_effect=RuntimeError("Sarvam down"))
    @override_settings(GEMINI_API_KEY="test-gemini-key")
    def test_sarvam_failure_falls_back_to_gemini_ocr(self, mock_sarvam, mock_gemini, _mock_sleep):
        mock_gemini.return_value = [
            {"page": 1, "text": "Record of Rights 7/12 Extract Survey No 123/4", "avg_confidence": 0.85}
        ]

        doc = ocr_document(self.doc)
        self.assertEqual(doc.ocr_status, Document.OcrStatus.DONE)
        self.assertEqual(AIRun.objects.filter(provider=AIRun.Provider.SARVAM, status=AIRun.Status.ERROR).count(), 3)
        self.assertEqual(AIRun.objects.filter(provider=AIRun.Provider.GEMINI, status=AIRun.Status.OK).count(), 1)

    @patch("ai.ocr._run_sarvam_ocr")
    def test_short_ocr_text_marks_document_failed(self, mock_ocr):
        mock_ocr.return_value = [{"page": 1, "text": "blurry", "avg_confidence": 0.2}]
        doc = ocr_document(self.doc)
        self.assertEqual(doc.ocr_status, Document.OcrStatus.FAILED)

    @patch("ai.views.launch_pipeline_async")
    def test_admin_rerun_endpoint_permissions(self, mock_launch):
        user_resp = self.client.post(
            f"/api/admin/cases/{self.case.id}/rerun/",
            {"from_stage": "OCR"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.user_token}",
        )
        self.assertEqual(user_resp.status_code, 403)

        admin_resp = self.client.post(
            f"/api/admin/cases/{self.case.id}/rerun/",
            {"from_stage": "OCR"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(admin_resp.status_code, 202)
        mock_launch.assert_called_once()
