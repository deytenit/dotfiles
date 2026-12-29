---
name: plan
description: Use when asked for an implementation plan, or when solve needs an ordered breakdown of an approved design or unambiguous requirements.
---

# Plan a verifiable change

Keep the caller's task and profile. On a fresh run resolve the profile via
`../_shared/profiles.py` as in [setup](../setup/SKILL.md). Follow the
[agent workflow](../_shared/agent-workflow.md) and
[artifact policy](../_shared/artifact-policy.md). Only private planning
artifacts are writable.

1. **Fix the input.** Read the exact approved design and record its absolute
   path and version, or quote the clear requirement and its source. Verify
   approval still matches the document. An unapproved later draft cannot
   replace it. If the behavior itself needs a decision, surface the precise
   question for `design`, or return `clarify` to a background caller.
2. **Inspect the project.** Read the applicable instructions, owners of the
   behavior, consumers, nearby tests and declared check commands. Distinguish
   current interfaces from proposed ones. Resolve missing facts from sources
   or report the specific gap that prevents a usable plan.
3. **Write `plan.md`.** One small change needs only a short ordered list.
   Give each task a responsible owner, prerequisites, exact writable paths,
   relevant inputs and outputs, observable result and checks with expected
   outcomes. Include a final check of the combined behavior. Full code is
   optional. For a multi-task plan or delegated draft use the
   [planning contract](plan-worker.md) for the index, interfaces and ordering.
4. **Read back and verify.** Map each requirement to a task and a check.
   Confirm prerequisites exist before use, paths and contracts agree, and
   conflicting writes are ordered. Check commands against the current guide.
   Describe expected results as predictions. Report unresolved dependencies
   explicitly instead of claiming the plan is ready.

Return the absolute plan path, input version, first unblocked task and any
limitations. Standalone planning stops here, with no implementation launch,
project edits, branch operation or publication. Inside `solve`, return to the
controller with the original handoff reference. No extra plan approval is
needed there.
