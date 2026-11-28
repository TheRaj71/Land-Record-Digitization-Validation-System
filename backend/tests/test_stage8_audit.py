from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from ai.field_catalog import get_fields_for_doc_type
from ai.models import AIRun, ExtractedField, FieldRevision
from audit.models import AuditLog
from cases.models import Case
from complaints.models import Complaint
from documents.models import Document
from lands.models import LandParcel, Ownership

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
class Stage8AuditEnhancementsTests(TestCase):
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
            clerk_user_id="user_s8",
            email="user_s8@example.com",
            role=User.Role.USER,
        )
        self.admin = User.objects.create_user(
            clerk_user_id="admin_s8",
            email="admin_s8@example.com",
            role=User.Role.ADMIN,
        )
        self.user_token = _make_token(self.private_key, sub="user_s8")
        self.admin_token = _make_token(self.private_key, sub="admin_s8")

        self.case = Case.objects.create(
            applicant=self.user,
            status=Case.Status.AI_REVIEWED,
            claimed_survey_number="888/2",
            claimed_village="Kothrud",
            claimed_tehsil="Haveli",
            claimed_district="Pune",
            claimed_state="Maharashtra",
            claimed_owner_name="Anil Kulkarni",
        )
        self.ror_doc = Document.objects.create(
            case=self.case,
            uploaded_by=self.user,
            doc_type_ai=Document.DocType.RECORD_OF_RIGHTS,
            file_key="cases/s8/ror.pdf",
            file_name="ror_888.pdf",
            mime_type="application/pdf",
            size_bytes=120,
            sha256="s8hash",
            ocr_status=Document.OcrStatus.DONE,
        )
        AIRun.objects.create(
            case=self.case,
            document=self.ror_doc,
            stage=AIRun.Stage.OCR,
            provider=AIRun.Provider.SARVAM,
            model="doc-ai",
            status=AIRun.Status.OK,
            latency_ms=420,
        )

    def tearDown(self):
        self.jwk_patcher.stop()

    def test_indian_land_record_catalog_fields_and_endpoint(self):
        ror_keys = {f["key"] for f in get_fields_for_doc_type("RECORD_OF_RIGHTS")}
        for expected in (
            "khewat_number",
            "old_survey_number",
            "cultivated_area",
            "pot_kharab_area",
            "land_revenue_assessment",
            "tenant_or_cultivator_names",
            "government_restrictions",
        ):
            self.assertIn(expected, ror_keys)

        deed_keys = {f["key"] for f in get_fields_for_doc_type("SALE_DEED")}
        for expected in ("execution_date", "market_value", "stamp_paper_number", "book_volume_page"):
            self.assertIn(expected, deed_keys)

        cat_resp = self.client.get("/api/ai/field-catalog/", HTTP_AUTHORIZATION=f"Bearer {self.user_token}")
        self.assertEqual(cat_resp.status_code, 200)
        self.assertIn("case_claim_fields", cat_resp.json())
        self.assertIn("document_fields", cat_resp.json())

        cmp_cat = self.client.get("/api/complaints/categories/", HTTP_AUTHORIZATION=f"Bearer {self.user_token}")
        self.assertEqual(cmp_cat.status_code, 200)
        self.assertGreaterEqual(len(cmp_cat.json()["complaint_categories"]), 7)

    def test_manual_add_field_put_field_and_upsert_by_key(self):
        # 1. POST add new field
        add_resp = self.client.post(
            f"/api/admin/documents/{self.ror_doc.id}/fields/",
            {
                "key": "khewat_number",
                "value": "KH-42",
                "reason": "Added manually from 7/12 header",
                "source_page": 1,
                "source_snippet": "Khewat No: KH-42",
            },
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(add_resp.status_code, 201)
        field_id = add_resp.json()["id"]
        self.assertEqual(add_resp.json()["current_value"], "KH-42")
        self.assertIsNone(add_resp.json()["ai_value"])
        self.assertIn("latest_decision", add_resp.json())
        self.assertTrue(AuditLog.objects.filter(action="FIELD_ADD", entity_id=field_id).exists())

        # 2. PUT full detail update on field_id
        put_resp = self.client.put(
            f"/api/admin/fields/{field_id}/",
            {
                "value": "KH-43",
                "reason": "Corrected digit from header",
                "source_page": 2,
                "source_snippet": "Khewat No: KH-43",
            },
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(put_resp.status_code, 200)
        self.assertEqual(put_resp.json()["current_value"], "KH-43")
        self.assertEqual(put_resp.json()["source_page"], 2)
        self.assertEqual(FieldRevision.objects.filter(extracted_field_id=field_id).count(), 2)

        # 3. PUT upsert by key for new field (government_restrictions)
        upsert_resp = self.client.put(
            f"/api/admin/documents/{self.ror_doc.id}/fields/government_restrictions/",
            {
                "value": "Navin Shart (New Tenure)",
                "reason": "Noted in remarks column",
                "source_page": 1,
            },
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(upsert_resp.status_code, 201)
        self.assertEqual(upsert_resp.json()["current_value"], "Navin Shart (New Tenure)")

        # 4. Review payload exposes ai_runs and final_decisions too
        rev_resp = self.client.get(
            f"/api/admin/cases/{self.case.id}/review/",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(rev_resp.status_code, 200)
        self.assertEqual(len(rev_resp.json()["ai_runs"]), 1)
        self.assertIn("final_decisions", rev_resp.json())

    def test_admin_parcel_update_and_unified_search(self):
        parcel = LandParcel.objects.create(
            survey_number="888/2",
            village="Kothrud",
            tehsil="Haveli",
            district="Pune",
            state="Maharashtra",
            source_case=self.case,
        )
        Ownership.objects.create(
            parcel=parcel,
            owner=self.user,
            owner_name="Anil Kulkarni",
            start_date=timezone.localdate(),
            is_current=True,
            source_case=self.case,
        )
        Complaint.objects.create(
            user=self.user,
            case=self.case,
            subject="Check 888/2 boundary",
            description="Please review map.",
        )

        # User cannot update parcel status
        self.assertEqual(
            self.client.patch(
                f"/api/admin/parcels/{parcel.id}/",
                {"status": "DISPUTED", "reason": "Court stay"},
                format="json",
                HTTP_AUTHORIZATION=f"Bearer {self.user_token}",
            ).status_code,
            403,
        )

        # Admin marks parcel DISPUTED
        upd = self.client.patch(
            f"/api/admin/parcels/{parcel.id}/",
            {"status": "DISPUTED", "reason": "Pending civil court stay order"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["status"], "DISPUTED")
        self.assertTrue(AuditLog.objects.filter(action="PARCEL_UPDATED", entity_id=str(parcel.id)).exists())

        # Unified admin search by survey number 888/2 finds case, parcel, and complaint
        search = self.client.get(
            "/api/admin/search/?q=888/2",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(search.status_code, 200)
        body = search.json()
        self.assertEqual(len(body["cases"]), 1)
        self.assertEqual(len(body["parcels"]), 1)
        self.assertEqual(len(body["complaints"]), 1)
