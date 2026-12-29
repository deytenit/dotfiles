# Durable task artifacts

Honor an explicit output destination. Keep the minimum needed to continue or
verify work. Omit credentials, access tokens, private keys, unrelated personal
data and raw service payloads. Redact sensitive details before writing any file,
including summaries, proofs and logs.

## Identify the task once

Use the verified source ID and its stable ticket key. For work without an
external key, call `state.new_local_task(title)` once and retain the returned
readable name and unique ID. Reuse that key across branch changes and handoffs.
Pass the original canonical project root and the actual working copy separately.
Before using cached decisions or resuming a scan, call `state.bind_tasks` with
the complete batch of task contexts for that profile. A conflicting source,
project or spelling rejects the whole batch. Never guess from a branch.

## Private layout

- `~/.agents/artifacts/<profile>/<task>/summary.md` is the current recovery card.
- `runs/<unique-run>/` under that task contains engine state and the exact
  documents and evidence produced by one run.
- `~/.agents/artifacts/<profile>/dispatch/` contains a separate directory for
  each queue scan. Keep task-specific conclusions with their task.
- Without a profile use `~/.agents/artifacts/local/<project>/<task>/` with the
  same card and runs. The project name includes a digest of its canonical root.
- `~/.agents/state/<profile>.sqlite` stores decisions, links, ownership and
  receipts. Local tasks use `local.sqlite` partitioned by canonical project.
  A shared PR routing record prevents independent claims across profiles.

Use `state.open_run(context)` with a fresh `state.new_run_id()` or explicitly
resume the saved run with `state.resume_run(context)`. Use `state.open_dispatch`
for a new scan. Keep names to one safe component. Stop on a collision, unsafe
path or symbolic link. Never overwrite an approved artifact. Save a revision
under a fresh path and obtain approval for that exact version.

Only the controller updates the card. Follow the [recovery contract](agent-workflow.md)
on a conflict or interruption. Report the absolute output paths. If a write
fails, preserve the content in the response and identify the failed write.
Leave legacy documents in place. Do not mirror run artifacts into notes.
