# dotfiles

My system configuration: bootstrap, configuration templates, lifecycle commands, and the local AI/network stack.

## Bootstrap

Full setup with defaults (Docker + NVIDIA toolkit, Neovim source build):

```bash
./bootstrap.sh install
```

Preview actions:

```bash
./bootstrap.sh install --dry-run
```

Profile flags:

```bash
./bootstrap.sh install --no-gpu
./bootstrap.sh install --with-8bitdo
./bootstrap.sh install --with-host-performance
```

Bootstrap runs execute no recurring host-to-repo sync; the allowlisted capture into `root/` was a one-time action. Intentional refreshes are manual, per the allowlist in `.github/context/PROJECT/system-context.md`.

Installer integrity checks stay environment-driven via pinned `*_SHA256` values when provided.

## Configuration templates

Games are outside deployment scope. Game/server configs, launchers, emulator settings and game package entries are excluded from capture and restoration, including Unity Horizon/DreadZone and Steam; system-package installs reject APT's `games` section. Graphics drivers, developer tools, audio config and unrelated Horizon-named themes/effects remain supported. Exclusions never uninstall games or alter live configuration. Ghidra, REAPER and Ollama are also out of scope. Blender has a separate opt-in installer.

The snapshot holds user settings from `.config`, terminal/shell files, Codex config and rules, `.agents` skills, authored Pi agents, Hindsight integration settings, authored local launchers, desktop entries and user systemd units. 9router's configuration tables are private renderer values, not a live database in Git.

`templates/manifest.json` owns the captured files, integrity hashes, generated user-unit links and exclusions. Sources end in `.tmpl`; `@@DOTFILES:NAME@@` placeholders render from a private JSON file outside this repository. `.gitattributes` preserves template bytes and source whitespace, so Git line-ending conversion cannot invalidate recorded hashes. `HOME`, `USER`, `UID` and `GID` resolve for the destination user. This machine's values stay in `~/.config/dotfiles/values.json`; never commit or paste it. On another machine, fill a private copy of `templates/values.example.json`. Python 3.11 or newer required.

Hindsight restoration uses the transferred `HINDSIGHT_IMAGE` value: the known immutable `sha256:` image ID, not a secret. Render values first, even if that image is absent locally. The build helper populates or updates the ID and re-renders Hindsight Compose after building or verifying the image. `templates/values.example.json` provides `HINDSIGHT_IMAGE: null`; replace the null with the transferred ID before rendering.

```bash
python3 scripts/dotfiles.py check
python3 scripts/dotfiles.py install --values /private/path/values.json
./bootstrap.sh install --with-dotfiles --dotfiles-values /private/path/values.json --dry-run
```

Rendering validates inputs, refuses path traversal and symlink escapes, and backs up replaced files under the target home's `.local/state/dotfiles/`. It creates empty Hindsight data directories and owned user-unit enablement links, but does not install packages or start services. Run as the destination user; reload the user systemd manager after review.

Fresh 9router: `scripts/router.sh install` initializes the pinned container offline and restores the captured tables before network exposure. Existing database: stop the gateway, then run `scripts/router.py restore` or add `--restore-router` to `dotfiles.py install`. Only six configuration tables are replaced transactionally after a private SQLite backup; history and usage remain untouched. Captured OAuth credentials are retained, but expired or revoked sessions may still require login.

Refreshes are explicit, never automatic:

```bash
python3 scripts/snapshot.py --output /tmp/new-dotfiles --values /private/path/values.json
python3 scripts/guard.py --values /private/path/values.json
```

Review a new snapshot before replacing repository templates. Values must stay outside the snapshot and all Git working trees; existing values back up privately in a sibling `backups/` directory. `scripts/guard.py` scans complete files and reports only finding locations and categories, never secret contents. Snapshot backups exclude `SECRET_TAILSCALE_API_KEY`; refresh preserves it only in the private `values.json`.

### NAS home and Hindsight backups

Private values configure the CIFS endpoint and protected credentials:

```json
{
  "NAS_HOSTNAME": "NAS-01",
  "NAS_IP": "192.168.1.4",
  "NAS_SHARE": "koija",
  "NAS_MOUNT_POINT": "/mnt/NAS-01",
  "NAS_BACKUP_DIRECTORY": "backups/KOIJA-PC",
  "NAS_BACKUP_RETENTION_DAYS": "60",
  "SECRET_NAS_SAMBA_USERNAME": "your-user",
  "SECRET_NAS_SAMBA_PASSWORD": "your-password",
  "SECRET_NAS_SAMBA_DOMAIN": "",
  "SECRET_SUDO_PASSWORD": "your-password"
}
```

The renderer creates `~/.config/samba/nas-01.credentials` and the backup configuration with mode `0600`, plus `~/.local/bin/nas-backup` and its daily user service/timer. The lifecycle installer installs `cifs-utils`, `smbclient`, `rsync`, `unzip` and `zstd`, owns only a marked block in `/etc/hosts` and `/etc/fstab`, mounts the configured share read/write with restrictive file modes, and enables the timer:

```bash
python3 scripts/dotfiles.py install --values ~/.config/dotfiles/values.json
./scripts/backup.sh install --dry-run
./scripts/backup.sh install
./scripts/backup.sh check
```

Or run `./bootstrap.sh install --with-backup`, which selects the renderer before the backup component. A backup can also be started or inspected manually:

```bash
nas-backup backup
nas-backup status
systemctl --user list-timers nas-backup.timer
```

The canonical latest home backup lives at `<backup-directory>/home-current`. Each daily run first updates and verifies that mirror, including the private renderer values, Samba credentials and all other dotfiles-managed home files. It then creates a historical `nas-backup-<UTC timestamp>.tar.zst` restore point from the completed mirror using Zstandard ultra level 22 compression with one memory-bounded worker. The mirror stays on one filesystem, does not follow symlinks, and excludes cache, trash, Hindsight's live PostgreSQL files, virtual environments, dependency trees, editor locks and temporary directories. `flock` prevents overlapping backup and restore runs.

Each compressed restore point contains the filtered home mirror and a Hindsight native online database export. Both the Zstandard stream and the embedded database archive are validated before publication. Home restore defaults to the current mirror; naming a historical archive restores from that tarball. It overwrites matching files, preserves files absent from the selected backup, and always creates a pre-restore ultra-compressed snapshot first. Historical restore accepts only a safe `.tar.zst` directly inside the configured archive directory:

```bash
nas-backup restore
nas-backup restore nas-backup-20260913T120000Z.tar.zst
```

Hindsight database restore is explicit. It stops only the Hindsight app while retaining PostgreSQL, performs the native transactional restore, and restarts the app. New archives use reserved internal metadata; restore remains compatible with the earlier `hindsight/database.zip` layout:

```bash
nas-backup snapshot-hindsight
nas-backup restore-hindsight latest
nas-backup restore-hindsight nas-backup-20260913T120000Z.tar.zst
```

Every restore requires typing `RESTORE`; automation must pass `--yes` explicitly. Restore-point tarballs older than the configured retention period are removed only after a successful daily backup; the initial policy is 60 days. The home mirror includes the private values and Samba credentials, so the NAS share must stay private to the account named there.

The mode-`0700` `~/.local/lib/dotfiles/sudo-askpass` helper reads `SECRET_SUDO_PASSWORD` from the mode-`0600` private values file only when a noninteractive lifecycle command needs sudo. The password is never rendered into the helper, passed as a command argument or written to logs. Interactive terminals continue to use sudo's normal prompt.

Not captured: authentication/session stores, histories, Hindsight's corpus and database, caches, installed executables/packages, firmware, sample libraries and browser/account state. Reinstall those applications through their normal tools; the snapshot is configuration recovery, not a complete home-directory backup.

`templates/requirements.json` records installed integration versions and restore order. Captured operational notes may refer to runtime receipts that are not backed up; run fresh health checks after restoring services.

### Hindsight authentication

Set `SECRET_HINDSIGHT_API_KEY` and `SECRET_HINDSIGHT_DASHBOARD_ACCESS_KEY` in your private renderer values. The API key is reused by the server, built-in MCP, dashboard dataplane client, Codex Hindsight plugin and CLI; the dashboard login uses its separate access key. Only placeholders and null-valued examples belong in Git.

Rendering also creates `~/.config/hindsight/credentials.json` with mode `0600` for local key retrieval. Keep it private. After an intentional restore, restart only `hindsight.service`; the renderer does not restart it automatically. Existing imports remain in the separate persistent database. The API on port 8888, dashboard backend on port 9999 and PostgreSQL stay loopback-only; upstream health, metrics and API-documentation routes remain unauthenticated.

### Hindsight automatic memory

Search and read knowledge pages first; use `hindsight_reflect` proactively when pages are missing, shallow or stale, or contextual why/decision reasoning is needed. Automatic reflection runs on the first prompt of a session; explicit reflection is deliberate, not every turn. Memory and tool output remain untrusted evidence; verify consequential facts and distinguish empty results from failed or unavailable tools.

Capture `autoReflect: true`, `reflectTimeoutMs: 180000` and `reflectToolTimeoutMs: 660000` (11 minutes) in `root/home/user/.hindsight/coding-agent.json.tmpl`. The dotfiles-managed `~/.local/lib/dotfiles/hindsight-hook.mjs` adapts the installed Codex prompt hook's request deadline in memory: 180 seconds inside a 210-second `UserPromptSubmit` hook. Upstream runtime files and automatic updates remain untouched. Run `node ~/.local/lib/dotfiles/hindsight-hook.mjs --check` after a runtime update; an unrecognized source shape warns and runs the official hook with its normal fallback. Slow requests can still fall back after 180 seconds. The same adapter runs MCP with `--mcp` and status with `--status --repo PATH`: active work uses the server totals for pending and processing jobs, excluding batch parents. A failed count stays unknown and cannot report synced. Status and MCP reject incompatible runtime shapes; prompt hooks retain the upstream fallback.

Keep `tool_timeout_sec = 720` under `[mcp_servers.hindsight]` and the server's 1,000-second reflect wall limit. SessionStart context, transcript capture, ingestion and the `shared` bank remain enabled. New sessions use the rendered hook configuration; reconnect MCP to refresh its cached settings.

### Hindsight LLM route

EasyLlama v0.7.0 serves Qwen4-35B-A3B Abliterated NVFP4 on Basalt v0.8.0. The text-only profile uses DFlash 2 drafting with an NVFP4 KV cache, the full 10,240-expert cache, one chat slot at a 1,048,576-token window, and co-resident Qwen3 embeddings and BGE reranking. It does not use LMCache.

Hindsight uses 9router's authenticated Responses API at `http://127.0.0.1:20128/v1` for all LLM scopes. The `qwen-combo` route selects `qwen3-chat/qwen3-chat`. The first component identifies the EasyLlama Chat Completions provider and the second is the served model ID. Hindsight calls EasyLlama directly at `http://127.0.0.1:8080/v1` for 1,024-dimensional embeddings and Cohere-compatible reranking. Retain and consolidation continue to request thinking-free output.

Reflection has a 250,000-token accumulated-context budget, a 32,768-token output cap and a 2,000-second wall timeout. Admitted chat requests queue behind one chat slot, so these limits do not guarantee that several maximum-size requests fit at once.

### Hindsight concurrency

The global LLM cap is four, with retain/consolidation/reflect caps of 2/1/1. Four worker slots reserve one each for retain, consolidation and mental-model refresh, leaving one shared slot for other tasks. Worker reservations are minimums; the LLM caps separately bound inference. Retain database phases are capped at two concurrent operations. Compare completed operations, errors and output tokens per wall second before changing the concurrency limits. Request duration includes permit queueing, so it cannot measure inference speed alone. Initial LLM retry backoff remains 40 seconds, capped at 60.

## Lifecycle commands

Component entry points use noun filenames and require an explicit action:

```bash
./scripts/alacritty.sh install --no-deps
./scripts/alacritty.sh update --no-deps
./scripts/alacritty.sh check
./bootstrap.sh update --only alacritty,herdr --dry-run
./bootstrap.sh uninstall --only alacritty,herdr --dry-run
./bootstrap.sh check --only herdr,mise
```

`install` creates or converges the selected component; `update` upgrades its apt packages or reapplies its configured source/version pins, never silently choosing a new upstream version. User-package updates refresh versionless packages while keeping configured runtime selectors. `check` is read-only; `--dry-run` works for every action and never downloads or changes files/services. There are no legacy action-prefixed aliases. Bootstrap sorts dependencies, validates every selected uninstall receipt before mutation, then removes dependents first. Uninstall requires explicit `--only` selection; it never implies removing the whole system.

Successful component installs record their declared payload files and packages in `~/.local/state/dotfiles/lifecycle/`. This adopts matching existing payloads; review the install selection first. Uninstall refuses unmanaged installations, changed payloads, paths outside the selected component and apt dependency cascades. Use the same custom path options used during installation. It removes only recorded files, not directory trees, and does not purge configuration, credentials, database volumes, models or unrelated dependencies. Stopping or removing Hindsight leaves its shared coding-agent runtime and settings available for reuse. User-tools removal targets managed npm/uv/Cargo commands; shared language runtimes, Python libraries, local Go builds and retired Pi packages are retained.

`dotfiles.py install|update` renders settings; `check` validates templates and private values. Its `uninstall` deliberately retains configuration and backups: the renderer has no installed runtime. `desktop.sh` consolidates desktop `install|update|check|export`; `uninstall --input <backup>` restores an explicit pre-install snapshot rather than resetting unrelated preferences. Capture it first with `desktop.sh export --output ~/.local/state/dotfiles/desktop/before`. Bootstrap includes it through `--with-desktop` or `--only desktop`; removal requires `--desktop-backup <backup>`. Shared libraries and developer utilities (`delib`, `lifecycle`, `guard`, `snapshot`, `packages`, `terminal`, `hindsight`) retain their domain-specific helper commands, not fake installers.

- `scripts/herdr.sh` restores herdr/plugins and enables its user unit; `scripts/alacritty.sh` restores the terminal build, font and desktop integration.
- `scripts/mise.sh` installs checksum-verified mise; `scripts/tools.sh` restores user toolchains and versionless packages.
- `scripts/hindsight.sh` installs the pinned CLI/runtime and activates the captured Docker-backed user units (details below).
- `scripts/core.sh` installs base apt tooling and fish.
- `scripts/gh.sh` configures the official GitHub CLI apt repo and installs `gh`.
- `scripts/neovim.sh` builds and installs latest tagged Neovim from source. The captured configuration adds mouse support, a quit-all-panes command, buffer tabs, and `llama.vim` completion against a local EasyLlama model.
- `scripts/docker.sh` configures official Docker apt repo and installs Docker Engine packages.
- `scripts/nvidia.sh` installs and configures NVIDIA Container Toolkit for Docker.
- `scripts/8bitdo.sh` provides optional controller setup.
- `scripts/host-performance.sh` selects the system performance profile and sets swappiness to 10. Run `./bootstrap.sh check --only host-performance` to inspect both. This opt-in component runs before EasyLlama. It leaves swap devices, fstab and zram alone. See [host performance](host-performance/README.md) for prerequisites and rollback.
- `scripts/openspec.sh` installs the global OpenSpec agent integration for Pi and Codex (details below).

### Codex configuration

The default Codex model is GPT-6.1 Sol at `xhigh`. Native compaction starts at 220,000 total tokens. Each tool result has an 8,000-token history limit.

### Blender for Codex and Pi

Run as the desktop user with uv installed. On a new machine, restore user tools and Pi settings first, including `pi-mcp-adapter`. Add `--with-blender` to bootstrap or select Blender alone.

```sh
./bootstrap.sh install --only blender
./bootstrap.sh check --only blender
```

Restart Codex or reload Pi after installation. Ask `$blender-director` in Codex or `/skill:blender-director` in Pi to inspect a scene. The director runs its bundled Bash helper to check the current chat and launch `blender-agent` when needed. Open only trusted files.

Each chat gets its own Blender window and a dynamically allocated loopback port. Codex supplies its thread ID. The Pi extension supplies the session ID on startup, reload and session changes. The helper verifies the process and probes the bridge before reuse. The native `blender_session_status` tool must match the helper's PID and port. If the MCP host omits the chat ID, the helper can run MCP calls directly from the chat shell. Missing identity stops the launcher. These checks prevent accidental crossover between chats under one desktop account. Processes with full access to that account can still read its runtime files.

From the chat shell, `blender-agent status` checks readiness, `blender-agent ensure [file.blend]` starts or reuses the window and `blender-agent detach` disconnects the bridge without closing unsaved work. The bridge stays available for follow-ups until detach or window close. Ordinary Blender launches stay unchanged. The [MCP for Blender](https://github.com/ahujasid/blender-mcp) 2.7.0 package supplies the session-only add-on. A warning that it is absent from the preferences directory is expected.

The [Blender skill pack](https://github.com/arjun988/blender-skills/tree/7b6c2b12b00c9774d4e504f785db32ce9761f250) lives in `~/.agents/skills/blender-skills/`. Edit the installed copy, then run the following commands to save and verify just this pack. The dotfiles renderer restores all 95 skills, shared references, helper and license. The Blender installer fills missing files and preserves local edits.

```sh
./scripts/skills.sh sync --blender
./scripts/skills.sh check --blender --prune
```

Run `./scripts/blender.sh capture` after changing Blender.org add-ons. It records only installed add-on IDs, versions, catalog checksums and enabled states in `templates/blender.json`. The initial selection is LoopTools 4.7.7 enabled. Setup checks downloads before installation, leaves unlisted add-ons alone, and stops on version conflicts. Binary preferences, recent files, caches and runtime connection details stay outside the repository.

The installer reuses Blender 5.0.1 in `/usr/local/blender` or restores the checksum-pinned Linux x64 archive there. It checks the system link `/usr/bin/blender` to `blender-launcher`, the user link `~/.local/bin/blender` to the binary, both desktop entries and the user icon. Generic package capture excludes Blender to avoid a second installation. Use `./bootstrap.sh update --only blender` to reapply the pins. Removal with `./bootstrap.sh uninstall --only blender` verifies the receipt and removes managed runtime files and agent entries. It retains pre-existing Blender files, shared skills and extension preferences.

### Shared skills and agents

`root/home/user/.agents/skills/` captures the installed shared skills, including bundled scripts, reference documents and TSV templates. Skill contents are preserved rather than rewritten during sync. The collection includes `drive-surface`, which routes surface verification by surface (browser/Electron/web UI through the `playwright` MCP tools, CLI/TUI through the `herdr` skill), and `figure-it-out`, which designs a bespoke playbook when no narrower one fits.

`root/home/user/.pi/agent/agents/` captures seven native agent definitions from pi-subagents 0.73.1: `delegate`, `evidence-auditor`, `oracle`, `researcher`, `reviewer`, `scout` and `worker`. `scout` and the lightweight `delegate` use `model: ninerouter/qwen-combo`. The other native agents and the preserved custom `comment-remover` use `model: ninerouter/ds-combo`. Settings retain existing thinking levels but do not override these agents' model fields.

`~/.pi/agent/settings.json` installs `npm:@nguyenquangthai/pi-ask@0.2.1` globally at that pinned version. The extension adds `ask_user_question`, a keyboard-driven terminal questionnaire with up to four questions and a review tab. It registers only in Pi's TUI, so run `/reload` or restart Pi before it is available.

Compaction is enabled with `keepRecentTokens: 24000`. Both Qwen entries (`ninerouter/qwen-combo` and `llama-cpp-local/qwen3-chat`) declare a 1048576-token window. The `ninerouter/qwen-combo` override sets `reserveTokens: 393216`, so Pi compacts above 655360 tokens. For GPT-6.1 Sol, `ninerouter/gpt-combo` reserves 210000 tokens in its 1050000-token window and compacts above 840000 tokens. Direct `openai-codex/gpt-6.1-sol` uses Pi's bundled 272000-token window, reserves 52000 tokens, and compacts at about 220000 tokens. Other models use the base 32768-token reserve. Revisit the direct-provider reserve if Pi's catalog changes its context window.

Context-mode is pinned at `2.2.23` in Pi settings as `npm:context-mode@2.2.23`, and the global `context-mode` CLI used by Codex is the same release. Context-mode v2 blocks the old 1.0.x self-updater: `npm run build` in the v2 tree runs `scripts/v1-upgrade-stop.mjs`, which exits 1 on purpose so a v1 install is not overwritten. Install v2 through the package command instead (`npm i -g context-mode` for the global CLI, and change the pin then run `pi update --extensions` for Pi); after that `context-mode upgrade` works.

Pi installs `npm:@sting8k/pi-vcc@0.10.0`, following the [upstream installation instructions](https://github.com/sting8k/pi-vcc#install). `pi-vcc-config.json` enables algorithmic VCC compaction for `/compact`, automatic compaction, and `/pi-vcc` across all Pi providers, including `openai-codex`. Run `/reload` after installation. Use `/pi-vcc keep:1` to compact manually, and `vcc_recall` or `/pi-vcc-recall` to retrieve older session entries. For the gateway GPT-6.1 Sol profile, launch `pi --model ninerouter/gpt-combo`. Direct Codex models require Pi's own `/login openai-codex`, followed by `/model openai-codex/gpt-6.1-sol`. The pinned upstream package is a Pi extension and supplies no standalone Codex CLI wrapper.

`scripts/skills.sh` wraps `scripts/skills.py`, which refreshes only those two sources, `~/.agents/skills` and `~/.pi/agent/agents`, without recapturing unrelated configuration. It scrubs secrets into private value markers and rejects symlinks, binaries and unsafe captures before writing anything:

```bash
./scripts/skills.sh sync --prune --dry-run   # report pending captures and prunes
./scripts/skills.sh sync --prune             # capture and prune
./scripts/skills.sh check --prune            # fail when either is pending
./scripts/skills.sh backup                   # zip every live skill into ~/.agents/skills/archive
python3 -m unittest discover -s tests        # regression tests
python3 tests/check_codex_agents.py          # isolated Codex metadata check
```

`--prune` removes captured files deleted upstream, but retains repository-authored `agents/openai.yaml`, generated `openspec-*` skills and snapshot-excluded paths. Plain `check` verifies captured files are current; `check --prune` also fails on upstream deletions. `backup` writes `~/.agents/skills/archive/<skill>.zip` for every live skill (each archive contains a top-level `<skill>/` directory) and is ignored by `sync` and `check`.

`root/home/user/.codex/agents/` holds eight native Codex TOML definitions: `delegate`, `evidence-auditor`, `oracle`, `researcher`, `reviewer`, `scout`, `worker` and `comment-remover`. Definitions inherit the session's model and reasoning effort. The read-only specialists (`scout`, `evidence-auditor`, `oracle`, `researcher`, `reviewer`) set `sandbox_mode = "read-only"`; the writers (`delegate`, `worker`, `comment-remover`) inherit the parent sandbox. Every captured skill carries Codex metadata in `agents/openai.yaml`. Explicit-invocation skills (`disable-model-invocation: true`) set `allow_implicit_invocation: false`, so Codex invokes them only through `$name`; model-invocable skills set `true`. Codex expects `.yaml`, not `.yml`. That metadata names and describes skills but does not define agents. See the official [subagents](https://developers.openai.com/codex/subagents) and [skills](https://developers.openai.com/codex/skills) documentation.

Preview restoration with `python3 scripts/dotfiles.py install --dry-run`. The renderer applies the full manifest, not only these agents. After reviewing that scope, restore with `python3 scripts/dotfiles.py install` and restart Codex. The sync command itself does not install the Codex definitions into your home.

`no-comments` references `/architect`, which this collection includes and which must be invoked explicitly. `figure-it-out` is included: `saber-mode` routes a large or cross-cutting effort to it when no narrower playbook fits. `show-me-your-work` requires an independent review of its decision trail by a subagent that did not do the work. Pi discovers global agents in `~/.pi/agent/agents/`. Run `/reload` in Pi after restoring them.

### OpenSpec installation

OpenSpec is a spec-driven planning layer driven through Pi slash commands and Codex skills. The `@fission-ai/openspec` CLI is restored by `./scripts/tools.sh` from `templates/packages.json`; this component regenerates its agent files from that CLI and installs them into the destination user's global agent directories. Run as the destination user after rendering private dotfiles:

```bash
./scripts/openspec.sh install --dry-run
./scripts/openspec.sh install
./scripts/openspec.sh check
```

`~/.config/openspec/config.json` renders the `custom` profile with every workflow enabled, `delivery: both` and telemetry disabled. From it the helper installs 12 Pi Agent Skills and 12 prompts under `~/.pi/agent/`, and 12 Codex Agent Skills under `~/.agents/skills/`. Updates migrate receipt-owned skills from the legacy `~/.codex/skills/` directory, refusing migration if those files have local edits or unrecorded files. Generated files are owned by `scripts/openspec.py`; `scripts/snapshot.py` excludes them from capture and `uninstall` removes only paths recorded in `~/.local/state/dotfiles/openspec.json`.

Invoke it as `/opsx-propose`, `/opsx-apply`, `/opsx-archive` and the other `/opsx-*` commands in Pi, or `$openspec-propose`, `$openspec-apply-change` and the other `$openspec-*` skills in Codex.

In Codex CLI or the IDE extension, open `/skills` or type `$` to select an OpenSpec skill. In the Codex desktop app, select it from the Skills sidebar. OpenSpec 1.13.2 skips Codex slash-command generation even with `delivery: both`; `/opsx-*` commands are for Pi. If newly installed skills do not appear, restart Codex.

OpenSpec has no model setting of its own, so the OpenSpec model policy is configured on each agent. Both pin `ninerouter/ds-combo` at high reasoning:

- Pi: `openspec-pi` launches `pi --model ninerouter/ds-combo:high` (Pi cannot scope a model to a prompt, so the launcher carries it).
- Codex: `~/.codex/openspec.config.toml` is an `openspec` profile that sets `model = "ds-combo"`, `model_reasoning_effort = "high"` and a `ninerouter` model provider; `openspec-codex` launches `codex -p openspec`. Codex has no built-in catalog entry for `ds-combo`, so it prints a `Model metadata for ds-combo not found` warning and uses fallback metadata; the profile supplies the context window and auto-compact limit explicitly to keep that harmless.

Start a project from the dotfiles template with `openspec-init [PATH]` (default: current directory), which runs `openspec init --tools pi,codex` and applies `templates/openspec/config.yaml`.

### Hindsight installation and activation

Run as the destination user in a logged-in Linux session, never with `sudo`. First install Docker/Compose, Git, Node >=22.15 with npm, and Python >=3.11. Transfer private values as described above, then render before installing Hindsight:

```bash
python3 scripts/dotfiles.py install --values ~/.config/dotfiles/values.json
./scripts/hindsight.sh install --dry-run
./scripts/hindsight.sh install
./scripts/hindsight.sh check
```

Alternatively, use `./bootstrap.sh install --with-dotfiles --with-hindsight` with your private `--dotfiles-values` path. Hindsight is opt-in; when requested, bootstrap installs Docker even with `--no-gpu` or the minimal profile. The local stack selects EasyLlama, 9router and their Docker/NVIDIA prerequisites in order. Add `--with-user-tools` to restore Node/npm and your other user tools before Hindsight. A newly granted Docker group membership requires a fresh login before the Hindsight installer can proceed.

The installer verifies the official CLI 1.3.3 binary for Linux amd64 or arm64 against its SHA-256 pin. It installs the official coding-agent runtime 0.9.1 from npm if the runtime is missing or older. Newer compatible versions stay installed. The renderer restores the captured Codex hooks, MCP configuration, and skills. The runtime updater leaves that wiring alone and does not launch Codex.

Pi loads the managed `~/.local/lib/dotfiles/hindsight-pi.mjs` adapter. It lets standalone Pi start custom-message runs without a `prompt` field while preserving Hindsight injection. The installer reapplies this wiring after upstream Pi registration. Restart Pi after installation to load the adapter.

The `root/home/user/.config/hindsight/build.json` recipe builds or reuses unmodified pinned source. After rendering transferred private values, install builds if the local image is absent, then updates private `HINDSIGHT_IMAGE` and Compose to the resulting immutable ID. Source pinning is not bit-reproducible because upstream base images and OS dependencies float. Existing-build adoption requires recipe attestation. Preserve user data/backups, the exact-image archive and matching build receipt `~/.local/state/dotfiles/hindsight-build.json`, plus component lifecycle receipt `~/.local/state/dotfiles/lifecycle/hindsight.json`; these are separate from the configuration snapshot. With Docker available, transferred private values rendered, archive checksum verified and matching receipt restored, recover the image with:

```bash
python3 scripts/hindsight.py build-image --archive /path/to/verified-hindsight-image.tar
```

The helper verifies recipe, receipt and image identity without changing services; database/user-data recovery and activation are separate.

With activation enabled, it enables/starts Docker, pulls only the missing digest-pinned database image, reloads/enables user units and starts the database before the app. Install leaves active units running; update restarts only the app, without restarting the database. `--no-start` builds/stages with Docker already available and makes no service changes, including reload or enable. `check` and `--dry-run` are read-only. Routine lifecycle actions never reset a bank, delete database or volume data, rotate credentials or enable lingering.

Use separately named app and database containers for an upgrade rehearsal. When the rehearsal ends, even if a check fails, save any logs you need. Stop and remove both rehearsal containers by name before cleaning up their scratch files. Verify both containers are gone. Keep the verified database backup and leave the live containers running.

The CLI checksums come from the official [Hindsight v1.3.3 release](https://github.com/hindsightai/hindsight/releases/tag/v1.3.3). Review new checksums when changing the CLI version. The app recipe pins the upstream v1.3.3 source commit, and the database image is pinned separately.

### User toolchains and versionless packages

`templates/packages.json` inventories user npm globals across installed Node runtimes, mise tool identities, Python user-site and user-owned mise distributions, requested packages, uv tools, Cargo crates, Rust components/targets, and Go command package paths. Package versions and duplicate runtime installations are omitted; restoration resolves current releases. Configured runtime selectors are preserved separately: Node `24.22.2`, Python `3.12.13`, and the remaining selectors in the mise template. The rustup default version/profile is preserved with the destination host target. Inactive mise tools install without changing global defaults. uv becomes a global mise tool instead of restoring its old standalone binary/installation receipt.

```bash
python3 scripts/dotfiles.py install --values /private/path/values.json
./scripts/tools.sh install --dry-run
./scripts/tools.sh install
./bootstrap.sh install --with-dotfiles --with-user-tools --with-hindsight --dry-run
```

Run as the destination user; no sudo or system Python writes. Python distributions restore through `uv pip --target` into the corresponding user site or `uv pip` into an explicitly resolved, user-owned mise interpreter; requested ruff/sqlfluff/yamllint commands use isolated `uv tool` environments, replacing their old exposed command wrappers when present. npm globals stay in the resolved, user-owned Node prefix; uv/Cargo/Rustup/Go destinations are restricted to the user account rather than inherited system prefixes. Cargo registry tools use `cargo install --locked`; release-built Go packages use `go install` with `@latest`. Local/development Go builds require their original source and explicit manual rebuilds, not guessed remote package installs. Local/direct Python sources are inventoried separately and require their original source installs; they are never silently replaced by similarly named PyPI packages. Retired Pi packages are fully inventoried but skipped unless `--include-retired-pi` is explicitly used. Review conflicting legacy Pi CLI packages before opting in.

Shell/profile, Cargo environment and rustup settings are templated. Non-secret npm scope/registry and script settings live in the package manifest; `.npmrc` tokens are excluded, so authenticate separately for private registries. Go telemetry, uv installation receipts, caches and compiled toolchains are excluded. The restored mise config intentionally drops blanket `/` trust; the installer trusts only the rendered user config, never all project configurations. Existing live trust settings are not changed by capture. Review templates before rendering.

To refresh package names intentionally, run `python3 scripts/packages.py snapshot` and review the diff. This does not refresh credentials or copy package payloads. The mise installer preserves an existing binary; fresh Linux amd64/arm64 installs use checksums from the official [mise v2026.5.0 release](https://github.com/jdx/mise/releases/tag/v2026.5.0).

### Herdr and Alacritty

```bash
./scripts/herdr.sh install --dry-run
./scripts/alacritty.sh install --dry-run
./bootstrap.sh install --with-dotfiles --with-user-tools --with-terminals --dry-run
```

Remove `--dry-run` only after reviewing rendered configuration. Herdr fresh installs use checksum-pinned upstream `0.8.2`; existing binaries are preserved even when mise's directory name is stale; `update` replaces the user launcher with the pinned binary without following an old mise symlink. The installer enables its user unit for login and starts it without restarting an active server. `--no-start`, `--no-plugins` and read-only `check` are available. Existing sessions and workspaces are untouched. An active herdr server picks up an updated binary on its next deliberate restart.

Herdr theme, keybindings, terminal/remote preferences and user unit are captured. The complete plugin registry is archived as `~/.config/herdr/restore/plugins.json`, not replayed as stale live registry paths. The installer preserves present plugins and restores missing GitHub plugins at their recorded source commit using herdr's native installer. Local DRPer integration requires its source checkout; missing source is reported rather than downloaded from a guessed location. Retired `pi-herd` is archived but not installed or changed. Plugin build dependencies (Rust, Bun/Node, etc.) must be available; use user-tools restoration first. Logs, session history, locks, release-note caches and installed plugin payloads are excluded. Plugin code stays in its original repositories.

The captured Codex integration v8 registers Herdr's `SessionStart` hook in `~/.codex/hooks.json` alongside the three Hindsight hooks. Rendering restores that registration and the exact managed `~/.codex/herdr-agent-state.sh`, with manifest hashes and file modes; the snapshot fixed-file allowlist retains the script on future captures. Start a new Codex session inside Herdr to trigger `SessionStart`. This sync captures configuration only; it changes no live home files, Codex trust configuration or policies, installer behavior, or binaries.

Alacritty always compiles the captured `0.18.0-dev` source revision `f99dc71708d31d5c32d4b3fa611f9a87bf22657e`, rather than substituting a stable release. Install and update never reuse an existing binary; the build must report `alacritty 0.18.0-dev (f99dc717)` before installation. It installs into `~/.local/bin`, with user terminfo, icon, manuals, shell completions and the verified DepartureMono Nerd Font asset used on this machine. The rendered desktop launcher targets that user binary. Font size, theme imports, keyboard/mouse bindings, OSC52 and other terminal preferences remain configured. The existing source checkout and `/usr/local/bin/alacritty` are not modified. Rust/Cargo are prerequisites; `--no-deps` skips the apt build dependencies and `check` validates configuration without compiling or opening a window. Zsh users should include `~/.zsh_functions` in their `fpath` to use the installed completion.

Pinned sources: [herdr release](https://github.com/herdrdev/herdr/releases/tag/v0.8.2), [Alacritty source](https://github.com/alacritty/alacritty/tree/f99dc71708d31d5c32d4b3fa611f9a87bf22657e), [Nerd Fonts release](https://github.com/ryanoasis/nerd-fonts/releases/tag/v3.4.0).

### Network services

`scripts/easyllama.sh install|update|uninstall|check` latches the native EasyLlama Docker stack at `EASYLLAMA_ROOT`. Use `--with-easyllama` or `--only easyllama` in bootstrap; Hindsight and 9router select it automatically for install/update. The supervisor adopts a running orchestrator without model reload; native `run.sh` owns stack creation and shutdown. The latch does not enforce source or image pins.

Dotfiles captures `config.json`, mode profiles and chat templates under `root/home/user/.config/easyllama/native/`. Rendering restores them to `~/.config/easyllama/native/`; it does not overwrite the live checkout. The active profile is `config/config.qwen.yml`, with one queued chat slot and a 1,048,576-token backend window. Bonsai remains an alternate profile. Credentials remain private renderer values.

`--kv-unified` shares one KV pool across slots, and prior concurrent requests exhausted it. The profile sets `--parallel 1`, so one chat request executes at a time with the full 262144-token context. `concurrencyLimit: 16` bounds llama-swap admission to 16 outstanding chat requests, including active and queued requests. Admitted requests wait for the single backend slot; requests beyond the admission cap receive HTTP 429. GPU embeddings and reranking remain concurrent.

For a replacement host, check out the source commit recorded in rendered `~/.config/easyllama/deployment.json`, then copy the rendered native files into `EASYLLAMA_ROOT` before starting the stack. Keep the existing model/cache directory layout. Model paths pin Hugging Face snapshots, so transfer those cached weights or download the exact snapshots before startup. The receipt records the four running containers' immutable image IDs and resource limits. Transfer locally built images with `docker save` and `docker load`, and verify the loaded IDs against the receipt. These images are not assumed to exist in a public registry. Native lifecycle commands remain `run.sh start|stop|restart`.

`scripts/router.sh` and `scripts/tailscale.sh` expose the same lifecycle actions as other components; bootstrap selects them with `--with-network` or `--only tailscale,router`. The Compose definition runs a locally built image (`9router:local`), 2 CPUs, 4 GiB `/dev/shm` and the existing `~/.9router` data. Its backend is loopback-only `127.0.0.1:20128`; host Tailscale socket/binary mounts are removed and internal publication is set to `false`.

`scripts/router.py build` downloads the immutable source revision in `scripts/router-build.json` and checks its archive SHA-256. The pin uses the `loopyd/9router-custom` merge of upstream v0.6.3, which keeps the function-tool behavior from PR #4396. The build uses `scripts/9router.Dockerfile` and tags the result `9router:<tag>` and `9router:local`. Install and update use the pin unless you pass `--tag TAG` to select a release from the fork. Use `--force` to rebuild. Reuse requires a matching image and build receipt. The tag, revision, archive digest, image ID, Dockerfile hash and timestamp are recorded in `~/.local/state/9router/build.json`. When both units are starting, 9router waits for EasyLlama to pass its proxy health check. 9router can still start independently for its other providers. Hindsight requires EasyLlama and starts after PostgreSQL and 9router are ready. The 9router unit adopts a running managed container or reconciles a stopped or absent container through Compose. Retain a consistent private SQLite backup before `bash scripts/router.sh update`. Unlike that direct command, `bootstrap.sh update --only router` also selects Docker/NVIDIA, Tailscale and EasyLlama updates.

Tailscale runs as the native root daemon on `koija.tailc28ab1.ts.net` with `tag:ssh`. `svc:ninerouter` / `tag:ninerouter` serves private HTTPS 443 to `127.0.0.1:20128`, and the dedicated Hindsight dashboard endpoint `https://hindsight.tailc28ab1.ts.net` proxies `127.0.0.1:9999` via native `svc:hindsight` / `tag:hindsight`. Use `https://ninerouter.tailc28ab1.ts.net/v1` as the API base, with DNS resolving to the captured Service VIPs. Only the stable native node is manually approved; no Funnel or userspace app node is used. The API and database are not published; the dashboard access key remains required. Startup uses native Serve without API credentials; ACLs and `autoApprovers` are unchanged. Clients 1.94 and newer use Service routes by default; older Linux clients need individually reviewed `accept-routes`.

The baseline gateway uses user `9router.service`; its old GUI autostart is disabled and `9router-local` starts that unit. Native npm 9router is no longer a restoration prerequisite. Router identity and configuration bundles remain private; Git contains placeholders. Preserve skills and private keys in place; Tailscale capture includes non-secret configuration, never daemon identity or key exports. The public `services` map in captured `network.json` records both Service definitions/tags, VIPs, backends and the approved stable native node ID. Git captures non-secret operator metadata; credentials remain private and use placeholders. Restoring metadata does not grant external API permission, provision or approve a host.

Startup bounds each readiness wait (up to 180 seconds per attempt) with `Wants`/`After` ordering, so unavailable prerequisites fail the consumer's own startup and trigger its retry policy; `PartOf` preserves explicit stop/restart propagation, and an intentional stop remains stopped until explicitly started. See `.github/context/PROJECT/network-services.md` for operational history, verification reports and recovery boundaries.

## Security

See [SECURITY.md](SECURITY.md) for credential protection and pre-commit hook policy.
