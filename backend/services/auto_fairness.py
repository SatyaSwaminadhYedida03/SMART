"""
Auto Fairness Report Generator
================================
Automatically generates and stores fairness reports after candidate
evaluation (assessment completion or interview completion).

Runs as a lightweight, non-blocking post-evaluation hook.
"""

import logging
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)


def trigger_fairness_report(job_id: str, trigger_event: str = "evaluation",
                            candidate_id: Optional[str] = None):
    """
    Generate a fairness report for the given job_id and store it
    in the ``fairness_reports`` MongoDB collection.

    Parameters
    ----------
    job_id : str
        The job whose applications should be audited.
    trigger_event : str
        What triggered this report (e.g. "assessment_completed",
        "interview_completed", "manual").
    candidate_id : str, optional
        The candidate whose evaluation triggered this (for context).

    This function catches ALL exceptions internally so it never blocks
    the caller.
    """
    try:
        from backend.db import get_db
        from bson import ObjectId

        db = get_db()

        # Collect all applications for this job
        applications = list(db["applications"].find({
            "$or": [
                {"job_id": job_id},
                {"job_id": ObjectId(job_id)},
            ]
        }))

        if len(applications) < 2:
            logger.info("Skipping fairness report for job=%s — fewer than 2 applications.", job_id[:8])
            return

        # Build a flat list for the audit service
        app_dicts = []
        for app in applications:
            status = app.get("status", "pending")
            # Map status to binary decision for fairness: positive = shortlisted/interviewed/hired
            is_positive = status in ("shortlisted", "interviewed", "hired", "assessment_completed")

            # Pull candidate demographic info (anonymised / optional)
            cid = str(app.get("candidate_id", ""))
            candidate = db["users"].find_one({"_id": ObjectId(cid)}) if cid else None

            app_dicts.append({
                "application_id": str(app["_id"]),
                "candidate_id": cid,
                "status": status,
                "decision": "Hire" if is_positive else "Reject",
                "overall_score": app.get("overall_score", 0),
                "skill_match_score": app.get("skill_match_score", 0),
                "gender": (candidate or {}).get("gender", "unknown"),
                "age_group": (candidate or {}).get("age_group", "unknown"),
                "ethnicity": (candidate or {}).get("ethnicity", "unknown"),
            })

        # --- Use audit service ---
        try:
            from backend.services.fairness_audit_service import get_fairness_service
            service = get_fairness_service()
            audit_result = service.audit_application_batch(
                app_dicts,
                decision_field="decision",
                attribute_fields=["gender", "age_group", "ethnicity"],
            )
        except Exception:
            audit_result = {"error": "Fairness audit service unavailable"}

        # --- Also use legacy fairness_service for the badge ---
        badge = {"label": "N/A", "color": "gray", "score": 0}
        try:
            from backend.services.fairness_service import generate_fairness_report as gen_report, get_fairness_badge
            legacy = gen_report(job_id, app_dicts)
            score = legacy.get("fairness_score", 0)
            badge = get_fairness_badge(score) if score else badge
            audit_result["legacy_report"] = legacy
            audit_result["fairness_score"] = score
            audit_result["fairness_badge"] = badge
        except Exception:
            pass

        # Store
        report_doc = {
            "job_id": job_id,
            "trigger_event": trigger_event,
            "trigger_candidate_id": candidate_id or "",
            "total_applications": len(app_dicts),
            "overall_status": audit_result.get("overall_status", "UNKNOWN"),
            "fairness_score": audit_result.get("fairness_score", 0),
            "fairness_badge": badge,
            "audit_result": audit_result,
            "generated_at": datetime.utcnow(),
        }

        db["fairness_reports"].replace_one(
            {"job_id": job_id},         # one report per job (overwrite)
            report_doc,
            upsert=True,
        )

        logger.info(
            "Auto fairness report generated for job=%s trigger=%s status=%s",
            job_id[:8], trigger_event, audit_result.get("overall_status"),
        )

    except Exception as exc:
        logger.warning("Auto fairness report failed (non-blocking): %s", exc)
