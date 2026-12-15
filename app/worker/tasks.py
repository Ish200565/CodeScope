import logging
import uuid
from contextlib import contextmanager

from app.analysis.review_context import build_review_context
from app.config import settings
from app.db import SessionLocal
from app.github.auth import get_installation_id
from app.github.client import get_file_content, get_pr_diff, set_status
from app.models import Run, StepRun, utcnow
from app.review.baseline import scanner_review
from app.review.poster import post_findings
from app.worker.celery_app import celery_app
from app.worker.exceptions import PermanentError, TransientError
from app.review.analyzer import combine, llm_review

logger = logging.getLogger(__name__)


@contextmanager
def step(db, run, name):
    """Record a unit of work in step_runs: running -> succeeded/failed."""
    s = StepRun(run_id=run.id, name=name, status="running", started_at=utcnow())
    db.add(s)
    db.commit()
    try:
        yield s
    except Exception as e:
        s.status = "failed"
        s.error = str(e)[:2000]
        s.finished_at = utcnow()
        db.commit()
        raise
    else:
        s.status = "succeeded"
        s.finished_at = utcnow()
        db.commit()


def do_work(run: Run) -> None:
    """Fault-injection hook (FAIL_MODE). Week 2 puts the agent call elsewhere."""
    mode = settings.fail_mode
    if mode == "transient":
        raise TransientError("simulated transient failure")
    if mode == "permanent":
        raise PermanentError("simulated permanent failure")
    if mode == "flaky" and run.attempts < 3:
        raise TransientError(f"simulated flaky failure on attempt {run.attempts}")


def mark_failed(db, run, message: str) -> None:
    run.status = "failed"
    run.error = message[:2000]
    run.finished_at = utcnow()
    db.commit()
    logger.error("run %s failed: %s", run.id, message)
    if run.installation_id:
        try:
            set_status(run.repo_full_name, run.head_sha, "error",
                       f"CodeScope failed: {message}", run.installation_id)
        except Exception:   # reporting must never mask the original failure
            logger.exception("could not report failure to GitHub for run %s", run.id)


def step_done(db, run, name: str) -> bool:
    return (
        db.query(StepRun)
        .filter(StepRun.run_id == run.id, StepRun.name == name, StepRun.status == "succeeded")
        .first()
        is not None
    )


@celery_app.task(
    bind=True,
    acks_late=True,
    autoretry_for=(TransientError,),
    retry_backoff=True,        # 1s, 2s, 4s ...
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
)
def process_run(self, run_id: str):
    with SessionLocal() as db:
        run = db.get(Run, uuid.UUID(run_id))
        if run is None:
            logger.error("run %s not found", run_id)
            return  # nothing to retry: the row doesn't exist

        # Idempotency: a redelivered job for a finished run does nothing
        if run.status in ("succeeded", "failed"):
            logger.info("run %s already %s, skipping", run.id, run.status)
            return

        run.status = "running"
        run.attempts += 1
        run.started_at = run.started_at or utcnow()
        run.error = None
        db.commit()
        logger.info("run %s started (attempt %s)", run.id, run.attempts)

        try:
            if run.installation_id is None:
                with step(db, run, "resolve_installation"):
                    run.installation_id = get_installation_id(run.repo_full_name)
                    db.commit()
            inst = run.installation_id

            with step(db, run, "set_pending"):
                set_status(run.repo_full_name, run.head_sha, "pending",
                           "CodeScope is reviewing this PR", inst)

            with step(db, run, "fetch_diff") as s:
                diff_text = get_pr_diff(run.repo_full_name, run.pr_number, inst)
                s.meta = {"diff_chars": len(diff_text)}

            with step(db, run, "build_context") as s:
                review = build_review_context(
                    run.repo_full_name, run.pr_number, run.head_sha, diff_text,
                    lambda path: get_file_content(run.repo_full_name, path, run.head_sha, inst),
                )
                run.context = review.model_dump(mode="json")
                s.meta = review.summary()

            with step(db, run, "review") as s:
                findings = scanner_review(review)
                notes: dict = {}
                if settings.llm_review_enabled:
                    llm_findings, llm_errors = llm_review(review)
                    findings = combine(llm_findings, findings)
                    notes = {"llm_findings": len(llm_findings), "llm_errors": llm_errors}
                s.meta = {
                    "finding_count": len(findings),
                    **notes,
                    "findings": [f.model_dump() for f in findings],
                }

            with step(db, run, "placeholder_work"):
                do_work(run)

            if not step_done(db, run, "post_review"):   # a retried run must not post twice
                with step(db, run, "post_review") as s:
                    s.meta = post_findings(
                        run.repo_full_name, run.pr_number, run.head_sha, review, findings, inst
                    )

            blocking = sum(1 for f in findings if f.is_blocking)
            with step(db, run, "set_final_status"):
                set_status(run.repo_full_name, run.head_sha,
                           "failure" if blocking else "success",
                           f"CodeScope: {len(findings)} finding(s), {blocking} blocking", inst)

        except PermanentError as e:
            mark_failed(db, run, f"permanent: {e}")
            return
        except TransientError as e:
            if self.request.retries >= self.max_retries:
                mark_failed(db, run, f"gave up after {run.attempts} attempts: {e}")
                return
            run.error = f"retrying: {e}"
            db.commit()
            logger.warning("run %s transient error, will retry: %s", run.id, e)
            raise  # autoretry_for schedules the retry with backoff
        except Exception as e:  # unexpected bug: don't retry forever
            mark_failed(db, run, f"unexpected: {e!r}")
            return

        run.status = "succeeded"
        run.error = None
        run.finished_at = utcnow()
        db.commit()
        logger.info("run %s succeeded", run.id)