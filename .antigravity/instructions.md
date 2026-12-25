# Project: ANITAVPN (`asyralzibala-commits/v2rayN`)

## 1. Core Stack & Repository Setup
- **Overview:** Public fork of [`2dust/v2rayN`](https://github.com/2dust/v2rayN) used to maintain and distribute **Anita VPN** desktop releases (`Anita VPN v2.x.x`).
- **Remotes:**
  - `origin` → `https://github.com/asyralzibala-commits/v2rayN.git` (default branch `master`, **public**).
  - `upstream` → `https://github.com/2dust/v2rayN.git`.
- **Framework & SDK:** `.NET 10` (`net10.0`, Windows WPF targets `net10.0-windows10.0.19041.0`; `global.json` configures `Microsoft.Testing.Platform`).
- **Solutions:** `v2rayN/v2rayN.sln` and `v2rayN/v2rayN.slnx`.
- **Language & Tone:** Communicate concisely in **Persian (Farsi)** by default, or match the user's language if they write in English.

> [!NOTE]
> As of the initial multi-device Antigravity setup, `origin/master` is based on unmodified upstream `v2rayN 7.25.5` (`f5747bb3`, 271 commits behind `upstream/master`), while GitHub Releases (`v2.3.0`–`v2.6.0`) host built **Anita VPN** binaries (e.g. `AnitaVPN_Portable_v2.6.0.zip`, `AnitaVPN_Setup_v2.6.0.exe`). Any custom Anita VPN source changes should be committed and pushed to `origin/master` from the original build machine so every device builds from the same source tree.

## 2. Key Modules (`v2rayN/`)
- `v2rayN/ServiceLib/` — Shared core library (`Handler/`, `Manager/`, `Models/`, `Services/`, `ViewModels/`, `Resx/` localization, `Common/`, `Helper/`, `Sample/`).
- `v2rayN/v2rayN/` — Windows WPF desktop client (`Views/`, `ViewModels/`, `Converters/`, `Resources/`).
- `v2rayN/v2rayN.Desktop/` — Cross-platform Avalonia UI client for Windows, Linux, and macOS (`Views/`, `ViewModels/`, `Assets/`).
- `v2rayN/AmazTool/` — Update/restart helper tool.
- `v2rayN/GlobalHotKeys/` — Cross-platform global hotkey library.
- `v2rayN/ServiceLib.Tests/` — Unit test project (`TUnit` / `Microsoft.Testing.Platform`).
- `v2rayN/ServiceLib.UdpTest/` — UDP testing utility.
- `v2rayN/Directory.Build.props` & `v2rayN/Directory.Packages.props` — Version (`7.25.5` at setup), target framework, and central NuGet package versions.

## 3. Packaging & GitHub Actions Workflows (`.github/workflows/`)
- `test.yml` — Runs `dotnet test --project ./v2rayN/ServiceLib.Tests -c Release` on `ubuntu-latest` with `.NET 10.x`.
- `build-all.yml` — Manual `workflow_dispatch` trigger that dispatches `build-windows.yml`, `build-windows-desktop.yml`, `build-windows-x86.yml`, `build-linux.yml`, and `build-osx.yml`.
- `package-zip.yml`, `upload-sign.yml`, `pub-key.yml`, `winget-publish.yml` — Packaging and release signing/publishing workflows.
- Top-level packaging scripts: `package-debian*.sh`, `package-rhel*.sh`, `package-osx.sh`.
- **Secrets (never commit values):** Any release signing keys (e.g., `GPG_PRIVATE_KEY`) live only in GitHub Actions Secrets.

## 4. Development, Upstream Sync & Multi-Device Rules
- **Multi-Device & Multi-Agent Git Sync (MANDATORY):**
  - **Pull before starting:** Run `git fetch origin && git status`, then `git pull --rebase origin master` when clean and behind `origin/master`. Warn the user before overwriting if uncommitted local changes conflict with remote commits.
  - **Push upon finishing:** Verify changes/tests (locally if `.NET 10 SDK` is installed, or via GitHub Actions), commit, and `git push origin master` (or push the active feature branch if working concurrently) so every device and Antigravity instance stays up to date.
  - **Keep instructions synced in Git:** Update `AGENTS.md`, `.antigravity/instructions.md`, and `.agents/skills/anitavpn-ops/SKILL.md` together whenever project rules, customizations, or workflows change.
- **Syncing with upstream `2dust/v2rayN`:**
  - Verify `upstream` remote exists (`git remote add upstream https://github.com/2dust/v2rayN.git` if missing).
  - Run `git fetch upstream` and review changes (`git log --oneline origin/master..upstream/master`).
  - Merge or rebase on a branch first when upstream has major changes (e.g., jumping major versions), resolve conflicts while preserving ANITAVPN customizations, and avoid destructive force-pushes to `master`.
- **Public repo hygiene:** Never commit personal subscription links, proxy configs, API keys, tokens, or signing keys.
