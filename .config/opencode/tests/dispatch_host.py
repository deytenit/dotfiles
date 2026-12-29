"""One private service fixture shared by scan, worker and heartbeat trials."""

import importlib.util
import json
import re
from pathlib import Path


SKILLS = Path(__file__).resolve().parents[1] / "skills"
WITH_ENGINE = all(importlib.util.find_spec(name) for name in ("agent_runbooks", "yaml"))


class Host:
    def __init__(self, env):
        self.env = env
        self.project = env.project
        self.copy = env.root / "isolated"
        self.copy.mkdir()
        (self.project / "original").write_text("user work")
        self.base = env.home / ".agents/artifacts/storefront"
        self.flow = env.root / "installed"
        self.flow.symlink_to(SKILLS / "dispatch", target_is_directory=True)
        self.flow /= "flow.py"
        self.comments = []
        self.chat = "chat-A"
        self.services = {}

    def reply(self, name, **fields):
        if "main/" + name not in self.output:
            raise AssertionError(self.output[:450])
        args = self.env.reply_args(self.run, self.output, **fields)
        self.output = self.env.run_flow(self.flow, self.run, *args)

    def scan(self, name, *, decision="ready", grants=("launch_solve",), estimate=35, reply=None,
             skip_reason=None, ticket="", schedule_target=""):
        self.run = self.base / "dispatch" / name
        self.run.mkdir(parents=True)
        row = dict(key="A", summary="Restore filters", requirements="Preserve the selection", assignment="me",
                   status="open", work="free", comments=self.comments, dependencies=[], related=[])
        data = dict(operator="me", source="fixture", complete=True, pages=[dict(cursor=None, next=None, items=[row])])
        (self.run / "items.json").write_text(json.dumps(data))
        args = dict(repo=str(self.project), intent="solve", ticket=ticket, schedule_target=schedule_target,
                    **{g: True for g in grants})
        self.output = self.env.run_flow(self.flow, self.run, "start", args)
        if "main/assess" in self.output:
            item, = json.loads(next(self.run.glob("*-pending.json")).read_text())
            self.identity = dict(key="A", assignment="me", version=item["version"], source="fixture")
            candidate = {key: item[key] for key in ("key", "assignment", "version", "work")}
            candidate.update(decision=decision, scope=["listing.py"], reason="local change", next="Which filters?",
                             estimated_lines=estimate)
            if reply is not None:
                candidate["reply"] = reply
            if skip_reason is not None:
                candidate["skip_reason"] = skip_reason
            path, = re.findall(r"^write decisions.json: (.+)$", self.output, re.M)
            Path(path).write_text(json.dumps([candidate]))
            self.reply("assess")
        self.facts = dict(self.identity, workspace=str(self.copy), work="free", open_prs=[], guarded=True,
                          grants=list(grants), isolated=True, target="origin/feature", expected_tip="base",
                          dependencies=[], scope=["listing.py"])

    def authorize(self, **updates):
        self.reply("inspect_task", observation=self.facts)
        self.reply("recheck_task", observation={**self.facts, **updates})

    def create(self, lost=False):
        if "main/launch_chat" not in self.output:
            raise AssertionError(self.output[:450])
        folder = self.base / "A/runs"
        (self.handoff,) = [json.loads(p.read_text()) for p in folder.glob("*/handoff.json")
                           if str(p.parent) in self.output]
        self.worker = Path(self.handoff["run"])
        self.receipt = dict(self.identity, workspace=str(self.copy), profile="storefront", run=self.worker.name,
                            proof="service/chat", chat=self.chat, outcome="created")
        self.services[self.identity["version"]] = self.receipt.copy()
        self.env.effects.write("launch_solve", "A", self.identity["version"], "host")
        if lost:
            resumed = self.env.run_flow(self.flow, self.run)
            assert "still running:" in resumed and "launch step" not in resumed
        self.reply("launch_chat")

    def confirm(self, accepted):
        self.reply("lookup_chat", observation=self.services[self.identity["version"]])
        self.reply("read_acceptance", observation=dict(self.receipt, proof="worker/ack", accepted=accepted))

    def feedback(self, operation, *, performed=False, after="confirmed"):
        fact = dict(self.identity, operation=operation, authorized=True, guarded=True, proof="ticket/" + operation)
        if operation == "schedule":
            fact.update(target="planned", work="free", parent="ticket/question")
        self.reply("feedback_read", observation=dict(fact, outcome="confirmed" if performed else "absent"))
        if not performed:
            self.env.effects.write(operation, "A", self.identity["version"], "host")
            self.reply("feedback_" + operation)
            self.reply("feedback_read", observation=dict(fact, outcome=after, authorized=True))

    def records(self):
        return json.loads(next(self.run.glob("*-feedback.json")).read_text())["items"]
