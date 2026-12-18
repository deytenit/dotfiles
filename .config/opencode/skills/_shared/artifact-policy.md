# Durable Artifact Output

Apply this policy whenever the workflow writes a durable document. Honor an explicit output destination. Redact credentials, tokens, private keys, and personal data that are not essential to the document.

## Save finalized documents in Joplin

When Joplin MCP is connected and the artifact fits its configured scope, save the finalized Markdown in Joplin. Use the configured inbox for automatic captures and a verified curated notebook for a destination the user authorizes. Search for duplicates, read back the saved note, and report its link. Include the relevant project and document title so the note can be found later.

Use a local working file whenever a workflow requires an absolute path for execution, handoff, recovery, or review. Report both the required path and the Joplin link when both exist. Save finalized handoff and recovery documents once, using their last relevant version. If Joplin is unavailable or the appropriate notebook is outside scope, use the local path below when a file is needed and report that the Joplin copy could not be saved.

## Local working and fallback paths

1. Determine the active branch only through a capability declared by the project or current environment. Do not assume a VCS or a remembered command. If the branch cannot be determined reliably, use `global`.
2. Convert the scope to one safe path component: retain letters, digits, `.`, `_`, and `-`; replace every other run with `-`; trim leading and trailing separators. Use `global` if the result is empty.
3. Build the destination as `~/.agents/docs/<scope>/YYYY-MM-DD-HHMMSS-<skill>-<descriptive-slug>.md`.
4. Create the scope directory through the available filesystem capability. If the destination already exists, choose a new timestamp or append a numeric suffix. Never overwrite an existing artifact.
5. Use this path for local workflow files and fallback output unless the user requests a different destination.
6. Report the absolute artifact path when the write succeeds. If the write fails, preserve the content in the response and report the failure accurately.
