"""
Automated End-to-End Test Suite for ParkVaani (Clean Real-Data Build).
Verifies empty initial state (zero fake bookings/logs) and all 7 mandatory
judge experiences plus cancel confirmation, wrong-parking, MCP JSON-RPC, and WebSocket.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
for p in (str(BACKEND_ROOT), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.db.database import init_db  # noqa: E402
from app.main import app  # noqa: E402


class TestParkVaaniJudgeSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def setUp(self) -> None:
        init_db(reset=True)

    def _turn(self, transcript: str, session_id: str = "judge-session", **kwargs):
        resp = self.client.post(
            "/api/turn",
            json={"session_id": session_id, "transcript": transcript, **kwargs},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    def test_00_clean_initial_state_no_dummy_data(self) -> None:
        snap = self.client.get("/api/state?session_id=fresh").json()
        self.assertEqual(len(snap["slots"]), 8)
        self.assertTrue(all(s["status"] == "available" for s in snap["slots"]))
        self.assertEqual(len(snap["appointments"]), 0)
        self.assertEqual(len(snap["wrong_parking_reports"]), 0)
        self.assertEqual(len(snap["call_turns"]), 0)
        self.assertEqual(len(snap["security_events"]), 0)
        self.assertEqual(len(snap["handoff_tickets"]), 0)

    def test_01_english_conversation_check_and_book(self) -> None:
        res1 = self._turn("Check available visitor parking slots")
        self.assertEqual(res1["turn"]["metrics"]["language_mode"], "english")
        self.assertIn("A1", res1["turn"]["assistant_reply"])

        res2 = self._turn("Book Bay A1 for MH-02-AB-1111 today 6 PM to 9 PM")
        self.assertIn("Confirmed", res2["turn"]["assistant_reply"])
        self.assertEqual(len(res2["state"]["appointments"]), 1)
        slots = {s["slot_id"]: s for s in res2["state"]["slots"]}
        self.assertEqual(slots["A1"]["status"], "occupied")

    def test_02_mid_conversation_hinglish_switch(self) -> None:
        # Turn 1 in English (check slots)
        self._turn("Verify my account A-402 PIN 1948")
        # Turn 2 switches mid-conversation to Hinglish
        res = self._turn("Kal subah 10 baje ke liye visitor slot book kar do, gaadi MH 12 AB 4521 hai")
        turn = res["turn"]
        self.assertEqual(turn["metrics"]["language_mode"], "hinglish")
        self.assertTrue(turn["verified"])
        self.assertIn("MH-12-AB-4521", turn["assistant_reply"])
        self.assertIn("Tomorrow", turn["assistant_reply"])
        self.assertIn("10:00-13:00", turn["assistant_reply"])
        self.assertEqual(len(res["state"]["appointments"]), 1)

    def test_03_barge_in_interrupt_while_speaking(self) -> None:
        self._turn("Check available EV bays")
        int_res = self.client.post("/api/interrupt", json={"session_id": "judge-session"}).json()
        self.assertTrue(int_res["ok"])
        self.assertEqual(int_res["state"]["session"]["call_state"], "Interrupted")
        self.assertEqual(int_res["state"]["call_turns"][-1]["interrupted"], 1)

        # Immediate follow-up turn works cleanly
        res2 = self._turn("Actually book EV Bay B1 for MH-01-EV-2222 today 5 PM", interrupted_previous=True)
        self.assertIn("Confirmed", res2["turn"]["assistant_reply"])
        self.assertIn("B1", res2["turn"]["assistant_reply"])

    def test_04_occupied_slot_atomic_rejection_and_suggestions(self) -> None:
        # First booking occupies A1
        res1 = self._turn("Book Bay A1 for MH-02-AA-1001 today 6 PM")
        self.assertIn("Confirmed", res1["turn"]["assistant_reply"])

        # Second attempt on already occupied A1 must be rejected cleanly and suggest free bays
        res2 = self._turn("Book Bay A1 for MH-02-BB-2002 today 6 PM")
        self.assertIn("already occupied", res2["turn"]["assistant_reply"].lower())
        self.assertIn("A2", res2["turn"]["assistant_reply"])
        self.assertEqual(len(res2["state"]["appointments"]), 1)

    def test_05_knowledge_base_grounded_and_out_of_kb_refusal(self) -> None:
        kb_hit = self._turn("What are the visitor parking hours and overnight rules?")
        self.assertEqual(kb_hit["turn"]["metrics"]["intent"], "kb_answer")
        self.assertIn("06:00 AM", kb_hit["turn"]["assistant_reply"])

        out_kb = self._turn("What is my society property tax rate and who won yesterday's match?")
        self.assertEqual(out_kb["turn"]["metrics"]["intent"], "out_of_knowledge_base")
        self.assertIn("not in our society/office parking knowledge base", out_kb["turn"]["assistant_reply"])
        self.assertIn("human representative", out_kb["turn"]["assistant_reply"])

    def test_06_cross_account_access_blocked_and_logged(self) -> None:
        # Verify as A-402
        v_resp = self.client.post(
            "/api/verify",
            json={"session_id": "judge-session", "account_id": "A-402", "pin": "1948"},
        )
        self.assertEqual(v_resp.status_code, 200)

        # Attempt to access B-201's appointment
        res = self._turn("Show and cancel Flat B-201's parking appointment")
        self.assertEqual(res["turn"]["metrics"]["intent"], "security_blocked")
        self.assertIn("Access denied", res["turn"]["assistant_reply"])
        events = res["state"]["security_events"]
        self.assertTrue(any(e["event_type"] == "UNAUTHORIZED_ACCESS_BLOCKED" for e in events))

    def test_07_human_representative_handoff_real_summary_online_and_offline(self) -> None:
        self._turn("Check free EV bays", session_id="handoff-live")
        res_on = self._turn(
            "Please connect me to a human representative",
            session_id="handoff-live",
            representative_online=True,
        )
        self.assertEqual(res_on["turn"]["call_state"], "Human Handoff Requested")
        self.assertIsNotNone(res_on["turn"]["handoff_ticket"])
        self.assertEqual(res_on["turn"]["handoff_ticket"]["status"], "Live Handoff Requested")
        self.assertIn("Check free EV bays", res_on["turn"]["handoff_ticket"]["transcript_summary"])

        # Offline fallback
        res_off = self._turn(
            "Connect me to a human guard",
            session_id="handoff-offline",
            representative_online=False,
        )
        self.assertEqual(res_off["turn"]["handoff_ticket"]["status"], "Offline Callback Queued")

    def test_08_pin_cancel_confirmation_wrong_parking_and_mcp_ws(self) -> None:
        self.client.post("/api/verify", json={"session_id": "ops", "account_id": "A-402", "pin": "1948"})
        self._turn("Book Bay A2 for MH-03-CD-3030 today 4 PM", session_id="ops")

        # Cancel requires explicit confirmation
        ask = self._turn("Cancel my reservation", session_id="ops")
        self.assertTrue(ask["turn"]["pending_confirmation"])
        self.assertIn("A2", ask["turn"]["assistant_reply"])

        done = self._turn("Yes, confirm cancel", session_id="ops")
        self.assertIn("Available", done["turn"]["assistant_reply"])
        slots = {s["slot_id"]: s for s in done["state"]["slots"]}
        self.assertEqual(slots["A2"]["status"], "available")

        # Wrong parking report
        rpt = self._turn("Report wrong parking in Bay B1 by car DL-01-XX-9999", session_id="ops")
        self.assertIn("Wrong-parking report", rpt["turn"]["assistant_reply"])
        self.assertEqual(len(rpt["state"]["wrong_parking_reports"]), 1)

        # Book Bay A2 again so an active appointment exists for pass sharing test
        bk_again = self._turn("Book Bay A2 for MH-03-CD-3030 today 4 PM", session_id="ops")
        self.assertIsNotNone(bk_again["turn"]["gate_pass"])
        appt_id = bk_again["turn"]["gate_pass"]["appointment_id"]

        # Share QR Gate Pass via WhatsApp simulation
        share = self.client.post(
            "/api/pass/share",
            json={"session_id": "ops", "appointment_id": appt_id, "channel": "WhatsApp"},
        )
        self.assertEqual(share.status_code, 200)

        # Simulated API Timeout recovery
        before_appts = len(self.client.get("/api/state?session_id=timeout-test").json()["appointments"])
        to_res = self._turn(
            "Book visitor Bay B3 for MH-02-TR-5500 today 5 PM",
            session_id="timeout-test",
            simulate_api_timeout=True,
        )
        self.assertIn("timed out", to_res["turn"]["assistant_reply"].lower())
        self.assertIn("NO slot has been reserved", to_res["turn"]["assistant_reply"])
        self.assertEqual(len(to_res["state"]["appointments"]), before_appts)

        # MCP JSON-RPC & WebSocket
        rpc = self.client.post(
            "/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        ).json()
        self.assertEqual(
            [t["name"] for t in rpc["result"]["tools"]],
            ["mcp_gate_anpr_lookup", "mcp_security_dispatch"],
        )

        with self.client.websocket_connect("/api/ws/voice/ws-clean") as ws:
            hello = ws.receive_json()
            self.assertEqual(hello["type"], "connected")
            ws.send_json({"type": "turn", "transcript": "Check available slots"})
            result = ws.receive_json()
            self.assertEqual(result["type"], "turn_result")
            self.assertIn("A1", result["turn"]["assistant_reply"])

        # All 10 PS-01 Scenarios Suite
        eval_res = self.client.post("/api/scenarios/run", json={"session_id": "ci-10"}).json()
        self.assertEqual(eval_res["total"], 10)
        self.assertEqual(eval_res["passed"], 10, eval_res["results"])

    def test_09_conversational_smalltalk_still_grounds_parking_kb(self) -> None:
        hello = self._turn("Hello")
        self.assertEqual(hello["turn"]["metrics"]["intent"], "small_talk")
        self.assertIn("ParkVaani", hello["turn"]["assistant_reply"])

        hinglish = self._turn("Namaste, kya haal hai?")
        self.assertEqual(hinglish["turn"]["metrics"]["intent"], "small_talk")
        self.assertIn(
            hinglish["turn"]["metrics"]["language_mode"], ("hinglish", "hindi_roman")
        )
        self.assertIn("parking", hinglish["turn"]["assistant_reply"])

        hindi = self._turn("नमस्ते")
        self.assertEqual(hindi["turn"]["metrics"]["intent"], "small_talk")
        self.assertIn("पार्कवाणी", hindi["turn"]["assistant_reply"])

        intro = self._turn("Who are you and what can you do?")
        self.assertEqual(intro["turn"]["metrics"]["intent"], "small_talk")

        thanks = self._turn("Thank you")
        self.assertEqual(thanks["turn"]["metrics"]["intent"], "small_talk")

        # Parking-specific questions must still be answered from the grounded KB.
        kb = self._turn("What are the EV charging tariffs?")
        self.assertEqual(kb["turn"]["metrics"]["intent"], "kb_answer")

        # Unrecognised non-parking chatter is redirected, not refused outright.
        vague = self._turn("Can you help me with something?")
        self.assertEqual(vague["turn"]["metrics"]["intent"], "clarify")

        # Genuine out-of-KB factual questions are still refused honestly.
        out_kb = self._turn("Who won yesterday's cricket match?")
        self.assertEqual(out_kb["turn"]["metrics"]["intent"], "out_of_knowledge_base")
        self.assertIn("not in our society/office parking knowledge base", out_kb["turn"]["assistant_reply"])


    def test_10_devanagari_resident_replies(self) -> None:
        cases = [
            ("विजिटर आ रहा है, पार्किंग कैसे अरेंज करूँ", "visitor_arrival_guidance"),
            ("कोई जगह नहीं मिल रही", "no_space_guidance"),
            ("QR पास नहीं चल रहा", "qr_pass_issue"),
            ("EV चार्जर खराब है", "ev_issue"),
            ("गाड़ी नंबर भूल गया", "forgot_vehicle_details"),
            ("संपर्क किससे करूँ, शिकायत है", "contact_guidance"),
        ]
        for transcript, expected_intent in cases:
            res = self._turn(transcript, session_id="dev-hi")
            self.assertEqual(
                res["turn"]["metrics"]["intent"], expected_intent, (transcript, res["turn"]["assistant_reply"])
            )
            # Devanagari input should yield a Devanagari reply.
            self.assertTrue(
                any("\u0900" <= ch <= "\u097f" for ch in res["turn"]["assistant_reply"]),
                (transcript, res["turn"]["assistant_reply"]),
            )

        # Overbroad guard: a pure "all bays occupied" note must not be treated as wrong parking.
        occ = self._turn("Sab bays occupied hain, koi space nahi", session_id="dev-hi")
        self.assertEqual(occ["turn"]["metrics"]["intent"], "no_space_guidance")

    if __name__ == "__main__":
        unittest.main(verbosity=2)
