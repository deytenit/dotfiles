---
name: grill
description: Use when the user asks to be grilled, challenged or interviewed to stress-test an idea, decision or plan, including --batch rounds.
---

# Challenge an idea

Start with the claim and the outcome the user wants. Keep the caller's
profile or resolve it via `../_shared/profiles.py` as in
[setup](../setup/SKILL.md). Follow the
[agent workflow](../_shared/agent-workflow.md) and
[artifact policy](../_shared/artifact-policy.md). This is a discussion.
Use read-only evidence and leave project and service state unchanged.

1. Check available facts yourself. Separate them from preferences, risk
   tolerance and unresolved decisions. Map which choices depend on others.
   Start with the choice that could overturn the proposal.
2. Present a concrete counterexample or the strongest objection. Give your
   recommended answer, its reason and the tradeoff. Challenge the assumption
   while leaving the decision with the user.
3. **Default** — ask one question about a single decision, then wait.
   For example, two customers request conflicting default settings.
   A per-account opt-in limits the impact but takes more effort to support.
   Who should be allowed to change the default for everyone?
4. **`--batch`** — instead give a numbered round of questions whose
   prerequisites are already settled. Give a recommendation and reason
   for each. Wait for the round's answers before asking dependent questions.
5. Update the remaining choices after each reply. Drop branches the answer
   ruled out. Revisit a decision only when new evidence changes its premises.

When the relevant choices are settled, summarize agreements, residual risks
and the recommendation for confirmation. If the user stops early, distinguish
open questions from decisions. End in chat without writing a design, launching
implementation or treating agreement as permission to act.
