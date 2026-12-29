# /// script
# requires-python = ">=3.10"
# dependencies = ["agent-runbooks==2.2.0", "PyYAML==6.0.3"]
# ///
"""Transfer only on an explicit request, under the same reservation as one PR pass."""

import sys
from pathlib import Path

from agent_runbooks import Runbook, StepFailed, end, files

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "_shared"), str(HERE.parent)]
from implement import evidence
from handoff import session, transfer


rb = Runbook()
rb.here = str(HERE)
rb.inputs(repo=str, project=str, source=str, task=str, profile="", pr="", current_chat="", chat=False,
          timer=False, digest=str, version="")
claim = rb.code("handoff_claim", run=transfer.claim, reply={"owner": str, "request": dict})
host = rb.executor("handoff_host", "Trusted chat and schedule host, one guarded operation per launch")
inspect = rb.step("handoff_inspect", executor=host, prompt="host.md", writes=["handoff-observation.json"])
check = rb.code("handoff_check", run=transfer.check,
                reply={"operation": str, "chat": str, "replacement_timer": str})
actions = {
    op: rb.step("handoff_" + op, executor=host, prompt="host.md",
                reads=["handoff-observation.json"] + (["prompt.md", "handoff.md"] if op == "send" else []),
                side_effects="handoff_chat" if op in transfer.CHAT_WRITES else "timer")
    for op in transfer.CHAT_WRITES + transfer.TIMER_WRITES
}
finish = rb.code("handoff_record", run=transfer.finish, writes=["transfer.json"])


@rb.flow
def handoff(ctx):
    if not ctx.inputs.chat:
        return end("prepared")
    try:
        held = yield claim()
    except StepFailed:
        return end("blocked")
    result, chat, detail = "unknown", "", "Check both chats before taking further action"
    try:
        # A stop during retirement can require two removals and a final absence check.
        for _ in range(8):
            reply = yield inspect(**held.request)
            step = yield check(owner=held.owner, request=held.request, path=files(reply)["handoff-observation.json"])
            if step.operation in ("confirmed", "restored", "stopped"):
                result, chat, detail = step.operation, step.chat, ""
                break
            yield actions[step.operation](**held.request, destination_chat=step.chat,
                                          replacement_timer=step.replacement_timer)
    except StepFailed as error:
        detail = error.reason
    try:
        yield finish(owner=held.owner, result=result, chat=chat, detail=detail)
    except StepFailed:
        return end("unknown")
    return end(result)


if __name__ == "__main__":
    if sys.argv[1:2] == ["prepare"]:
        session.cli(sys.argv[2:])
    else:
        raise SystemExit(evidence.run(rb))
