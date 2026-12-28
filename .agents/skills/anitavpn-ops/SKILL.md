---
name: anitavpn-ops
description: Automatic onboarding, multi-device Git sync rules, upstream v2rayN sync workflow, architecture overview, and .NET 10 build/test commands for ANITAVPN (asyralzibala-commits/v2rayN). Always load this skill at the start of any conversation working on ANITAVPN.
---
# ANITAVPN — Instant Context & Zero-Friction Ops

Whenever starting work in the `ANITAVPN` repository root (`asyralzibala-commits/v2rayN`, fork of `2dust/v2rayN`):

1. **Multi-Device Git Sync & Silent Bootstrap (MANDATORY — never ask the user to re-explain the setup):**
   - **Always pull first:** Run `git fetch origin && git status`. If clean and behind `origin/master`, run `git pull --rebase origin master` before reading or editing files. If uncommitted local changes conflict with remote commits, warn the user first.
   - Ensure `upstream` remote points to `https://github.com/2dust/v2rayN.git` (add it if missing on a new device).
   - Read `.antigravity/instructions.md` and run `git log -n 8 --oneline`.
   - Communicate concisely in **Persian (Farsi)** by default (or match the user's language if they write in English).
   - For non-trivial new features, ask 2–4 short clarifying questions first; small clear bug fixes can be fixed directly.
   - **Always push upon finishing:** Verify changes/tests, then commit and `git push origin master` (or push the active feature branch) so no finished work stays local-only.
   - **Keep agent instructions & skills synced in Git:** Update `AGENTS.md`, `.antigravity/instructions.md`, and `.agents/skills/anitavpn-ops/SKILL.md` together and push.
   - **Public repo safety:** Never commit secrets, signing keys, tokens, or personal proxy/subscription configs.

2. **Upstream Sync Workflow (`2dust/v2rayN`):**
   - Fetch latest upstream commits and tags:
     ```bash
     git fetch upstream --tags
     git rev-list --left-right --count origin/master...upstream/master
     git log --oneline origin/master..upstream/master | head -n 30
     ```
   - For small syncs or major upgrades, create a sync branch first (e.g. `git checkout -b sync/upstream-<version>`), merge/rebase `upstream/master`, preserve any ANITAVPN customizations and release workflows, verify tests/builds, and then merge back to `master` and push.
   - Never force-push `master` without explicit user confirmation.

3. **Build, Test & Release Commands:**
   - **Anita VPN Skin (`anita-ui/`, Material 3 Expressive UI + PattN Engine):**
     - Version single source of truth: `anita-ui/VERSION` (read by `core/version.py` and `.github/workflows/build-anita-windows.yml`, passed via `/DAppVersion` to `installer.iss`).
     - Structure: `anita-ui/main.py` (app shell + VPN lifecycle), `anita-ui/ui/` (`theme.py`, `widgets.py`, `simple_view.py`, `servers_subs_mixin.py`, `settings_tools_mixin.py`), and `anita-ui/core/` (including `version.py`, `downloader.py`, `self_update.py`, `updater.py`).
     - Engine source: `patterniha/PattN` (`8.0.6-P51`), bundled under `patten/` (`PattN.exe`, `xray.exe`, `sing-box.exe`, `aether.exe`, `mihomo.exe`, `geoip.dat`, `geosite.dat`).
     - Python unit tests:
       ```bash
       PYTHONPATH=anita-ui python -m unittest discover -s anita-ui/tests -v
       ```
     - Windows CI/Release build: `.github/workflows/build-anita-windows.yml` (builds `AnitaVPN_Portable_v<VERSION>.zip` & `AnitaVPN_Setup_v<VERSION>.exe`; dispatch with `publish_release=true` to publish a GitHub Release).
   - **Upstream C# Solution (`v2rayN/`):**
     - **SDK:** `.NET 10 SDK` (`net10.0`; Windows WPF requires Windows SDK `net10.0-windows10.0.19041.0`).
     - **Tests:**
       ```bash
       dotnet test --project ./v2rayN/ServiceLib.Tests -c Release
       ```
       (If `.NET 10 SDK` is not installed locally, rely on `.github/workflows/test.yml` after pushing.)
     - **Legacy CI / Release Builds:** `.github/workflows/build-all.yml` and packaging scripts (`package-debian*.sh`, `package-rhel*.sh`, `package-osx.sh`).
   - GitHub Releases are published as `Anita VPN v2.x.x` (previous: `v2.6.0`; current PattN-based build: `v2.9.0` before `v3.0.0`).
