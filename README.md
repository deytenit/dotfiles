# ᓭ⍑ᒷꖎꖎ ᒲᔑ⊣╎ᓵ <sup>[1](#footnote-1)</sup>

![Preview](./assets/preview.png)

A self-contained, cross-platform dotfiles management system with declarative YAML configuration and automated deployment.

## Overview

This repository contains my personal configuration files (dotfiles) for macOS and Linux systems. The system is built around a custom "strap" framework that makes it easy to deploy, manage, and synchronize configurations across different machines and platforms.

### What's Inside

Configurations for:

- **Terminal**: Fish shell, Ghostty
- **Editor**: Neovim
- **macOS**: Yabai (tiling WM), Skhd (hotkey daemon), Hammerspoon
- **Linux**: Hyprland, Waybar, Rofi, Dunst, Darkman
- **Multiplexer**: Zellij
- **Agent Harness**: Shared skills, instructions, and Codex agents
- **Git**: Custom aliases and semantic commit tool

### Key Features

- **Self-Contained Bootstrap**: Python 3.10+ with vendored interactive UI dependencies
- **Reviewed Setup**: Interactive selection and a final deployment review before changes are applied
- **Platform-Specific Configs**: Generic configuration combined with macOS or Linux settings
- **Declarative YAML Format**: Simple, readable configuration files
- **Automatic Symlink Management**: No manual linking required
- **Safe Copy Semantics**: Conflicts are preserved unless a strap explicitly authorizes replacement
- **Git Integration**: Built-in sync command with auto-commit and push
- **Cron Job Management**: Per-strap ownership with validation and rollback
- **Native Notifications**: Desktop notifications on macOS and Linux

## Quick Start

Clone the repository and run the bootstrap script:

```bash
git clone <your-repo-url> ~/.dotfiles
cd ~/.dotfiles
python3 bootstrap.py
```

Interactive setup lets you choose individual configurations or set up everything, then presents a final review before applying changes. Nothing is selected by default in Choose mode.

For explicit unattended deployment, use `--all`:

```bash
python3 bootstrap.py --all
```

The bootstrap process will:

1. Discover and validate all strap configuration files
2. Combine generic settings with the current Linux or macOS settings
3. Plan symlinks, copies, cron changes, and hooks without modifying the system
4. Show the complete deployment review
5. Apply the confirmed plan and abort if reviewed filesystem state changed
6. Set up the `deytefiles` command in your PATH

After bootstrap, you can use the `deytefiles` command from anywhere:

```bash
deytefiles sync              # Sync changes with git
deytefiles bootstrap         # Run the interactive bootstrap again
deytefiles bootstrap --all   # Set up every configuration without prompts
```

## Strap Configuration System

The heart of this dotfiles system is the "strap" framework. Each component has a YAML configuration file that defines how it should be deployed.

### File Naming

Accepted configuration filenames are:

- `strap.yaml` - The primary configuration in a directory
- `{id}.strap.yaml` - Additional independently selectable configurations in the same directory

Legacy executable `.strap` files and platform-suffixed filenames are rejected. Platform-specific actions live inside each strap's `platforms` mapping; `generic` actions combine with the current `linux` or `darwin` actions.

### YAML Format

Basic structure of a strap configuration file:

```yaml
name: component-name
category: System
description: Description shown during setup
platforms:
  generic:
    link:
      - file.conf
      - [source.conf, ~/.config/target.conf]
    copy:
      - [file.txt, ~/target.txt]
    cron:
      - ["0 * * * *", "~/script.sh"]
    hooks:
      pre:
        - 'mkdir -p "$HOME/.config/app/conf.d"'
      post:
        - 'echo Configuration deployed'
```

### Hooks

`hooks` is a mapping alongside `link`, `copy`, and `cron`. Its `pre` and `post`
keys contain lists of shell commands.
For each selected strap, bootstrap runs its `pre` commands, deploys its files and
cron section, then runs its `post` commands before moving to the next strap.
Generic commands run before commands for the current platform within each phase.
Commands run in separate `/bin/sh -e` processes from the strap file's directory,
with `HOME` set to the deployment home. Use `$HOME` or `~` for home paths and
quote paths that may contain spaces. Environment changes do not carry between
commands. Hook-only straps are supported.

Hooks appear in the selection summary and final setup review. They run only
after confirmation (or with `--all`), including when deployed files are already
current. Write hooks so they are safe to run again. A failed command stops setup;
completed file changes and hook side effects are not rolled back. Complete mode
removes obsolete cron sections after all selected straps finish.

For example, `.config/rclone/strap.yaml` creates the local rclone configuration
directory in `hooks.pre` and enables the platform's Seafile service in `hooks.post`.

### Entry Formats

The `link` and `copy` sections support multiple formats for flexibility:

#### 1. Simple String (Automatic Target)

```yaml
platforms:
  generic:
    link:
      - config.fish
      - aliases.fish
```

The target path is automatically inferred from the directory structure.
Example: `config.fish` in `.config/fish/` → `~/.config/fish/config.fish`

#### 2. Explicit Target

```yaml
platforms:
  generic:
    link:
      - [source.conf, ~/.config/app/target.conf]
    copy:
      - [script.sh, ~/.local/bin/script.sh]
```

Specify both source and target paths explicitly.

#### 3. Current Directory

```yaml
platforms:
  generic:
    link:
      - [., ~/.config/nvim]
```

Link the entire directory containing the strap file.

### Examples

**Simple configuration** (`.config/fish/strap.yaml`):

```yaml
name: Fish
category: Terminal
description: Fish shell configuration
platforms:
  generic:
    link:
      - config.fish
      - aliases.fish
      - functions.fish
```

**With platform-specific targets** (`.config/darkman/strap.yaml`):

```yaml
name: Darkman
category: Desktop
description: Automatic light and dark themes
platforms:
  linux:
    link:
      - [config.yaml, ~/.config/darkman/config.yaml]
      - [dark-mode.d, ~/.local/share/dark-mode.d]
      - [light-mode.d, ~/.local/share/light-mode.d]
```

**Directory linking** (`.config/nvim/strap.yaml`):

```yaml
name: Neovim
category: Editor
description: Neovim editor configuration
platforms:
  generic:
    link:
      - [., ~/.config/nvim]
```

**With copy and cron** (`.config/app/strap.yaml`):

```yaml
name: App
category: System
description: Example application configuration
platforms:
  generic:
    link:
      - config.conf
    copy:
      - [.theme.conf, ~/.config/app/.theme.conf]
    cron:
      - ["0 * * * *", "~/script.sh"]
```

### Deployment Harness Example

The [agent catalog](.config/opencode/skills/README.md) contains fifteen workflow commands, two text utilities and the explicit-only joke skill `vibe-review`. Choose **Shared skills** and **Shared instructions** in interactive bootstrap. The former installs 18 directory links and four shared file links at each of five destinations. The latter copies four instruction files, replacing previous versions. The **Codex agents** strap is optional.

Keep project details in `~/.agents/profiles/<name>/PROFILE.md` and private specialists in its sibling `skills/` directory. Start with `$setup` to preview a profile or use general commands without one. A read-only `$dispatch` needs a confirmed task source. Installation starts no task, schedule or publishing workflow.

#### Upgrade and rollback

1. Stop new runs and reconcile outstanding work. Save the original source revision and local changes, each affected link target and the exact instruction bytes. Check for collisions before confirming the plan. Preserve unrelated links and directories, including third-party skills with retired names.
2. Before retiring a private specialist, confirm its destination with the user and verify a byte-identical profile copy. Leave the existing installation in place until that is done. Review the selected plan, then check every installed link and instruction copy. The installer leaves obsolete links in place. Remove only links still pointing to the verified retired source.
3. For rollback, stop new launches and check pending effects first. Compare each installed target with the recorded result. Restore only unchanged managed entries and the corresponding sources. Keep both versions on a conflict. Reconcile current tasks and PRs before allowing any previous controller to write again.

### Joplin knowledge partner

The original code in `.local/share/joplin-agent/`, the `.local/bin/joplin-agent` entry point, and the Joplin-specific additions to shared straps, instructions, documentation, and tests are covered by the [MIT license](.local/share/joplin-agent/LICENSE). Unrelated dotfiles and third-party dependencies retain their existing licensing.

Select **Joplin integration** and **Shared instructions** in `python3 bootstrap.py`. The integration uses Joplin Desktop's local Web Clipper API, and a locked `joplin-mcp` runtime for recall, artifact capture, and approved curation. Requires Python 3.11+ and `uv` on macOS or Linux.

Enable **Web Clipper** in Joplin's settings. Create the desired root notebook (`Work` or `Personal`) in Joplin, then provision this machine locally:

```sh
joplin-agent setup --install --profile work --credentials --hierarchy --harness codex
```

The token prompt is hidden. Use `--port PORT` if Joplin displays a different port. For a home machine, use `--profile home`: it grants all notebooks except the root `Work` and its children. Work mode grants only the root `Work` and its children. Anchored patterns distinguish the root from an unrelated nested notebook named `Work`.

Credentials live in `~/.config/joplin-agent/server.json`; notebook rules, hierarchy paths, and tool switches live in `~/.config/joplin-agent/policy.json`. Both files are private (0600), in a private directory (0700), outside this repository. Examples live in [.local/share/joplin-agent/examples](.local/share/joplin-agent/examples). `setup --profile` explicitly replaces the policy with that preset; keep custom policies by omitting this option. `joplin-agent context` shows only nonsecret scope and hierarchy information.

The `--hierarchy` option prepares **Agent Inbox**, **Projects**, **Areas**, **Reference**, and **Archive** under the existing chosen root. Existing content is preserved. This optional hierarchy does not activate automatic report capture. Select the notebook in a local profile. When the service cannot guarantee a version-conditional edit, review the proposed diff instead. Custom paths can be set in the private policy before rerunning `setup --hierarchy`.

For a narrower scope, use an anchored rule such as `["/Work/Agent Inbox"]` and place all hierarchy destinations inside that subtree. Create that scope root in Joplin first. Its existing ancestors may be resolved during setup, but only descendants of the existing scope root can be created automatically; notes outside that subtree remain inaccessible.

Register Antigravity when desired:

```sh
joplin-agent setup --harness antigravity
```

Its default configuration is `~/.gemini/config/mcp_config.json`. If the installed surface's **View raw config** points elsewhere, supply `--harness-config /absolute/path/to/mcp_config.json`. The same option supports a nonstandard Codex configuration. Registration preserves unrelated settings, keeps a private backup when changing an existing file, and is idempotent. It refuses symlinked configurations and destinations inside a checkout or Joplin's private/runtime directories. A legacy `~/.gemini` symlink into dotfiles therefore needs a local harness configuration location before registration. Reload the harness's MCP connections after registration.

Each connection owns an independent stdio process. The startup guard validates private settings and removes inherited Joplin overrides before replacing itself with the server process. A small initialization module applies the validated configuration to the upstream tools, publishes the nonsecret hierarchy as server instructions, and suppresses upstream logs that may contain note previews. There is no shared daemon or public endpoint.

Run `joplin-agent doctor` to verify credentials, destinations, and the MCP handshake without displaying notes. Run a real note query in each harness afterward to verify that it loaded its registration. Missing Joplin does not block unrelated agent work.

Access rules are path-based, with exclusions taking precedence. Renames and moves can change access; upstream caches notebook paths for up to five seconds. Private policy changes require restarting **every existing Joplin MCP connection**. This does not remove previously retrieved text from conversations. The guard is not an OS sandbox against programs that already possess the same user's credentials.

The pinned upstream release exposes global tag names through listing and lookup errors, so global tag operations and tag mutations are withheld. Note-specific tag inspection remains available. Its ping tool can return credential-bearing error URLs, so use `doctor` for health checks. Deletion, restore, bulk import, and whole-library enumeration are also disabled. Normal agents must not enable withheld tools or bypass them through the raw API. Explicit deletion requests require separately authorized maintenance.

Concurrent recall and separate captures are supported. Rereading and exact-match editing reduce conflicts, but independent sessions can still overwrite the same note; the integration does not claim atomic edits or distributed locks.

For development, install the locked dependencies in an isolated directory and run the behavioral suites:

```sh
UV_PROJECT_ENVIRONMENT=/tmp/joplin-agent-tests uv sync --project .local/share/joplin-agent --frozen --no-dev --no-install-project
/tmp/joplin-agent-tests/bin/python -m unittest discover -s .local/share/joplin-agent/tests -v
python3 -m unittest discover -s .local/share/dotfiles/tests -p test_repository_straps.py
python3 -m unittest discover -s .config/opencode/tests
```

The MCP tests use a synthetic loopback Clipper service, never your notes. Upgrades must update the lock, reviewed tool set, and pinned-version check together, then rerun these tests before redeploying with `setup --install`.

### Optional local project documentation search

[QMD](https://github.com/tobi/qmd) is optional. Select the relevant project collection in local profile instructions. Bootstrap installs no QMD dependencies. On a machine with QMD already installed, register the documentation roots you choose:

```sh
qmd collection add /path/to/project/docs --name project-docs
qmd collection exclude project-docs
qmd search "how to run the tests" -c project-docs -n 5
```

Repeat for each project. QMD keeps the machine's collection config in `~/.config/qmd/index.yml` by default and honors `XDG_CONFIG_HOME`. Use `qmd update` to refresh the index and `qmd embed -c project-docs` to opt into semantic search for a collection. Excluding a collection from default queries keeps it available when explicitly named. Keep Joplin notes in their scoped MCP.

To expose the same collections through MCP, register the absolute path to your installed QMD executable as a stdio command with the argument `mcp` in the client's local settings. Use the CLI if QMD is installed but MCP is unavailable. Regular project search remains the fallback when no matching collection is configured.

### Zellij agent status

Zellij 0.46 and later provide a built-in Session Manager and Attention Inbox. In the default and work layouts, the compact bar shows attention markers and the Inbox receives status from agents that emit OSC 7501, including current Codex CLI releases.

Press `Alt+o`, then `w` to open the Session Manager. Press `Alt+o`, then `i` to toggle the native attention panel. Use `Tab` inside the manager to switch between Sessions and Inbox, and `Esc` to close it.

The previous WASM plugin, bridge and Codex hooks are kept for reference. The layouts no longer load the plugin and the bridge only publishes when the plugin is loaded in the current session.

### Harness destinations

The **Shared skills** strap links individual entries from `.config/opencode/skills/`. Leave client-managed directories untouched. The **Codex configuration** strap seeds new installations and preserves existing local configuration.

| Strap | Destinations |
| --- | --- |
| OpenCode | `~/.config/opencode/opencode.jsonc` |
| Shared skills | `~/.config/opencode/skills`, `~/.agents/skills`, `~/.claude/skills`, `~/.gemini/config/skills`, `~/.cursor/skills` |
| Shared instructions | `~/.config/opencode/AGENTS.md`, `~/.codex/AGENTS.md`, `~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md` |
| Codex agents | `~/.codex/agents` |
| Gemini agents | `~/.gemini/config/agents`, `~/.gemini/agents` |

## deytefiles CLI Reference

The `deytefiles` command is the main interface for managing your dotfiles.

### Commands

#### bootstrap

Run the interactive bootstrap process:

```bash
deytefiles bootstrap        # Choose configurations and review the plan
deytefiles bootstrap --all  # Set up every configuration without prompts
deytefiles bootstrap -q     # Suppress completion notifications
```

Without `--all`, bootstrap requires an interactive terminal. The `-q` option suppresses notifications only; it does not make setup non-interactive.

#### sync

Synchronize local changes with the remote git repository:

```bash
deytefiles sync                      # Auto-commit with timestamp
deytefiles sync -m "Custom message"  # Custom commit message
deytefiles sync -f                   # Force push (--force-with-lease)
deytefiles sync -q                   # Quiet mode (no notifications)
```

Sync stages and commits the current changes, pulls with rebase and pushes to origin.
A conflict aborts the rebase. Use `-q` to suppress desktop notifications.

To check for private terms, keep a UTF-8 file at `~/.config/deytefiles/blocked-terms.txt` outside the repository.
Each line matches a literal substring regardless of case. Prefix a word with `=` to match it alone.
Letters, digits, underscores and hyphens are part of a word. Blank lines and lines starting with `#` are ignored.

```text
# Example local rules
private.example
=sampleteam
```

With this file present, sync checks the branch, message, paths and text in a temporary Git index before staging.
After rebase it checks each outgoing commit, including intermediate versions, and pushes only the checked revision.
A match stops sync even with `-f` or `-q`. A blocked push leaves local commits intact.
An empty or unreadable list stops sync. A missing list disables checks with a warning.
Binary contents, submodule contents and direct Git commands are outside this check.

### Options

- `-q, --quiet` - Suppress desktop notifications
- `-m, --message MESSAGE` - Custom sync commit message
- `-f, --force` - Use `--force-with-lease` when syncing
- `--all` - Set up every configuration without interactive prompts

## Repository Structure

```text
.dotfiles/
├── bootstrap.py              # Interactive bootstrap entry point
├── strap.yaml                # Root configuration
├── .codex/
│   ├── agents/               # Codex role definitions
│   └── strap.yaml            # Codex agents deployment
├── .config/
│   ├── fish/
│   │   ├── strap.yaml        # Fish shell config
│   │   ├── config.fish
│   │   ├── aliases.fish
│   │   └── functions.fish
│   ├── opencode/
│   │   ├── strap.yaml
│   │   ├── instructions.strap.yaml
│   │   ├── skills.strap.yaml
│   │   └── skills/           # Portable skill catalog
│   └── nvim/
│       └── strap.yaml        # Neovim config
├── .local/
│   ├── bin/
│   │   ├── strap.yaml
│   │   └── deytefiles        # Dotfiles CLI
│   └── share/dotfiles/
│       ├── cli/              # CLI implementation
│       ├── strap/            # Bootstrap discovery, planning, UI, and execution
│       └── vendor/           # Vendored bootstrap dependencies
└── README.md
```

## Technical Details

### Vendored Bootstrap Dependencies

The interactive bootstrap uses vendored wheels for Questionary, prompt-toolkit, and wcwidth, so no package installation is needed. Checksums, licenses, upstream projects, and embedded notices are listed in `.local/share/dotfiles/vendor/THIRD_PARTY_LICENSES.md`.

### Reviewed Deployment

Bootstrap discovers and validates every strap before planning any changes. The final review shows links, copies, replacements, cron updates, and hook commands together. Execution verifies that reviewed filesystem state is still current and aborts safely when it is stale.

Ordinary copies create missing targets, report matching targets as current, and preserve conflicting targets. A `force: true` copy authorizes replacement. Forced directory copies overlay managed children when the destination is a real directory and preserve unrelated children; otherwise the destination root is atomically replaced with a real directory copy.

### Cron Job Management

Cron entries are owned by individually marked strap sections:

- Selecting one strap updates only that strap's section
- Complete mode and `--all` reconcile every managed section
- Unmanaged crontab content is preserved
- Failed installation restores the original crontab

### Notification System

Desktop notifications use native OS facilities:

- **macOS**: AppleScript via `osascript`
- **Linux**: `notify-send` (works with dunst, mako, notification-daemon, etc.)

Notifications can be disabled with the `-q/--quiet` flag.

### Context-Aware Execution

The `deytefiles` command automatically determines the repository location based on its installation path, allowing it to work from any directory on your system. This is achieved through:

1. The `deytefiles` script calculates the repo root from its own location
2. All git operations use the repo path explicitly
3. Commands work regardless of your current working directory

## Footnotes

- <a name="footnote-1">[1]</a>: eng. Shell Magic _(Standard Galactic Alphabet)_
