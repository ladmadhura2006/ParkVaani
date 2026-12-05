import json
import sqlite3
from datetime import datetime
from typing import Any
from uuid import uuid4


def classify_gap_theme(transcript: str) -> str:
    t = transcript.lower()
    if any(k in t for k in ("ayushman", "insurance", "mediclaim", "cashless", "cghs")):
        return "Insurance & Senior Coverage"
    if any(k in t for k in ("wifi", "wi-fi", "parking", "wheelchair", "ramp")):
        return "Clinic Accessibility & Facilities"
    if any(k in t for k in ("side effect", "antibiotic", "dosage", "tablet", "prescription")):
        return "Medical Advice Boundary"
    return "General Care Policy Gap"


def log_improvement_gap(
    conn: sqlite3.Connection,
    session_id: str,
    transcript: str,
    gap_type: str,
) -> None:
    now_iso = datetime.now().isoformat(timespec="seconds")
    theme = classify_gap_theme(transcript)
    conn.execute(
        """
        INSERT INTO improvement_events (id, session_id, transcript, gap_type, theme, resolved, created_at)
        VALUES (?, ?, ?, ?, ?, 0, ?)
        """,
        (f"IMP-{uuid4().hex[:6].upper()}", session_id, transcript, gap_type, theme, now_iso),
    )


def analyze_and_propose(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """Group unresolved failed/escalated gaps into themes, validate a draft KB fix, and request operator approval."""
    rows = conn.execute(
        """
        SELECT theme, COUNT(*) AS cnt, MIN(transcript) AS sample_transcript
        FROM improvement_events
        WHERE resolved = 0
        GROUP BY theme
        ORDER BY cnt DESC
        LIMIT 1
        """
    ).fetchone()

    if rows is None:
        return None

    theme = rows["theme"]
    gap_count = int(rows["cnt"])
    sample = rows["sample_transcript"]

    # Skip creating duplicate pending proposal for the same theme
    existing = conn.execute(
        "SELECT * FROM improvement_proposals WHERE theme = ? AND status = 'pending_approval' LIMIT 1",
        (theme,),
    ).fetchone()
    if existing:
        return dict(existing)

    if theme == "Insurance & Senior Coverage":
        faq_id = "FAQ-INSURANCE"
        topic = "Senior Insurance & Ayushman Bharat Policy"
        keywords = ["ayushman", "insurance", "mediclaim", "cashless", "cghs", "card"]
        answer_normal = (
            "We accept senior health insurance reimbursement bills for all lab tests and doctor visits, "
            "and CGHS/Ayushman Bharat discounts apply at partner diagnostic centers. Our care desk provides stamped receipts for easy claims."
        )
        answer_simple = (
            "Yes, you get stamped bills for health insurance claims. Partner labs also support senior card discounts."
        )
        regression_input = "Do you accept Ayushman Bharat or senior health insurance?"
    elif theme == "Clinic Accessibility & Facilities":
        faq_id = "FAQ-ACCESSIBILITY"
        topic = "Wheelchair & Senior Accessibility"
        keywords = ["wheelchair", "ramp", "parking", "lift", "accessibility"]
        answer_normal = (
            "All partner clinics have step-free wheelchair ramps, reserved senior drop-off parking, and priority seating."
        )
        answer_simple = (
            "Clinics have wheelchair ramps and easy senior parking right at the gate."
        )
        regression_input = sample
    else:
        faq_id = f"FAQ-AUTO-{uuid4().hex[:4].upper()}"
        topic = f"{theme} Guidance"
        tokens = [w.strip("?,.") for w in sample.lower().split() if len(w.strip("?,.")) >= 4][:6]
        keywords = tokens or ["policy", "support"]
        answer_normal = (
            "For specialized clinical or policy requests outside standard home-care bookings, our senior care desk reviews your note and confirms eligibility within 15 minutes."
        )
        answer_simple = (
            "Our care desk checks special requests and calls you back in 15 minutes."
        )
        regression_input = sample

    # Validate draft config against regression test query in-memory before requesting approval
    reg_tokens = set(regression_input.lower().replace("?", "").split())
    validation_passed = bool(set(keywords) & reg_tokens)

    now_iso = datetime.now().isoformat(timespec="seconds")
    proposal_id = f"PROP-{uuid4().hex[:5].upper()}"
    conn.execute(
        """
        INSERT INTO improvement_proposals (
            id, theme, gap_count, recommended_faq_id, recommended_topic,
            recommended_keywords_json, recommended_answer_normal, recommended_answer_simple,
            regression_test_input, validation_passed, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_approval', ?, ?)
        """,
        (
            proposal_id,
            theme,
            gap_count,
            faq_id,
            topic,
            json.dumps(keywords),
            answer_normal,
            answer_simple,
            regression_input,
            1 if validation_passed else 0,
            now_iso,
            now_iso,
        ),
    )
    return dict(
        conn.execute(
            "SELECT * FROM improvement_proposals WHERE id = ?", (proposal_id,)
        ).fetchone()
    )


def decide_proposal(
    conn: sqlite3.Connection,
    proposal_id: str,
    decision: str,
) -> dict[str, Any] | None:
    prop = conn.execute(
        "SELECT * FROM improvement_proposals WHERE id = ?", (proposal_id,)
    ).fetchone()
    if prop is None:
        return None

    now_iso = datetime.now().isoformat(timespec="seconds")
    if decision == "reject":
        conn.execute(
            "UPDATE improvement_proposals SET status = 'rejected', updated_at = ? WHERE id = ?",
            (now_iso, proposal_id),
        )
        return dict(
            conn.execute(
                "SELECT * FROM improvement_proposals WHERE id = ?", (proposal_id,)
            ).fetchone()
        )

    # Save rollback snapshot of faqs before applying controlled update
    current_faqs = [dict(r) for r in conn.execute("SELECT * FROM faqs").fetchall()]
    version_id = f"KB-V{uuid4().hex[:4].upper()}"
    conn.execute(
        """
        INSERT INTO kb_versions (version_id, proposal_id, snapshot_json, deployed_at)
        VALUES (?, ?, ?, ?)
        """,
        (version_id, proposal_id, json.dumps(current_faqs), now_iso),
    )

    conn.execute(
        """
        INSERT OR REPLACE INTO faqs (id, topic, keywords, answer_normal, answer_simple)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            prop["recommended_faq_id"],
            prop["recommended_topic"],
            prop["recommended_keywords_json"],
            prop["recommended_answer_normal"],
            prop["recommended_answer_simple"],
        ),
    )

    conn.execute(
        "UPDATE improvement_events SET resolved = 1 WHERE theme = ?",
        (prop["theme"],),
    )
    conn.execute(
        "UPDATE improvement_proposals SET status = 'deployed', updated_at = ? WHERE id = ?",
        (now_iso, proposal_id),
    )

    return dict(
        conn.execute(
            "SELECT * FROM improvement_proposals WHERE id = ?", (proposal_id,)
        ).fetchone()
    )


def rollback_last_kb_deploy(conn: sqlite3.Connection) -> bool:
    latest_ver = conn.execute(
        "SELECT * FROM kb_versions ORDER BY deployed_at DESC, rowid DESC LIMIT 1"
    ).fetchone()
    if latest_ver is None:
        return False

    snapshot = json.loads(latest_ver["snapshot_json"])
    conn.execute("DELETE FROM faqs")
    for faq in snapshot:
        conn.execute(
            """
            INSERT INTO faqs (id, topic, keywords, answer_normal, answer_simple)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                faq["id"],
                faq["topic"],
                faq["keywords"],
                faq["answer_normal"],
                faq["answer_simple"],
            ),
        )

    now_iso = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        "UPDATE improvement_proposals SET status = 'rolled_back', updated_at = ? WHERE id = ?",
        (now_iso, latest_ver["proposal_id"]),
    )
    conn.execute("DELETE FROM kb_versions WHERE version_id = ?", (latest_ver["version_id"],))
    return True
