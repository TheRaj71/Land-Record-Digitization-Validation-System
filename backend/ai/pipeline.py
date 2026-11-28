import logging
import threading

from django.db import close_old_connections

from cases.models import Case
from cases.services import transition

from .classify import classify_document
from .crosscheck import rebuild_canonical_fields, run_crosschecks, sync_flags
from .decision import create_decision
from .extract import extract_document_fields
from .models import Decision
from .ocr import ocr_document
from .risk import run_risk_checks
from .rules import run_validation_rules

logger = logging.getLogger(__name__)

PIPELINE_STAGES = [
    Case.PipelineStatus.OCR,
    Case.PipelineStatus.CLASSIFY,
    Case.PipelineStatus.EXTRACT,
    Case.PipelineStatus.VALIDATE,
    Case.PipelineStatus.CROSSCHECK,
    Case.PipelineStatus.RISK,
    Case.PipelineStatus.DECIDE,
]


def _stage_ocr(case: Case) -> None:
    for doc in case.documents.order_by("created_at"):
        ocr_document(doc)


def _stage_classify(case: Case) -> None:
    for doc in case.documents.order_by("created_at"):
        classify_document(doc)


def _stage_extract(case: Case) -> None:
    for doc in case.documents.order_by("created_at"):
        extract_document_fields(doc)


def _stage_validate(case: Case) -> None:
    val_specs, _ = run_validation_rules(case)
    sync_flags(case, val_specs)


def _stage_crosscheck(case: Case) -> None:
    rebuild_canonical_fields(case)
    val_specs, _ = run_validation_rules(case)
    cross_specs, _ = run_crosschecks(case)
    sync_flags(case, val_specs + cross_specs)


def _stage_risk(case: Case) -> None:
    rebuild_canonical_fields(case)
    val_specs, _ = run_validation_rules(case)
    cross_specs, _ = run_crosschecks(case)
    risk_specs = run_risk_checks(case)
    sync_flags(case, val_specs + cross_specs + risk_specs)


def _stage_decide(case: Case, triggered_by: str = Decision.TriggeredBy.PIPELINE) -> None:
    _, cross_metrics = run_crosschecks(case)
    create_decision(case, triggered_by=triggered_by, cross_metrics=cross_metrics)


STAGE_HANDLERS = {
    Case.PipelineStatus.OCR: _stage_ocr,
    Case.PipelineStatus.CLASSIFY: _stage_classify,
    Case.PipelineStatus.EXTRACT: _stage_extract,
    Case.PipelineStatus.VALIDATE: _stage_validate,
    Case.PipelineStatus.CROSSCHECK: _stage_crosscheck,
    Case.PipelineStatus.RISK: _stage_risk,
    Case.PipelineStatus.DECIDE: _stage_decide,
}


def run_pipeline(case_id, from_stage: str | None = None, actor=None) -> Case:
    """Run the resumable AI pipeline sequentially for a case."""
    case = Case.objects.get(pk=case_id)
    triggered_by = Decision.TriggeredBy.ADMIN_RERUN if from_stage else Decision.TriggeredBy.PIPELINE

    if case.status in (Case.Status.SUBMITTED, Case.Status.FAILED):
        transition(case, Case.Status.PROCESSING, actor=actor)

    start_idx = 0
    if from_stage and from_stage in PIPELINE_STAGES:
        start_idx = PIPELINE_STAGES.index(from_stage)
    elif case.pipeline_status in PIPELINE_STAGES:
        start_idx = PIPELINE_STAGES.index(case.pipeline_status)

    try:
        for stage in PIPELINE_STAGES[start_idx:]:
            case.pipeline_status = stage
            case.save(update_fields=["pipeline_status", "updated_at"])
            if stage == Case.PipelineStatus.DECIDE:
                _stage_decide(case, triggered_by=triggered_by)
            else:
                STAGE_HANDLERS[stage](case)

        case.pipeline_status = Case.PipelineStatus.DONE
        case.save(update_fields=["pipeline_status", "updated_at"])
        if case.status == Case.Status.PROCESSING:
            transition(case, Case.Status.AI_REVIEWED, actor=actor)
    except Exception as exc:
        logger.exception("Pipeline failed for case %s", case.id)
        case.pipeline_status = Case.PipelineStatus.FAILED
        case.save(update_fields=["pipeline_status", "updated_at"])
        if case.status == Case.Status.PROCESSING:
            transition(
                case,
                Case.Status.FAILED,
                actor=actor,
                details={"error": str(exc)[:500]},
            )
        raise

    return case


def launch_pipeline_async(case_id, from_stage: str | None = None, actor=None) -> threading.Thread:
    """Start the pipeline in a background daemon thread."""

    def _runner():
        close_old_connections()
        try:
            run_pipeline(case_id, from_stage=from_stage, actor=actor)
        except Exception:
            pass
        finally:
            close_old_connections()

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    return thread
