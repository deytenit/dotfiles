---
name: implement
description: Use when asked to execute a plan, make a bounded local change, or correct a confirmed defect during solve.
---

# Implement a verified local change

Keep the caller's task and profile. On a fresh run resolve the profile via
`../_shared/profiles.py` as in [setup](../setup/SKILL.md). Follow the
[agent workflow](../_shared/agent-workflow.md) and
[artifact policy](../_shared/artifact-policy.md). The controller owns user
decisions, integration, recovery and independent review.

## Establish the work

Read the exact `plan.md` or short ordered plan, approved design when applicable,
requirements, permitted paths and actual working copy. A direct, unambiguous
change may use a short inline plan. Check project instructions, existing edits,
dependencies, interfaces and expected results against the current sources.
Keep other people's work intact. If ownership or isolation cannot be verified,
stop before edits and identify the conflict. Clarify implementation details
within scope. Return material changes in behavior to `design` or the caller.

Use [one execution route](execution-worker.md) for all sizes of change. Keep
small or tightly coupled work inline and honor a request to work alone. When
delegation is appropriate and available, give each worker only the
[bounded brief](implementer-prompt.md) and the precise inputs it consumes.
Run independent tasks together only when their inputs are ready and their
writes cannot overlap. Sequence shared files, generated outputs and dependent
tasks. For example, two changes to the same defaults file must run in order,
even if they affect different features.

## Integrate and verify

1. Check each return against the actual edits and observed output. Follow
   the regression, visual or text checks in [execution-worker.md](execution-worker.md).
   Resolve missing context and correct concrete defects before combining work.
2. Inspect the complete diff, including new files, against the task boundaries.
   Exercise the integrated behavior and run applicable project checks on that
   exact result. Compare actual outcomes to every required expectation. Preserve
   failure evidence. Retry only after a changed hypothesis or correction.
3. Save `implementation.md` with the requirement version, task status, paths,
   deviations, commands, observed outcomes, proof paths, residual risks and
   any missing checks. Give each correction a fresh artifact path. The current
   handoff is `evidence.json` in the run or the precise output path assigned
   by the caller. Use the format below.
4. Arrange one independent [review](../review/SKILL.md) of the entire result
   using [task-reviewer-prompt.md](task-reviewer-prompt.md). Inside `solve`
   hand the evidence back for its review step. Do not start a parallel second
   review. A trusted complete result for the exact same requirements, scope,
   revision and content can be reused. A reviewed subset cannot certify the whole.
5. On confirmed findings, return to implementation and use the
   [correction contract](re-review-prompt.md). Resolve gaps or report them as
   incomplete. Never certify your own work as independent.

Standalone execution ends locally. Report the exact change, fresh check
results, review verdict, remaining risks and artifact paths. No commit, push,
PR, comment, or external status change.

## Evidence

Use [evidence.py](evidence.py). Record the actual base or current `revision`,
stable `requirements_id`, `implementer` ID, and a sorted unique `scope` of
every changed relative file including additions and removals. Compute
`diff_id` with `fingerprint(repo, scope)` over the final contents and modes.
Verify the actual changed paths independently. A fingerprint only covers its
listed files.

Each entry in `checks` records `command`, actual `result`, `time`, exact
`diff_id`, and `proof` as a fresh absolute path to the saved output within
the current private run. Keep proof files immutable across attempts. Describe a manual observation
precisely enough to repeat it. List residual `risks` and any `gaps`. Run
`validate_checks(repo, evidence)` before reporting verification. Only current
passing checks with real evidence qualify. Keep earlier failures and before
states in the report. An unavailable check, zero executed tests, or an import
failure cannot count as success. A changed input invalidates affected proof.
