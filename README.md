# Enable Chrome AI ✨

Originally researched and scripted by [lcandy2](https://twitter.com/vanillaCitron); updated to support modern Chrome (`VariationsSeedV2` / Chrome 159+).

[![Twitter](https://img.shields.io/twitter/follow/vanillaCitron)](https://twitter.com/vanillaCitron)


English | [中文](README.zh.md)

Enable Gemini in Chrome (Ask Gemini / Glic), AI Powered History search, and DevTools AI Innovations in Google Chrome—without cleaning data or reinstalling.

<img width="512" alt="Google Chrome Gemini in Chrome" src="https://github.com/user-attachments/assets/a88c56a7-f20b-432a-926c-0184194225b4" />

Tiny Python helper that enables Chrome's built-in AI features by patching your local Chrome regional state (`VariationsSeedV2`, `Local State`, and profile `Preferences`)—no browser flags required.

## ✅ Requirements
- Python `3.13+` (see `.python-version` / `pyproject.toml`)
- Google Chrome installed (Stable/Canary/Dev/Beta)

## ⚡️ Quick Start (uv)
1. Install uv (once):
   - Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
   - macOS & Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - See [uv installation docs](https://docs.astral.sh/uv/getting-started/installation/) for more options.
2. Install deps (creates venv automatically): `uv sync`.
3. Run the script: `uv run main.py`.
4. Chrome will close while patching; after it restarts, press Enter to finish.

Optional flags:
- `uv run main.py --dry-run` — Inspect current Chrome seed/profile status without closing Chrome or modifying files.
- `uv run main.py --country us` — Specify a 2-letter ISO country code (default: `us`).
- `uv run main.py --no-restart --no-pause` — Skip auto-restarting Chrome or waiting for Enter.

## ⚡️ Quick Start (pip)
1. Create and activate a venv.
2. Install deps: `python -m pip install psutil zstandard`.
3. Run: `python main.py`.

## 🔧 What Happens
- Finds Chrome user data for Stable/Canary/Dev/Beta on Windows, macOS, and Linux.
- Gracefully quits Chrome (falling back to force-kill only if needed) so files aren't locked or overwritten on exit.
- Creates `.bak` backups before modifying any file and writes updates atomically.
- **Patches `VariationsSeedV2` & `VariationsSafeSeedV2`** (required for modern Chrome 140+/159+): decompresses the Zstandard-encoded `StoredSeedInfo` protobuf, sets `session_country_code` (field 6) and `permanent_country_code` (field 7) to `"us"` while keeping the seed payload and ECDSA signature untouched, and re-compresses with round-trip verification.
- **Patches `Local State`**: sets `is_glic_eligible` to `true` across all profiles (`profile.info_cache.*`), sets `variations_country` to `"us"`, and sets `variations_permanent_consistency_country` to `["<version>", "us"]`.
- **Patches `<Profile>/Preferences`**: resets `glic.previously_not_allowed` from `true` to `false` across all profiles.
- Restarts any Chrome builds that were running before the patch.

## ⚠️ Caveats / Known Limitations
- **Proxy routing matters (to prevent reverting)**: Chrome fetches its variations seed from `clientservices.googleapis.com`. Make sure `clientservices.googleapis.com` is routed through a supported region (e.g., US) rather than direct/restricted IPs, otherwise Chrome will write the restricted country code back into `VariationsSeedV2` on a future seed refresh.
- The script expects `User Data/Local State` to exist; if it's missing, launch Chrome once to generate it.
- Chrome restart only happens if the main browser executable path can be detected from running processes.

## 🛟 Notes
- The script creates `.bak` backups next to each modified file; back up `User Data` if you want an extra safety net.
- Run as the same OS user who owns the Chrome profile to ensure write access.
- Not affiliated with Google—use at your own risk.

## 📜 License
Please credit the original project ([lcandy2/enable-chrome-ai](https://github.com/lcandy2/enable-chrome-ai)) when reposting or creating derivative works.

## 🙏 Acknowledgments
- [lcandy2/enable-chrome-ai](https://github.com/lcandy2/enable-chrome-ai)
- [show-copilot](https://github.com/hzkaai/show-copilot)
