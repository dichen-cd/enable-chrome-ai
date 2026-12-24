import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import psutil
import zstandard

TARGET_COUNTRY = "us"
SEED_FILES = ("VariationsSeedV2", "VariationsSafeSeedV2")
# StoredSeedInfo protobuf field numbers (components/variations/proto/stored_seed_info.proto):
#   field 1: data (compressed seed payload, covered by ECDSA signature)
#   field 2: signature
#   field 6: session_country_code (not covered by signature)
#   field 7: permanent_country_code (not covered by signature)
COUNTRY_PROTO_FIELDS = (6, 7)


def get_version_and_user_data_path():
    os_and_user_data_paths = {
        "win32": {
            "stable": "~/AppData/Local/Google/Chrome/User Data",
            "canary": "~/AppData/Local/Google/Chrome SxS/User Data",
            "dev": "~/AppData/Local/Google/Chrome Dev/User Data",
            "beta": "~/AppData/Local/Google/Chrome Beta/User Data",
        },
        "linux": {
            "stable": "~/.config/google-chrome",
            "canary": "~/.config/google-chrome-canary",
            "dev": "~/.config/google-chrome-unstable",
            "beta": "~/.config/google-chrome-beta",
        },
        "darwin": {
            "stable": "~/Library/Application Support/Google/Chrome",
            "canary": "~/Library/Application Support/Google/Chrome Canary",
            "dev": "~/Library/Application Support/Google/Chrome Dev",
            "beta": "~/Library/Application Support/Google/Chrome Beta",
        },
    }

    for platform, version_and_user_data_path in os_and_user_data_paths.items():
        if sys.platform.startswith(platform):
            available = {}
            for version, user_data_path in version_and_user_data_path.items():
                expanded = os.path.abspath(os.path.expanduser(user_data_path))
                if os.path.exists(expanded):
                    available[version] = expanded
            return available

    raise RuntimeError(f"Unsupported platform {sys.platform}")


def _find_chrome_processes():
    """Return (all_chrome_procs, main_executables) currently running."""
    all_procs = []
    main_exes = set()

    for proc in psutil.process_iter(["name", "exe"]):
        try:
            name = proc.info.get("name") or ""
            exe = proc.info.get("exe") or ""
            if sys.platform == "darwin":
                if not name.startswith("Google Chrome"):
                    continue
                all_procs.append(proc)
                # Record only the top-level browser binary, not Helper/Crashpad processes
                if (
                    "Helper" not in name
                    and "Crashpad" not in name
                    and exe.endswith(f"/Contents/MacOS/{name}")
                ):
                    main_exes.add(exe)
            elif sys.platform.startswith("win"):
                if os.path.splitext(name)[0].lower() != "chrome":
                    continue
                all_procs.append(proc)
                if exe:
                    main_exes.add(exe)
            else:
                base_name = os.path.splitext(name)[0]
                if base_name not in ("chrome", "google-chrome"):
                    continue
                all_procs.append(proc)
                if exe:
                    main_exes.add(exe)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    return all_procs, main_exes


def shutdown_chrome(timeout=8.0):
    """Gracefully quit Chrome first to avoid crash streaks, falling back to kill."""
    procs, main_exes = _find_chrome_processes()
    if not procs:
        return set()

    # 1. Try graceful quit on macOS via AppleScript so Chrome records exited_cleanly=true
    if sys.platform == "darwin":
        app_names = {os.path.basename(exe) for exe in main_exes}
        for app_name in app_names:
            subprocess.run(
                ["osascript", "-e", f'tell application "{app_name}" to quit'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
    else:
        for proc in procs:
            try:
                proc.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

    # 2. Wait for all Chrome processes to exit cleanly
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        remaining, _ = _find_chrome_processes()
        if not remaining:
            return main_exes
        time.sleep(0.25)

    # 3. Fallback: terminate / kill any lingering processes
    remaining, _ = _find_chrome_processes()
    for proc in remaining:
        try:
            proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    psutil.wait_procs(remaining, timeout=3.0)
    return main_exes


def backup_file(path):
    bak_path = path + ".bak"
    shutil.copy2(path, bak_path)
    return bak_path


def atomic_write_bytes(path, content):
    dir_name = os.path.dirname(path)
    fd, tmp_path = tempfile.mkstemp(prefix=".patch_", dir=dir_name)
    try:
        with os.fdopen(fd, "wb") as fp:
            fp.write(content)
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def atomic_write_json(path, data):
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    atomic_write_bytes(path, encoded)


def get_last_version(user_data_path):
    last_version_file = os.path.join(user_data_path, "Last Version")
    if not os.path.exists(last_version_file):
        return None
    with open(last_version_file, "r", encoding="utf-8") as fp:
        return fp.read().strip()


def _encode_varint(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            break
    return bytes(out)


def _zstd_decompress(raw):
    dctx = zstandard.ZstdDecompressor()
    with dctx.stream_reader(io.BytesIO(raw)) as reader:
        return reader.read()


def _zstd_compress(data):
    cctx = zstandard.ZstdCompressor()
    return cctx.compress(data)


def patch_stored_seed_proto(buf, target_country=TARGET_COUNTRY):
    """Replace session_country_code (field 6) & permanent_country_code (field 7) in StoredSeedInfo.

    Field 1 (seed payload) and field 2 (ECDSA signature) are preserved byte-for-byte.
    """
    target_bytes = target_country.encode("ascii")
    i = 0
    n = len(buf)
    out = bytearray()
    changes = []

    while i < n:
        start = i
        shift = 0
        key = 0
        while True:
            b = buf[i]
            i += 1
            key |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        fnum = key >> 3
        wtype = key & 7

        if wtype == 0:  # varint
            while True:
                b = buf[i]
                i += 1
                if not (b & 0x80):
                    break
            out.extend(buf[start:i])
        elif wtype == 2:  # length-delimited
            shift = 0
            length = 0
            while True:
                b = buf[i]
                i += 1
                length |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            val = buf[i : i + length]
            i += length
            if fnum in COUNTRY_PROTO_FIELDS:
                changes.append((fnum, val, target_bytes))
                out.extend(_encode_varint(key))
                out.extend(_encode_varint(len(target_bytes)))
                out.extend(target_bytes)
            else:
                out.extend(buf[start:i])
        elif wtype == 1:  # 64-bit
            i += 8
            out.extend(buf[start:i])
        elif wtype == 5:  # 32-bit
            i += 4
            out.extend(buf[start:i])
        else:
            raise ValueError(f"Unsupported protobuf wire type {wtype} at offset {i}")

    return bytes(out), changes


def patch_variations_seeds(user_data_path, country=TARGET_COUNTRY, dry_run=False):
    """Patch Zstd-compressed VariationsSeedV2 / VariationsSafeSeedV2 used by modern Chrome (140+/159+)."""
    for filename in SEED_FILES:
        seed_path = os.path.join(user_data_path, filename)
        if not os.path.exists(seed_path):
            continue

        with open(seed_path, "rb") as fp:
            raw = fp.read()

        try:
            decompressed = _zstd_decompress(raw)
            patched, changes = patch_stored_seed_proto(decompressed, country)
        except Exception as exc:
            print(f"Warning: failed to parse {filename}: {exc}")
            continue

        needs_write = any(old != new for _, old, new in changes)
        if not needs_write:
            print(f"OK {filename}: country fields already '{country}'")
            continue

        for fnum, old, new in changes:
            if old != new:
                print(f"  {filename} field {fnum}: {old.decode('ascii', 'replace')!r} -> {new.decode('ascii')!r}")

        if dry_run:
            print(f"[dry-run] Would patch {filename}")
            continue

        bak_path = backup_file(seed_path)
        recompressed = _zstd_compress(patched)
        if _zstd_decompress(recompressed) != patched:
            raise RuntimeError(f"Round-trip zstd verification failed for {filename}")
        atomic_write_bytes(seed_path, recompressed)
        print(f"Patched {filename} (backup: {os.path.basename(bak_path)})")


def set_all_is_glic_eligible(obj):
    """Recursively find and set all existing is_glic_eligible keys to True."""
    modified = False
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "is_glic_eligible" and value is not True:
                obj[key] = True
                modified = True
            elif isinstance(value, (dict, list)):
                if set_all_is_glic_eligible(value):
                    modified = True
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                if set_all_is_glic_eligible(item):
                    modified = True
    return modified


def patch_local_state(user_data_path, last_version, country=TARGET_COUNTRY, dry_run=False):
    local_state_file = os.path.join(user_data_path, "Local State")
    if not os.path.exists(local_state_file):
        print("Failed to patch Local State. File not found:", local_state_file)
        return []

    with open(local_state_file, "r", encoding="utf-8") as fp:
        local_state = json.load(fp)

    modified = False

    # 1. Set all existing is_glic_eligible to True (recursive)
    if set_all_is_glic_eligible(local_state):
        modified = True
        print("  Local State: updated existing is_glic_eligible -> True")

    # 2. Ensure every profile in profile.info_cache has is_glic_eligible = True
    info_cache = local_state.get("profile", {}).get("info_cache", {})
    profile_names = []
    if isinstance(info_cache, dict):
        for prof_name, info in info_cache.items():
            profile_names.append(prof_name)
            if isinstance(info, dict) and info.get("is_glic_eligible") is not True:
                info["is_glic_eligible"] = True
                modified = True
                print(f"  Local State: set profile.info_cache.{prof_name}.is_glic_eligible -> True")

    # 3. Set variations_country to target country (root level, legacy/compat)
    if local_state.get("variations_country") != country:
        print(f"  Local State: variations_country {local_state.get('variations_country')!r} -> {country!r}")
        local_state["variations_country"] = country
        modified = True

    # 4. Set variations_permanent_consistency_country[0] to last_version, [1] to target country
    vpcc = local_state.get("variations_permanent_consistency_country")
    if isinstance(vpcc, list) and len(vpcc) >= 2:
        if vpcc[0] != last_version or vpcc[1] != country:
            print(f"  Local State: variations_permanent_consistency_country {vpcc!r} -> {[last_version, country]!r}")
            vpcc[0] = last_version
            vpcc[1] = country
            modified = True

    if modified:
        if dry_run:
            print("[dry-run] Would patch Local State")
        else:
            bak_path = backup_file(local_state_file)
            atomic_write_json(local_state_file, local_state)
            print(f"Patched Local State (backup: {os.path.basename(bak_path)})")
    else:
        print("OK Local State: no changes needed")

    return profile_names


def patch_profile_preferences(user_data_path, profile_names, dry_run=False):
    """Reset glic.previously_not_allowed = False in each profile's Preferences."""
    candidates = list(dict.fromkeys(["Default", *profile_names]))
    for prof_name in candidates:
        pref_path = os.path.join(user_data_path, prof_name, "Preferences")
        if not os.path.exists(pref_path):
            continue

        try:
            with open(pref_path, "r", encoding="utf-8") as fp:
                prefs = json.load(fp)
        except Exception as exc:
            print(f"Warning: failed to read {prof_name}/Preferences: {exc}")
            continue

        glic_pref = prefs.get("glic")
        if isinstance(glic_pref, dict) and glic_pref.get("previously_not_allowed") is True:
            print(f"  {prof_name}/Preferences: glic.previously_not_allowed True -> False")
            if dry_run:
                print(f"[dry-run] Would patch {prof_name}/Preferences")
                continue
            glic_pref["previously_not_allowed"] = False
            bak_path = backup_file(pref_path)
            atomic_write_json(pref_path, prefs)
            print(f"Patched {prof_name}/Preferences (backup: {os.path.basename(bak_path)})")
        else:
            print(f"OK {prof_name}/Preferences: no changes needed")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Enable Gemini in Chrome (Glic) by patching VariationsSeedV2, Local State, and Preferences."
    )
    parser.add_argument(
        "--country",
        default=TARGET_COUNTRY,
        help="2-letter ISO country code to patch into Chrome variations data (default: us).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect Chrome files and show what would change without closing Chrome or modifying files.",
    )
    parser.add_argument(
        "--no-restart",
        action="store_true",
        help="Do not automatically restart Chrome after patching.",
    )
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help="Exit immediately without waiting for Enter.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    country = args.country.strip().lower()
    if len(country) != 2 or not country.isalpha():
        raise ValueError(f"Invalid 2-letter country code: {args.country!r}")

    version_and_user_data_path = get_version_and_user_data_path()
    if not version_and_user_data_path:
        raise RuntimeError("No available Chrome user data path found")

    terminated_chromes = set()
    if not args.dry_run:
        terminated_chromes = shutdown_chrome()
        if terminated_chromes:
            print("Closed Chrome cleanly")

    for channel, user_data_path in version_and_user_data_path.items():
        last_version = get_last_version(user_data_path)
        if last_version is None:
            print("Failed to get version. File not found:", os.path.join(user_data_path, "Last Version"))
            continue
        print(f'\nPatching Chrome ({channel} {last_version}) "{user_data_path}"')
        patch_variations_seeds(user_data_path, country=country, dry_run=args.dry_run)
        profile_names = patch_local_state(
            user_data_path, last_version, country=country, dry_run=args.dry_run
        )
        patch_profile_preferences(user_data_path, profile_names, dry_run=args.dry_run)

    if terminated_chromes and not args.no_restart and not args.dry_run:
        print("\nRestarting Chrome...")
        for chrome_exe in sorted(terminated_chromes):
            subprocess.Popen([chrome_exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if not args.no_pause and sys.stdin.isatty():
        input("Enter to continue...")


if __name__ == "__main__":
    main()
