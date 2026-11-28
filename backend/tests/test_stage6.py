import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from ai.crosscheck import rebuild_canonical_fields
from ai.decision import compute_decision_metrics, create_decision
from ai.field_catalog import get_fields_for_doc_type
from ai.models import AIRun, Decision, ExtractedField, Flag
from audit.models import AuditLog
from cases.models import Case, FinalDecision
from cases.services import approve_case
from complaints.models import AdminRequest, Complaint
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
class Stage6DecisionLandsComplaintsTests(TestCase):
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
            clerk_user_id="user_s6",
            email="user_s6@example.com",
            full_name="Ramesh Patil",
            role=User.Role.USER,
        )
        self.other_user = User.objects.create_user(
            clerk_user_id="other_s6",
            email="other_s6@example.com",
            full_name="Suresh Joshi",
            role=User.Role.USER,
        )
        self.admin = User.objects.create_user(
            clerk_user_id="admin_s6",
            email="admin_s6@example.com",
            full_name="Officer One",
            role=User.Role.ADMIN,
        )
        self.admin2 = User.objects.create_user(
            clerk_user_id="admin2_s6",
            email="admin2_s6@example.com",
            full_name="Officer Two",
            role=User.Role.ADMIN,
        )
        self.user_token = _make_token(self.private_key, sub="user_s6")
        self.other_token = _make_token(self.private_key, sub="other_s6")
        self.admin_token = _make_token(self.private_key, sub="admin_s6")
        self.admin2_token = _make_token(self.private_key, sub="admin2_s6")

    def tearDown(self):
        self.jwk_patcher.stop()
        self.media_override.disable()
        self.temp_dir.cleanup()

    def _create_clean_case(self, owner_user=None, survey="123/4", owner_name="Ramesh Patil"):
        applicant = owner_user or self.user
        case = Case.objects.create(
            applicant=applicant,
            status=Case.Status.AI_REVIEWED,
            claimed_survey_number=survey,
            claimed_village="Kharadi",
            claimed_tehsil="Haveli",
            claimed_district="Pune",
            claimed_state="Maharashtra",
            claimed_area_value="1.0000",
            claimed_area_unit="ACRE",
            claimed_owner_name=owner_name,
        )
        doc = Document.objects.create(
            case=case,
            uploaded_by=applicant,
            doc_type_ai=Document.DocType.RECORD_OF_RIGHTS,
            file_key=f"cases/{case.id}/ror.pdf",
            file_name="ror.pdf",
            mime_type="application/pdf",
            size_bytes=200,
            sha256=f"hash_{case.id}",
            ocr_status=Document.OcrStatus.DONE,
        )
        sample_vals = {
            "record_type": "712",
            "survey_number": survey,
            "village": "Kharadi",
            "tehsil": "Haveli",
            "district": "Pune",
            "state": "Maharashtra",
            "owner_names": [owner_name],
            "area": {"value": 1, "unit": "ACRE", "raw_text": "1 acre", "area_sqm": 4046.8564},
            "land_use": "AGRICULTURAL",
        }
        for fdef in get_fields_for_doc_type(Document.DocType.RECORD_OF_RIGHTS):
            if fdef["key"] in sample_vals:
                ExtractedField.objects.create(
                    document=doc,
                    case=case,
                    key=fdef["key"],
                    ai_value=sample_vals[fdef["key"]],
                    current_value=sample_vals[fdef["key"]],
                    confidence=0.95,
                    status=ExtractedField.Status.AI_EXTRACTED,
                )
        rebuild_canonical_fields(case)
        return case

    def test_decision_engine_all_three_branches_and_gemini_fallback(self):
        # 1. RECOMMEND_APPROVE
        clean_case = self._create_clean_case()
        score1, rec1, _ = compute_decision_metrics(clean_case, cross_metrics={"checks_run": 4, "checks_passed": 4})
        self.assertGreaterEqual(score1, 85.0)
        self.assertEqual(rec1, Decision.Recommendation.RECOMMEND_APPROVE)

        # 2. NEEDS_REVIEW (open HIGH flag lowers score below 85 / blocks RECOMMEND_APPROVE)
        Flag.objects.create(
            case=clean_case,
            rule_code="R10_SURVEY_MISMATCH",
            severity=Flag.Severity.HIGH,
            message="Survey mismatch",
        )
        score2, rec2, _ = compute_decision_metrics(clean_case, cross_metrics={"checks_run": 4, "checks_passed": 3})
        self.assertEqual(rec2, Decision.Recommendation.NEEDS_REVIEW)

        # 3. RECOMMEND_REJECT (open CRITICAL flag)
        Flag.objects.create(
            case=clean_case,
            rule_code="R21_EXISTING_VERIFIED_PARCEL",
            severity=Flag.Severity.CRITICAL,
            message="Parcel already owned by someone else",
        )
        _, rec3, _ = compute_decision_metrics(clean_case, cross_metrics={"checks_run": 4, "checks_passed": 3})
        self.assertEqual(rec3, Decision.Recommendation.RECOMMEND_REJECT)

        # Gemini 429 rate-limit fallback does NOT fail create_decision
        with override_settings(GEMINI_API_KEY="fake-gemini-key"):
            with patch("ai.explain._call_gemini_explain", side_effect=RuntimeError("429 Resource exhausted")):
                dec = create_decision(clean_case, triggered_by=Decision.TriggeredBy.PIPELINE)
        self.assertTrue(dec.explanation)
        self.assertTrue(AIRun.objects.filter(case=clean_case, stage=AIRun.Stage.EXPLAIN, status=AIRun.Status.ERROR).exists())

    def test_approve_case_creates_parcel_blocks_self_approval_and_r21(self):
        case1 = self._create_clean_case(owner_user=self.user, survey="55/1", owner_name="Ramesh Patil")
        create_decision(case1)

        # Admin cannot approve their own case
        own_case = self._create_clean_case(owner_user=self.admin, survey="99/1", owner_name="Officer One")
        with self.assertRaises(PermissionDenied):
            approve_case(own_case, admin=self.admin)

        # Approve clean case via API
        resp = self.client.post(
            f"/api/admin/cases/{case1.id}/decision/",
            {"decision": "APPROVED", "note": "Verified against original"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["case"]["status"], "APPROVED")
        self.assertEqual(LandParcel.objects.count(), 1)
        parcel = LandParcel.objects.first()
        self.assertEqual(Ownership.objects.filter(parcel=parcel, is_current=True).count(), 1)

        # Parcel scoping: owner can view, other_user gets 403
        self.assertEqual(
            self.client.get(f"/api/parcels/{parcel.id}/", HTTP_AUTHORIZATION=f"Bearer {self.user_token}").status_code,
            200,
        )
        self.assertEqual(
            self.client.get(f"/api/parcels/{parcel.id}/", HTTP_AUTHORIZATION=f"Bearer {self.other_token}").status_code,
            403,
        )
        timeline = self.client.get(
            f"/api/parcels/{parcel.id}/ownership/",
            HTTP_AUTHORIZATION=f"Bearer {self.user_token}",
        )
        self.assertEqual(timeline.status_code, 200)
        self.assertEqual(len(timeline.json()), 1)

        # Another user submitting same parcel is blocked by R21
        case2 = self._create_clean_case(owner_user=self.other_user, survey="55/1", owner_name="Suresh Joshi")
        with self.assertRaises(ValidationError):
            approve_case(case2, admin=self.admin)

    def test_approve_case_transaction_rollback_leaves_no_partial_data(self):
        case = self._create_clean_case(survey="77/2")
        with patch("cases.services.transition", side_effect=RuntimeError("Simulated DB failure")):
            with self.assertRaises(RuntimeError):
                approve_case(case, admin=self.admin)

        self.assertEqual(LandParcel.objects.count(), 0)
        self.assertEqual(Ownership.objects.count(), 0)
        self.assertEqual(FinalDecision.objects.count(), 0)
        case.refresh_from_db()
        self.assertEqual(case.status, Case.Status.AI_REVIEWED)

    def test_complaint_box_ai_triage_and_inter_admin_requests(self):
        # 1. With TypeSafe mocked (simulating jev)
        with override_settings(TYPESAFE_API_KEY="ts-test-key"):
            with patch(
                "complaints.triage._call_typesafe_complaint",
                return_value={
                    "category": Complaint.Category.OCR_OR_DATA_ERROR,
                    "priority": Complaint.Priority.HIGH,
                    "confidence": 0.94,
                    "reason": "Auto-tagged by TypeSafe System One (jev).",
                },
            ):
                cmp_resp = self.client.post(
                    "/api/complaints/",
                    {
                        "subject": "Wrong survey number extracted",
                        "description": "Sarvam OCR misread my survey number as 999 instead of 123/4.",
                    },
                    format="json",
                    HTTP_AUTHORIZATION=f"Bearer {self.user_token}",
                )
        self.assertEqual(cmp_resp.status_code, 201)
        data = cmp_resp.json()
        self.assertEqual(data["ai_category"], Complaint.Category.OCR_OR_DATA_ERROR)
        self.assertEqual(data["final_category"], Complaint.Category.OCR_OR_DATA_ERROR)
        self.assertEqual(data["ai_priority"], Complaint.Priority.HIGH)

        # 2. Other user cannot view complaint
        cmp_id = data["id"]
        self.assertEqual(
            self.client.get(f"/api/complaints/{cmp_id}/", HTTP_AUTHORIZATION=f"Bearer {self.other_token}").status_code,
            403,
        )

        # 3. Admin updates complaint category & resolves it
        upd_resp = self.client.patch(
            f"/api/admin/complaints/{cmp_id}/",
            {
                "final_category": Complaint.Category.OCR_OR_DATA_ERROR,
                "status": Complaint.Status.RESOLVED,
                "admin_response": "Corrected survey number in review.",
            },
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(upd_resp.status_code, 200)
        self.assertEqual(upd_resp.json()["status"], Complaint.Status.RESOLVED)

        # 4. Inter-admin request
        req_resp = self.client.post(
            "/api/admin/requests/",
            {
                "to_admin": str(self.admin2.id),
                "request_type": AdminRequest.RequestType.FIELD_VERIFICATION,
                "priority": AdminRequest.Priority.HIGH,
                "complaint": cmp_id,
                "title": "Verify parcel on ground",
                "message": "Please cross-check village map for complaint ticket.",
            },
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin_token}",
        )
        self.assertEqual(req_resp.status_code, 201)
        req_id = req_resp.json()["id"]

        # Regular user gets 403 on admin requests
        self.assertEqual(
            self.client.get("/api/admin/requests/", HTTP_AUTHORIZATION=f"Bearer {self.user_token}").status_code,
            403,
        )

        # Admin2 completes the request
        comp_resp = self.client.patch(
            f"/api/admin/requests/{req_id}/",
            {"status": AdminRequest.Status.COMPLETED, "response_note": "Verified on Tehsil map."},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.admin2_token}",
        )
        self.assertEqual(comp_resp.status_code, 200)
        self.assertEqual(comp_resp.json()["status"], AdminRequest.Status.COMPLETED)
        self.assertTrue(AuditLog.objects.filter(action="ADMIN_REQUEST_UPDATED", entity_id=req_id).exists())
