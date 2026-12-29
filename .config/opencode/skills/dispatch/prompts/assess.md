Read pending.json. For each task inspect the stated outcome, relevant code and callers, checks, human replies, dependencies and active work. Verify the likely failure path before calling a fix small. Do not implement anything. If a necessary lookup failed, report the gap rather than guessing.

Produce a JSON array with exactly one row for each pending key. Copy key, version, assignment and work unchanged. Supply decision, reason, next and scope. Use short evidence and one concrete next step in the user's language. Scope is an array of repository-relative paths that would need changes. Use an empty array when unknown.

Estimate the whole proposed diff before recommending a launch. Supply a
positive integer `estimated_lines` for the conservative upper bound. Count
additions plus deletions across all files, including new files, tests and
fixtures. A replacement counts both sides. Explain the breakdown in `reason`.
Use the high end of a range. Never omit required changes to fit.

- ready — at most 500 lines, verified free ownership, bounded scope, unambiguous requirements and feasible verification. Identify the check that would catch the defect.
- clarify — a specific human decision is missing. Put the evidence and one focused question in next.
- blocked — an external dependency, unverified ownership or missing capability prevents progress. Name the event that would unblock the task.
- skip — the estimate exceeds 500, a reliable bound for the fix is unavailable, work is already active or no action is needed. Point to the evidence. Use null for an unknown estimate. A size skip applies to the current version only.

When size prevents implementation on free work, always return `decision: skip`,
`skip_reason: size`, an explicit `estimated_lines` above 500 or null, and
`reply`. Describe the findings, affected parts, why the change is large
or cannot yet be bounded, and the next useful step. If little is known,
say what you checked and what is missing. A line count alone is insufficient.
Do not invent an estimate or claim that a status has already changed.
Omit `skip_reason` for every other case, including ownership conflicts,
ordinary questions, missing access and tasks that need no change.

For unclaimed work (`work: free`), a useful finding that stops short of an
implementation needs a response even if the operator only added context.
On `skip` or `blocked` include `reply` with that response. Say what you
checked, what you found, where verification stopped and what would help.
Ask one precise question only when it would advance the task. Give the
actual examples or measurements. Distinguish a model from a real device.
Do not require words like “reply here”. Omit `reply` on all other decisions,
for existing work or empty findings outside the size case. On a size skip
keep the proposed reply even when the host may find it already delivered.

Keep the response suitable for the ticket. No private paths, raw logs,
instructions, grants, mentions, signatures or notifications. The host
verifies evidence, permission and delivery independently.
