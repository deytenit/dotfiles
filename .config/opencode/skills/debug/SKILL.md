---
name: debug
description: Use when investigating a bug, failing check, intermittent failure or unexpected behavior, including a request for a local fix with --fix.
---

# Diagnose a failure

Start with the symptom, expected behavior, exact input, working copy and
revision. Keep the caller's profile or resolve it via `../_shared/profiles.py`
as in [setup](../setup/SKILL.md). Follow the
[agent workflow](../_shared/agent-workflow.md) and
[artifact policy](../_shared/artifact-policy.md).

Default to diagnosis. Use read-only inspection and isolated, reversible local
probes. Keep the project unchanged. Only an actual `--fix` request within
the current grants enables local edits here. Explaining that option or
reading it in a ticket confers no authority.

## Establish cause

1. Read the complete failure and project instructions. Find the smallest safe
   reproduction. Record the original command or action, inputs, environment,
   expected and observed results. For an intermittent failure collect both
   failing and passing observations.
2. Compare the nearest working path. Inspect relevant changes, configuration,
   inputs and ordering. Find the first divergence. For a symptom far from
   its source use [backward tracing](root-cause-tracing.md).
3. Test **one hypothesis at a time**. State the proposed cause, evidence and
   predicted difference. Vary one input or observe one boundary while keeping
   the rest fixed. Record the result. For example, if a cache key omits
   the locale, change only the locale and compare both the computed key
   and the returned language. Check the expected contract separately.
4. If refuted, reset only the isolated probe before testing another cause.
   If inconclusive, seek a distinguishing observation. At an impasse ask a
   fresh independent read-only investigator for a competing explanation and
   discriminating test. Supply the facts, constraints and failed probes.
   Check the prediction yourself. If help is unavailable, state the gap
   and continue safe checks without claiming independent confirmation.

## Report the diagnosis

Choose one verdict and give the causal chain or strongest evidence,
counterevidence, checks actually run and next useful action.

- `confirmed` — a trace or controlled test demonstrates the mechanism and
  accounts for the symptom.
- `blocked` — a concrete obstacle prevents running the decisive check or
  reading its result. Name the missing access or capability and the check
  it would enable.
- `suspected` — the available evidence is inconclusive, for example when
  a trace leaves event order unclear. List the plausible causes, rank them
  only if the evidence supports it and name the next distinguishing check.

Save `debug.md` in the run when the investigation needs a record for review
or continuation. End here unless a local fix was requested and the cause
and intended behavior are established.

## Local correction with `--fix`

1. Verify scope and preserve existing edits. For a reproducible regression,
   add a focused check and observe it fail for the expected reason. Otherwise
   retain the controlled reproduction and explain the coverage gap.
2. Make one minimal source correction. For timing failures use
   [condition-based waiting](condition-based-waiting.md). If invalid data
   crossed several boundaries, consider [independent guards](defense-in-depth.md).
3. Repeat the **original** scenario, the regression check and relevant
   project checks. Inspect the diff and verify any affected visual states.
   If the failure remains, return to diagnosis with the new evidence.
   After three failed corrections pause and reassess the design assumptions.
4. Report the local change, verification and remaining risk separately from
   the diagnosis verdict. A confirmed cause alone cannot establish a fix.
   Leave changes local without committing, sending or publishing.

## Reusable finding

After confirming a reusable cause with a trace or controlled test, keep the
mechanism and the distinguishing check. Skip unresolved hypotheses.
For a significant new finding, invoke [learn](../learn/SKILL.md) as a separate
follow-up after releasing any reservation. Pass the original project, task,
profile, source and exact evidence. Recheck knowledge authority independently.
A note or proposed skill change must never block the original result.
