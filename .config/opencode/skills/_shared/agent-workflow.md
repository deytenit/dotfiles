# Agent Workflow Contract

Use this contract across design, planning, and execution. The main session is
the controller. It owns user dialogue, authorization, accepted
decisions, task ordering, integration, and the current recovery record. Workers
perform the detailed investigation, drafting, implementation, and review assigned
by the owning skill. That skill keeps its original sequence, interaction,
approvals, reviews, retry limits and completion rules. This contract changes
workload placement and context transfer, not those rules.

Design stays interactive unless the user delegates remaining details in the main session. Workers support the
current question or section; the user and main session develop the design
together. The owning skill determines when recording a complete artifact begins.

## Dispatch and Context

1. Discover available delegation and file capabilities. Use fresh worker context
   with the smallest task brief; disable inherited conversation when supported.
   Otherwise supply a bounded brief and treat context isolation as unavailable.
2. Assign one outcome, applicable instruction paths, exact input paths and
   relevant sections, constraints, allowed writes, and required evidence. Give
   workers only the decisions and interfaces their task consumes. Include the
   applicable worker contract, artifact policy and compact-return format in
   each brief; fresh workers cannot rely on instructions loaded by the parent.
3. Use `researcher` for a bounded read-only lookup, `implementer` for one
   approved change with clear verification, and `checker` for a review that
   needs independent judgment. Use a document worker for drafting only when
   it can write to named artifacts. Keep ambiguous diagnosis and tightly
   coupled work in the main session. Use equivalent available roles; a role name never grants a missing capability. Workers do
   not delegate. Read-only workers return concise evidence for the controller
   to persist; do not ask them to write reports.
4. Run dependent work sequentially. Parallel work requires independent inputs
   and disjoint writable ownership. Tell each writer it shares the workspace,
   must preserve others' edits, and must report conflicting external changes.
5. Require the return below. Inspect cited evidence only as needed to resolve a
   decision, finding, conflict, or verification gap. Perform the reviews required
   by the owning skill; delegate their detailed inspection where useful. Retain
   author self-review where that is the original requirement. A worker status
   alone is not proof of completion.

If delegation is unavailable, report the context limitation and continue the
original workflow inline when its capabilities and authorization allow it; this
does not add a new permission or blocker gate. Honor explicit user instructions
about delegation. Small coordination work may stay in the main session; a heavy
tightly coupled sequence can stay with one worker.

## Compact Return

Keep the worker's final message within 200 words, excluding artifact paths:

- Status: done, needs-context, or blocked; executors may use their existing statuses.
- Artifact: absolute path and the exact section needed for coordination, or none.
- Summary: at most five decision-relevant findings, with evidence references.
- Verification: checks actually run and their results, or not run with reason.
- Open issue: the missing fact, decision, or capability and its consequence, or none.

Put detailed reasoning, source excerpts, code, logs, and full plans in named
artifacts under the shared artifact policy. A controller persists a read-only
worker's bounded result when needed. Resolve a missing report by requesting a
compact corrected return, rather than ingesting a transcript.

## Verify each outcome

Identify the observable result before acting. Run the relevant check on the
exact inputs, revision and complete diff including new files. Inspect its exit
status, actual output, failures and skips. Use a fresh readback for external
effects. For a regression, demonstrate the original failure and the changed
behavior. Never substitute a worker report, request receipt or check launch
for a verified result. Recheck affected work after a correction. Name any
unverified part and its consequence.

Save comments privately unless the exact send is authorized. Drafts, titles
and commits carry no signatures or emoji. Prefix only an explicitly authorized
public message posted by the agent with 🤖. Leave first publication and merge
to the user. Recheck any republication permission on the same PR.

## Local write guard

Prefer a native conditional operation (`guarded: true`). Where the owning
skill permits a local guard, a host with ordinary reads and writes can use
this observation instead, including on the very first attempt.

```json
{"guarded":false,"local_guard":{"recheck":true,"readback":true,"proof":"task A, version 7, complete lookup 19"}}
```

1. Read the actual destination, version, rights, ownership and any matching
   effect. `proof` references this fresh observation. Set `recheck` only if
   those facts can be checked again just before the call. Set `readback`
   only if the result can be found independently by stable identity, even
   without a returned ID. Do not copy the example or infer absence from a
   partial listing. Reuse an existing match. Escalate ambiguous matches.
2. Use the workflow's exclusive local claim and durable intent for this
   exact operation. Only its new writer may recheck and make one call.
   Recheck after acquiring the claim. On drift, revocation or a competing
   writer, stop before the call. Keep network activity outside transactions.
3. Reread even after success or a lost reply. Confirm the exact effect
   with its service reference. If uncertain, preserve the intent, report
   the affected operation for human review and continue independent work.
   Never retry without proving absence and that the previous call cannot
   still complete. A local claim coordinates only writers sharing this ledger.

This fallback supplies no grants. It cannot replace checks on changed human
content, destructive writes, branch history, visibility or first publication.

## Recovery

The main controller is the only writer of `summary.md`. Workers write only their
assigned run artifacts. Use the [artifact policy](artifact-policy.md) for all
paths. Keep engine state, progress snapshots and manifests inside the run.
Only the controller advances manifest lineage. Workers return their input
manifest path alongside results. Approved versions stay immutable.

Record the goal, verified source and task key, current grants with their source
and scope, decisions, controller and worker ownership, working copy, revision,
linked PR, checks, blockers, next action and exact evidence paths. Mark missing
facts explicitly. A new task needs no existing card. Existing approved plans
remain valid without a coordination index. A worker can extract the relevant
task summary during preflight without adding an approval step. Workers cannot
approve designs, change scope, authorize publication or advance approval gates.

After compaction restore the latest card and exact progress or manifest record.
Keep detailed research, code and logs with workers and inspect only the evidence
needed for the next action. Retain the owning skill's completion requirements.

1. Read `state.read_summary(context)` and pass its version to
   `state.record_summary(context, expected_version, text)`. Start with an empty
   version. Only the current task holder may write while a reservation is
   active. A released run must reacquire ownership before writing. On conflict,
   reread and reconcile. Preserve unexpected manual edits.
2. On recovery verify the source, task, actual working copy, revision and PR.
   Compare the card with saved receipts and the service. Restore an interrupted
   file from the committed record. Recheck any conclusion whose inputs changed.
   Use `record_check` and `check_proof` only for matching revisions and PRs.
   Look up the canonical PR ID with `pr_scope` before claiming it. If an explicit
   profile conflicts, verify the saved link before continuing in that scope.
3. Derive grants from the current user request or authorized automation.
   Intersect them with inherited constraints and check revocation before each
   operation. A reservation, old card, profile, ticket or worker report grants
   no rights. Return proposals to the controller for approval.
4. For each authorized write use the stable scope, canonical target ID, operation,
   input version and item ID. Use a stable destination across retries when
   creating a chat or PR. Check the owner token before each write. Only a fresh
   `perform` permits a call. Keep network calls outside transactions.
5. Record a response or readback reference. After interruption or loss of
   ownership, reconcile with the service first. Reuse a confirmed result.
   Unknown means stop. Retry only after proven absence and a fresh check of
   ownership, inputs and grants. Elapsed time alone never transfers ownership.
   Release only your own reservation after verifying the previous work stopped.
