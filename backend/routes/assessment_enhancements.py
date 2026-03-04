"""
Assessment Enhancement Routes
==============================
New features for the Smart Assessment module:

1. Assessment Templates — reusable pre-built assessment configurations
2. SJT (Situational Judgement Test) question type — evaluate soft skills
3. Difficulty Auto-Calibration — adjust difficulty based on running performance
4. Assessment Analytics — detailed stats per config / across all configs
5. Multi-Language Support — candidate selects language for the assessment UI

Endpoints added:
  POST   /api/smart-assessments/templates                 — Create template
  GET    /api/smart-assessments/templates                 — List templates
  GET    /api/smart-assessments/templates/<id>            — Get template
  POST   /api/smart-assessments/templates/<id>/apply      — Create config from template
  DELETE /api/smart-assessments/templates/<id>            — Delete template

  POST   /api/smart-assessments/generate-sjt              — Generate SJT questions (AI)
  POST   /api/smart-assessments/sessions/<id>/answer-sjt  — Score SJT answer

  POST   /api/smart-assessments/calibrate/<session_id>    — Get next calibrated question
  GET    /api/smart-assessments/analytics/overview        — Cross-config analytics
  GET    /api/smart-assessments/languages-ui              — UI translation strings
"""

import logging
from datetime import datetime
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from bson import ObjectId

from backend.models.database import get_db
from backend.security.rbac import require_permission, Permissions

logger = logging.getLogger(__name__)

bp = Blueprint("assessment_enhancements", __name__)


# ─────────────────────────────────────────────────────
# Helper
# ─────────────────────────────────────────────────────

def _get_user_info(identity):
    if isinstance(identity, dict):
        return identity.get("user_id", ""), identity.get("role", "")
    db = get_db()
    user = db["users"].find_one({"_id": ObjectId(identity)})
    return str(identity), (user.get("role") if user else "")


def _ser(doc):
    """Make a Mongo doc JSON-serialisable."""
    if doc is None:
        return None
    doc["_id"] = str(doc["_id"])
    for k in ("created_at", "updated_at", "generated_at"):
        if k in doc and hasattr(doc[k], "isoformat"):
            doc[k] = doc[k].isoformat()
    return doc


# ═════════════════════════════════════════════════════
# 1.  ASSESSMENT TEMPLATES
# ═════════════════════════════════════════════════════

BUILTIN_TEMPLATES = [
    {
        "name": "Full-Stack Developer Screening",
        "description": "Balanced mix of coding, MCQ & debugging for full-stack roles",
        "category": "engineering",
        "question_types": {"mcq": 5, "coding": 3, "debugging": 2},
        "difficulty_distribution": {"easy": 3, "medium": 5, "hard": 2},
        "duration_minutes": 60,
        "passing_score": 65,
        "skills": ["javascript", "python", "sql", "html", "css", "react"],
        "builtin": True,
    },
    {
        "name": "Data Science Assessment",
        "description": "Python-heavy coding + statistics MCQs for DS roles",
        "category": "data",
        "question_types": {"mcq": 4, "coding": 4, "short_answer": 2},
        "difficulty_distribution": {"easy": 2, "medium": 5, "hard": 3},
        "duration_minutes": 75,
        "passing_score": 60,
        "skills": ["python", "statistics", "machine learning", "pandas", "sql"],
        "builtin": True,
    },
    {
        "name": "Behavioural / SJT Screen",
        "description": "Situational Judgement Tests for soft-skill evaluation",
        "category": "behavioural",
        "question_types": {"sjt": 8, "mcq": 2},
        "difficulty_distribution": {"medium": 10},
        "duration_minutes": 30,
        "passing_score": 60,
        "skills": ["communication", "teamwork", "leadership", "problem-solving"],
        "builtin": True,
    },
    {
        "name": "Quick Technical Screen",
        "description": "Short 15-minute screen with MCQs only",
        "category": "engineering",
        "question_types": {"mcq": 10},
        "difficulty_distribution": {"easy": 4, "medium": 4, "hard": 2},
        "duration_minutes": 15,
        "passing_score": 70,
        "skills": ["programming fundamentals", "data structures", "algorithms"],
        "builtin": True,
    },
    {
        "name": "DevOps / Cloud Engineer",
        "description": "MCQ + debugging for cloud & DevOps roles",
        "category": "devops",
        "question_types": {"mcq": 5, "debugging": 3, "short_answer": 2},
        "difficulty_distribution": {"easy": 2, "medium": 5, "hard": 3},
        "duration_minutes": 45,
        "passing_score": 60,
        "skills": ["docker", "kubernetes", "aws", "linux", "ci/cd", "terraform"],
        "builtin": True,
    },
]


@bp.route("/templates", methods=["GET"])
@jwt_required()
@require_permission(Permissions.VIEW_ASSESSMENT)
def list_templates():
    """List assessment templates (built-in + user-created)."""
    try:
        user_id, role = _get_user_info(get_jwt_identity())
        db = get_db()

        # User-created templates
        query = {} if role in ("admin",) else {"$or": [{"created_by": user_id}, {"is_public": True}]}
        custom = list(db["assessment_templates"].find(query).sort("created_at", -1))
        for t in custom:
            _ser(t)

        # Combine with built-ins
        all_templates = [dict(t, _id=f"builtin-{i}") for i, t in enumerate(BUILTIN_TEMPLATES)]
        all_templates.extend(custom)

        return jsonify({"templates": all_templates}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/templates", methods=["POST"])
@jwt_required()
@require_permission(Permissions.CREATE_ASSESSMENT)
def create_template():
    """Save a custom assessment template."""
    try:
        user_id, _ = _get_user_info(get_jwt_identity())
        data = request.get_json(silent=True) or {}
        required = ("name", "question_types", "duration_minutes")
        missing = [f for f in required if f not in data]
        if missing:
            return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

        doc = {
            "name": data["name"],
            "description": data.get("description", ""),
            "category": data.get("category", "custom"),
            "question_types": data["question_types"],
            "difficulty_distribution": data.get("difficulty_distribution", {"medium": 10}),
            "duration_minutes": data["duration_minutes"],
            "passing_score": data.get("passing_score", 60),
            "skills": data.get("skills", []),
            "is_public": data.get("is_public", False),
            "builtin": False,
            "created_by": user_id,
            "created_at": datetime.utcnow(),
        }
        result = get_db()["assessment_templates"].insert_one(doc)
        doc["_id"] = str(result.inserted_id)
        return jsonify({"template": doc}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/templates/<template_id>", methods=["GET"])
@jwt_required()
@require_permission(Permissions.VIEW_ASSESSMENT)
def get_template(template_id):
    """Get a single template."""
    if template_id.startswith("builtin-"):
        idx = int(template_id.replace("builtin-", ""))
        if 0 <= idx < len(BUILTIN_TEMPLATES):
            return jsonify({"template": dict(BUILTIN_TEMPLATES[idx], _id=template_id)}), 200
        return jsonify({"error": "Template not found"}), 404
    try:
        doc = get_db()["assessment_templates"].find_one({"_id": ObjectId(template_id)})
        if not doc:
            return jsonify({"error": "Template not found"}), 404
        return jsonify({"template": _ser(doc)}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/templates/<template_id>/apply", methods=["POST"])
@jwt_required()
@require_permission(Permissions.CREATE_ASSESSMENT)
def apply_template(template_id):
    """
    Create an assessment config from a template.
    Body: { "job_id": "...", "title": "optional override" }
    """
    try:
        user_id, _ = _get_user_info(get_jwt_identity())
        data = request.get_json(silent=True) or {}
        job_id = data.get("job_id")
        if not job_id:
            return jsonify({"error": "job_id is required"}), 400

        # Resolve template
        if template_id.startswith("builtin-"):
            idx = int(template_id.replace("builtin-", ""))
            tmpl = BUILTIN_TEMPLATES[idx] if 0 <= idx < len(BUILTIN_TEMPLATES) else None
        else:
            tmpl = get_db()["assessment_templates"].find_one({"_id": ObjectId(template_id)})
        if not tmpl:
            return jsonify({"error": "Template not found"}), 404

        db = get_db()
        job = db["jobs"].find_one({"_id": ObjectId(job_id)})

        config = {
            "title": data.get("title") or tmpl.get("name", "Assessment"),
            "job_id": job_id,
            "job_role": job.get("title", "") if job else "",
            "question_types": tmpl.get("question_types", {}),
            "difficulty_distribution": tmpl.get("difficulty_distribution", {}),
            "duration_minutes": tmpl.get("duration_minutes", 60),
            "passing_score": tmpl.get("passing_score", 60),
            "skills": tmpl.get("skills", []),
            "total_questions": sum(tmpl.get("question_types", {}).values()),
            "is_active": True,
            "show_results": True,
            "auto_schedule_interview": True,
            "template_id": template_id,
            "created_by": user_id,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }
        result = db["assessment_configs"].insert_one(config)
        config["_id"] = str(result.inserted_id)
        return jsonify({"config": config, "message": "Config created from template"}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/templates/<template_id>", methods=["DELETE"])
@jwt_required()
@require_permission(Permissions.CREATE_ASSESSMENT)
def delete_template(template_id):
    """Delete a custom template."""
    if template_id.startswith("builtin-"):
        return jsonify({"error": "Cannot delete built-in templates"}), 400
    try:
        user_id, role = _get_user_info(get_jwt_identity())
        db = get_db()
        tmpl = db["assessment_templates"].find_one({"_id": ObjectId(template_id)})
        if not tmpl:
            return jsonify({"error": "Template not found"}), 404
        if role != "admin" and str(tmpl.get("created_by")) != user_id:
            return jsonify({"error": "Forbidden"}), 403
        db["assessment_templates"].delete_one({"_id": ObjectId(template_id)})
        return jsonify({"message": "Template deleted"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ═════════════════════════════════════════════════════
# 2.  SJT (SITUATIONAL JUDGEMENT TEST) QUESTIONS
# ═════════════════════════════════════════════════════

SJT_SAMPLE_POOL = [
    {
        "id": "sjt_1",
        "type": "sjt",
        "difficulty": "medium",
        "skill": "teamwork",
        "question": "A teammate is consistently missing deadlines, impacting the team. What would you do?",
        "options": [
            "A. Report them to the manager immediately.",
            "B. Have a private conversation to understand any issues and offer help.",
            "C. Take on their tasks yourself to keep the project on track.",
            "D. Ignore it; it's the manager's job to address it.",
        ],
        "ranking": ["B", "A", "C", "D"],  # best → worst
        "points": 10,
    },
    {
        "id": "sjt_2",
        "type": "sjt",
        "difficulty": "medium",
        "skill": "leadership",
        "question": "You receive credit for an idea that was actually suggested by a quieter team member. What do you do?",
        "options": [
            "A. Accept the credit – you did present it.",
            "B. Publicly acknowledge the original contributor in the next meeting.",
            "C. Privately tell the team member you're sorry.",
            "D. Email your manager to set the record straight.",
        ],
        "ranking": ["B", "D", "C", "A"],
    },
    {
        "id": "sjt_3",
        "type": "sjt",
        "difficulty": "medium",
        "skill": "problem-solving",
        "question": "You discover a critical bug in production right before a holiday weekend. What do you do?",
        "options": [
            "A. Log the issue and deal with it after the weekend.",
            "B. Notify the on-call team, document the bug, and assess severity.",
            "C. Try to fix it yourself quickly, even if untested.",
            "D. Escalate directly to the CTO.",
        ],
        "ranking": ["B", "D", "C", "A"],
    },
    {
        "id": "sjt_4",
        "type": "sjt",
        "difficulty": "medium",
        "skill": "communication",
        "question": "A client sends an angry email about a feature that isn't working. You're not sure of the cause. What do you respond?",
        "options": [
            "A. Wait until you identify the root cause before replying.",
            "B. Acknowledge the issue immediately, explain you're investigating, and give a timeline for an update.",
            "C. Forward the email to your manager to handle.",
            "D. Reply with a detailed technical explanation of possible causes.",
        ],
        "ranking": ["B", "A", "D", "C"],
    },
    {
        "id": "sjt_5",
        "type": "sjt",
        "difficulty": "medium",
        "skill": "ethics",
        "question": "You notice that a colleague's code uses an API key that's hard-coded in a public repository. What do you do?",
        "options": [
            "A. Mention it casually next time you chat.",
            "B. Immediately notify the colleague and security team, and rotate the key.",
            "C. Fix it yourself in a pull request without telling anyone.",
            "D. Ignore it — it's their responsibility.",
        ],
        "ranking": ["B", "C", "A", "D"],
    },
    {
        "id": "sjt_6",
        "type": "sjt",
        "difficulty": "hard",
        "skill": "conflict-resolution",
        "question": "Two senior engineers on your team disagree about the architecture for a major feature, and the conflict is blocking progress. As the tech lead, what do you do?",
        "options": [
            "A. Let them work it out themselves — they're experienced.",
            "B. Organise a structured decision-making session: both present pros/cons, then the team votes on technical merits.",
            "C. Pick the design you personally prefer to end the stalemate.",
            "D. Escalate to engineering management and let them decide.",
        ],
        "ranking": ["B", "D", "C", "A"],
    },
    {
        "id": "sjt_7",
        "type": "sjt",
        "difficulty": "medium",
        "skill": "adaptability",
        "question": "Your project scope just doubled, but the deadline hasn't changed. What's your first action?",
        "options": [
            "A. Work overtime to try to meet the deadline.",
            "B. Identify the highest-priority features, negotiate scope with stakeholders, and propose a phased release.",
            "C. Ask management next week for a deadline extension.",
            "D. Cut corners on testing to ship faster.",
        ],
        "ranking": ["B", "C", "A", "D"],
    },
    {
        "id": "sjt_8",
        "type": "sjt",
        "difficulty": "easy",
        "skill": "teamwork",
        "question": "A new team member is struggling with the codebase. What do you do?",
        "options": [
            "A. Point them to the documentation and move on.",
            "B. Pair-program with them for a couple of hours and explain the architecture.",
            "C. Tell them to ask questions in the team channel.",
            "D. Let the manager assign a formal mentor.",
        ],
        "ranking": ["B", "D", "C", "A"],
    },
]


@bp.route("/generate-sjt", methods=["POST"])
@jwt_required()
@require_permission(Permissions.CREATE_ASSESSMENT)
def generate_sjt():
    """
    Generate or return SJT questions.
    Body: { "count": 5, "skills": ["teamwork", "leadership"] }
    Returns AI-generated if available, else pool-based.
    """
    try:
        data = request.get_json(silent=True) or {}
        count = min(data.get("count", 5), len(SJT_SAMPLE_POOL))
        target_skills = [s.lower() for s in data.get("skills", [])]

        # Filter by skill if requested
        pool = SJT_SAMPLE_POOL
        if target_skills:
            matched = [q for q in pool if q.get("skill", "").lower() in target_skills]
            pool = matched if matched else pool

        # Try AI generation first
        try:
            from backend.services.ai_question_generator import _call_groq
            prompt = (
                f"Generate {count} Situational Judgement Test (SJT) questions for a job interview. "
                f"Skills to assess: {', '.join(target_skills) or 'teamwork, leadership, communication'}.\n"
                "Return JSON array where each item has:\n"
                '  "question": str, "options": ["A. ...", "B. ...", "C. ...", "D. ..."],\n'
                '  "ranking": ["B","A","C","D"] (best to worst),\n'
                '  "skill": str, "difficulty": "easy"|"medium"|"hard"\n'
                "Only output valid JSON, no markdown."
            )
            import json
            raw = _call_groq(prompt)
            ai_questions = json.loads(raw)
            if isinstance(ai_questions, list) and len(ai_questions) >= 1:
                for idx, q in enumerate(ai_questions):
                    q["id"] = f"sjt_ai_{idx}"
                    q["type"] = "sjt"
                    q["points"] = 10
                return jsonify({"questions": ai_questions[:count], "source": "ai"}), 200
        except Exception:
            pass  # fallback to pool

        import random
        selected = random.sample(pool, min(count, len(pool)))
        return jsonify({"questions": selected, "source": "pool"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/sessions/<session_id>/answer-sjt", methods=["POST"])
@jwt_required()
def answer_sjt(session_id):
    """
    Score an SJT answer.  SJT scoring uses a ranking-based approach:
    - Best choice = 10/10
    - 2nd = 7/10
    - 3rd = 3/10
    - 4th = 0/10
    Body: { "question_id": "sjt_1", "answer": "B" }
    """
    try:
        data = request.get_json(silent=True) or {}
        qid = data.get("question_id", "")
        answer = data.get("answer", "").strip().upper()

        db = get_db()
        session = db["smart_sessions"].find_one({"_id": ObjectId(session_id)})
        if not session:
            return jsonify({"error": "Session not found"}), 404

        # Find the question in the session
        question = None
        for q in session.get("questions", []):
            if q.get("id") == qid:
                question = q
                break
        if not question:
            return jsonify({"error": "Question not found in session"}), 404

        ranking = question.get("ranking", [])
        score_map = {0: 10, 1: 7, 2: 3, 3: 0}
        rank_idx = ranking.index(answer) if answer in ranking else len(ranking) - 1
        earned = score_map.get(rank_idx, 0)
        max_pts = question.get("points", 10)

        # Save
        db["smart_sessions"].update_one(
            {"_id": ObjectId(session_id)},
            {
                "$set": {
                    f"answers.{qid}": answer,
                    f"question_scores.{qid}": {
                        "earned": earned,
                        "max": max_pts,
                        "rank": rank_idx + 1,
                        "feedback": f"Your choice ranked #{rank_idx + 1} of {len(ranking)}.",
                    },
                }
            },
        )

        return jsonify({
            "question_id": qid,
            "earned": earned,
            "max": max_pts,
            "rank": rank_idx + 1,
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ═════════════════════════════════════════════════════
# 3.  DIFFICULTY AUTO-CALIBRATION
# ═════════════════════════════════════════════════════

@bp.route("/calibrate/<session_id>", methods=["POST"])
@jwt_required()
def calibrate_next(session_id):
    """
    Return the next question whose difficulty is calibrated
    based on the candidate's running accuracy.

    This is called AFTER the candidate finishes each question
    during an adaptive-mode assessment.

    Body: (empty or { "force_difficulty": "hard" })
    Returns: { "next_question": {...}, "calibrated_difficulty": "medium" }
    """
    try:
        db = get_db()
        session = db["smart_sessions"].find_one({"_id": ObjectId(session_id)})
        if not session:
            return jsonify({"error": "Session not found"}), 404

        questions = session.get("questions", [])
        scores = session.get("question_scores", {})
        answered_ids = set(session.get("answers", {}).keys())

        # Calculate running accuracy
        total_earned = sum(s.get("earned", 0) for s in scores.values())
        total_max = sum(s.get("max", 10) for s in scores.values()) or 1
        accuracy = total_earned / total_max

        data = request.get_json(silent=True) or {}
        forced = data.get("force_difficulty")

        if forced:
            target_diff = forced
        elif accuracy >= 0.8:
            target_diff = "hard"
        elif accuracy >= 0.5:
            target_diff = "medium"
        else:
            target_diff = "easy"

        # Find next unanswered question matching target difficulty
        next_q = None
        fallback = None
        for q in questions:
            qid = q.get("id", "")
            if qid in answered_ids:
                continue
            if fallback is None:
                fallback = q
            if q.get("difficulty", "medium") == target_diff:
                next_q = q
                break

        next_q = next_q or fallback
        if not next_q:
            return jsonify({"next_question": None, "all_answered": True}), 200

        return jsonify({
            "next_question": next_q,
            "calibrated_difficulty": target_diff,
            "running_accuracy": round(accuracy * 100, 1),
            "answered_count": len(answered_ids),
            "remaining": len(questions) - len(answered_ids),
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ═════════════════════════════════════════════════════
# 4.  ASSESSMENT ANALYTICS (cross-config overview)
# ═════════════════════════════════════════════════════

@bp.route("/analytics/overview", methods=["GET"])
@jwt_required()
@require_permission(Permissions.VIEW_COMPANY_ANALYTICS)
def analytics_overview():
    """
    Aggregated analytics across all assessment configs
    for the current company / admin user.
    """
    try:
        user_id, role = _get_user_info(get_jwt_identity())
        db = get_db()

        cfg_query = {"is_active": True}
        if role in ("company", "recruiter"):
            cfg_query["created_by"] = user_id
        configs = list(db["assessment_configs"].find(cfg_query))
        cids = [str(c["_id"]) for c in configs]

        sessions = list(db["smart_sessions"].find({
            "config_id": {"$in": cids},
            "status": "completed",
        }))

        if not sessions:
            return jsonify({
                "total_configs": len(configs),
                "total_sessions": 0,
                "avg_score": 0,
                "pass_rate": 0,
                "difficulty_breakdown": {},
                "type_accuracy": {},
                "score_distribution": [],
                "daily_completions": [],
            }), 200

        total = len(sessions)
        avg_score = sum(s.get("final_percentage", 0) for s in sessions) / total
        passed = sum(1 for s in sessions if s.get("passed"))

        # Score distribution histogram (0-10, 10-20, ..., 90-100)
        buckets = [0] * 10
        for s in sessions:
            pct = min(int(s.get("final_percentage", 0) // 10), 9)
            buckets[pct] += 1
        score_dist = [{"range": f"{i*10}-{i*10+9}", "count": buckets[i]} for i in range(10)]

        # Difficulty breakdown
        diff_stats = {}
        type_stats = {}
        for s in sessions:
            for qa in (s.get("detailed_analytics") or {}).get("per_question", []):
                d = qa.get("difficulty", "medium")
                t = qa.get("type", "unknown")
                diff_stats.setdefault(d, {"total": 0, "correct": 0})
                diff_stats[d]["total"] += 1
                if qa.get("correct"):
                    diff_stats[d]["correct"] += 1
                type_stats.setdefault(t, {"total": 0, "correct": 0})
                type_stats[t]["total"] += 1
                if qa.get("correct"):
                    type_stats[t]["correct"] += 1

        diff_breakdown = {
            d: {"total": v["total"], "accuracy": round(v["correct"]/v["total"]*100) if v["total"] else 0}
            for d, v in diff_stats.items()
        }
        type_accuracy = {
            t: {"total": v["total"], "accuracy": round(v["correct"]/v["total"]*100) if v["total"] else 0}
            for t, v in type_stats.items()
        }

        # Daily completions (last 30 days)
        from datetime import timedelta
        now = datetime.utcnow()
        daily = {}
        for s in sessions:
            d = s.get("completed_at")
            if d and (now - d).days <= 30:
                key = d.strftime("%Y-%m-%d")
                daily[key] = daily.get(key, 0) + 1
        daily_list = [{"date": k, "count": v} for k, v in sorted(daily.items())]

        # Fairness snapshot
        fairness_reports = list(db["fairness_reports"].find(
            {"job_id": {"$in": [c.get("job_id", "") for c in configs]}}
        ))
        fairness_summary = []
        for fr in fairness_reports:
            fairness_summary.append({
                "job_id": fr.get("job_id"),
                "overall_status": fr.get("overall_status"),
                "fairness_score": fr.get("fairness_score", 0),
                "generated_at": fr.get("generated_at").isoformat() if fr.get("generated_at") else None,
            })

        return jsonify({
            "total_configs": len(configs),
            "total_sessions": total,
            "avg_score": round(avg_score, 1),
            "pass_rate": round(passed / total * 100, 1),
            "score_distribution": score_dist,
            "difficulty_breakdown": diff_breakdown,
            "type_accuracy": type_accuracy,
            "daily_completions": daily_list,
            "fairness_summary": fairness_summary,
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ═════════════════════════════════════════════════════
# 5.  MULTI-LANGUAGE UI STRINGS
# ═════════════════════════════════════════════════════

UI_STRINGS = {
    "en": {
        "start_assessment": "Start Assessment",
        "submit_answer": "Submit Answer",
        "next_question": "Next Question",
        "finish": "Finish Assessment",
        "time_remaining": "Time Remaining",
        "question_of": "Question {current} of {total}",
        "results_title": "Assessment Results",
        "passed": "PASSED",
        "failed": "NOT PASSED",
        "review": "UNDER REVIEW",
        "score": "Score",
        "back_to_dashboard": "Back to Dashboard",
        "loading": "Loading…",
        "error_loading": "Error loading assessment.",
        "no_assessment": "No Assessment Selected",
        "confirm_submit": "Are you sure you want to finish? You cannot change your answers later.",
        "session_expired": "Session expired. Please log in again.",
        "strengths": "Strengths",
        "improve": "Areas to Improve",
        "questions_answers": "Questions & Your Answers",
        "your_answer": "Your Answer",
        "your_code": "Your Code",
        "correct": "Correct",
        "incorrect": "Incorrect",
    },
    "es": {
        "start_assessment": "Iniciar Evaluación",
        "submit_answer": "Enviar Respuesta",
        "next_question": "Siguiente Pregunta",
        "finish": "Finalizar Evaluación",
        "time_remaining": "Tiempo Restante",
        "question_of": "Pregunta {current} de {total}",
        "results_title": "Resultados de la Evaluación",
        "passed": "APROBADO",
        "failed": "NO APROBADO",
        "review": "EN REVISIÓN",
        "score": "Puntuación",
        "back_to_dashboard": "Volver al Panel",
        "loading": "Cargando…",
        "error_loading": "Error al cargar la evaluación.",
        "no_assessment": "No se ha Seleccionado Evaluación",
        "confirm_submit": "¿Está seguro de que desea terminar? No podrá cambiar sus respuestas después.",
        "session_expired": "Sesión expirada. Inicie sesión nuevamente.",
        "strengths": "Fortalezas",
        "improve": "Áreas de Mejora",
        "questions_answers": "Preguntas y Sus Respuestas",
        "your_answer": "Su Respuesta",
        "your_code": "Su Código",
        "correct": "Correcto",
        "incorrect": "Incorrecto",
    },
    "fr": {
        "start_assessment": "Démarrer l'Évaluation",
        "submit_answer": "Soumettre la Réponse",
        "next_question": "Question Suivante",
        "finish": "Terminer l'Évaluation",
        "time_remaining": "Temps Restant",
        "question_of": "Question {current} sur {total}",
        "results_title": "Résultats de l'Évaluation",
        "passed": "RÉUSSI",
        "failed": "NON RÉUSSI",
        "review": "EN COURS D'EXAMEN",
        "score": "Score",
        "back_to_dashboard": "Retour au Tableau de Bord",
        "loading": "Chargement…",
        "error_loading": "Erreur lors du chargement de l'évaluation.",
        "no_assessment": "Aucune Évaluation Sélectionnée",
        "confirm_submit": "Êtes-vous sûr de vouloir terminer ? Vous ne pourrez pas modifier vos réponses.",
        "session_expired": "Session expirée. Veuillez vous reconnecter.",
        "strengths": "Points Forts",
        "improve": "Axes d'Amélioration",
        "questions_answers": "Questions et Vos Réponses",
        "your_answer": "Votre Réponse",
        "your_code": "Votre Code",
        "correct": "Correct",
        "incorrect": "Incorrect",
    },
    "hi": {
        "start_assessment": "मूल्यांकन शुरू करें",
        "submit_answer": "उत्तर सबमिट करें",
        "next_question": "अगला प्रश्न",
        "finish": "मूल्यांकन समाप्त करें",
        "time_remaining": "शेष समय",
        "question_of": "प्रश्न {current} / {total}",
        "results_title": "मूल्यांकन परिणाम",
        "passed": "उत्तीर्ण",
        "failed": "अनुत्तीर्ण",
        "review": "समीक्षाधीन",
        "score": "अंक",
        "back_to_dashboard": "डैशबोर्ड पर वापस",
        "loading": "लोड हो रहा है…",
        "error_loading": "मूल्यांकन लोड करने में त्रुटि।",
        "no_assessment": "कोई मूल्यांकन चयनित नहीं",
        "confirm_submit": "क्या आप वाकई समाप्त करना चाहते हैं? आप बाद में उत्तर नहीं बदल पाएंगे।",
        "session_expired": "सत्र समाप्त। कृपया फिर से लॉग इन करें।",
        "strengths": "शक्तियाँ",
        "improve": "सुधार के क्षेत्र",
        "questions_answers": "प्रश्न और आपके उत्तर",
        "your_answer": "आपका उत्तर",
        "your_code": "आपका कोड",
        "correct": "सही",
        "incorrect": "गलत",
    },
    "de": {
        "start_assessment": "Bewertung starten",
        "submit_answer": "Antwort senden",
        "next_question": "Nächste Frage",
        "finish": "Bewertung beenden",
        "time_remaining": "Verbleibende Zeit",
        "question_of": "Frage {current} von {total}",
        "results_title": "Bewertungsergebnisse",
        "passed": "BESTANDEN",
        "failed": "NICHT BESTANDEN",
        "review": "IN PRÜFUNG",
        "score": "Punktzahl",
        "back_to_dashboard": "Zurück zum Dashboard",
        "loading": "Laden…",
        "error_loading": "Fehler beim Laden der Bewertung.",
        "no_assessment": "Keine Bewertung Ausgewählt",
        "confirm_submit": "Sind Sie sicher? Sie können Ihre Antworten danach nicht mehr ändern.",
        "session_expired": "Sitzung abgelaufen. Bitte erneut anmelden.",
        "strengths": "Stärken",
        "improve": "Verbesserungsbereiche",
        "questions_answers": "Fragen und Ihre Antworten",
        "your_answer": "Ihre Antwort",
        "your_code": "Ihr Code",
        "correct": "Richtig",
        "incorrect": "Falsch",
    },
}


@bp.route("/languages-ui", methods=["GET"])
@jwt_required(optional=True)
def get_languages_ui():
    """
    Return UI translation strings for the assessment interface.
    Query: ?lang=es  (default: en)
    """
    lang = request.args.get("lang", "en").lower()
    strings = UI_STRINGS.get(lang, UI_STRINGS["en"])
    return jsonify({
        "language": lang,
        "strings": strings,
        "available_languages": list(UI_STRINGS.keys()),
    }), 200
