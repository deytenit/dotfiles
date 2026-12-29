---
name: design
description: Use when the user asks to design a solution, explore alternatives or resolve a material choice, or a manual solve handoff needs a design decision.
---

# Agree on a design

Work from the request or the current `solve` handoff. Keep its task, profile,
constraints and exact input versions. On a fresh run resolve the profile via
`../_shared/profiles.py` as in [setup](../setup/SKILL.md). Follow the
[agent workflow](../_shared/agent-workflow.md) and
[artifact policy](../_shared/artifact-policy.md). Keep this work to
inspection, discussion and private documents.

## Make the decision

1. Read the applicable instructions, current behavior and closest working
   example. Identify the outcome, boundaries and evidence of success. Look
   up facts before asking for preferences. If several decisions
   interact, start with the one that constrains the others.
2. Compare viable options on the same criteria. Lead with a recommendation
   and its main cost. Ask **one material question per turn**, then wait.
   For instance, “I recommend rejecting a whole import on error so totals
   stay consistent. Accepting valid rows saves rework but leaves a partial
   result. Should users ever see a partial import?”
3. Revisit only choices affected by the answer. Keep a small, reversible
   decision brief. For a risky change work through ownership, interfaces,
   data flow, failure handling and verification with the user.
4. “Take it from here” («Давай дальше сам») delegates the remaining details.
   Choose reasonable defaults within scope, explain their consequences and
   finish the document without further detail questions. Keep assumptions
   distinct from user decisions. Final approval is still pending.

The controller owns the dialogue. Use [design-worker.md](design-worker.md)
for bounded investigation or drafting. In a background `solve` return
`clarify` with the unresolved question to the controller instead of assuming
an answer.

## Review and stop

- Save `design.md` in the run. Include the goal, chosen behavior, tradeoffs,
  boundaries, assumptions and checks. Read it back against the request.
- For a complex decision, including shared ownership, irreversible effects
  or a change across contracts, obtain an independent read-only `review`
  of the exact document against the requirements before final approval.
  Address substantiated findings and recheck the revised version independently.
  If that review is unavailable or incomplete, show the draft and name the
  pending review. Self-review alone cannot complete this step.
- Show the exact reviewed document by absolute path, identify its version
  and ask the user to approve **that version**. Preserve prior versions.
  Edits require a fresh path, relevant review and renewed approval. Verify
  the bytes still match before recording approval.
- Return the exact path and approval state to the caller. Standalone design
  ends here. Leave planning and implementation to a separately authorized
  workflow. No project edits, scaffolding or publication.
