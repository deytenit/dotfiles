# Shared agent skills

Install the **Shared skills** and **Shared instructions** straps together.
The catalog has 15 workflow commands, two text utilities and one opt-in joke.
Profiles, private specialists, service names, account mappings and permissions
stay local.

## Start here

Use [setup](setup/SKILL.md) to preview a profile. Its free-form prompt can
name the project tools, source of tasks and preferred notebook. The closest
matching root wins unless an explicit or inherited choice takes precedence.
One parent is supported. A missing profile leaves general commands usable.

[dispatch](dispatch/SKILL.md) starts with a read-only assessment. Use the
[fixture format](dispatch/profile.md) for a complete snapshot. Only an
authorized sweep may pass independent tasks to [solve](solve/SKILL.md).
Default to two concurrent assignments per profile. After a confirmed draft
a supported host can monitor the PR in the worker chat every 15 minutes.
First publication and merge belong to the user.

| Command | When to use it |
| --- | --- |
| [design](design/SKILL.md) | Explore a material choice and approve the exact document |
| [plan](plan/SKILL.md) | Turn an approved design or clear request into ordered work with checks |
| [implement](implement/SKILL.md) | Make local changes, inline or with bounded workers |
| [review](review/SKILL.md) | Check a document, working copy or revision independently before reading discussion |
| [deliver](deliver/SKILL.md) | Save, push, create a private draft or republish a human-published PR within explicit permissions |
| [refine](refine/SKILL.md) | Handle one PR event or manual pass, including a stop request |
| [debug](debug/SKILL.md) | Diagnose a defect or request a local fix with `--fix` |
| [research](research/SKILL.md) | Check a question against sources or an isolated experiment |
| [grill](grill/SKILL.md) | Challenge a proposal one question at a time or in a batch |
| [handoff](handoff/SKILL.md) | Prepare a document and prompt, or transfer ownership with `--chat` |
| [author](author/SKILL.md) | Edit an instruction, test a proposal or run behavioral checks with `--test` |
| [learn](learn/SKILL.md) | Keep a verified reusable finding or offer a diff that preserves human additions |
| [ru-text](ru-text/SKILL.md) | Write and edit Russian text |
| [to-questionnaire](to-questionnaire/SKILL.md) | Prepare a private questionnaire |
| [vibe-review](vibe-review/SKILL.md) | Explicit requests only. This joke can apply a sticker and drop open issues. It never runs as part of a review |

## Runtime and evidence

Six commands have executable flows built with
[Agent Runbooks](https://github.com/agent-runbooks/skills). Run each
`flow.py` with its declared interpreter and pinned dependencies. Other
commands use Markdown and focused helpers. The host supplies workers, checks,
chat capabilities and verified reads and writes. For supported operations
without native conditional creation, use the [local write guard](_shared/agent-workflow.md#local-write-guard).
Installing the catalog grants
no service permission and creates no schedule.

The four shared files cover [run artifacts](_shared/artifact-policy.md),
[ownership and checks](_shared/agent-workflow.md), [profiles](_shared/profiles.py)
and [state](_shared/state.py). The [implementation evidence helper](implement/evidence.py)
travels with its skill. Keep the whole set together. Private run documents
belong in `~/.agents/artifacts/`. Knowledge defaults to `~/.agents/knowledge/`.
A safe edit requires a whole-note version check. Otherwise show a diff.

For a host with separate roles use `implementer` for one bounded change,
`researcher` for read-only investigation and `checker` for independent
review. The optional **Codex agents** strap installs the role manifests
from `.codex/agents` into `~/.codex/agents`.

## Migration

| Previous entries | Current owner |
| --- | --- |
| `brainstorming`, `writing-plans` | `design`, `plan` |
| `continuous-driven-development`, `subagent-driven-development` | `implement` |
| `requesting-code-review`, `review-changes` | `review` |
| `finishing-a-development-branch` | `deliver` |
| `all-green`, `receiving-code-review` | `refine` |
| `systematic-debugging` | `debug` |
| Bundled `grill-me`, `grilling` | `grill` |
| `writing-skills` | `author` |
| `verification-before-completion` | Shared verification rules and command-specific checks |

Keep external links intact. Move project-specific specialists only to a
user-selected local profile after comparing the source bytes. Never put
credentials or personal data in this catalog.

## Credits and sources

- `ru-text` is imported from [talkstream/ru-text](https://github.com/talkstream/ru-text/tree/e398aec9e6f02d1bf28ae5a79a118e2404d52e90/skills/ru-text), revision `e398aec9e6f02d1bf28ae5a79a118e2404d52e90`, under its bundled MIT license. Its reference to an unavailable author-local research note is marked as unavailable.
- The general engineering lifecycle—design, planning, execution, debugging, test-driven development, review, verification, and skill authoring—is adapted from [obra's Superpowers](https://github.com/obra/superpowers), baseline `v6.2.0` (`3dcbd5c`).
- `grill-me`, `grilling`, `handoff`, `research`, and `to-questionnaire` are adapted from [Matt Pocock's skills](https://github.com/mattpocock/skills), snapshot 2026-08-11.

Where the sources overlap, Superpowers remains the baseline; Matt Pocock's work is included for distinct capabilities. Both sources were adapted to this bundle's portable artifact, tool-discovery, delegation, and review contracts.

The runbook library is an external pinned dependency. Keep the bundled
[ru-text license](ru-text/LICENSE) and attribution with that utility.
Review future upstream changes against the recorded baseline and the local
changes. Behavior cases live in `.config/opencode/tests/cases/`.
