import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from ai.crosscheck import normalize_name, rebuild_canonical_fields, revalidate_case
from ai.models import CanonicalField, ExtractedField, Flag
from audit.models import AuditLog
from cases.models import Case
from documents.models import Document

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
class Stage5ValidationCrosscheckTests(TestCase):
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
            clerk_user_id="user_s5",
            email="user_s5@example.com",
            role=User.Role.USER,
        )
        self.admin = User.objects.create_user(
            clerk_user_id="admin_s5",
            email="admin_s5@example.com",
            role=User.Role.ADMIN,
        )
        self.user_token = _make_token(self.private_key, sub="user_s5")
        self.admin_token = _make_token(self.private_key, sub="admin_s5")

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
        self.deed = Document.objects.create(
            case=self.case,
            uploaded_by=self.user,
            doc_type_ai=Document.DocType.SALE_DEED,
            file_key="cases/s5/deed.pdf",
            file_name="deed.pdf",
            mime_type="application/pdf",
            size_bytes=100,
            sha256="deedhash",
            ocr_status=Document.OcrStatus.DONE,
        )
        self.ror = Document.objects.create(
            case=self.case,
            uploaded_by=self.user,
            doc_type_ai=Document.DocType.RECORD_OF_RIGHTS,
            file_key="cases/s5/ror.pdf",
            file_name="ror.pdf",
            mime_type="application/pdf",
            size_bytes=100,
            sha256="rorhash",
            ocr_status=Document.OcrStatus.DONE,
        )

    def tearDown(self):
        self.jwk_patcher.stop()
        self.media_override.disable()
        self.temp_dir.cleanup()

    def _add_field(self, doc, key, val, status=ExtractedField.Status.AI_EXTRACTED):
        return ExtractedField.objects.create(
            document=doc,
            case=self.case,
            key=key,
            ai_value=val,
            current_value=val,
            confidence=0.9,
            status=status,
        )

    def test_name_normalization_with_honorifics_and_father_suffix(self):
        self.assertEqual(normalize_name("Shri Ramesh Patil S/o Suresh Patil"), "ramesh patil")
        self.assertEqual(normalize_name("Smt. Sunita Devi W/o Mohan Lal"), "sunita devi")

    def test_survey_mismatch_clears_on_admin_field_edit_and_canonical_updates(self):
        self._add_field(self.deed, "survey_number", "123/4")
        ror_survey = self._add_field(self.ror, "survey_number", "999/9")
        self._add_field(self.ror, "owner_names", ["Shri Ramesh Patil S/o Suresh Patil"])
        self._add_field(self.deed, "buyer_names", ["Ramesh Patil"])

        flags = revalidate_case(self.case)
        codes = {f.rule_code for f in flags}
        self.assertIn("R10_SURVEY_MISMATCH", codes)
        # Name normalization should match Shri Ramesh Patil S/o Suresh Patil with Ramesh Patil
        self.assertNotIn("R14_APPLICANT_ROR_MISMATCH", codes)

        # Admin edits ROR survey number to 123/4 -> R10 clears immediately without manual rerun
        edit_resp = self.client.patch(
            f"/api/admin/fields/{ror_survey.id}/",
            {"value": "123/4", "reason": "OCR misread 123/4 as 999/9"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(edit_resp.status_code, 200)
        new_codes = {f["rule_code"] for f in edit_resp.json()["flags"]}
        self.assertNotIn("R10_SURVEY_MISMATCH", new_codes)

        cf = CanonicalField.objects.get(case=self.case, key="survey_number")
        self.assertEqual(cf.value, "123/4")
        self.assertEqual(cf.status, CanonicalField.Status.OK)

    def test_flag_resolution_persists_across_revalidation_and_user_sees_no_score(self):
        self._add_field(self.deed, "survey_number", "123/4")
        self._add_field(self.deed, "consideration_amount", 500000)
        self._add_field(self.deed, "stamp_duty_paid", 0)

        flags = revalidate_case(self.case)
        r06 = next(f for f in flags if f.rule_code == "R06_MISSING_STAMP_DUTY")

        resolve_resp = self.client.patch(
            f"/api/admin/flags/{r06.id}/",
            {"status": "OVERRIDDEN", "note": "Exempted under agricultural scheme"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(resolve_resp.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="FLAG_RESOLVE", entity_id=str(r06.id)).exists())

        # Revalidate again -> OVERRIDDEN status carries over
        flags_after = revalidate_case(self.case)
        r06_after = next(f for f in flags_after if f.rule_code == "R06_MISSING_STAMP_DUTY")
        self.assertEqual(r06_after.status, Flag.Status.OVERRIDDEN)
        self.assertEqual(r06_after.resolution_note, "Exempted under agricultural scheme")

        # User detail endpoint shows plain-language issues and never score/recommendation
        user_resp = self.client.get(
            f"/api/cases/{self.case.id}/",
            HTTP_AUTHORIZATION=f"Bearer {self.user_token}",
        )
        self.assertEqual(user_resp.status_code, 200)
        body = user_resp.json()
        self.assertIn("issues", body)
        self.assertNotIn("score", body)
        self.assertNotIn("recommendation", body)
