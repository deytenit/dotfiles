# Bounded implementation brief

The controller fills in the task and plan anchor, current working copy,
requirements and relevant decisions, consumed interfaces, permitted writes,
project instructions, verification expectations and unique private report
path. Include the report path in the allowed writes. Keep unrelated tasks
and prior conversation out of the brief.

Read the brief and [execution instructions](execution-worker.md). You share
the workspace. Preserve others' work and report unexpected changes. Implement
only the assigned outcome and check it in the current project. No delegation,
external writes, shared recovery updates or extension of scope.

Return one status and the report path. Use `DONE` for verified work,
`DONE_WITH_CONCERNS` for verified work with a named risk, `NEEDS_CONTEXT` for
a missing input or `BLOCKED` for a concrete constraint. Record changed paths,
behavior, checks and proofs, self-review and any missing context. The caller
must inspect concerns and supply the missing facts before another attempt.
A correction gets a fresh path and identifies which findings it addresses.
