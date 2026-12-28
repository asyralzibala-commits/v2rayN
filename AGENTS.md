# AGENTS.md — ANITAVPN (`v2rayN` fork)

Device-agnostic repository instructions for Antigravity and compatible coding agents across all machines and accounts.

## 1. Instant Onboarding (Silent Bootstrap)
- First, sync with remote Git state: run `git fetch origin && git status`. If the working tree is clean and behind `origin/master`, run `git pull --rebase origin master`.
- Ensure the upstream remote exists: check `git remote -v`, and if missing, add it with `git remote add upstream https://github.com/2dust/v2rayN.git`.
- Read `.antigravity/instructions.md` and run `git log -n 8 --oneline` before proposing changes.
- Also load `.agents/skills/anitavpn-ops/SKILL.md` for full operational and upstream-sync commands.
- Do **not** ask the user to re-explain the repository, fork setup, or multi-device workflow.

## 2. Language & Workflow
- Communicate concisely in **Persian (Farsi)** by default (or match the user's language if they write in English).
- For non-trivial new features, ask **2–4 short clarifying questions** first. Small, clear bug fixes can be fixed directly.

## 3. Multi-Device Always-Synced Rule (MANDATORY)
- **Start of every session:** Always pull the latest `origin/master` (`git fetch origin && git status`, then `git pull --rebase origin master` when clean and behind) so no device works on stale code. If uncommitted local changes conflict with remote commits, warn the user before overwriting anything.
- **End of every task:** Verify changes/builds as applicable (locally when `.NET 10 SDK` is available, or via GitHub Actions), commit, and push to GitHub (`git push origin master`, or push the active feature branch if working concurrently on separate features) so every device and Antigravity instance stays in sync. Never leave completed work unpushed locally.
- **Keep rules & skills synced in Git:** Whenever project rules, ops workflows, or architecture invariants change, update `AGENTS.md`, `.antigravity/instructions.md`, and `.agents/skills/anitavpn-ops/SKILL.md` together and push them to GitHub.
- **Public repository safety:** This repository is **public**. Never commit secrets, signing keys, tokens, personal configs, or private credentials.

## 4. Fork, Upstream Sync & Build Stack
- **Fork (`origin`):** `asyralzibala-commits/v2rayN` (public repo, default branch `master`).
- **Upstream (`upstream`):** `2dust/v2rayN` (`https://github.com/2dust/v2rayN.git`).
- **Upstream sync workflow:** Run `git fetch upstream`, inspect incoming commits (`git log --oneline origin/master..upstream/master`), and merge or rebase carefully while preserving any ANITAVPN customizations and release workflows.
- **Stack:** `.NET 10` (`net10.0` / `net10.0-windows10.0.19041.0`), solution `v2rayN/v2rayN.sln` (`v2rayN/v2rayN.slnx`):
  - `v2rayN/ServiceLib` — shared core service library (Xray/sing-box handlers, subscriptions, routing, ViewModels, `Resx` localization).
  - `v2rayN/v2rayN` — Windows WPF UI client.
  - `v2rayN/v2rayN.Desktop` — cross-platform Avalonia UI client (Windows/Linux/macOS).
  - `v2rayN/AmazTool`, `v2rayN/GlobalHotKeys`, `v2rayN/ServiceLib.Tests`, `v2rayN/ServiceLib.UdpTest`.
- **Anita VPN Skin (`anita-ui/`, Material 3 Expressive UI + PattN Engine):**
  - Single source of truth for app version: `anita-ui/VERSION` (read by `anita-ui/core/version.py` and `.github/workflows/build-anita-windows.yml`, which also passes `/DAppVersion` to `installer.iss`).
  - Python + CustomTkinter desktop wrapper/skin (`anita-ui/main.py`, `anita-ui/ui/` view/theme/widget modules: `theme.py`, `widgets.py`, `simple_view.py`, `servers_subs_mixin.py`, `settings_tools_mixin.py`, plus `anita-ui/core/` including `version.py`, `downloader.py`, `self_update.py`, `updater.py`, `shapes.py`, and `anita-ui/assets/`).
  - Underlying engine & component auto-updater switched from `2dust/v2rayN` to [`patterniha/PattN`](https://github.com/patterniha/PattN) (`8.0.6-P51`), bundled under `patten/` (`PattN.exe`, `xray.exe`, `sing-box.exe`, `aether.exe`, `mihomo.exe`, `geoip.dat`, `geosite.dat`).
  - Tests: `PYTHONPATH=anita-ui python -m unittest discover -s anita-ui/tests -v`.
  - Windows CI & packaging: `.github/workflows/build-anita-windows.yml` builds `AnitaVPN_Portable_v<VERSION>.zip` and `AnitaVPN_Setup_v<VERSION>.exe` (PyInstaller + Inno Setup + bundled `PattN-windows-64.zip`).
- **Verification & Releases:**
  - .NET tests: `dotnet test --project ./v2rayN/ServiceLib.Tests -c Release` (requires `.NET 10 SDK`; also runs automatically in `.github/workflows/test.yml`).
  - Anita VPN Windows releases: `.github/workflows/build-anita-windows.yml` (manual `publish_release` option publishes `Anita VPN v3.x.x`).
  - Legacy upstream C# builds: `.github/workflows/build-all.yml` and `package-*.sh`. Current target/release: defined in `anita-ui/VERSION` (currently `v3.2.1`, Material 3 Expressive UI + PattN Engine).
