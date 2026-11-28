import hashlib
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.test import override_settings
from django.utils import timezone

from ai.decision import run_risk_and_decision
from ai.models import Decision, ExtractedField
from audit.utils import log as audit_log
from cases.models import Case
from complaints.models import AdminRequest, Complaint
from documents import storage
from documents.models import Document
from lands.models import LandParcel, Ownership

User = get_user_model()


def _make_simple_pdf(title: str, lines: list[str]) -> bytes:
    """Create a minimal valid single-page PDF containing readable text (invented demo data only)."""
    safe_lines = [title, *lines]
    stream_ops = ["BT", "/F1 12 Tf", "50 750 Td", "16 TL"]
    for idx, line in enumerate(safe_lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            stream_ops.append(f"({escaped}) Tj")
        else:
            stream_ops.append(f"T* ({escaped}) Tj")
    stream_ops.append("ET")
    stream_bytes = "\n".join(stream_ops).encode("latin-1", errors="replace")

    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
        + stream_bytes
        + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_start = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode("latin-1")
    )
    return bytes(buf)


class Command(BaseCommand):
    help = "Idempotently seed demo users, fake/redacted PDFs, 5 sample cases, verified parcel, complaints, and admin requests."

    def handle(self, *args, **options):
        seed_dir = Path(settings.BASE_DIR).parent / "seed"
        seed_dir.mkdir(parents=True, exist_ok=True)

        # 1. Users
        admin1, _ = User.objects.get_or_create(
            email="theraj714@gmail.com",
            defaults={
                "clerk_user_id": "seed_admin_1",
                "full_name": "Raj (Primary Admin)",
                "role": User.Role.ADMIN,
            },
        )
        if admin1.role != User.Role.ADMIN:
            admin1.role = User.Role.ADMIN
            admin1.save(update_fields=["role"])

        admin2, _ = User.objects.get_or_create(
            email="officer2@landrecords.demo",
            defaults={
                "clerk_user_id": "seed_admin_2",
                "full_name": "Meera Nair (Officer)",
                "role": User.Role.ADMIN,
            },
        )

        users = {}
        for idx, (email, name) in enumerate(
            [
                ("ramesh.patil@example.com", "Ramesh Patil"),
                ("sunita.devi@example.com", "Sunita Devi"),
                ("arjun.mehta@example.com", "Arjun Mehta"),
                ("kavita.rao@example.com", "Kavita Rao"),
            ],
            start=1,
        ):
            u, _ = User.objects.get_or_create(
                email=email,
                defaults={
                    "clerk_user_id": f"seed_user_{idx}",
                    "full_name": name,
                    "role": User.Role.USER,
                },
            )
            users[email] = u

        # 2. Existing verified parcel (for R21 duplicate demo)
        verified_case, _ = Case.objects.get_or_create(
            reference_no="LR-2026-900001",
            defaults={
                "applicant": users["kavita.rao@example.com"],
                "status": Case.Status.APPROVED,
                "pipeline_status": Case.PipelineStatus.DONE,
                "claimed_survey_number": "500/1",
                "claimed_village": "Baner",
                "claimed_tehsil": "Haveli",
                "claimed_district": "Pune",
                "claimed_state": "Maharashtra",
                "claimed_area_value": "1.5000",
                "claimed_area_unit": Case.AreaUnit.ACRE,
                "claimed_owner_name": "Vikram Kulkarni",
                "assigned_admin": admin1,
                "submitted_at": timezone.now(),
                "decided_at": timezone.now(),
            },
        )

        parcel, _ = LandParcel.objects.get_or_create(
            state="Maharashtra",
            district="Pune",
            tehsil="Haveli",
            village="Baner",
            survey_number="500/1",
            sub_division="",
            defaults={
                "area_sqm": 6070.2846,
                "area_original_text": "1.5 acre",
                "land_use": LandParcel.LandUse.RESIDENTIAL,
                "source_case": verified_case,
            },
        )
        if not parcel.ownerships.filter(is_current=True).exists():
            Ownership.objects.create(
                parcel=parcel,
                owner=None,
                owner_name="Vikram Kulkarni",
                share_percent=100,
                start_date=timezone.localdate(),
                is_current=True,
                source_case=verified_case,
            )

        # 3. Five demo cases per Section 19
        demo_specs = [
            {
                "ref": "LR-2026-000101",
                "user": users["ramesh.patil@example.com"],
                "survey": "123/4",
                "village": "Kharadi",
                "owner": "Ramesh Patil",
                "ror_survey": "123/4",
                "ror_owner": "Ramesh Patil",
                "deed_area": {"value": 1, "unit": "ACRE", "raw_text": "1 acre", "area_sqm": 4046.8564},
                "ror_area": {"value": 1, "unit": "ACRE", "raw_text": "1 acre", "area_sqm": 4046.8564},
                "pdf_name": "case1_clean_deed.pdf",
                "pdf_lines": ["Sale Deed No: SD-2025-101", "Survey No: 123/4", "Village: Kharadi", "Buyer: Ramesh Patil"],
            },
            {
                "ref": "LR-2026-000102",
                "user": users["sunita.devi@example.com"],
                "survey": "204/2",
                "village": "Wakad",
                "owner": "Sunita Devi",
                "ror_survey": "204/9",  # R10 mismatch!
                "ror_owner": "Sunita Devi",
                "deed_area": {"value": 2, "unit": "ACRE", "raw_text": "2 acre", "area_sqm": 8093.7128},
                "ror_area": {"value": 2, "unit": "ACRE", "raw_text": "2 acre", "area_sqm": 8093.7128},
                "pdf_name": "case2_survey_mismatch.pdf",
                "pdf_lines": ["Record of Rights 7/12", "Survey No: 204/9 (Claimed 204/2)", "Owner: Sunita Devi"],
            },
            {
                "ref": "LR-2026-000103",
                "user": users["arjun.mehta@example.com"],
                "survey": "308/1",
                "village": "Hinjewadi",
                "owner": "Arjun Mehta",
                "ror_survey": "308/1",
                "ror_owner": "Mohan Deshmukh",  # R14 mismatch!
                "deed_area": {"value": 1, "unit": "ACRE", "raw_text": "1 acre", "area_sqm": 4046.8564},
                "ror_area": {"value": 1, "unit": "ACRE", "raw_text": "1 acre", "area_sqm": 4046.8564},
                "pdf_name": "case3_owner_mismatch.pdf",
                "pdf_lines": ["Record of Rights 7/12", "Survey No: 308/1", "Recorded Owner: Mohan Deshmukh"],
            },
            {
                "ref": "LR-2026-000104",
                "user": users["kavita.rao@example.com"],
                "survey": "412/7",
                "village": "Balewadi",
                "owner": "Kavita Rao",
                "ror_survey": "412/7",
                "ror_owner": "Kavita Rao",
                "deed_area": {"value": 1.0, "unit": "ACRE", "raw_text": "1.0 acre", "area_sqm": 4046.8564},
                "ror_area": {"value": 0.88, "unit": "ACRE", "raw_text": "0.88 acre", "area_sqm": 3561.2336},  # ~12% R12!
                "pdf_name": "case4_area_mismatch.pdf",
                "pdf_lines": ["Sale Deed vs 7/12", "Survey No: 412/7", "Deed Area: 1.0 acre", "7/12 Area: 0.88 acre"],
            },
            {
                "ref": "LR-2026-000105",
                "user": users["ramesh.patil@example.com"],
                "survey": "500/1",
                "village": "Baner",
                "owner": "Ramesh Patil",  # R21 CRITICAL duplicate of Vikram Kulkarni's parcel!
                "ror_survey": "500/1",
                "ror_owner": "Ramesh Patil",
                "deed_area": {"value": 1.5, "unit": "ACRE", "raw_text": "1.5 acre", "area_sqm": 6070.2846},
                "ror_area": {"value": 1.5, "unit": "ACRE", "raw_text": "1.5 acre", "area_sqm": 6070.2846},
                "pdf_name": "case5_duplicate_parcel.pdf",
                "pdf_lines": ["Sale Deed (Sample Redacted)", "Survey No: 500/1 Baner", "Claimant: Ramesh Patil"],
            },
        ]

        for spec in demo_specs:
            pdf_bytes = _make_simple_pdf(f"Land Record Sample - {spec['ref']}", spec["pdf_lines"])
            (seed_dir / spec["pdf_name"]).write_bytes(pdf_bytes)

            if Case.objects.filter(reference_no=spec["ref"]).exists():
                continue

            # Upload documents to storage BEFORE opening the DB transaction
            temp_uuid = spec["ref"].lower().replace("-", "_")
            deed_key = f"cases/seed/{temp_uuid}_deed.pdf"
            ror_key = f"cases/seed/{temp_uuid}_ror.pdf"
            id_key = f"cases/seed/{temp_uuid}_id.pdf"
            sha = hashlib.sha256(pdf_bytes).hexdigest()

            storage.put(deed_key, pdf_bytes, "application/pdf")
            storage.put(ror_key, pdf_bytes, "application/pdf")
            storage.put(id_key, pdf_bytes, "application/pdf")

            with transaction.atomic():
                case, created = Case.objects.get_or_create(
                    reference_no=spec["ref"],
                    defaults={
                        "applicant": spec["user"],
                        "status": Case.Status.AI_REVIEWED,
                        "pipeline_status": Case.PipelineStatus.DONE,
                        "claimed_survey_number": spec["survey"],
                        "claimed_village": spec["village"],
                        "claimed_tehsil": "Haveli",
                        "claimed_district": "Pune",
                        "claimed_state": "Maharashtra",
                        "claimed_area_value": "1.0000",
                        "claimed_area_unit": Case.AreaUnit.ACRE,
                        "claimed_owner_name": spec["owner"],
                        "submitted_at": timezone.now(),
                    },
                )
                if not created:
                    continue

                deed_sha = hashlib.sha256(f"{sha}_deed_{case.reference_no}".encode()).hexdigest()
                ror_sha = hashlib.sha256(f"{sha}_ror_{case.reference_no}".encode()).hexdigest()
                id_sha = hashlib.sha256(f"{sha}_id_{case.reference_no}".encode()).hexdigest()

                deed_doc = Document.objects.create(
                    case=case,
                    uploaded_by=spec["user"],
                    doc_type_user=Document.DocType.SALE_DEED,
                    doc_type_ai=Document.DocType.SALE_DEED,
                    file_key=deed_key,
                    file_name=spec["pdf_name"],
                    mime_type="application/pdf",
                    size_bytes=len(pdf_bytes),
                    sha256=deed_sha,
                    page_count=1,
                    ocr_status=Document.OcrStatus.DONE,
                    ocr_text="\n".join(spec["pdf_lines"]),
                )
                ror_doc = Document.objects.create(
                    case=case,
                    uploaded_by=spec["user"],
                    doc_type_user=Document.DocType.RECORD_OF_RIGHTS,
                    doc_type_ai=Document.DocType.RECORD_OF_RIGHTS,
                    file_key=ror_key,
                    file_name="ror_712.pdf",
                    mime_type="application/pdf",
                    size_bytes=len(pdf_bytes),
                    sha256=ror_sha,
                    page_count=1,
                    ocr_status=Document.OcrStatus.DONE,
                    ocr_text=f"7/12 Extract Survey No {spec['ror_survey']} Owner {spec['ror_owner']}",
                )
                id_doc = Document.objects.create(
                    case=case,
                    uploaded_by=spec["user"],
                    doc_type_user=Document.DocType.ID_PROOF,
                    doc_type_ai=Document.DocType.ID_PROOF,
                    file_key=id_key,
                    file_name="id_redacted.pdf",
                    mime_type="application/pdf",
                    size_bytes=len(pdf_bytes),
                    sha256=id_sha,
                    page_count=1,
                    ocr_status=Document.OcrStatus.DONE,
                    ocr_text=f"Sample ID Holder {spec['owner']} Last 4: 4321",
                )

                deed_vals = {
                    "deed_number": f"SD-{spec['ref']}",
                    "registration_date": "2024-06-15",
                    "seller_names": ["Previous Owner"],
                    "buyer_names": [spec["ror_owner"]],
                    "survey_number": spec["survey"],
                    "village": spec["village"],
                    "tehsil": "Haveli",
                    "district": "Pune",
                    "state": "Maharashtra",
                    "area": spec["deed_area"],
                    "consideration_amount": 2500000,
                    "stamp_duty_paid": 150000,
                }
                for k, v in deed_vals.items():
                    ExtractedField.objects.create(
                        document=deed_doc,
                        case=case,
                        key=k,
                        ai_value=v,
                        current_value=v,
                        confidence=0.93,
                        source_page=1,
                        status=ExtractedField.Status.AI_EXTRACTED,
                    )

                ror_vals = {
                    "record_type": "712",
                    "survey_number": spec["ror_survey"],
                    "village": spec["village"],
                    "tehsil": "Haveli",
                    "district": "Pune",
                    "state": "Maharashtra",
                    "owner_names": [spec["ror_owner"]],
                    "area": spec["ror_area"],
                    "land_use": "AGRICULTURAL",
                }
                for k, v in ror_vals.items():
                    ExtractedField.objects.create(
                        document=ror_doc,
                        case=case,
                        key=k,
                        ai_value=v,
                        current_value=v,
                        confidence=0.91,
                        source_page=1,
                        status=ExtractedField.Status.AI_EXTRACTED,
                    )

                id_vals = {
                    "id_type": "AADHAAR",
                    "holder_name": spec["owner"],
                    "id_last4": "4321",
                }
                for k, v in id_vals.items():
                    ExtractedField.objects.create(
                        document=id_doc,
                        case=case,
                        key=k,
                        ai_value=v,
                        current_value=v,
                        confidence=0.95,
                        source_page=1,
                        status=ExtractedField.Status.AI_EXTRACTED,
                    )

                with override_settings(GEMINI_API_KEY="", TYPESAFE_API_KEY=""):
                    run_risk_and_decision(case, triggered_by=Decision.TriggeredBy.PIPELINE)
                audit_log(actor=spec["user"], action="CASE_STATUS_CHANGE", entity=case, details={"seeded": True})

        # 4. Sample Complaint & AdminRequest
        cmp_obj, _ = Complaint.objects.get_or_create(
            ticket_no="CMP-2026-000001",
            defaults={
                "user": users["sunita.devi@example.com"],
                "case": Case.objects.filter(reference_no="LR-2026-000102").first(),
                "subject": "Survey number misread on 7/12 extract",
                "description": "My survey number is 204/2, not 204/9.",
                "ai_category": Complaint.Category.OCR_OR_DATA_ERROR,
                "final_category": Complaint.Category.OCR_OR_DATA_ERROR,
                "ai_confidence": 0.92,
                "ai_priority": Complaint.Priority.HIGH,
                "ai_reason": "Seeded sample complaint.",
            },
        )
        AdminRequest.objects.get_or_create(
            request_no="REQ-2026-000001",
            defaults={
                "from_admin": admin1,
                "to_admin": admin2,
                "request_type": AdminRequest.RequestType.ESCALATION,
                "priority": AdminRequest.Priority.HIGH,
                "case": Case.objects.filter(reference_no="LR-2026-000105").first(),
                "complaint": cmp_obj,
                "title": "Review R21 duplicate parcel claim on Baner 500/1",
                "message": "Please verify prior ownership records before rejecting.",
            },
        )

        self.stdout.write(self.style.SUCCESS("Seeded demo data and sample PDFs in seed/ successfully."))
