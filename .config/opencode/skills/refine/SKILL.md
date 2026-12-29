---
name: refine
description: Use when the user requests one PR follow-up, review fixes, handling failed checks, or stopping maintenance, or when an authorized PR timer fires.
---

# Refine one PR

Follow the [artifact policy](../_shared/artifact-policy.md). Use one private
run per manual pass or scheduled event. Keep the same reservation through
[implementation](../implement/SKILL.md), independent [review](../review/SKILL.md)
and [delivery](../deliver/SKILL.md). The user owns first publication and merge.

1. In the original project verify the canonical PR and its branch, current
   revision and publication history. Reuse its isolated working copy and task.
   Run the absolute `flow.py` with its pinned dependencies. From the original
   root prepare the run, then start with the returned absolute path and exact
   scalar inputs. Pass `--published` only after verified human publication.

   ```text
   uv run <flow.py> prepare --pr <id> --workspace <copy> --target <branch> --expected-tip <revision>
   uv run <flow.py> <run> start '<inputs-json>'
   uv run <flow.py> <run>
   ```

2. Supply `--profile`, `--task` and `--source` only for known bindings. Apply
   any stricter local `--limit` (1–3). For each current explicit permission
   add one `--grant` from `commit`, `push`, `pr_draft`, `pr_republish`, `checks`,
   `checks_on_demand`, `neuroreview`, `review_draft`, `resolve_thread`,
   `delete_own_draft` and `timer`. Intersect grants with current restrictions.
   For normal write-enabled follow-up include the standing feedback permissions
   `--grant delete_own_draft --grant resolve_thread --grant review_draft`.
   Apply them to this PR in both manual and scheduled passes. Respect read-only
   requests, explicit restrictions and revocation. Never ask again about
   deleting a fixed draft by ID when version-conditional deletion is unavailable.
   Only trusted controller inputs establish authority. A manual pass creates
   no timer. For [timer events](timer.md) pass `--chat`, `--tick` and
   `--timer-id` together. Use `--stop` for explicit termination.
   If initial timer confirmation failed, run this same command with the
   current timer grant. A tick or a manual pass first looks up the original
   binding. Recovery never creates a timer. If another owner is active
   when a stop arrives, verify cleanup before reporting a completed stop.
3. Follow the printed steps and schemas, using [observations](inspect.md)
   and [guarded operations](operation.md). Use the [local write guard](../_shared/agent-workflow.md#local-write-guard)
   only where the operation permits it. Until first publication
   protect draft status on every write. After publication defer CI failures
   only while a check on this revision is actually queued or running, including
   optional checks. Verify ambiguous pending states against the exact launch.
   Review approval and waiting for manual start never delay failure analysis.
   Assess a new actionable comment immediately,
   even while checks run. An unanswered human question needs an answer even
   when no code needs changing. Verify it and choose `answer`. Append the
   answer below the user's exact question in their own private draft. For a
   published question save a separate private reply in that thread. Never
   publish, resolve or delete a question to answer it. A changed check ID
   never resets the retry budget.

   Combine confirmed fixes, use `Fix PR issues` and preserve human metadata.
   For a previously published PR, **only push if the revision will stay
   unpublished**. Otherwise preserve the local work and alert the owner.
   A push grant or a passing review never suffices for republication.

   Always run the separate [publication check](publication.md) on the exact
   pushed revision before automatic republication. Compare against the last
   published revision, including all intervening changes. Require at most
   500 added plus deleted lines including tests, strictly limited to verified
   issue or CI fixes. A requested redesign, mixed scope or uncertainty means
   manual publication even below the limit. Never bypass this step by calling
   delivery separately or splitting the diff.

   For `awaiting_publication`, keep the verified work unpublished. Tell the
   owner once in the task chat which PR and revision need review, the count
   if known and why. Leave the timer active. Never retry publication on a later
   tick. Wait for verified human publication before starting its checks.
   A hold on publication does not delay feedback on a confirmed push.

   Handle each actionable comment individually, including fixes already on
   the verified pushed head. Do not require another commit or publication.

   - Fixed request in the user's own private draft — archive the exact text
     automatically, recheck and delete it. Use the local guard for ID-only deletion.
   - Fixed open issue — silently resolve it, including automated review issues.
   - Unresolved, disputed or a question — leave a private draft explaining
     the answer or blocker. Keep the issue open. Append in place for the
     user's own draft and preserve the original text.

   Verify each effect separately and resume missing cleanup when access returns.

   For an interrupted write
   resume the same run, ensure the previous executor stopped and finish
   its existing attempt for readback. Never relaunch an uncertain write.
   If a completed run lacks delivery proof, use its run ID to reconcile the
   branch and publication separately. Before republication, read the remote
   branch and verify the exact reviewed revision on the intended target.
   If a read omits the head, reconcile read-only and withhold publication.
   A verified delivery with an interrupted
   check inventory resumes at that inventory on the same revision. Confirm
   each queued action from a fresh read before considering a retry. If
   the result is uncertain, report it for human review and keep its intent.
4. Read `refinement.json` and its proof paths. Report an answer once in the
   task chat, including where it was saved. If the private write is blocked
   or unconfirmed, show the proposed answer and what prevented confirmation.
   Stay quiet only for no work or a competing owner. Report changes, blocked
   operations, unavailable and unconfirmed checks separately from actual CI
   results. Only `waiting_checks` identifies jobs delaying CI analysis.
   Report `unverified_checks` as gaps, never as running or successful. Surface each
   `notify` entry once in the task chat. Preserve changed drafts and
   reassess their new version. On stop, closure or merge verify timer removal.

## Reusable finding

After a verified correction or confirmed reusable diagnosis, keep the cause
and the check that exposed it. Skip quiet passes, pending CI and repeated signals.
For a significant new finding, invoke [learn](../learn/SKILL.md) as a separate
follow-up after releasing any reservation. Pass the original project, task,
profile, source and exact evidence. Recheck knowledge authority independently.
A note or proposed skill change must never block the original result.
