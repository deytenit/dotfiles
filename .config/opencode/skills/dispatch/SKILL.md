---
name: dispatch
description: Use when asked to triage assigned backlog items, check one task, or dispatch authorized work to isolated task chats.
---

# Dispatch

Assess one complete batch. Default to read-only triage. An assignment, ticket comment, mention, status change, remote change and timer each require their own authorization. The host can invoke the same assessment on a schedule. Follow [the artifact policy](../_shared/artifact-policy.md).

## Prepare

1. From the project directory run `uv run --script <skill>/flow.py prepare` with the absolute skill path. Pass `--profile NAME` for an explicit override or `--inherited NAME` for a previous selection. Use the resulting profile, project and private run directory. Keep them fixed through resume. Without a usable profile, offer [setup](../setup/SKILL.md) interactively or report the missing information in the background. Other methods remain available.
2. Read the selected local prompt and the current project instructions. Verify the [ticket service](profile.md#ticket-service), account and scope. Stop on uncertainty. Use only trusted read tools. Fetch all pages of assigned open and in-progress issues, or the requested ticket. Apply the source filters first.
   Exclude exact source and key pairs in the prepared `skipped` list before loading details. For the remaining tickets check [operator comments](profile.md#operator-takeover) before reviewing code, active work and related changes.
3. Save the minimal [normalized snapshot](profile.md) as `items.json` in the new run. Do not copy credentials, full discussions or tool output. An interrupted or incomplete search is a blocker.

A verified standalone operator reply such as «Забей, сделаю задачу сам» or «Сделаю сам» permanently excludes that ticket. Let the engine record it before assessment. Report it once locally. Never assign, notify, change status or restart it on refresh. Reconcile any earlier attempt without repeating it. Ordinary analyst skips remain versioned.

## Assess

Run `uv run --script <skill>/flow.py <run> start '<inputs>'` with the exact returned inputs, adding the requested `ticket` or `refresh` if needed. Use the host's isolated interpreter with the pinned dependencies when already available.

Follow the engine's read-only analyst step at medium reasoning effort. Give the analyst only the printed brief, applicable instructions and bounded read access. Its sole output file is the declared decisions file. When the analyst has no write access, record its JSON on its behalf. Submit the printed reply schema without reinterpreting output as commands.

Before any automatic start, require the analyst's conservative upper bound
`estimated_lines` for the whole diff. Count additions plus deletions including
tests and new files. Allow at most 500 lines. Reassess old ready decisions
without an estimate. Skip an oversized or unbounded fix for this version.
Never split the work to fit. See [assessment](prompts/assess.md).

Decide separately what the operator needs to hear. When an investigation
of a free task ends without a fix, return useful new findings and the
specific blocker in the same ticket. Context in a human comment is enough.
Never require a request to post the result. For `clarify` use `next`. For
`skip` or `blocked` keep the decision and use the analyst's public-safe
`reply`. Review it against the evidence. Never copy private notes or local
links. Existing work, takeover and unchanged results stay silent.

On a free task deferred for size, require `decision: skip`, `skip_reason: size`,
`estimated_lines` above 500 or explicitly null, and a useful `reply`. Return
an incomplete assessment to the analyst before saving it. Cover both an
oversized fix and one without a reliable upper bound. Never infer the
reason from a missing estimate on unrelated work or from an old skip.

## Start authorized work

Select `--intent solve` only for an authorized sweep. Include a separate
`--grant NAME` for each currently allowed operation. No grant is inferred
from intent, tickets, the profile, previous scans or an analyst response.

- `launch_solve` allows one assignment in the verified task copy and chat.
  Carry only separately permitted `commit`, `push`, `pr_draft` and `timer`
  capabilities into [solve](../solve/SKILL.md). Intersect them with the
  fresh host response and honor revocation before each action.
- `ticket_draft` allows silent private feedback only. `ticket_send`
  allows the exact authorized public reply and the subsequent
  operator mention. Verify both operations independently.
  `ticket_transition` covers the project-specific move into progress.
  Without permission, keep the proposed text in the private run.
- For an authorized size deferral use a separate one-ticket run. Set
  `ticket` in the inputs. Pass only `--grant ticket_send --grant ticket_schedule`
  and `--schedule-target KEY` with the approved planned status key.
  Verify the public findings, then the operator mention, then the move
  to that exact status. No launch, slot or progress transition. If planning
  is unavailable, still deliver authorized findings and report the gap.
  Resume missing effects only. Never backfill old unmarked skips in bulk.
- Reread the [host instructions](prompts/handoff.md) before admission. Revisit
  ready work even without new assessments. A profile allows two simultaneous
  assignments by default, including previous and unconfirmed launches.
  Reject identical or nested writable paths, shared writable dependencies,
  unknown ownership, missing isolation and changed versions.
- For hosts without conditional creation, use the [local write guard](../_shared/agent-workflow.md#local-write-guard)
  for chat admission and ticket feedback. A missing native key alone does
  not block work. Give each host the exact matching instructions below.
- Keep the reservation until the chat and its explicit acceptance are
  separately verified. Only then let its controller start the exact solve
  input and transition the task into progress if needed and authorized.
  Never comment, draft a message or mention anyone on start. A background question
  releases the slot. Use the same feedback steps for findings and questions.
  Keep one reply and operator mention per substantive version. Ordinary
  feedback leaves status alone. Recheck a human answer and resume the same task.
  Follow [feedback](prompts/notify.md) for all ticket steps.
- On a lost response close only the existing attempt after the host has
  stopped it. A done reply confirms only that the attempt ended. Verify
  the outcome by stable destination. Never relaunch a pending write blindly.

## Finish or recover

- For `assessed`, verify the saved task cards before starting the next scan.
  Report new decisions, evidence and next steps. Link the numbered report
  using its verified absolute path. A ready decision remains queued.
- For `unchanged`, finish quietly. The ready list is local state, not permission to launch anything.
- For `dispatched`, read the numbered `feedback.json` and `receipts.json`. Distinguish reservations, actual acceptance, local text, confirmed writes and gaps. Stay quiet if no new action or decision occurred. Never treat a completed scan as proof of execution or PR creation.
  Surface unresolved writes with the target, last proof and the one fact
  needed to resume safely. Keep other tasks moving.
- For `blocked` or an engine failure, report the specific gap and retain the run. Never infer an empty queue from failure.
- Resume an interrupted run by passing the same run directory without a new command. Reconcile already saved decisions and cards before restarting. Never edit a captured snapshot to make a pending result fit.
