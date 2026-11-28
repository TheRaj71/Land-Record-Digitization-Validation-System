from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from audit.models import AuditLog
from audit.utils import get_client_ip, log as audit_log
from cases.models import Case
from cases.serializers import CaseAdminDetailSerializer, FinalDecisionSerializer
from documents import storage
from documents.models import Document

from .decision import run_risk_and_decision
from .extract import sanitize_id_last4
from .field_catalog import CASE_CLAIM_FIELDS, FIELD_CATALOG
from .models import AIRun, CanonicalField, Decision, ExtractedField, FieldRevision, Flag
from .pipeline import PIPELINE_STAGES, launch_pipeline_async
from .serializers import (
    AIRunSerializer,
    CanonicalFieldSerializer,
    CanonicalSetSerializer,
    DecisionSerializer,
    ExtractedFieldSerializer,
    FieldCreateSerializer,
    FieldEditSerializer,
    FieldPutSerializer,
    FieldRevertSerializer,
    FieldRevisionSerializer,
    FlagResolutionSerializer,
    FlagSerializer,
)
from rest_framework.permissions import IsAuthenticated

EDITABLE_CASE_STATUSES = {Case.Status.AI_REVIEWED, Case.Status.UNDER_REVIEW}


class RerunSerializer(serializers.Serializer):
    from_stage = serializers.ChoiceField(
        choices=[(s, s) for s in PIPELINE_STAGES],
        default=Case.PipelineStatus.OCR,
    )


class AdminCaseRerunView(APIView):
    """Re-run the AI pipeline from a specified stage (ADMIN only)."""

    permission_classes = [IsAdminRole]

    def post(self, request, case_id):
        case = get_object_or_404(Case, pk=case_id)
        serializer = RerunSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        from_stage = serializer.validated_data["from_stage"]

        audit_log(
            actor=request.user,
            action="PIPELINE_RUN",
            entity=case,
            details={"from_stage": from_stage},
            ip=get_client_ip(request),
        )
        launch_pipeline_async(case.id, from_stage=from_stage, actor=request.user)
        return Response(
            {"detail": "Pipeline started.", "from_stage": from_stage},
            status=status.HTTP_202_ACCEPTED,
        )


class AdminCaseReviewView(APIView):
    """Side-by-side review payload for an admin: documents + signed URLs + extracted fields + canonical + flags."""

    permission_classes = [IsAdminRole]

    def get(self, request, case_id):
        case = get_object_or_404(
            Case.objects.prefetch_related(
                "documents__extracted_fields__revisions__changed_by",
                "canonical_fields",
                "flags__resolved_by",
            ).select_related("applicant", "assigned_admin"),
            pk=case_id,
        )

        docs_payload = []
        for doc in case.documents.all():
            fields_qs = doc.extracted_fields.prefetch_related("revisions__changed_by").order_by("confidence", "key")
            docs_payload.append(
                {
                    "id": str(doc.id),
                    "file_name": doc.file_name,
                    "mime_type": doc.mime_type,
                    "size_bytes": doc.size_bytes,
                    "page_count": doc.page_count,
                    "ocr_status": doc.ocr_status,
                    "ocr_pages": doc.ocr_pages,
                    "doc_type_user": doc.doc_type_user,
                    "doc_type_ai": doc.doc_type_ai,
                    "doc_type_final": doc.doc_type_final,
                    "effective_doc_type": doc.effective_doc_type,
                    "language": doc.language,
                    "signed_url": storage.signed_url(doc.file_key, expires=300),
                    "fields": ExtractedFieldSerializer(fields_qs, many=True).data,
                }
            )

        return Response(
            {
                "case": CaseAdminDetailSerializer(case).data,
                "documents": docs_payload,
                "canonical_fields": CanonicalFieldSerializer(case.canonical_fields.all(), many=True).data,
                "flags": FlagSerializer(case.flags.all(), many=True).data,
                "latest_decision": DecisionSerializer(case.decisions.first()).data if case.decisions.exists() else None,
                "decisions": DecisionSerializer(case.decisions.all(), many=True).data,
                "final_decisions": FinalDecisionSerializer(case.final_decisions.all(), many=True).data,
                "ai_runs": AIRunSerializer(case.ai_runs.all(), many=True).data,
                "field_catalog": FIELD_CATALOG,
            }
        )


def _save_manual_field_edit(
    *,
    field: ExtractedField,
    new_value,
    reason: str,
    user,
    ip: str | None,
    action: str = "FIELD_EDIT",
    source_page=None,
    source_snippet=None,
    value_en=None,
    update_metadata: bool = False,
) -> tuple[ExtractedField, list[Flag], Decision]:
    """Shared atomic helper for PATCH/PUT/POST field modifications with revision & re-scoring."""
    if field.key == "id_last4":
        new_value = sanitize_id_last4(new_value)

    with transaction.atomic():
        old_value = field.current_value
        field.current_value = new_value
        field.status = ExtractedField.Status.EDITED
        field.edited_by = user
        field.edited_at = timezone.now()
        update_fields = ["current_value", "status", "edited_by", "edited_at", "updated_at"]
        if update_metadata:
            field.source_page = source_page
            field.source_snippet = source_snippet
            field.value_en = value_en
            update_fields.extend(["source_page", "source_snippet", "value_en"])
        field.save(update_fields=update_fields)

        FieldRevision.objects.create(
            extracted_field=field,
            old_value=old_value,
            new_value=new_value,
            changed_by=user,
            reason=reason,
        )

        audit_log(
            actor=user,
            action=action,
            entity=field,
            details={
                "case_id": str(field.case_id),
                "document_id": str(field.document_id),
                "key": field.key,
                "old_value": old_value,
                "new_value": new_value,
                "reason": reason,
            },
            ip=ip,
        )
        flags, decision = run_risk_and_decision(field.case, triggered_by=Decision.TriggeredBy.FIELD_EDIT)

    return field, flags, decision


class AdminFieldEditView(APIView):
    """Edit (PATCH) or replace full details (PUT) of an ExtractedField with revision & revalidation."""

    permission_classes = [IsAdminRole]

    def patch(self, request, field_id):
        field = get_object_or_404(ExtractedField.objects.select_related("case", "document"), pk=field_id)
        if field.case.status not in EDITABLE_CASE_STATUSES:
            raise ValidationError(
                {"detail": f"Fields can only be edited in AI_REVIEWED or UNDER_REVIEW status (current: {field.case.status})."}
            )

        serializer = FieldEditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        field, flags, decision = _save_manual_field_edit(
            field=field,
            new_value=serializer.validated_data["value"],
            reason=serializer.validated_data["reason"],
            user=request.user,
            ip=get_client_ip(request),
        )
        data = ExtractedFieldSerializer(field).data
        data["flags"] = FlagSerializer(flags, many=True).data
        data["latest_decision"] = DecisionSerializer(decision).data
        return Response(data)

    def put(self, request, field_id):
        field = get_object_or_404(ExtractedField.objects.select_related("case", "document"), pk=field_id)
        if field.case.status not in EDITABLE_CASE_STATUSES:
            raise ValidationError(
                {"detail": f"Fields can only be updated in AI_REVIEWED or UNDER_REVIEW status (current: {field.case.status})."}
            )

        serializer = FieldPutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data
        field, flags, decision = _save_manual_field_edit(
            field=field,
            new_value=v["value"],
            reason=v["reason"],
            user=request.user,
            ip=get_client_ip(request),
            source_page=v.get("source_page"),
            source_snippet=v.get("source_snippet"),
            value_en=v.get("value_en"),
            update_metadata=True,
        )
        data = ExtractedFieldSerializer(field).data
        data["flags"] = FlagSerializer(flags, many=True).data
        data["latest_decision"] = DecisionSerializer(decision).data
        return Response(data)


class AdminDocumentFieldAddView(APIView):
    """Add a new manual ExtractedField to a document when AI missed it or a custom field is needed."""

    permission_classes = [IsAdminRole]

    def post(self, request, doc_id):
        doc = get_object_or_404(Document.objects.select_related("case"), pk=doc_id)
        if doc.case.status not in EDITABLE_CASE_STATUSES:
            raise ValidationError(
                {"detail": f"Fields can only be added in AI_REVIEWED or UNDER_REVIEW status (current: {doc.case.status})."}
            )

        serializer = FieldCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data
        key = v["key"]
        if ExtractedField.objects.filter(document=doc, key=key).exists():
            raise ValidationError({"key": f"Field '{key}' already exists on this document. Use PUT or PATCH instead."})

        new_value = sanitize_id_last4(v["value"]) if key == "id_last4" else v["value"]
        with transaction.atomic():
            field = ExtractedField.objects.create(
                document=doc,
                case=doc.case,
                key=key,
                ai_value=None,
                current_value=new_value,
                value_en=v.get("value_en"),
                confidence=1.0,
                source_page=v.get("source_page"),
                source_snippet=v.get("source_snippet"),
                status=ExtractedField.Status.EDITED,
                edited_by=request.user,
                edited_at=timezone.now(),
            )
            FieldRevision.objects.create(
                extracted_field=field,
                old_value=None,
                new_value=new_value,
                changed_by=request.user,
                reason=v["reason"],
            )
            audit_log(
                actor=request.user,
                action="FIELD_ADD",
                entity=field,
                details={
                    "case_id": str(doc.case_id),
                    "document_id": str(doc.id),
                    "key": key,
                    "new_value": new_value,
                    "reason": v["reason"],
                },
                ip=get_client_ip(request),
            )
            flags, decision = run_risk_and_decision(doc.case, triggered_by=Decision.TriggeredBy.FIELD_EDIT)

        data = ExtractedFieldSerializer(field).data
        data["flags"] = FlagSerializer(flags, many=True).data
        data["latest_decision"] = DecisionSerializer(decision).data
        return Response(data, status=status.HTTP_201_CREATED)


class AdminDocumentFieldUpsertView(APIView):
    """PUT upsert for a document field by key (creates if missing, updates if existing)."""

    permission_classes = [IsAdminRole]

    def put(self, request, doc_id, key):
        doc = get_object_or_404(Document.objects.select_related("case"), pk=doc_id)
        if doc.case.status not in EDITABLE_CASE_STATUSES:
            raise ValidationError(
                {"detail": f"Fields can only be updated in AI_REVIEWED or UNDER_REVIEW status (current: {doc.case.status})."}
            )

        serializer = FieldPutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data
        existing = ExtractedField.objects.filter(document=doc, key=key).first()
        if existing is None:
            new_value = sanitize_id_last4(v["value"]) if key == "id_last4" else v["value"]
            with transaction.atomic():
                field = ExtractedField.objects.create(
                    document=doc,
                    case=doc.case,
                    key=key,
                    ai_value=None,
                    current_value=new_value,
                    value_en=v.get("value_en"),
                    confidence=1.0,
                    source_page=v.get("source_page"),
                    source_snippet=v.get("source_snippet"),
                    status=ExtractedField.Status.EDITED,
                    edited_by=request.user,
                    edited_at=timezone.now(),
                )
                FieldRevision.objects.create(
                    extracted_field=field,
                    old_value=None,
                    new_value=new_value,
                    changed_by=request.user,
                    reason=v["reason"],
                )
                audit_log(
                    actor=request.user,
                    action="FIELD_ADD",
                    entity=field,
                    details={"case_id": str(doc.case_id), "document_id": str(doc.id), "key": key, "reason": v["reason"]},
                    ip=get_client_ip(request),
                )
                flags, decision = run_risk_and_decision(doc.case, triggered_by=Decision.TriggeredBy.FIELD_EDIT)
            status_code = status.HTTP_201_CREATED
        else:
            field, flags, decision = _save_manual_field_edit(
                field=existing,
                new_value=v["value"],
                reason=v["reason"],
                user=request.user,
                ip=get_client_ip(request),
                source_page=v.get("source_page"),
                source_snippet=v.get("source_snippet"),
                value_en=v.get("value_en"),
                update_metadata=True,
            )
            status_code = status.HTTP_200_OK

        data = ExtractedFieldSerializer(field).data
        data["flags"] = FlagSerializer(flags, many=True).data
        data["latest_decision"] = DecisionSerializer(decision).data
        return Response(data, status=status_code)


class FieldCatalogView(APIView):
    """Expose the single-source-of-truth Indian land-record field catalog for dynamic UI forms."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            {
                "case_claim_fields": CASE_CLAIM_FIELDS,
                "document_fields": FIELD_CATALOG,
            }
        )


class AdminFieldConfirmView(APIView):
    """Confirm an ExtractedField value matches the document without changing it."""

    permission_classes = [IsAdminRole]

    def post(self, request, field_id):
        field = get_object_or_404(ExtractedField.objects.select_related("case", "document"), pk=field_id)
        if field.case.status not in EDITABLE_CASE_STATUSES:
            raise ValidationError(
                {"detail": "Fields can only be confirmed in AI_REVIEWED or UNDER_REVIEW status."}
            )

        with transaction.atomic():
            field.status = ExtractedField.Status.CONFIRMED
            field.edited_by = request.user
            field.edited_at = timezone.now()
            field.save(update_fields=["status", "edited_by", "edited_at", "updated_at"])

            audit_log(
                actor=request.user,
                action="FIELD_CONFIRM",
                entity=field,
                details={"case_id": str(field.case_id), "key": field.key},
                ip=get_client_ip(request),
            )

        return Response(ExtractedFieldSerializer(field).data)


class AdminFieldRevertView(APIView):
    """Revert an ExtractedField's current_value back to ai_value and revalidate."""

    permission_classes = [IsAdminRole]

    def post(self, request, field_id):
        field = get_object_or_404(ExtractedField.objects.select_related("case", "document"), pk=field_id)
        if field.case.status not in EDITABLE_CASE_STATUSES:
            raise ValidationError(
                {"detail": "Fields can only be reverted in AI_REVIEWED or UNDER_REVIEW status."}
            )

        serializer = FieldRevertSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data["reason"]

        with transaction.atomic():
            old_value = field.current_value
            field.current_value = field.ai_value
            field.status = (
                ExtractedField.Status.MISSING
                if field.ai_value is None
                else ExtractedField.Status.AI_EXTRACTED
            )
            field.edited_by = request.user
            field.edited_at = timezone.now()
            field.save(update_fields=["current_value", "status", "edited_by", "edited_at", "updated_at"])

            FieldRevision.objects.create(
                extracted_field=field,
                old_value=old_value,
                new_value=field.ai_value,
                changed_by=request.user,
                reason=reason,
            )

            audit_log(
                actor=request.user,
                action="FIELD_REVERT",
                entity=field,
                details={"case_id": str(field.case_id), "key": field.key, "reason": reason},
                ip=get_client_ip(request),
            )
            flags, decision = run_risk_and_decision(field.case, triggered_by=Decision.TriggeredBy.FIELD_EDIT)

        data = ExtractedFieldSerializer(field).data
        data["flags"] = FlagSerializer(flags, many=True).data
        data["latest_decision"] = DecisionSerializer(decision).data
        return Response(data)


class AdminCanonicalSetView(APIView):
    """Set a CanonicalField value directly (origin=ADMIN_SET) to resolve conflicts."""

    permission_classes = [IsAdminRole]

    def patch(self, request, case_id, key):
        case = get_object_or_404(Case, pk=case_id)
        if case.status not in EDITABLE_CASE_STATUSES:
            raise ValidationError(
                {"detail": "Canonical fields can only be set in AI_REVIEWED or UNDER_REVIEW status."}
            )

        serializer = CanonicalSetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        val = serializer.validated_data["value"]
        reason = serializer.validated_data["reason"]

        with transaction.atomic():
            cf, _ = CanonicalField.objects.update_or_create(
                case=case,
                key=key,
                defaults={
                    "value": val,
                    "source_field": None,
                    "origin": CanonicalField.Origin.ADMIN_SET,
                    "status": CanonicalField.Status.MISSING if val is None else CanonicalField.Status.OK,
                },
            )
            audit_log(
                actor=request.user,
                action="CANONICAL_SET",
                entity=cf,
                details={"case_id": str(case.id), "key": key, "value": val, "reason": reason},
                ip=get_client_ip(request),
            )
            flags, decision = run_risk_and_decision(cf.case, triggered_by=Decision.TriggeredBy.FIELD_EDIT)

        data = CanonicalFieldSerializer(cf).data
        data["flags"] = FlagSerializer(flags, many=True).data
        data["latest_decision"] = DecisionSerializer(decision).data
        return Response(data)


class AdminFlagResolveView(APIView):
    """Resolve or override a flag with an explanation note (ADMIN only)."""

    permission_classes = [IsAdminRole]

    def patch(self, request, flag_id):
        flag = get_object_or_404(Flag.objects.select_related("case"), pk=flag_id)
        serializer = FlagResolutionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data["status"]
        note = serializer.validated_data["note"]

        flag.status = new_status
        flag.resolution_note = note
        if new_status == Flag.Status.OPEN:
            flag.resolved_by = None
            flag.resolved_at = None
        else:
            flag.resolved_by = request.user
            flag.resolved_at = timezone.now()
        flag.save(update_fields=["status", "resolution_note", "resolved_by", "resolved_at", "updated_at"])

        audit_log(
            actor=request.user,
            action="FLAG_RESOLVE",
            entity=flag,
            details={"case_id": str(flag.case_id), "rule_code": flag.rule_code, "status": new_status, "note": note},
            ip=get_client_ip(request),
        )
        _, decision = run_risk_and_decision(flag.case, triggered_by=Decision.TriggeredBy.FIELD_EDIT)
        data = FlagSerializer(flag).data
        data["latest_decision"] = DecisionSerializer(decision).data
        return Response(data)


class AdminCaseHistoryView(APIView):
    """Return audit logs and field revisions for a case."""

    permission_classes = [IsAdminRole]

    def get(self, request, case_id):
        case = get_object_or_404(Case, pk=case_id)
        revisions = FieldRevision.objects.filter(
            extracted_field__case=case
        ).select_related("changed_by", "extracted_field")

        doc_ids = [str(d) for d in case.documents.values_list("id", flat=True)]
        field_ids = [str(f) for f in case.extracted_fields.values_list("id", flat=True)]
        flag_ids = [str(fl) for fl in case.flags.values_list("id", flat=True)]
        entity_ids = [str(case.id), *doc_ids, *field_ids, *flag_ids]

        logs = AuditLog.objects.filter(
            Q(entity_id__in=entity_ids) | Q(details__case_id=str(case.id))
        ).select_related("actor")

        audit_payload = [
            {
                "id": str(entry.id),
                "actor_email": entry.actor.email if entry.actor else None,
                "action": entry.action,
                "entity_type": entry.entity_type,
                "entity_id": entry.entity_id,
                "details": entry.details,
                "ip": entry.ip,
                "created_at": entry.created_at,
            }
            for entry in logs
        ]

        return Response(
            {
                "case_id": str(case.id),
                "audit_logs": audit_payload,
                "field_revisions": FieldRevisionSerializer(revisions, many=True).data,
            }
        )
