# Enable Chrome AI ✨

原作者：[lcandy2](https://twitter.com/vanillaCitron)；本分支已升级支持新版 Chrome（`VariationsSeedV2` / Chrome 159+）。

[![Twitter](https://img.shields.io/twitter/follow/vanillaCitron)](https://twitter.com/vanillaCitron)

[English](README.md) | 中文

在 Google Chrome 中启用 Gemini in Chrome（Ask Gemini / Glic）、AI 历史搜索、DevTools AI 等内置功能——无需清除数据或重新安装。

<img width="512" alt="Google Chrome Gemini in Chrome" src="https://github.com/user-attachments/assets/a88c56a7-f20b-432a-926c-0184194225b4" />

轻量 Python 脚本，通过修补本地 Chrome 地区与资格配置（`VariationsSeedV2`、`Local State` 以及各 Profile 的 `Preferences`）启用浏览器内置 AI 功能，无需额外实验开关。

## ✅ 环境要求
- Python `3.13+`（见 `.python-version` / `pyproject.toml`）
- 已安装 Google Chrome（Stable/Canary/Dev/Beta）

## ⚡️ 快速开始（uv）
1. 安装 uv（一次性）：
   - Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
   - macOS & Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - 更多安装方式请参考 [uv 安装文档](https://docs.astral.sh/uv/getting-started/installation/)。
2. 安装依赖（自动创建虚拟环境）：`uv sync`。
3. 运行脚本：`uv run main.py`。
4. 补丁过程中 Chrome 会自动关闭并在完成后重启，根据提示按 Enter 结束。

常用可选参数：
- `uv run main.py --dry-run`：仅检查当前种子和配置文件状态，不关闭 Chrome、不修改任何文件。
- `uv run main.py --country us`：指定目标国家两位代码（默认 `us`）。
- `uv run main.py --no-restart --no-pause`：不自动重启 Chrome，且运行完直接退出。

## ⚡️ 快速开始（pip）
1. 创建并激活虚拟环境。
2. 安装依赖：`python -m pip install psutil zstandard`。
3. 运行：`python main.py`。

## 🔧 做了什么
- 自动定位 Windows / macOS / Linux 上的 Chrome Stable / Canary / Dev / Beta 用户数据目录。
- 优先优雅退出 Chrome（macOS 通过 AppleScript 退出，避免触发异常崩溃计数），超时才回退强制结束，防止文件锁或配置回写。
- 修改任何文件前都会自动生成 `.bak` 备份，并使用原子替换写入。
- **修补 `VariationsSeedV2` 与 `VariationsSafeSeedV2`**（适配 Chrome 140+/159+ 的关键）：Zstandard 解压 `StoredSeedInfo` Protobuf，仅将 `session_country_code`（field 6）和 `permanent_country_code`（field 7）修改为 `"us"`，完整保留种子正文和 ECDSA 签名不破坏校验，再重新压缩并做回读验证。
- **修补 `Local State`**：递归并将 `profile.info_cache.*` 下所有 Profile 的 `is_glic_eligible` 设为 `true`，将 `variations_country` 设为 `"us"`，将 `variations_permanent_consistency_country` 设为 `["<版本号>", "us"]`。
- **修补 `<Profile>/Preferences`**：遍历所有 Profile，将 `glic.previously_not_allowed` 从 `true` 重置为 `false`。
- 自动重启补丁前正在运行的 Chrome 主程序。

## ⚠️ 已知限制 / 注意事项
- **防止后续复发（代理规则提示）**：Chrome 会定期从 `clientservices.googleapis.com` 拉取 Variations 种子。请确保代理规则中 **`clientservices.googleapis.com` 走受支持地区（如美国）节点而非直连**，否则下次种子自动更新时国家代码可能会被重新写回受限地区。
- 脚本假设 `User Data/Local State` 已存在；若缺失请先启动一次 Chrome 生成配置。
- 只有在能从运行中的主进程取到可执行文件路径时，脚本才会自动重启 Chrome。

## 🛟 注意
- 脚本会在每个被修改文件的同目录生成 `.bak` 备份；如需更稳妥，可提前完整备份 `User Data`。
- 请使用拥有该 Chrome 配置的同一系统用户运行，确保有写入权限。
- 与 Google 无关，风险自担。

## 📜 许可
转载或基于本研究二次创作需要注明原作者项目（[lcandy2/enable-chrome-ai](https://github.com/lcandy2/enable-chrome-ai)）。

## 🙏 致谢
- [lcandy2/enable-chrome-ai](https://github.com/lcandy2/enable-chrome-ai)
- [show-copilot](https://github.com/hzkaai/show-copilot)
