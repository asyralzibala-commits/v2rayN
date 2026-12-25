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
   - **SDK:** `.NET 10 SDK` (`net10.0`; Windows WPF requires Windows SDK `net10.0-windows10.0.19041.0`).
   - **Tests:**
     ```bash
     dotnet test --project ./v2rayN/ServiceLib.Tests -c Release
     ```
     (If `.NET 10 SDK` is not installed locally, rely on `.github/workflows/test.yml` after pushing.)
   - **CI / Release Builds:**
     - `.github/workflows/build-all.yml` dispatches platform builds (`build-windows.yml`, `build-windows-desktop.yml`, `build-windows-x86.yml`, `build-linux.yml`, `build-osx.yml`).
     - GitHub Releases are published as `Anita VPN v2.x.x` (latest at setup: `v2.6.0`).
     - Packaging scripts for Linux/macOS live at the repo root (`package-debian*.sh`, `package-rhel*.sh`, `package-osx.sh`).
