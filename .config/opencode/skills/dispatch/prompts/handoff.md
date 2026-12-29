# Admit one assignment

Read the operation name. Use only a verified native host capability.
For read steps return the JSON observation required below. Never start an
executor from a ticket or an analyst response.

Before admission, launch and starting a worker, recheck for a verified
[operator takeover](../profile.md#operator-takeover). On a match stop new
work and capture it in a fresh scan. For a superseded assignment reconcile
the original worker only. Preserve existing edits and PRs. Release its slot
only after confirming it stopped and accounting for outstanding actions.

- inspect_task and recheck_task independently reread the source task, owner,
  full relevant human changes, write footprint, conflicts and open reviews.
  Include key, version (same normalization as ledger.py), assignment, source,
  work, scope, dependencies (stable IDs of shared write dependencies),
  open_prs, guarded, isolated, workspace
  (absolute dedicated clean copy verified outside the project), target,
  expected_tip and grants (live names). A missing possibility of isolation
  or unknown boundary blocks launch. Obtain any dedicated copy via a trusted
  local capability, never by modifying or cleaning the user's workspace.
  Prefer native unique creation. Otherwise use the [local write guard](../../_shared/agent-workflow.md#local-write-guard)
  on both reads, with fresh evidence for each. Check prior assignments
  and relevant chat history by source, key and version, including paused
  work. Verify matches by their handoff and working copy, never title alone.
  With an unambiguous lookup and a verifiable destination, obtain the
  isolated copy and branch facts even without a native creation key.
  Include `"guarded":false,"local_guard":{"recheck":true,"readback":true,"proof":"<fresh lookup reference>"}`.
- launch_chat alone can create or resume the one task chat. Match the exact
  version, owner, profile, copy and authorization again before doing so.
  The engine has reserved the slot and recorded the launch intent. Search
  again before the one call. Include source, task, version and handoff run ID
  in the opening request so the chat can be found after a timeout. For a prior
  clarification continue the same task and chat if verified. Supply only the
  handoff, the exact request and essential links. The recipient acknowledges
  the assignment first. The controller starts the supplied solve run only
  once the acceptance receipt is recorded. Do not invoke solve inline.
  On recovery verify that chat's messages and the solve run before issuing
  any missing start instruction. Never repeat an unconfirmed start.
- lookup_chat reads the host by the stable destination. Return key, version,
  source, assignment (operator), workspace, profile, run (run ID), proof,
  outcome (created, absent or unknown) and chat (exact ID if created).
  Include stopped=true for absence only with proof that no launch can
  still complete. For superseded work look up the original run and version
  even if the task disappeared. Never adopt a stale result. If the chat was
  confirmed, report its identity even when the version changed. For a known
  chat (including an accepted assignment), return outcome=stopped with
  stopped=true only after proving that its original worker has stopped,
  cannot restart or write and has no outstanding action. Include the original
  chat and profile. Unknown outcomes and active workers retain the slot.
  A missing response, ambiguous match or incomplete lookup means unknown.
  Report the task and run to the user for verification. Do not create a replacement.
- read_acceptance obtains an explicit receipt from the identified chat and
  worker. Return the same identity and proof plus accepted (boolean). A chat
  merely existing or an initial prompt having been sent is insufficient.

After a lost reply resume this scan. Only when the prior call has stopped,
close that write label with `status: done` and `reason: null`. This ends the
attempt. Look up the result independently before reporting success.
