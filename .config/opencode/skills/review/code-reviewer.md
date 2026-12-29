# Independent assessment

Use a fresh, read-only checker. Its task is to review the supplied version and
requirements. The controller records its answer in `assessment.json`. Do not
inspect discussions, previous reviews or drafts. No project or external writes.

Read the identity and verification references from `evidence.json`. Use the
supplied requirements and plan if present, or the user's explicit contract and
source identified by `requirements_id`. Inspect the actual subject, callers
and relevant surrounding material. For a document, follow a reader's next
decision through the named sections. For a code change, trace a supported
producer through the changed behavior and check adjacent callers, earlier
guarantees and tests. Distinguish the task's intent from the proposed solution.

Choose depth by risk. A small isolated change may need one direct comparison
and a regression check. Investigate boundary conditions, failures, compatibility
and interactions for changes to shared contracts or state. Honor `focus` as a
priority and `deep` as a request to trace all relevant paths, realistic risk
scenarios, evidence and counterexamples. Record missing coverage explicitly.

Judge requirements, correctness, usability and quality together. Confirm the
trigger, observable consequence and absence of an existing safeguard. Use safe
isolated checks where permitted. Explain whether mock inputs can actually
occur. If a preference has no concrete consequence, leave it out.

Return a JSON object with the four identity fields unchanged (`revision`,
`requirements_id`, `scope`, `diff_id`), your actual `reviewer` ID, `independent`
true only for a fresh reviewer, `coverage` text, arrays of strings `risks` and
`gaps`, and `findings`. Each finding has `severity` (`blocking` or `comment`),
`location` (line or section), concrete `evidence`, `impact` and a `verify` step.
Use `[]` for no findings. Give one `verdict` of `pass` (full coverage without
blockers), `changes` (a substantiated correction) or `incomplete` (name the
unresolved gaps). If independent review is unavailable, return blocked.
