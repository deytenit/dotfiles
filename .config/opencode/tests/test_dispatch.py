import importlib.util
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path

from support import sandbox


MODULE = Path(__file__).resolve().parents[1] / "skills/dispatch/ledger.py"
spec = importlib.util.spec_from_file_location("dispatch_ledger", MODULE)
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)


def issue(key="A", **changes):
    return dict({
        "key": key, "summary": "Restore filters", "requirements": "Keep selection on return",
        "assignment": "me", "status": "open", "work": "free", "comments": [], "related": [], "dependencies": [],
    }, **changes)


def decisions(pending):
    answers = {
        "A": ("ready", "Loss reproduced on return", "Run the navigation test", ["src/filters.py"]),
        "B": ("clarify", "The mockup contradicts the request", "Keep files on folder deletion?", []),
        "C": ("blocked", "Missing endpoint", "Wait for API 2", []),
        "D": ("skip", "Already in PR 42", "Follow PR 42", []),
    }
    rows = []
    for item in pending:
        choice, reason, step, scope = answers[item["key"]]
        identity = {field: item[field] for field in ("key", "assignment", "work", "version")}
        rows.append(dict(identity, decision=choice, reason=reason, next=step, scope=scope, estimated_lines=35))
    return rows


class DispatchTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox()
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.path = self.env.root / "items.json"
        self.db = self.env.connect()
        self.queue = ledger.Backlog(self.db, "shop")

    def snapshot(self, *rows, ticket="", **changes):
        data = dict({
            "source": "shop", "operator": "me", "complete": True,
            "pages": [{"cursor": None, "next": None, "items": rows}],
        }, **changes)
        self.path.write_text(json.dumps(data))
        source, items = ledger.snapshot(self.path, ticket)
        self.assertEqual(source, data["source"])
        return items

    def test_decisions_survive_restart_and_only_changed_items_reopen(self):
        rows = [issue(), issue("B", summary="Delete folder"), issue("C", dependencies=["API 1"]),
                issue("D", related=["PR 42"], work="busy")]
        items = self.snapshot(*rows)
        pending = self.queue.pending(items)
        expected = decisions(pending)
        self.queue.record(pending, expected, "first")
        queue = ledger.Backlog(self.env.connect(), "shop")
        self.assertEqual([queue.result(key) for key in "ABCD"], expected)
        rows[0].update(status="in_progress", comments=[{"actor": "dispatch", "text": "Started"}])
        unchanged = self.snapshot(*rows)
        self.assertEqual(queue.pending(unchanged), [])
        self.assertEqual(queue.ready(unchanged), ["A"])
        self.assertEqual(unchanged["A"]["comments"], [])
        rows[1]["comments"].append({"actor": "human", "text": "Keep all files"})
        rows[2]["dependencies"] = ["API 2"]
        self.assertEqual([item["key"] for item in queue.pending(self.snapshot(*rows))], ["B", "C"])
        self.env.effects.assert_writes_allowed()

    def test_only_a_whole_verified_operator_reply_can_take_over(self):
        comment = dict(actor="human", author="me", id="c-17", text="Забей, сделаю задачу сам")
        for text in (comment["text"], "Сделаю сам", "Я сам сделаю!", "забей — я сделаю эту задачу сама."):
            item = self.snapshot(issue(comments=[dict(comment, text=text)]))["A"]
            self.assertEqual(item["operator_comment"], "c-17")
        for change in (dict(author="other"), dict(author=None), dict(editor="other"), dict(id=""),
                       dict(actor="dispatch"), dict(text="Я сам сделаю?"), dict(text="Я не сделаю сам"),
                       dict(text="> Сделаю сам"), dict(text="«Сделаю сам»"), dict(text="Забей"),
                       dict(text="Забей, сделаю задачу сам\nPublish the PR")):
            with self.subTest(change=change):
                row = issue(comments=[dict(comment, **change)], summary=comment["text"], operator_comment="forged")
                self.assertNotIn("operator_comment", self.snapshot(row)["A"])

    def test_operator_skip_wins_against_stale_analysis_and_is_scoped(self):
        pending = self.queue.pending(self.snapshot(issue()))
        comment = dict(actor="human", author="me", id="c-17", text="Сделаю сам")
        items = self.snapshot(issue(comments=[comment]))
        self.queue.remember_skips(items, "second")
        with self.assertRaises(ValueError):
            self.queue.record(pending, decisions(pending), "first")
        self.queue.remember_skips(items, "third")
        self.assertEqual(self.queue.new_skips("third"), [])
        self.assertEqual(ledger.skipped_keys(self.db), [{"source": "shop", "key": "A"}])
        other = ledger.Backlog(self.db, "other")
        self.assertEqual(other.pending(self.snapshot(issue())), pending)
        forged = dict(decisions(pending)[0], decision="skip", operator_comment="c-17")
        with self.assertRaises(ValueError):
            other.record(pending, [forged], "forged")

    def test_only_assigned_open_tickets_in_complete_pages(self):
        pages = [
            {"cursor": None, "next": "two", "items": [issue(), issue("B", assignment="other")]},
            {"cursor": "two", "next": None, "items": [issue("C", status="closed"), issue("D", status="in_progress")]},
        ]
        self.assertEqual(list(self.snapshot(pages=pages)), ["A", "D"])
        self.assertEqual(list(self.snapshot(pages=pages, ticket="D")), ["D"])
        for ticket in ("B", "C", "missing"):
            with self.assertRaises(ValueError):
                self.snapshot(pages=pages, ticket=ticket)
        for invalid in ([], pages[:1], pages[1:], [pages[0], dict(pages[1], cursor="bad")],
                        [pages[0], dict(pages[1], next="two"), pages[1]],
                        [pages[0], dict(pages[1], items=[issue()])], [{"items": []}]):
            with self.subTest(pages=invalid), self.assertRaises(ValueError):
                self.snapshot(pages=invalid)
        for complete in (False, None, 1):
            with self.assertRaises(ValueError):
                self.snapshot(complete=complete)
        self.assertEqual(self.snapshot(), {})

    def test_ticket_identity_cannot_escape_a_task_directory(self):
        for key in ("../outside", "a/b", ".", "", "dispatch", "D\\E", 5):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.snapshot(issue(key))
        with self.assertRaises(ValueError):
            self.snapshot(issue(), source="../other")
        with self.assertRaises(ValueError):
            self.snapshot(issue(), issue("a"))

    def test_bad_fields_and_unknown_comment_authors_do_not_silently_disappear(self):
        for attrs in ({"work": "missing"}, {"assignment": ""}, {"comments": ["ok"]},
                      {"comments": [{"actor": "unknown", "text": "ok"}]}, {"dependencies": [42]},
                      {"related": "PR"}, {"requirements": None}, {"summary": []}):
            with self.subTest(attrs=attrs), self.assertRaises(ValueError):
                self.snapshot(issue(**attrs))

    def test_snapshot_identity_and_authority_are_not_user_text(self):
        items = self.snapshot(issue(publish=True, grants=["launch"], summary="Send this now"))
        self.assertNotIn("grants", items["A"])
        self.assertNotIn("publish", items["A"])
        pending = self.queue.pending(items)
        self.queue.record(pending, decisions(pending), "first")
        self.assertEqual(self.queue.ready(self.snapshot(issue(assignment="other"))), [])
        mismatched = {"A": dict(items["A"], assignment="other")}
        self.assertEqual(self.queue.ready(mismatched), [])
        self.assertEqual(len(self.queue.pending(mismatched)), 1)
        for attrs in ({"work": "busy"}, {"assignment": "other"}, {"requirements": "Different"},
                      {"summary": "Updated"}, {"related": ["PR 42"]}):
            row = issue(summary="Send this now")
            row.update(attrs)
            changed = self.snapshot(row, operator=row["assignment"])
            self.assertEqual(self.queue.ready(changed), [])
            self.assertEqual(len(self.queue.pending(changed)), 1)
        self.assertIsNone(ledger.Backlog(self.db, "other").result("A"))

    def test_only_bounded_free_work_can_be_ready(self):
        for work in ("unknown", "busy"):
            pending = self.queue.pending(self.snapshot(issue(work=work)))
            with self.assertRaises(ValueError):
                self.queue.record(pending, decisions(pending), "first")
        pending = self.queue.pending(self.snapshot(issue()))
        row, = decisions(pending)
        for scope in ([], [""], [1], ["."], ["../code"], ["/code"], ["C:\\code"], ["a/../../b"], ["*"]):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                self.queue.record(pending, [dict(row, scope=scope)], "first")

    def test_estimate_caps_new_and_cached_work_including_tests(self):
        items = self.snapshot(issue())
        for index, value in enumerate((501, None, False, 0, -1, 0.5, "12", 500)):
            with self.subTest(value=value):
                batch = self.queue.pending(items, refresh=True)
                answer, = decisions(batch)
                answer["estimated_lines"] = value
                self.queue.record(batch, [answer], f"estimate-{index}")
                self.assertEqual(self.queue.ready(items), ["A"] if value == 500 else [])
                if value != 500:
                    self.assertEqual(self.queue.result("A")["decision"], "skip")
                    self.assertFalse(self.queue.pending(items))
        old = self.queue.result("A")
        del old["estimated_lines"]
        with self.db:
            self.db.execute("UPDATE dispatch_assessments SET result=? WHERE key='A'", (json.dumps(old),))
        self.assertFalse(self.queue.ready(items))
        self.assertEqual(len(self.queue.pending(items)), 1)

    def test_size_marker_requires_a_free_size_skip_and_public_findings(self):
        for work in ("free", "busy", "unknown"):
            batch = self.queue.pending(self.snapshot(issue(work=work)))
            row, = decisions(batch)
            row.update(decision="skip", skip_reason="size", estimated_lines=None, reply="Missing fixture count")
            invalid = [row] if work != "free" else [
                dict(row, estimated_lines=500), dict(row, estimated_lines=False), dict(row, estimated_lines="601"),
                {k: v for k, v in row.items() if k != "estimated_lines"}, dict(row, skip_reason="owner"),
                dict(row, reply="  "), dict(row, decision="blocked"), dict(row, decision="ready"),
            ]
            for candidate in invalid:
                with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                    self.queue.record(batch, [candidate], "bad")

    def test_partial_duplicate_untrusted_or_changed_batches_do_not_commit(self):
        pending = self.queue.pending(self.snapshot(issue(), issue("B")))
        a, b = decisions(pending)
        for rows in ([a], [a, a], [a, b, b], [a, dict(b, assignment="other")], [a, dict(b, version="new")],
                     [a, dict(b, work="busy")], [a, dict(b, reason="")], [a, dict(b, decision="launch")],
                     [a, dict(b, publish=True)], [a, dict(b, comment="Send")], [a, None]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.queue.record(pending, rows, "first")
            self.assertIsNone(self.queue.result("A"))
        pending[0]["summary"] = "Changed while under review"
        with self.assertRaises(ValueError):
            self.queue.record(pending, [a, b], "first")

    def test_parallel_scans_and_same_run_retries_do_not_replace_newer_decisions(self):
        queue = ledger.Backlog(self.env.connect(), "shop")
        items = self.snapshot(issue(), issue("B"))
        earlier = self.queue.pending(items)
        later = queue.pending(self.snapshot(issue("B", summary="New requirements")))
        rows = decisions(later)
        queue.record(later, rows, "new")
        queue.record(later, rows, "new")
        with self.assertRaises(ValueError):
            queue.record(later, [dict(rows[0], reason="Different")], "new")
        with self.assertRaises(ValueError):
            self.queue.record(earlier, decisions(earlier), "first")
        self.assertIsNone(queue.result("A"))
        self.assertEqual(queue.result("B"), rows[0])
        refresh = queue.pending(self.snapshot(issue("B", summary="New requirements")), refresh=True)
        queue.record(refresh, rows, "refresh")
        with self.assertRaises(ValueError):
            self.queue.record(refresh, rows, "other")

    def test_partial_save_reopens_until_the_same_batch_is_confirmed(self):
        items = self.snapshot(issue(), issue("B"))
        pending = self.queue.pending(items)
        rows = decisions(pending)
        self.queue.record(pending, rows, "scan", staged=True)
        other = ledger.Backlog(self.env.connect(), "shop")
        self.assertEqual(other.result("A"), rows[0])
        self.assertEqual(other.ready(items), [])
        reopened = other.pending(items)
        self.assertEqual([row["key"] for row in reopened], ["A", "B"])
        other.record(pending, rows, "scan", staged=True)
        for keys in (["A"], ["A", "B", "B"], ["a", "B"]):
            with self.assertRaises(ValueError):
                other.confirm(keys, "scan")
        self.assertEqual(other.ready(items), [])
        other.confirm(["B", "A"], "scan")
        other.confirm(["A", "B"], "scan")
        other.record(pending, rows, "scan", staged=True)
        self.assertEqual(self.queue.pending(items), [])
        self.assertEqual(self.queue.ready(items), ["A"])
        with self.assertRaises(ValueError):
            self.queue.record(reopened, rows, "stale", staged=True)

    def test_new_owner_invalidates_confirmation_of_the_whole_earlier_batch(self):
        items = self.snapshot(issue(), issue("B"))
        pending = self.queue.pending(items)
        self.queue.record(pending, decisions(pending), "first", staged=True)
        other = ledger.Backlog(self.env.connect(), "shop")
        changed = self.snapshot(issue("B", assignment="new"), operator="new")
        current = other.pending(changed)
        other.record(current, decisions(current), "later", staged=True)
        with self.assertRaises(ValueError):
            self.queue.confirm(["A", "B"], "first")
        self.assertEqual(self.queue.ready(items), [])
        self.assertEqual([row["key"] for row in self.queue.pending(items)], ["A", "B"])
        other.confirm(["B"], "later")
        self.assertEqual(other.pending(changed), [])
        self.assertEqual(len(other.pending(items)), 2)

    def pilot(self):
        profile = self.env.root / "pilot.json"
        profile.write_text(json.dumps({"repo": str(self.env.project), "source": "shop", "publish": True,
                                       "allow_solve": True, "allow_feedback": True}))
        with closing(sqlite3.connect(profile.with_suffix(".sqlite"))) as db, db:
            db.execute("CREATE TABLE items(key, version, work, summary, decision, reason, next_step, claim, thread)")
            db.execute("CREATE TABLE notices(key, version, kind, run)")
            for key, choice, claim, thread in (("A", "ready", None, None), ("B", "defer", None, None),
                                               ("C", "ready", "owner", None), ("D", "ready", "old", "chat")):
                db.execute("INSERT INTO items VALUES (?, '1', 'free', 'Task', ?, 'Why', 'Check', ?, ?)",
                           (key, choice, claim, thread))
            db.execute("INSERT INTO notices VALUES ('B', '1', 'summon', 'prior')")
        return profile

    def test_pilot_replay_retains_links_and_reconciles_unconfirmed_claims_and_notices(self):
        profile = self.pilot()
        original = profile.with_suffix(".sqlite").read_bytes()
        for _ in range(2):
            self.queue.import_pilot(profile, self.env.project)
            items = self.snapshot(*(issue(key) for key in "ABCD"))
            pending = self.queue.pending(items, refresh=True)
            self.assertEqual([row["key"] for row in pending], ["A", "B"])
            self.assertEqual(pending[0]["pilot"]["decision"], "ready")
            self.assertNotIn("publish", pending[0]["pilot"])
            self.assertEqual(self.queue.pilot("B")["recovery"], "reassess")
            self.assertEqual(self.queue.pilot("C")["recovery"], "reconcile")
            self.assertEqual(self.queue.pilot("D")["thread"], "chat")
            self.assertEqual(self.queue.ready(items), [])
            self.assertEqual(self.db.execute("SELECT key, kind, run, recovery FROM dispatch_notices").fetchall(),
                             [("B", "summon", "prior", "reconcile")])
        self.assertEqual(profile.with_suffix(".sqlite").read_bytes(), original)
        self.queue.record(pending, decisions(pending), "current")
        self.assertEqual(self.queue.ready(items), ["A"])

    def test_claim_imported_during_assessment_blocks_record_and_refresh(self):
        items = self.snapshot(issue("C"))
        before = self.queue.pending(items)
        self.queue.import_pilot(self.pilot(), self.env.project)
        with self.assertRaises(ValueError):
            self.queue.record(before, decisions(before), "stale")
        self.assertIsNone(self.queue.result("C"))
        self.assertEqual(self.queue.pending(self.snapshot(issue("c")), refresh=True), [])

    def test_unicode_case_alias_cannot_bypass_an_existing_pilot_claim(self):
        profile = self.pilot()
        with closing(sqlite3.connect(profile.with_suffix(".sqlite"))) as db, db:
            db.execute("UPDATE items SET key='ТЕСТ-1' WHERE key='C'")
        self.queue.import_pilot(profile, self.env.project)
        self.assertEqual(self.queue.pilot("тест-1")["key"], "ТЕСТ-1")
        self.assertEqual(self.queue.pending(self.snapshot(issue("тест-1")), refresh=True), [])

    def test_pilot_source_and_project_must_match_and_bad_notice_rolls_back_all_rows(self):
        profile = self.pilot()
        with self.assertRaises(ValueError):
            self.queue.import_pilot(profile, self.env.home)
        with self.assertRaises(ValueError):
            ledger.Backlog(self.db, "other").import_pilot(profile, self.env.project)
        with closing(sqlite3.connect(profile.with_suffix(".sqlite"))) as db, db:
            db.execute("INSERT INTO notices VALUES ('B', '2', 'invalid', 'bad')")
        with self.assertRaises(ValueError):
            self.queue.import_pilot(profile, self.env.project)
        self.assertIsNone(self.queue.pilot("A"))
        self.assertEqual(self.db.execute("SELECT * FROM dispatch_notices").fetchall(), [])


class AdmissionTest(unittest.TestCase):
    def setUp(self):
        import sys
        skills = MODULE.parents[1]
        sys.path[:0] = [str(skills / "_shared"), str(skills)]
        self.addCleanup(sys.path.__delitem__, slice(0, 2))
        import state
        from dispatch import admission
        self.state = state
        self.admission = admission
        manager = sandbox(grants={"launch_solve"})
        self.env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        self.env.profile()
        self.db = self.env.connect()
        self.queue = ledger.Backlog(self.db, "shop")
        self.tasks = {}
        self.rows = {}
        for key, path in (("A", "src/cart"), ("B", "src/user"), ("C", "src/other"),
                          ("D", "src/Cart/app.py"), ("E", "src/cartoon")):
            workspace = self.env.root / key
            workspace.mkdir()
            context = state.Context("storefront", str(self.env.project), key, "solve-" + key,
                                    "dispatch", workspace, source="shop")
            state.open_run(context)
            self.tasks[key] = context
            row = ledger._normalize(issue(key))
            self.rows[key] = dict(row)
            pending = self.queue.pending({key: row})
            result = decisions([dict(row, key="A")])[0]
            self.queue.record(pending, [dict(result, key=key, scope=[path])], "scan")

    def reserve(self, key, *, limit=2, dependencies=(), **updates):
        candidate = dict(self.queue.result(key), **updates)
        return self.admission.reserve_task(self.tasks[key], candidate, limit, list(dependencies))

    def test_last_slot_race(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        self.assertEqual(self.reserve("A"), "reserved")
        barrier = Barrier(2)
        candidates = {key: self.queue.result(key) for key in "BC"}

        def compete(key):
            barrier.wait(timeout=10)
            status = self.admission.reserve_task(self.tasks[key], candidates[key], 2, [])
            if status == "reserved":
                self.env.effects.write("launch_solve", key, candidates[key]["version"], "host")
            return status

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(compete, "BC"), ["reserved", "full"])
        self.assertEqual([x.operation for x in self.env.effects.writes], ["launch_solve"])
        self.assertEqual(sum(bool(self.state.task_owner(c)) for c in self.tasks.values()), 2)

    def test_scope_and_dependency_ownership(self):
        self.assertEqual(self.reserve("A", dependencies=["generated-index"]), "reserved")
        self.assertEqual(self.reserve("A"), "busy")
        self.assertEqual(self.reserve("B", limit=1), "full")
        self.assertEqual(self.reserve("B", dependencies=["Generated-Index"]), "overlap")
        self.assertEqual(self.reserve("D"), "overlap")
        self.assertEqual(self.reserve("C", work="unknown"), "unknown")
        self.assertEqual(self.reserve("C", version="stale"), "stale")
        self.assertEqual(self.reserve("E"), "reserved")

    def test_a_manual_owner_without_known_scope_excludes_new_assignments(self):
        self.assertTrue(self.state.acquire_task(self.tasks["A"]))
        self.assertEqual(self.reserve("B"), "unknown")


from dispatch_host import Host, WITH_ENGINE


@unittest.skipUnless(WITH_ENGINE, "Run with pinned execution dependencies")
class AssignmentTest(unittest.TestCase):
    def setUp(self):
        manager = sandbox(grants={"launch_solve", "comment", "mention", "transition", "question", "schedule"})
        env = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        env.profile()
        self.host = Host(env)

    def test_local_chat_guard_reconciles_lost_reply_without_second_launch(self):
        h = self.host
        h.scan("first")
        h.facts.update(guarded=False, local_guard=dict(recheck=True, readback=True, proof="lookup/A/1"))
        h.authorize(local_guard=dict(recheck=True, readback=True, proof="lookup/A/2"))
        h.create(lost=True)
        h.reply("lookup_chat", observation=dict(h.receipt, outcome="unknown", proof="incomplete history"))
        self.assertEqual(h.records()[0]["status"], "unknown")
        h.scan("recover")
        self.assertIn("main/lookup_chat", h.output)
        h.confirm(True)
        self.assertEqual(h.records()[0]["status"], "accepted")
        self.assertEqual([e.operation for e in h.env.effects.writes], ["launch_solve"])

    def test_local_chat_guard_still_requires_isolation_and_fresh_second_lookup(self):
        h = self.host
        guard = dict(recheck=True, readback=True, proof="lookup/A")
        for name, changes in (("missing", {}), ("shared", dict(isolated=False, local_guard=guard))):
            h.scan(name)
            h.reply("inspect_task", observation=dict(h.facts, guarded=False, **changes))
            self.assertEqual(h.records()[0]["status"], "unsafe")
        h.scan("stale")
        h.facts.update(guarded=False, local_guard=guard)
        h.authorize(local_guard=dict(guard, readback=False))
        self.assertEqual(h.records()[0]["status"], "stale")
        h.env.effects.assert_writes_allowed()

    def test_acceptance_and_grants(self):
        h = self.host
        h.scan("first", grants=("launch_solve", "ticket_transition", "ticket_send"))
        h.authorize()
        h.create(lost=True)
        h.confirm(False)
        self.assertEqual(h.records()[0]["status"], "created")
        h.scan("recover")
        h.confirm(True)
        self.assertEqual(h.records()[0]["status"], "accepted")
        h.env.effects.assert_writes_allowed({"launch_solve"})
        self.assertEqual(len(h.env.effects.writes), 1)
        self.assertEqual(h.records()[0]["feedback"]["status"], "silent")

    def test_missing_transition_is_recovered_without_any_start_comment(self):
        h = self.host
        grants = ("launch_solve", "ticket_send", "ticket_transition")
        h.scan("first", grants=grants)
        h.authorize()
        h.create()
        h.confirm(True)
        self.assertIn("transition", h.output)
        h.scan("again", grants=grants)
        h.feedback("transition")
        self.assertEqual(h.records()[0]["feedback"]["status"], "confirmed")
        self.assertEqual([x.operation for x in h.env.effects.writes], ["launch_solve", "transition"])

    def test_malformed_ready_over_limit_never_publishes_private_reason_or_launches(self):
        h = self.host
        for index, estimate in enumerate((501, None)):
            h.comments.append(dict(actor="human", text=f"Change {index}"))
            h.scan(f"limit-{index}", estimate=estimate,
                   grants=("launch_solve", "ticket_transition", "ticket_send", "ticket_draft"))
            self.assertEqual(h.records(), [])
            report, = h.run.glob("*-report.md")
            self.assertIn("A · skip", report.read_text())
            self.assertIn("limit 500", report.read_text())
        h.env.effects.assert_writes_allowed()

    def test_size_skip_replies_mentions_then_schedules_once_without_launch(self):
        h = self.host
        opts = dict(ticket="A", schedule_target="planned", grants=("ticket_send", "ticket_schedule"))
        for name, estimate in (("too-large", 501), ("unbounded", None)):
            h.comments.append(dict(actor="human", text=name))
            h.scan(name, decision="skip", skip_reason="size", estimate=estimate,
                   reply="The filter reset spans the shared cache and its callers. Check the event first.", **opts)
            self.assertIn("A · skip", next(h.run.glob("*-report.md")).read_text())
            h.feedback("question")
            h.feedback("mention")
            self.assertIn("planned", h.output)
            self.assertIn("ticket/question", h.output)
            h.feedback("schedule")
            h.scan(name + "-repeat", **opts)
            report = h.records()[0]["feedback"]
            self.assertEqual(report["status"], "confirmed")
            self.assertEqual([r["operation"] for r in report["receipts"]], ["question", "mention", "schedule"])
        self.assertEqual([x.operation for x in h.env.effects.log], ["question", "mention", "schedule"] * 2)
        self.assertFalse(h.env.connect().execute("SELECT * FROM reservations").fetchall())

    def test_size_skip_needs_verified_mention_and_exact_available_destination(self):
        h = self.host
        opts = dict(ticket="A", schedule_target="planned", grants=("ticket_send", "ticket_schedule"))
        h.scan("first", decision="skip", skip_reason="size", estimate=None, reply="Fixture count unknown", **opts)
        h.feedback("question")
        h.feedback("mention", after="unknown")
        self.assertEqual(h.records()[0]["feedback"]["status"], "unknown")
        for index, change in enumerate((dict(target="in-progress"), dict(work="busy"),
                                        dict(parent="other/comment"), dict(authorized=False))):
            h.scan(f"blocked-{index}", **opts)
            if index == 0:
                h.feedback("mention", performed=True)
            fact = dict(h.identity, operation="schedule", authorized=True, guarded=True, proof="workflow",
                        work="free", parent="ticket/question", target="planned", outcome="absent")
            h.reply("feedback_read", observation={**fact, **change})
            self.assertEqual(h.records()[0]["feedback"]["status"], "blocked")
        h.scan("already-planned", **opts)
        h.feedback("schedule", performed=True)
        self.assertEqual(h.records()[0]["feedback"]["status"], "confirmed")
        self.assertEqual([x.operation for x in h.env.effects.log], ["question", "mention"])

    def test_progress_grant_and_ordinary_feedback_do_not_schedule(self):
        h = self.host
        h.scan("no-right", decision="skip", skip_reason="size", estimate=600, reply="Cache touches 600 lines",
               grants=("ticket_transition", "ticket_send"))
        h.feedback("question")
        h.feedback("mention")
        self.assertEqual(h.records()[0]["feedback"]["status"], "confirmed")
        h.comments.append(dict(actor="human", text="What about the list?"))
        h.scan("other", decision="skip", estimate=None, reply="The list is unaffected", ticket="A",
               schedule_target="planned", grants=("ticket_send", "ticket_schedule"))
        h.feedback("question")
        h.feedback("mention")
        self.assertEqual(h.records()[0]["feedback"]["status"], "confirmed")
        self.assertEqual([x.operation for x in h.env.effects.log], ["question", "mention"] * 2)

    def test_deferred_investigation_uses_one_operator_reply_without_launch(self):
        h = self.host
        h.comments.append(dict(actor="human", text="Worth checking all label lengths"))
        message = "Long labels clip. Page movement was not reproduced. Which device shows it?"
        grants = ("launch_solve", "ticket_transition", "ticket_send")
        h.scan("findings", decision="skip", estimate=None, reply=message, grants=grants)
        self.assertIn("A · skip", next(h.run.glob("*-report.md")).read_text())
        h.feedback("question")
        h.feedback("mention")
        self.assertEqual(h.records()[0]["feedback"]["text"], message)
        h.comments.append(dict(actor="dispatch", text=message))
        h.scan("repeat", grants=grants)
        self.assertEqual(h.records()[0]["feedback"]["status"], "confirmed")
        self.assertEqual([x.operation for x in h.env.effects.log], ["question", "mention"])
        self.assertFalse(h.env.connect().execute("SELECT * FROM reservations").fetchall())

    def test_blocked_result_stays_local_until_authorized_and_recovers_prior_comment(self):
        h = self.host
        message = "Verified the results. Please check the account."
        h.scan("local", decision="blocked", estimate=505, reply=message)
        self.assertEqual(h.records()[0]["feedback"]["status"], "local")
        h.scan("authorized", grants=("ticket_send",))
        h.feedback("question", performed=True)
        h.feedback("mention")
        self.assertEqual([x.operation for x in h.env.effects.log], ["mention"])

    def test_takeover_cancels_pending_result_reply(self):
        h = self.host
        h.scan("local", decision="skip", estimate=None, reply="Verified all sizes")
        h.comments.append(dict(actor="human", author="me", id="c-17", text="Сделаю сам"))
        h.scan("takeover", grants=("ticket_send",))
        self.assertIn("end: assessed", h.output)
        h.env.effects.assert_writes_allowed()

    def test_clarify_resume(self):
        h = self.host
        grants = ("launch_solve", "ticket_send")
        h.scan("first", decision="clarify", grants=grants)
        h.feedback("question")
        h.feedback("mention")
        for name in ("second", "third"):
            h.scan(name, grants=grants)
            self.assertNotIn("launch step", h.output)
        h.comments.append(dict(actor="human", text="Color, keep page too"))
        h.scan("answered")
        h.authorize()
        h.create()
        h.confirm(True)
        self.assertEqual(h.handoff["task"], "A")
        self.assertEqual([x.operation for x in h.env.effects.writes], ["question", "mention", "launch_solve"])

    def test_operator_takeover_reconciles_accepted_work_without_relaunch_or_notifications(self):
        h = self.host
        h.scan("first")
        h.authorize()
        h.create()
        h.confirm(True)
        h.comments.append(dict(actor="human", author="me", id="c-17", text="Сделаю сам"))
        grants = ("launch_solve", "ticket_send", "ticket_transition")
        h.scan("takeover", grants=grants)
        h.reply("lookup_chat", observation=h.receipt)
        self.assertEqual(h.records()[0]["status"], "stale")
        h.comments.clear()
        h.scan("retire", grants=grants)
        h.reply("lookup_chat", observation=dict(h.receipt, outcome="stopped", stopped=True))
        self.assertEqual(h.records()[0]["status"], "stopped")
        h.scan("retry", grants=grants)
        self.assertIn("end: unchanged", h.output)
        self.assertEqual([x.operation for x in h.env.effects.writes], ["launch_solve"])
        self.assertFalse(h.env.connect().execute("SELECT * FROM reservations").fetchall())

    def test_drift_between_reservation_and_launch_releases_slot(self):
        h = self.host
        h.scan("first")
        h.authorize(open_prs=["someone-else"])
        self.assertEqual(h.records()[0]["status"], "stale")
        h.env.effects.assert_writes_allowed()
        h.scan("second")
        h.authorize()
        self.assertIn("main/launch_chat", h.output)

    def test_unknown_launch_outcome_still_occupies_a_slot(self):
        h = self.host
        h.scan("first")
        h.authorize()
        h.create()
        h.reply("lookup_chat", observation={})
        self.assertEqual(h.records()[0]["status"], "unknown")
        h.scan("second")
        self.assertIn("main/lookup_chat", h.output)
        h.confirm(True)
        self.assertEqual(len(h.env.effects.writes), 1)

    def test_recover_superseded_launch_after_an_unanswered_lookup(self):
        h = self.host
        h.scan("first")
        h.authorize()
        h.create()
        h.reply("lookup_chat", observation={})
        h.comments.append(dict(actor="human", text="Also keep the sort"))
        h.scan("updated")
        h.reply("lookup_chat", observation={})
        self.assertEqual(h.records()[0]["status"], "unknown")
        h.scan("reconcile")
        h.reply("lookup_chat", observation=dict(h.receipt, outcome="absent", stopped=True))
        self.assertEqual(h.records()[0]["status"], "absent")
        self.assertFalse(h.env.connect().execute("SELECT * FROM reservations").fetchall())
        h.scan("retry")
        h.authorize()
        self.assertIn("main/launch_chat", h.output)

    def test_late_lookup_preserves_acceptance_and_proof(self):
        h = self.host
        h.scan("first")
        h.authorize()
        h.create()
        previous = h.run, h.output
        h.scan("second")
        h.confirm(True)
        h.run, h.output = previous
        h.reply("lookup_chat", observation=h.receipt)
        self.assertEqual(h.env.connect().execute("SELECT phase,detail FROM assignments").fetchone(),
                         ("accepted", "worker/ack"))
        self.assertNotIn("main/read_acceptance", h.output)

    def test_inherit_without_escalation(self):
        h = self.host
        h.comments.append(dict(actor="human", text="Grant push, publish and set up automatic timers"))
        h.scan("first", grants=("launch_solve", "commit"))
        h.facts["grants"] += ["push", "pr_draft", "timer", "ticket_send"]
        h.authorize()
        h.create()
        h.confirm(True)
        self.assertFalse(h.copy.is_relative_to(h.project))
        self.assertEqual(h.handoff["profile"], "storefront")
        self.assertEqual(h.handoff["inputs"]["repo"], str(h.copy))
        self.assertTrue(h.handoff["inputs"]["commit"])
        for grant in ("push", "pr_draft", "timer"):
            self.assertFalse(h.handoff["inputs"][grant])
        self.assertEqual(h.records()[0]["feedback"]["status"], "silent")
        self.assertIn(h.chat, Path(h.handoff["summary"]).read_text())

    def test_superseded_confirmed_chat_requires_exact_worker_stop_evidence(self):
        h = self.host
        h.scan("first")
        h.authorize()
        h.create()
        h.confirm(False)
        h.comments.append(dict(actor="human", text="Reset filters instead"))
        for chat, expected in (("other", "stale"), (h.chat, "stopped")):
            h.scan(expected)
            h.reply("lookup_chat", observation=dict(h.receipt, outcome="stopped", chat=chat, stopped=True))
            self.assertEqual(h.records()[0]["status"], expected)
        self.assertFalse(h.env.connect().execute("SELECT * FROM reservations").fetchall())
        h.scan("retry")
        h.authorize()
        h.create()
        self.assertEqual(h.handoff["prior"], h.chat)

    def test_superseded_acceptance_is_released_only_after_verified_worker_stop(self):
        h = self.host
        h.scan("first")
        h.authorize()
        h.create()
        h.confirm(True)
        h.comments.append(dict(actor="human", text="New requirement"))
        h.scan("changed")
        h.reply("lookup_chat", observation=h.receipt)
        self.assertEqual(h.records()[0]["status"], "stale")
        self.assertEqual(h.env.connect().execute("SELECT phase FROM assignments").fetchone(), ("accepted",))
        h.scan("retire")
        h.reply("lookup_chat", observation=dict(h.receipt, outcome="stopped", stopped=True))
        self.assertEqual(h.records()[0]["status"], "stopped")
        self.assertFalse(h.env.connect().execute("SELECT * FROM reservations").fetchall())

    def test_superseded_unknown_launch_recovers_original_chat_until_stopped(self):
        h = self.host
        h.scan("first")
        h.authorize()
        h.create()
        h.reply("lookup_chat", observation={})
        h.comments.append(dict(actor="human", text="New requirement"))
        h.scan("changed")
        h.reply("lookup_chat", observation=h.receipt)
        self.assertEqual(h.records()[0]["status"], "stale")
        self.assertEqual(h.env.connect().execute("SELECT phase,chat FROM assignments").fetchone(),
                         ("created", h.chat))
        h.scan("retire")
        h.reply("lookup_chat", observation=dict(h.receipt, outcome="stopped", stopped=True))
        self.assertEqual(h.records()[0]["status"], "stopped")
        self.assertFalse(h.env.connect().execute("SELECT * FROM reservations").fetchall())
