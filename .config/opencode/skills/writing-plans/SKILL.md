---
name: writing-plans
description: Use when an approved specification or requirements describe a multi-step implementation task
---

# Writing Plans

Create an implementation plan that a capable engineer can execute without hidden
context or invented details. Draft inline by default. Delegate drafting only
when a substantial independent planning task warrants a separate worker. Read and follow [the agent workflow contract](../_shared/agent-workflow.md)
and [the artifact policy](../_shared/artifact-policy.md).

## Input and Scope

- Start from an approved specification and retain its absolute path in the plan,
  or from a low-ambiguity solve manifest whose assignment is the authorized
  specification.
- Give the worker applicable project instructions, the approved specification,
  constraints and relevant source paths to inspect before planning changes.
- If independent subsystems cannot form one coherent, testable delivery, split
  them into ordered plans instead of hiding decomposition inside oversized tasks.

## Workflow

1. Use [plan-worker.md](plan-worker.md) to draft and check the plan. If you
   delegate, give the worker the input paths, constraints, execution route and
   output path. Use `researcher` only for a separate read-only question.
2. Check the plan or the worker’s compact return. Resolve missing facts before
   finalizing, and report a blocker when they cannot be resolved.
3. Save the accepted plan path, index and next action in the recovery snapshot.
   For direct invocation, report the absolute plan artifact path, then offer
   subagent-driven-development for independent tasks or
   continuous-driven-development for inline execution. Do not require workspace
   isolation, a branch operation, or a save-to-VCS step.

## Solve Handoff

Preserve the supplied latest manifest path and shape the plan for its recorded
route without offering a choice. A continuous plan uses one sequential executor;
a subagent plan defines bounded task ownership, role intent, dependencies, and
review points. After self-review, return `status: done | blocked`,
`latest_manifest: absolute path`, `artifact: absolute plan path`, and concise
`evidence_or_blocker` to `solve`. Detailed tasks remain in the plan for the
assigned workers to read.
