"""Backend workspace actions for the interactive QAlprit Workbench UI."""

from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from glob import escape as glob_escape
from pathlib import Path
from typing import Any

import frontmatter
import yaml

from qalprit.handoff import BROKER
from qalprit.appium_manager import AppiumManager
from qalprit.config_loader import (
    DeviceProfile,
    ScreensCatalog,
    default_redact_for_env,
    load_devices,
    load_environments,
)
from qalprit.datasets import DatasetBundle, DatasetRow, load_datasets, resolve_dataset_vars
from qalprit.doctor import find_android_sdk, win_subprocess_kwargs
from qalprit.driver_factory import create_appium_driver
from qalprit.env_loader import load_env
from qalprit.error_text import friendly_error
from qalprit.inspector import extract_interactive_elements, format_inspect_output
from qalprit.report.generator import generate_batch_report, generate_reports
from qalprit.results import write_results_json
from qalprit.runner import TestRunner, installed_app_problems, normalize_screenshot_mode
from qalprit.spec_loader import TestSpec, load_flows, load_specs
from qalprit.validator import validate_project

_ALLOWED_APP_EXTS = {".apk", ".ipa", ".zip"}
_MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024
_SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _safe_slug(raw: str, default: str = "item") -> str:
    cleaned = _SLUG_RE.sub("_", (raw or "").strip()).strip("._-")
    return cleaned or default


def _read_axml_len8(buf: bytes, offset: int) -> tuple[int, int]:
    first = buf[offset]
    if first & 0x80:
        second = buf[offset + 1]
        return ((first & 0x7F) << 8) | second, offset + 2
    return first, offset + 1


def _read_axml_len16(buf: bytes, offset: int) -> tuple[int, int]:
    first = struct.unpack_from("<H", buf, offset)[0]
    if first & 0x8000:
        second = struct.unpack_from("<H", buf, offset + 2)[0]
        return ((first & 0x7FFF) << 16) | second, offset + 4
    return first, offset + 2


def _parse_android_manifest_package(data: bytes) -> str:
    """Extract the Android package ID from binary AndroidManifest.xml (AXML)."""
    if len(data) < 16 or struct.unpack_from("<H", data, 0)[0] != 0x0003:
        return ""

    pos = struct.unpack_from("<H", data, 2)[0]
    strings: list[str] = []
    while pos + 8 <= len(data):
        chunk_type, hdr_size, chunk_size = struct.unpack_from("<HHI", data, pos)
        if chunk_size < 8 or pos + chunk_size > len(data):
            break
        if chunk_type == 0x0001 and hdr_size >= 28:  # RES_STRING_POOL_TYPE
            str_count, _style_count, flags, strings_start = struct.unpack_from("<IIII", data, pos + 8)
            is_utf8 = bool(flags & 0x0100)
            offsets_base = pos + hdr_size
            pool_base = pos + strings_start
            for i in range(str_count):
                if offsets_base + (i + 1) * 4 > pos + chunk_size:
                    break
                rel_off = struct.unpack_from("<I", data, offsets_base + i * 4)[0]
                s_off = pool_base + rel_off
                if s_off >= pos + chunk_size:
                    strings.append("")
                    continue
                if is_utf8:
                    _, cur = _read_axml_len8(data, s_off)
                    byte_len, cur = _read_axml_len8(data, cur)
                    strings.append(data[cur : cur + byte_len].decode("utf-8", errors="replace"))
                else:
                    char_len, cur = _read_axml_len16(data, s_off)
                    strings.append(data[cur : cur + char_len * 2].decode("utf-16-le", errors="replace"))
        elif chunk_type == 0x0102 and hdr_size >= 16 and pos + hdr_size + 20 <= pos + chunk_size:
            name_idx = struct.unpack_from("<I", data, pos + hdr_size + 4)[0]
            attr_start, attr_size, attr_count = struct.unpack_from("<HHH", data, pos + hdr_size + 8)
            tag_name = strings[name_idx] if name_idx < len(strings) else ""
            if tag_name == "manifest" and attr_size >= 20:
                attr_pos = pos + hdr_size + attr_start
                for i in range(attr_count):
                    cur_attr = attr_pos + i * attr_size
                    if cur_attr + 20 > pos + chunk_size:
                        break
                    attr_name_idx, raw_val_idx = struct.unpack_from("<II", data, cur_attr + 4)
                    data_type, attr_data = struct.unpack_from("<BI", data, cur_attr + 15)
                    attr_name = strings[attr_name_idx] if attr_name_idx < len(strings) else ""
                    if attr_name == "package":
                        if raw_val_idx < len(strings):
                            return strings[raw_val_idx]
                        if data_type == 3 and attr_data < len(strings):
                            return strings[attr_data]
        pos += chunk_size
    return ""


def _detect_apk_package(apk_path: Path) -> str:
    """Detect Android package ID directly from APK binary manifest or aapt2/aapt."""
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            if "AndroidManifest.xml" in zf.namelist():
                pkg = _parse_android_manifest_package(zf.read("AndroidManifest.xml"))
                if pkg:
                    return pkg
    except Exception:
        pass

    candidates: list[Path] = []
    for name in ("aapt2", "aapt"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    sdk = find_android_sdk()
    if sdk is not None and (sdk / "build-tools").is_dir():
        for bt_dir in sorted((sdk / "build-tools").iterdir(), reverse=True):
            for name in ("aapt2", "aapt", "aapt2.exe", "aapt.exe"):
                cand = bt_dir / name
                if cand.is_file():
                    candidates.append(cand)

    for tool in candidates:
        try:
            proc = subprocess.run(
                [str(tool), "dump", "packagename", str(apk_path)],
                capture_output=True,
                text=True,
                timeout=8,
                **win_subprocess_kwargs(),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip().splitlines()[0].strip()
        except Exception:
            continue
    return ""


_APP_META_CACHE: dict[tuple[str, int, int], str] = {}


def _detect_ios_bundle_id(app_path: Path) -> str:
    """Extract CFBundleIdentifier from .app, .ipa, or zipped .app bundle."""
    try:
        if app_path.is_dir():
            plist_file = app_path / "Info.plist"
            if plist_file.is_file():
                data = plistlib.loads(plist_file.read_bytes())
                return str(data.get("CFBundleIdentifier") or "").strip()
            return ""
        with zipfile.ZipFile(app_path, "r") as zf:
            plists = [
                name
                for name in zf.namelist()
                if name.endswith("/Info.plist") and ".app/" in name
            ]
            if not plists:
                return ""
            # Prefer shallowest .app/Info.plist (the main bundle rather than PlugIns/Frameworks)
            plists.sort(key=lambda n: (n.count("/"), len(n)))
            data = plistlib.loads(zf.read(plists[0]))
            return str(data.get("CFBundleIdentifier") or "").strip()
    except Exception:
        return ""


def _detect_app_identifier(app_path: Path, kind: str) -> str:
    """Detect Android package ID or iOS bundle ID, caching by path/size/mtime."""
    try:
        st = app_path.stat()
        cache_key = (str(app_path.resolve()), st.st_size, st.st_mtime_ns)
    except OSError:
        cache_key = None
    if cache_key is not None and cache_key in _APP_META_CACHE:
        return _APP_META_CACHE[cache_key]

    ident = ""
    if kind == "apk":
        ident = _detect_apk_package(app_path)
    elif kind in {"ipa", "zip", "app"}:
        ident = _detect_ios_bundle_id(app_path)
    if cache_key is not None:
        _APP_META_CACHE[cache_key] = ident
    return ident


def env_for_app_file(env_cfg: Any, app_path: Path | None, platform: str) -> tuple[Any, str]:
    """Use the app id inside the chosen app file when it differs from the environment's.

    Picking an app file means "test this app". Opening the environment's app id instead installs
    one app and launches another, which Appium reports as a long "Cannot start" error.
    Returns the environment to use and a note for the run log (empty when nothing changed).
    """
    if app_path is None:
        return env_cfg, ""
    kind = "app" if app_path.is_dir() else app_path.suffix.lower().lstrip(".")
    if (kind == "apk") != (platform == "android"):
        return env_cfg, ""
    file_id = _detect_app_identifier(app_path, kind)
    field = "android_package" if platform == "android" else "ios_bundle_id"
    current = (getattr(env_cfg, field, "") or "").strip()
    if not file_id or file_id == current:
        return env_cfg, ""
    note = ""
    if current:
        note = (
            f"{app_path.name} is {file_id}, but this environment opens {current}. "
            f"Using {file_id} for this run. To make it permanent, change the app id in "
            "Settings & setup > Apps & environments."
        )
    return env_cfg.model_copy(update={field: file_id}), note


def _iter_app_entries(apps_dir: Path):
    """Yield app files and .app bundles under `apps/`, including subfolders such as `apps/android/`."""
    for entry in sorted(apps_dir.iterdir(), key=lambda p: p.name.lower()):
        if entry.name.startswith(".") or entry.is_symlink():
            continue
        ext = entry.suffix.lower()
        if entry.is_file() and ext in {".apk", ".ipa", ".zip"}:
            yield entry, ext.lstrip(".")
        elif entry.is_dir() and ext == ".app":
            yield entry, "app"
        elif entry.is_dir():
            yield from _iter_app_entries(entry)


def list_workspace_apps(project_root: Path) -> list[dict[str, Any]]:
    """List mobile binaries placed in workspace `apps/` (subfolders included)."""
    apps_dir = project_root / "apps"
    if not apps_dir.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for entry, kind in _iter_app_entries(apps_dir):
        rel = entry.relative_to(apps_dir).as_posix()
        items.append(
            {
                "name": entry.name,
                "rel_path": f"apps/{rel}",
                "kind": kind,
                "size_bytes": 0 if kind == "app" else entry.stat().st_size,
                "detected_package": _detect_app_identifier(entry, kind),
            }
        )
    return items


def list_workspace_configs(project_root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return summarized environments and devices dicts for workbench UI dropdowns."""
    envs_out: dict[str, Any] = {}
    env_path = project_root / "config" / "environments.yaml"
    if env_path.is_file():
        try:
            for name, cfg in load_environments(env_path).items():
                envs_out[name] = {
                    "android_package": cfg.android_package,
                    "ios_bundle_id": cfg.ios_bundle_id,
                    "default_timeout": cfg.default_timeout,
                    "redact_screenshots": cfg.redact_screenshots,
                }
        except Exception:
            pass

    devs_out: dict[str, Any] = {}
    dev_path = project_root / "config" / "devices.yaml"
    if dev_path.is_file():
        try:
            for name, prof in load_devices(dev_path).items():
                devs_out[name] = {
                    "platform": prof.platform,
                    "target_type": prof.target_type,
                    "device_name": prof.device_name,
                }
        except Exception:
            pass
    return envs_out, devs_out


def save_uploaded_app_stream(
    project_root: Path, filename: str, stream: Any, length: int
) -> dict[str, Any]:
    """Stream an uploaded app to `apps/` in chunks so large APK/IPA files never sit in memory."""
    if length <= 0:
        raise ValueError("Uploaded file is empty.")
    if length > _MAX_UPLOAD_BYTES:
        raise ValueError(f"Uploaded file exceeds {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")
    base_name = Path((filename or "").replace("\\", "/")).name
    if not base_name or base_name.startswith("."):
        raise ValueError("Invalid app filename.")
    ext = Path(base_name).suffix.lower()
    if ext not in _ALLOWED_APP_EXTS:
        raise ValueError(f"Unsupported app file extension '{ext}'. Upload an .apk, .ipa, or .zip.")
    safe_name = f"{_safe_slug(Path(base_name).stem, default='app')}{ext}"
    apps_dir = (project_root / "apps").resolve()
    apps_dir.mkdir(parents=True, exist_ok=True)
    dest = (apps_dir / safe_name).resolve()
    if not dest.is_relative_to(apps_dir):
        raise ValueError("Resolved upload path escapes apps/ directory.")
    tmp = dest.with_name(dest.name + ".part")
    remaining = length
    try:
        with tmp.open("wb") as fh:
            while remaining > 0:
                chunk = stream.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise ValueError("Upload ended before the whole file arrived.")
                fh.write(chunk)
                remaining -= len(chunk)
        tmp.replace(dest)
    finally:
        if tmp.exists():
            tmp.unlink()
    return {
        "ok": True,
        "name": safe_name,
        "rel_path": f"apps/{safe_name}",
        "kind": ext.lstrip("."),
        "size_bytes": length,
        "detected_package": _detect_app_identifier(dest, ext.lstrip(".")),
    }


def save_uploaded_app(project_root: Path, filename: str, raw_bytes: bytes) -> dict[str, Any]:
    """Validate and save an uploaded APK/IPA/ZIP binary inside `apps/`."""
    if len(raw_bytes) == 0:
        raise ValueError("Uploaded file is empty.")
    if len(raw_bytes) > _MAX_UPLOAD_BYTES:
        raise ValueError(f"Uploaded file exceeds {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")

    base_name = Path((filename or "").replace("\\", "/")).name
    if not base_name or base_name.startswith("."):
        raise ValueError("Invalid app filename.")
    ext = Path(base_name).suffix.lower()
    if ext not in _ALLOWED_APP_EXTS:
        raise ValueError(f"Unsupported app file extension '{ext}'. Upload an .apk, .ipa, or .zip.")

    safe_stem = _safe_slug(Path(base_name).stem, default="app")
    safe_name = f"{safe_stem}{ext}"
    apps_dir = (project_root / "apps").resolve()
    apps_dir.mkdir(parents=True, exist_ok=True)
    dest = (apps_dir / safe_name).resolve()
    if not dest.is_relative_to(apps_dir):
        raise ValueError("Resolved upload path escapes apps/ directory.")

    dest.write_bytes(raw_bytes)
    detected_pkg = _detect_app_identifier(dest, ext.lstrip("."))
    return {
        "ok": True,
        "name": safe_name,
        "rel_path": f"apps/{safe_name}",
        "kind": ext.lstrip("."),
        "size_bytes": len(raw_bytes),
        "detected_package": detected_pkg,
    }


def save_environment_entry(
    project_root: Path,
    *,
    env_name: str,
    android_package: str = "",
    ios_bundle_id: str = "",
    default_timeout: float = 12.0,
    redact_screenshots: bool | None = None,
    sync_placeholders: bool = False,
) -> dict[str, Any]:
    """Update or add an environment entry in config/environments.yaml safely."""
    clean_name = _safe_slug(env_name, default="qa")
    env_path = project_root / "config" / "environments.yaml"
    env_path.parent.mkdir(parents=True, exist_ok=True)

    raw: dict[str, Any] = {}
    if env_path.is_file():
        loaded = yaml.safe_load(env_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    envs_block = raw.get("environments")
    if not isinstance(envs_block, dict):
        envs_block = dict(raw) if isinstance(raw, dict) else {}
        raw = {"environments": envs_block}

    prev = dict(envs_block.get(clean_name) or {})
    if android_package.strip():
        prev["android_package"] = android_package.strip()
    if ios_bundle_id.strip():
        prev["ios_bundle_id"] = ios_bundle_id.strip()
    prev["default_timeout"] = max(1.0, float(default_timeout))
    prev.setdefault("poll_interval", 0.25)
    if redact_screenshots is not None:
        prev["redact_screenshots"] = bool(redact_screenshots)
    else:
        prev.setdefault("redact_screenshots", default_redact_for_env(clean_name))
    prev.setdefault("secure_evidence", True)
    prev.setdefault("save_page_source_on_failure", True)
    envs_block[clean_name] = prev

    if sync_placeholders and (android_package.strip() or ios_bundle_id.strip()):
        for other_name, other_cfg in list(envs_block.items()):
            if other_name == clean_name or not isinstance(other_cfg, dict):
                continue
            updated_other = dict(other_cfg)
            if android_package.strip() and updated_other.get("android_package") in (None, "", "com.example.app"):
                updated_other["android_package"] = android_package.strip()
            if ios_bundle_id.strip() and updated_other.get("ios_bundle_id") in (None, "", "com.example.app"):
                updated_other["ios_bundle_id"] = ios_bundle_id.strip()
            envs_block[other_name] = updated_other

    tmp_text = yaml.safe_dump(raw, sort_keys=False, allow_unicode=True)
    env_path.write_text(tmp_text, encoding="utf-8")
    load_environments(env_path)
    return {"ok": True, "env_name": clean_name, "config": prev}


def inspect_xml_payload(
    project_root: Path,
    *,
    xml_text: str,
    platform: str = "android",
    screen_name: str = "screen",
) -> dict[str, Any]:
    """Inspect XML hierarchy string cleanly and return ranked elements + YAML."""
    if not xml_text or not xml_text.strip():
        raise ValueError("XML hierarchy input is empty.")
    env_ctx = load_env(project_root)
    masker = env_ctx.masker
    ranked = extract_interactive_elements(xml_text, platform=platform, masker=masker)
    formatted = format_inspect_output(xml_text, screen_name=screen_name, platform=platform, masker=masker)
    return {
        "ok": True,
        "screen": _safe_slug(screen_name, "screen"),
        "platform": platform,
        "elements": ranked,
        "formatted": formatted,
    }


def _resolve_device_profile(
    devices: dict[str, DeviceProfile],
    device_profile: str,
    platform: str,
) -> DeviceProfile:
    """Resolve a named YAML device profile or a live USB/emulator identifier (`live:<plat>:<serial>`)."""
    if device_profile.startswith("avd:"):
        avd_name = device_profile.split(":", 1)[1].strip()
        if not avd_name:
            raise ValueError(f"Invalid AVD identifier '{device_profile}'.")
        if platform != "android":
            raise ValueError(f"AVD '{avd_name}' is for 'android', not '{platform}'.")
        return DeviceProfile(
            platform="android",
            target_type="simulator",
            device_name=avd_name,
            avd=avd_name,
            automation_name="UiAutomator2",
            auto_accept_alerts=True,
            capabilities={"appWaitActivity": "*"},
        )

    if device_profile.startswith("live:"):
        parts = device_profile.split(":", 2)
        if len(parts) == 3 and parts[1] in {"android", "ios"} and parts[2].strip():
            live_plat = parts[1]
            serial = parts[2].strip()
        elif len(parts) >= 2 and parts[1].strip():
            live_plat = platform if platform in {"android", "ios"} else "android"
            serial = parts[1].strip()
        else:
            raise ValueError(f"Invalid live device identifier '{device_profile}'.")
        if live_plat != platform:
            raise ValueError(f"Selected device '{serial}' is for '{live_plat}', not '{platform}'.")
        is_emu = serial.startswith("emulator-") or (live_plat == "ios" and len(serial) == 36 and "-" in serial)
        return DeviceProfile(
            platform="android" if live_plat == "android" else "ios",
            target_type="simulator" if is_emu else "device",
            device_name=serial,
            udid=serial,
            automation_name="UiAutomator2" if live_plat == "android" else "XCUITest",
            auto_accept_alerts=True,
            capabilities={"appWaitActivity": "*"} if live_plat == "android" else {},
        )

    if device_profile not in devices:
        if device_profile == "ios_simulator" and platform == "ios":
            return DeviceProfile(
                platform="ios",
                target_type="simulator",
                device_name="iPhone Simulator",
                automation_name="XCUITest",
                auto_accept_alerts=True,
                capabilities={},
            )
        if device_profile == "android_emulator" and platform == "android":
            return DeviceProfile(
                platform="android",
                target_type="simulator",
                device_name="Android Emulator",
                automation_name="UiAutomator2",
                auto_accept_alerts=True,
                capabilities={"appWaitActivity": "*"},
            )
        raise ValueError(f"Unknown device profile '{device_profile}'.")
    profile = devices[device_profile]
    if profile.platform != platform:
        raise ValueError(f"Device '{device_profile}' is for '{profile.platform}', not '{platform}'.")
    return profile


def inspect_live_screen(
    project_root: Path,
    *,
    platform: str,
    device_profile: str,
    env_name: str = "qa",
    app_path_str: str = "",
    screen_name: str = "screen",
    wait_seconds: float = 2.0,
) -> dict[str, Any]:
    """Attach to a connected device/emulator cleanly, dump XML, and rank elements."""
    val = validate_project(project_root, env_name=env_name)
    if env_name not in val.environments:
        raise ValueError(f"Unknown environment '{env_name}'.")
    profile = _resolve_device_profile(val.devices, device_profile, platform)
    env_cfg = val.environments[env_name]

    resolved_app: Path | None = None
    if app_path_str.strip():
        cand = Path(app_path_str.strip())
        resolved_app = cand if cand.is_absolute() else (project_root / cand)
        resolved_app = resolved_app.resolve()
        if not resolved_app.exists():
            raise ValueError(f"App path not found: {resolved_app}")

    log_path = project_root / "results" / "workbench_inspect_appium.log"
    masker = val.env_ctx.masker if val.env_ctx else None
    env_cfg, _ = env_for_app_file(env_cfg, resolved_app, platform)
    with AppiumManager(log_path=log_path, masker=masker) as mgr:
        driver = create_appium_driver(mgr.url, profile, env_cfg, app_path=resolved_app)
        try:
            if wait_seconds > 0:
                time.sleep(min(wait_seconds, 10.0))
            xml_text = driver.page_source
        finally:
            driver.quit()
    return inspect_xml_payload(
        project_root,
        xml_text=xml_text,
        platform=platform,
        screen_name=screen_name,
    )


def save_screen_locators(
    project_root: Path,
    *,
    screen_name: str,
    platform: str,
    entries: list[dict[str, Any]],
) -> dict[str, Any]:
    """Merge inspected locators for a screen into screens/screens.yaml after validation."""
    clean_screen = _safe_slug(screen_name, "screen")
    if not entries:
        raise ValueError("Select or provide at least one locator entry to save.")

    screens_path = project_root / "screens" / "screens.yaml"
    screens_path.parent.mkdir(parents=True, exist_ok=True)
    raw: dict[str, Any] = {}
    if screens_path.is_file():
        loaded = yaml.safe_load(screens_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded

    screen_block = dict(raw.get(clean_screen) or {})
    saved_keys: list[str] = []
    for item in entries:
        key = _safe_slug(str(item.get("key") or ""), "element")
        strategy = str(item.get("strategy") or "").strip()
        value = str(item.get("value") or "").strip()
        sensitive = bool(item.get("sensitive", False))
        if not strategy or not value:
            continue
        existing = screen_block.get(key)
        plat_payload: dict[str, Any] = {strategy: value}
        if sensitive:
            plat_payload["sensitive"] = True
        if isinstance(existing, dict) and ("android" in existing or "ios" in existing):
            updated = dict(existing)
            updated[platform] = plat_payload
            if sensitive:
                updated["sensitive"] = True
            screen_block[key] = updated
        else:
            screen_block[key] = {platform: plat_payload}
        saved_keys.append(f"{clean_screen}.{key}")

    if not saved_keys:
        raise ValueError("No valid strategy/value entries to save.")
    raw[clean_screen] = screen_block
    # Validate whole catalog cleanly before writing
    ScreensCatalog(raw)
    screens_path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return {"ok": True, "screen": clean_screen, "saved_targets": saved_keys}


def _dump_frontmatter_md(metadata: dict[str, Any], body: str) -> str:
    yaml_text = yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True).strip()
    body_text = (body or "").strip()
    return f"---\n{yaml_text}\n---\n\n{body_text}\n"


def save_flow_spec(
    project_root: Path,
    *,
    name: str,
    params: list[str],
    steps: list[Any],
    notes: str = "",
    platforms: list[str] | None = None,
    apps: dict[str, str] | None = None,
    references: list[str] | None = None,
) -> dict[str, Any]:
    """Save a reusable workflow (`flows/<name>.md`) and validate it parses cleanly.

    ``platforms`` is merged with the platforms already in the file, so editing a flow in the
    Workbench keeps them and recording it on a second platform adds that platform.
    """
    clean_parts = [_safe_slug(part, "flow") for part in (name or "").replace("\\", "/").split("/") if part.strip()]
    if not clean_parts:
        raise ValueError("Flow name is required (for example `auth/login`).")
    rel_name = "/".join(clean_parts)
    if not steps:
        raise ValueError("Workflow must include at least one step.")

    flows_dir = (project_root / "flows").resolve()
    flows_dir.mkdir(parents=True, exist_ok=True)
    dest = (flows_dir / f"{rel_name}.md").resolve()
    if not dest.is_relative_to(flows_dir):
        raise ValueError("Flow path escapes flows/ directory.")
    dest.parent.mkdir(parents=True, exist_ok=True)

    kept_platforms: list[str] = []
    kept_apps: dict[str, str] = {}
    kept_references: list[str] = []
    if dest.is_file():
        try:
            old_meta = frontmatter.loads(dest.read_text(encoding="utf-8")).metadata
            kept_platforms = [str(p).strip().lower() for p in (old_meta.get("platforms") or [])]
            if isinstance(old_meta.get("apps"), dict):
                kept_apps = {str(k).lower(): str(v) for k, v in old_meta["apps"].items()}
            raw_refs = old_meta.get("references") or []
            kept_references = [str(r).strip() for r in (raw_refs if isinstance(raw_refs, list) else [raw_refs]) if str(r).strip()]
        except Exception:
            kept_platforms = []
    merged_platforms = [
        p for p in dict.fromkeys([*kept_platforms, *(str(x).strip().lower() for x in (platforms or []))])
        if p in ("android", "ios")
    ]
    meta: dict[str, Any] = {
        "name": rel_name,
        "params": [str(p).strip() for p in params if str(p).strip()],
    }
    if merged_platforms:
        meta["platforms"] = sorted(merged_platforms)
    merged_apps = {
        k: v for k, v in {**kept_apps, **{str(k).strip().lower(): str(v).strip() for k, v in (apps or {}).items()}}.items()
        if k in ("android", "ios") and v
    }
    if merged_apps:
        meta["apps"] = dict(sorted(merged_apps.items()))
    # `None` keeps the saved links (recording and step edits do not send them); a list replaces them.
    final_refs = kept_references if references is None else list(dict.fromkeys(references))
    if final_refs:
        meta["references"] = final_refs
    meta["steps"] = steps
    dest.write_text(_dump_frontmatter_md(meta, notes or f"Reusable workflow `{rel_name}`."), encoding="utf-8")
    flows, errors = load_flows(flows_dir)
    if rel_name not in flows or errors:
        raise ValueError(f"Flow validation failed: {'; '.join(errors) or 'unknown parse error'}")
    return {"ok": True, "name": rel_name, "source_path": dest.relative_to(project_root).as_posix()}


# Front matter written by save_test_journey itself. Everything else in an edited file is carried over.
_JOURNEY_FORM_KEYS = (
    "id", "title", "tags", "platforms", "reset", "retries", "params", "setup", "steps", "teardown", "expected",
    "references",
)


def save_test_journey(project_root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Save an end-to-end test journey (`specs/<suite>/<id>.md`) and verify it loads.

    ``source_path`` names the file being edited. Fields the payload leaves out keep their saved
    value, and a new ID or suite moves that file and its data rows instead of adding a second journey.
    """
    root = project_root.resolve()
    spec_id = _safe_slug(str(payload.get("id") or ""), "TEST-001")
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("Journey title is required.")
    suite = _safe_slug(str(payload.get("suite") or "smoke"), "smoke")
    steps = list(payload.get("steps") or [])
    if not steps:
        raise ValueError("Journey must contain at least one main step.")

    specs_dir = (root / "specs").resolve()
    suite_dir = (specs_dir / suite).resolve()
    if not suite_dir.is_relative_to(specs_dir):
        raise ValueError("Suite path escapes specs/ directory.")
    dest = (suite_dir / f"{spec_id}.md").resolve()

    existing, errors_before = load_specs(specs_dir)
    src: Path | None = None
    old_meta: dict[str, Any] = {}
    old_body = ""
    old_id = ""
    raw_source = str(payload.get("source_path") or "").strip()
    if raw_source:
        src = (root / raw_source.lstrip("/")).resolve()
        if not src.is_relative_to(specs_dir) or not src.is_file():
            raise ValueError(f"Test journey file not found: {raw_source}")
        post = frontmatter.loads(src.read_text(encoding="utf-8"))
        old_meta, old_body = dict(post.metadata or {}), post.content or ""
        old_id = str(old_meta.get("id") or src.stem)
        old_suite = str(old_meta.get("suite") or src.parent.name)
        # The file name may differ from the ID. It only moves when the ID or the suite is changed.
        if spec_id == _safe_slug(old_id, "TEST-001"):
            spec_id = old_id
            if suite == _safe_slug(old_suite, "smoke"):
                dest = src
        taken = any(s.source_path.resolve() != src and s.id.lower() == spec_id.lower() for s in existing)
        same_file = dest.exists() and src.exists() and dest.samefile(src)
        if (taken and spec_id != old_id) or (dest.exists() and not same_file):
            raise ValueError(f"Test journey '{spec_id}' already exists. Choose another Journey ID.")

    def field(key: str, default: Any) -> Any:
        return payload[key] if key in payload and payload[key] is not None else old_meta.get(key, default)

    meta: dict[str, Any] = {
        "id": spec_id,
        "title": title,
        "tags": [str(t).strip() for t in (field("tags", None) or [suite]) if str(t).strip()],
        "platforms": list(field("platforms", None) or ["android"]),
    }
    for key, value in old_meta.items():
        if key not in _JOURNEY_FORM_KEYS:
            meta[key] = suite if key == "suite" else value
    meta["reset"] = str(field("reset", None) or "clear_data")
    retries = field("retries", None)
    if retries is not None and str(retries).strip() != "":
        meta["retries"] = int(retries)
    cleaned_params = [str(x).strip() for x in (field("params", None) or []) if str(x).strip()]
    if cleaned_params:
        meta["params"] = cleaned_params
    if field("setup", None):
        meta["setup"] = list(field("setup", None))
    meta["steps"] = steps
    if field("teardown", None):
        meta["teardown"] = list(field("teardown", None))
    if field("expected", None):
        meta["expected"] = str(field("expected", "")).strip()
    refs = field("references", None)
    if isinstance(refs, str):
        refs = [r for r in re.split(r"[\s,]+", refs) if r]
    if refs:
        meta["references"] = [str(r).strip() for r in refs if str(r).strip()]

    body = str(payload.get("notes") or old_body or f"# {spec_id}: {title}")
    if old_id and old_id != spec_id:
        # The heading names the journey, so it follows the ID.
        body = re.sub(rf"^(#\s+){re.escape(old_id)}(?=\s|:|$)", lambda m: m.group(1) + spec_id, body, count=1)

    old_data = _dataset_files_for(root, "spec", old_id) if old_id and old_id != spec_id else []
    moves = [(o, n) for o, n in zip(old_data, _dataset_files_for(root, "spec", spec_id)) if o.is_file() and o != n]
    for old_file, new_file in moves:
        if new_file.exists() and not new_file.samefile(old_file):
            raise ValueError(
                f"Data rows named '{spec_id}' already exist at {new_file.relative_to(root).as_posix()}. "
                "Choose another Journey ID."
            )

    prev_text = dest.read_text(encoding="utf-8") if dest.is_file() else None
    moving = src is not None and dest != src
    suite_dir.mkdir(parents=True, exist_ok=True)
    if moving:
        src.replace(dest)  # type: ignore[union-attr]
    src_text = dest.read_text(encoding="utf-8") if moving else prev_text
    dest.write_text(_dump_frontmatter_md(meta, body), encoding="utf-8")
    specs, errors = load_specs(specs_dir)
    # A broken file elsewhere is reported on its own and must not block this save.
    errors = [e for e in errors if e not in errors_before]
    if not any(s.id == spec_id for s in specs) or errors:
        if src is not None and src_text is not None:
            # Put the edited journey back as it was.
            dest.write_text(src_text, encoding="utf-8")
            if moving:
                dest.replace(src)
        raise ValueError(f"Journey parse error: {'; '.join(errors) or 'failed to load'}")
    for old_file, new_file in moves:
        new_file.parent.mkdir(parents=True, exist_ok=True)
        old_file.replace(new_file)
    return {"ok": True, "id": spec_id, "suite": suite, "source_path": dest.relative_to(root).as_posix()}


def remove_dataset_variable(project_root: Path, kind: str, name: str, variable: str) -> dict[str, Any]:
    """Remove a variable column, with its values, from a workflow or journey.

    Refused while a step still needs it, unless the environment gives it a value.
    """
    from qalprit.datasets import extract_variables_from_steps, save_datasets

    root = project_root.resolve()
    if kind not in ("flow", "spec"):
        raise ValueError("kind must be 'flow' or 'spec'.")
    var = (variable or "").strip()
    flows, _ = load_flows(root / "flows")
    if kind == "flow":
        item: Any = flows.get(name)
        steps = list(item.steps) if item else []
    else:
        specs, _ = load_specs(root / "specs")
        item = next((s for s in specs if s.id == name), None)
        steps = [*item.setup, *item.steps, *item.teardown] if item else []
    if item is None:
        raise ValueError(f"'{name}' was not found.")

    bundle = load_datasets(root, kind, name)  # type: ignore[arg-type]
    if not var or (var not in bundle.variables and var not in item.params):
        raise ValueError(f"'{var}' is not a variable of '{name}'.")
    used = var in extract_variables_from_steps(steps, flows=flows if kind == "spec" else None)
    if kind == "flow" and not used:
        used = f"{{{var}}}" in json.dumps([s.params for s in steps], default=str)
    if used and var not in environment_variable_names(root):
        raise ValueError(
            f"The steps still use ${{{var}}}. Change it there first, save, then remove the variable."
        )

    if var in bundle.variables:
        bundle.variables.remove(var)
        rows = [r.model_dump() for r in bundle.rows]
        save_datasets(
            root, kind, name,  # type: ignore[arg-type]
            {"variables": bundle.variables, "secret_columns": bundle.secret_columns, "rows": rows},
        )
    if var in item.params:
        post = frontmatter.loads(item.source_path.read_text(encoding="utf-8"))
        meta = dict(post.metadata or {})
        left = [p for p in (meta.get("params") or []) if str(p).strip() != var]
        if left:
            meta["params"] = left
        else:
            meta.pop("params", None)
        item.source_path.write_text(_dump_frontmatter_md(meta, post.content or ""), encoding="utf-8")
    return {"ok": True, "variable": var}


def environment_variable_names(project_root: Path) -> set[str]:
    """Names (never values) that the .env files or environments.yaml give a value."""
    from qalprit.env_loader import load_env

    names = set(load_env(project_root).variables)
    try:
        envs = load_environments(project_root / "config" / "environments.yaml")
    except Exception:
        envs = {}
    for env_name, cfg in envs.items():
        names |= set(cfg.as_env_vars())
        names |= set(load_env(project_root, env_name=env_name, include_os_env=False).variables)
    return names


def _suite_id_prefix(suite: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]", "", (suite or "").upper())
    mapping = {
        "SMOKE": "SMK",
        "REGRESSION": "REG",
        "AUTH": "AUTH",
        "CHECKOUT": "CHK",
        "SANITY": "SAN",
    }
    if clean in mapping:
        return mapping[clean]
    if len(clean) >= 3:
        return clean[:4]
    return clean or "TEST"


def next_journey_id(project_root: Path, suite: str = "smoke") -> str:
    """Return the next unused automated Test Journey ID for a suite (e.g. SMK-001, SMK-002)."""
    prefix = _suite_id_prefix(suite)
    specs, _ = load_specs(project_root / "specs")
    pat = re.compile(rf"^{re.escape(prefix)}-(\d+)$", re.IGNORECASE)
    used_nums: set[int] = set()
    used_ids = {s.id.upper() for s in specs}
    for s in specs:
        m = pat.match(s.id.strip())
        if m:
            used_nums.add(int(m.group(1)))
    num = (max(used_nums) + 1) if used_nums else 1
    while f"{prefix}-{num:03d}" in used_ids:
        num += 1
    return f"{prefix}-{num:03d}"


def upload_flow_markdown(project_root: Path, filename: str, content_text: str) -> dict[str, Any]:
    """Import an existing workflow `.md` file into `flows/` and validate it parses cleanly."""
    raw_name = Path(filename or "imported_flow.md").stem
    text = (content_text or "").strip()
    if not text:
        raise ValueError("Uploaded workflow file is empty.")
    post = frontmatter.loads(text)
    meta = dict(post.metadata or {})
    flow_name_raw = str(meta.get("name") or raw_name).strip()
    clean_parts = [_safe_slug(part, "flow") for part in flow_name_raw.replace("\\", "/").split("/") if part.strip()]
    if not clean_parts:
        clean_parts = [_safe_slug(raw_name, "imported_flow")]
    rel_name = "/".join(clean_parts)
    meta["name"] = rel_name
    if "steps" not in meta or not meta["steps"]:
        raise ValueError("Workflow markdown frontmatter must include a non-empty 'steps' list.")

    flows_dir = (project_root / "flows").resolve()
    flows_dir.mkdir(parents=True, exist_ok=True)
    dest = (flows_dir / f"{rel_name}.md").resolve()
    if not dest.is_relative_to(flows_dir):
        raise ValueError("Workflow path escapes flows/ directory.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    prev_text = dest.read_text(encoding="utf-8") if dest.exists() else None
    dest.write_text(_dump_frontmatter_md(meta, post.content or f"Imported workflow `{rel_name}`."), encoding="utf-8")
    flows, errors = load_flows(flows_dir)
    if rel_name not in flows or errors:
        if prev_text is not None:
            dest.write_text(prev_text, encoding="utf-8")
        else:
            dest.unlink(missing_ok=True)
        raise ValueError(f"Invalid workflow file: {'; '.join(errors) or 'parse error'}")
    return {"ok": True, "name": rel_name, "source_path": dest.relative_to(project_root).as_posix()}


def duplicate_flow_spec(project_root: Path, name: str, new_name: str = "") -> dict[str, Any]:
    """Duplicate an existing workflow `flows/<name>.md` to a new unique workflow name."""
    flows_dir = (project_root / "flows").resolve()
    flows, _ = load_flows(flows_dir)
    if name not in flows:
        raise ValueError(f"Workflow '{name}' was not found.")
    src_flow = flows[name]
    target_raw = (new_name or "").strip()
    if not target_raw:
        candidate = f"{name}_copy"
        idx = 2
        while candidate in flows:
            candidate = f"{name}_copy_{idx}"
            idx += 1
        target_raw = candidate

    clean_parts = [_safe_slug(part, "flow") for part in target_raw.replace("\\", "/").split("/") if part.strip()]
    if not clean_parts:
        raise ValueError("New workflow name is required.")
    rel_name = "/".join(clean_parts)
    if rel_name in flows:
        raise ValueError(f"Workflow '{rel_name}' already exists.")

    post = frontmatter.loads(src_flow.source_path.read_text(encoding="utf-8"))
    meta = dict(post.metadata or {})
    meta["name"] = rel_name
    dest = (flows_dir / f"{rel_name}.md").resolve()
    if not dest.is_relative_to(flows_dir):
        raise ValueError("Workflow path escapes flows/ directory.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(_dump_frontmatter_md(meta, post.content or f"Duplicated from `{name}`."), encoding="utf-8")
    for old_file, new_file in zip(
        _dataset_files_for(project_root.resolve(), "flow", name),
        _dataset_files_for(project_root.resolve(), "flow", rel_name),
    ):
        if old_file.is_file() and not new_file.exists():
            new_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old_file, new_file)
    return {"ok": True, "name": rel_name, "source_path": dest.relative_to(project_root).as_posix()}


def delete_flow_spec(project_root: Path, name: str) -> dict[str, Any]:
    """Delete an existing workflow file inside `flows/` safely."""
    flows_dir = (project_root / "flows").resolve()
    flows, _ = load_flows(flows_dir)
    target_path: Path | None = None
    if name in flows:
        target_path = flows[name].source_path.resolve()
    else:
        cand = (flows_dir / f"{name}.md").resolve()
        if cand.is_file():
            target_path = cand
    if target_path is None or not target_path.is_file():
        raise ValueError(f"Workflow '{name}' was not found.")
    if not target_path.is_relative_to(flows_dir):
        raise ValueError("Refusing to delete file outside flows/ directory.")
    rel_path = target_path.relative_to(project_root).as_posix()
    target_path.unlink()
    for ds_file in _dataset_files_for(project_root.resolve(), "flow", name):
        ds_file.unlink(missing_ok=True)
    return {"ok": True, "name": name, "deleted_path": rel_path}


def upload_spec_markdown(
    project_root: Path,
    filename: str,
    content_text: str,
    suite: str = "",
) -> dict[str, Any]:
    """Import an existing test journey `.md` file into `specs/<suite>/` and validate it."""
    raw_stem = Path(filename or "TEST-001.md").stem
    text = (content_text or "").strip()
    if not text:
        raise ValueError("Uploaded test journey file is empty.")
    post = frontmatter.loads(text)
    meta = dict(post.metadata or {})
    spec_id = _safe_slug(str(meta.get("id") or raw_stem), "TEST-001")
    meta["id"] = spec_id
    if not str(meta.get("title") or "").strip():
        meta["title"] = raw_stem.replace("_", " ").replace("-", " ").strip() or spec_id
    if "steps" not in meta or not meta["steps"]:
        raise ValueError("Journey markdown frontmatter must include a non-empty 'steps' list.")

    target_suite = _safe_slug(suite or "smoke", "smoke")
    specs_dir = (project_root / "specs").resolve()
    suite_dir = (specs_dir / target_suite).resolve()
    if not suite_dir.is_relative_to(specs_dir):
        raise ValueError("Suite path escapes specs/ directory.")
    suite_dir.mkdir(parents=True, exist_ok=True)
    dest = (suite_dir / f"{spec_id}.md").resolve()
    if not dest.is_relative_to(specs_dir):
        raise ValueError("Spec path escapes specs/ directory.")
    prev_text = dest.read_text(encoding="utf-8") if dest.exists() else None
    dest.write_text(_dump_frontmatter_md(meta, post.content or f"# {spec_id}: {meta['title']}"), encoding="utf-8")
    specs, errors = load_specs(specs_dir)
    if not any(s.id == spec_id for s in specs) or errors:
        if prev_text is not None:
            dest.write_text(prev_text, encoding="utf-8")
        else:
            dest.unlink(missing_ok=True)
        raise ValueError(f"Invalid test journey file: {'; '.join(errors) or 'parse error'}")
    return {"ok": True, "id": spec_id, "suite": target_suite, "source_path": dest.relative_to(project_root).as_posix()}


def duplicate_test_journey(
    project_root: Path,
    source_path: str,
    new_id: str = "",
    suite: str = "",
) -> dict[str, Any]:
    """Duplicate an existing test journey `.md` under `specs/` with a fresh Journey ID."""
    root = project_root.resolve()
    specs_dir = (root / "specs").resolve()
    src = (root / (source_path or "").lstrip("/")).resolve()
    if not src.is_relative_to(specs_dir) or not src.is_file():
        raise ValueError(f"Test journey file not found: {source_path}")

    post = frontmatter.loads(src.read_text(encoding="utf-8"))
    meta = dict(post.metadata or {})
    orig_id = str(meta.get("id") or src.stem)
    target_suite = _safe_slug(suite or src.parent.name or "smoke", "smoke")
    if target_suite == "specs":
        target_suite = "smoke"

    target_id = _safe_slug(new_id, "") if (new_id or "").strip() else next_journey_id(root, target_suite)
    meta["id"] = target_id
    if meta.get("title"):
        meta["title"] = f"{meta['title']} (Copy)"

    suite_dir = (specs_dir / target_suite).resolve()
    suite_dir.mkdir(parents=True, exist_ok=True)
    dest = (suite_dir / f"{target_id}.md").resolve()
    if not dest.is_relative_to(specs_dir):
        raise ValueError("Destination escapes specs/ directory.")
    if dest.exists():
        raise ValueError(f"Test journey '{target_id}' already exists.")
    dest.write_text(
        _dump_frontmatter_md(meta, post.content or f"# {target_id} (copied from {orig_id})"),
        encoding="utf-8",
    )
    return {"ok": True, "id": target_id, "suite": target_suite, "source_path": dest.relative_to(root).as_posix()}


def delete_test_journey(project_root: Path, source_path: str) -> dict[str, Any]:
    """Delete an existing test journey `.md` file inside `specs/` safely."""
    root = project_root.resolve()
    specs_dir = (root / "specs").resolve()
    target = (root / (source_path or "").lstrip("/")).resolve()
    if not target.is_relative_to(specs_dir):
        raise ValueError("Refusing to delete file outside specs/ directory.")
    if not target.is_file():
        raise ValueError(f"Test journey file not found: {source_path}")
    rel = target.relative_to(root).as_posix()
    target.unlink()
    return {"ok": True, "deleted_path": rel}


def _dataset_files_for(project_root: Path, kind: str, name: str) -> list[Path]:
    """Dataset CSV and its sidecar for a workflow or journey, limited to files inside datasets/."""
    from qalprit.datasets import _meta_path_for_csv, _safe_dataset_rel_path

    ds_root = (project_root / "datasets").resolve()
    csv_path = (project_root / _safe_dataset_rel_path(kind, name)).resolve()  # type: ignore[arg-type]
    if not csv_path.is_relative_to(ds_root):
        return []
    return [csv_path, _meta_path_for_csv(csv_path)]


def _retarget_run_flow_steps(steps: Any, old: str, new: str) -> bool:
    """Point `run_flow` steps at a renamed workflow. Returns True when something changed."""
    changed = False
    if not isinstance(steps, list):
        return False
    for step in steps:
        if not isinstance(step, dict) or "run_flow" not in step:
            continue
        ref = step["run_flow"]
        if isinstance(ref, str) and ref.strip() == old:
            step["run_flow"] = new
            changed = True
        elif isinstance(ref, dict):
            for key in ("flow", "name"):
                if str(ref.get(key) or "").strip() == old:
                    ref[key] = new
                    changed = True
    return changed


def rename_flow_spec(project_root: Path, name: str, new_name: str) -> dict[str, Any]:
    """Rename a workflow, move its dataset, and update every `run_flow` step that calls it."""
    root = project_root.resolve()
    flows_dir = (root / "flows").resolve()
    flows, _ = load_flows(flows_dir)
    if name not in flows:
        raise ValueError(f"Workflow '{name}' was not found.")
    clean_parts = [_safe_slug(part, "flow") for part in (new_name or "").replace("\\", "/").split("/") if part.strip()]
    if not clean_parts:
        raise ValueError("New workflow name is required.")
    rel_name = "/".join(clean_parts)
    if rel_name == name:
        return {"ok": True, "name": name, "updated_references": 0}
    if rel_name in flows:
        raise ValueError(f"Workflow '{rel_name}' already exists.")

    src = flows[name].source_path.resolve()
    dest = (flows_dir / f"{rel_name}.md").resolve()
    if not src.is_relative_to(flows_dir) or not dest.is_relative_to(flows_dir):
        raise ValueError("Workflow path escapes flows/ directory.")
    if dest.exists():
        raise ValueError(f"A file already exists at flows/{rel_name}.md.")

    post = frontmatter.loads(src.read_text(encoding="utf-8"))
    meta = dict(post.metadata or {})
    meta["name"] = rel_name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(_dump_frontmatter_md(meta, post.content or ""), encoding="utf-8")
    src.unlink()

    old_ds = _dataset_files_for(root, "flow", name)
    new_ds = _dataset_files_for(root, "flow", rel_name)
    for old_file, new_file in zip(old_ds, new_ds):
        if old_file.is_file() and not new_file.exists():
            new_file.parent.mkdir(parents=True, exist_ok=True)
            old_file.replace(new_file)

    updated = 0
    for folder in (flows_dir, (root / "specs").resolve()):
        if not folder.is_dir():
            continue
        for md_path in folder.rglob("*.md"):
            try:
                ref_post = frontmatter.loads(md_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            ref_meta = dict(ref_post.metadata or {})
            hit = False
            for block in ("setup", "steps", "teardown"):
                hit = _retarget_run_flow_steps(ref_meta.get(block), name, rel_name) or hit
            if hit:
                md_path.write_text(_dump_frontmatter_md(ref_meta, ref_post.content or ""), encoding="utf-8")
                updated += 1
    return {
        "ok": True,
        "name": rel_name,
        "source_path": dest.relative_to(root).as_posix(),
        "updated_references": updated,
    }


def delete_run_results(results_dir: Path, dir_name: str) -> dict[str, Any]:
    """Delete one run folder, or a batch folder together with its per-dataset runs."""
    res_dir = results_dir.resolve()
    clean = (dir_name or "").strip()
    if not clean or "/" in clean or "\\" in clean or clean in {".", ".."}:
        raise ValueError("A run folder name is required.")
    target = (res_dir / clean).resolve()
    if target.parent != res_dir or not target.is_dir() or (res_dir / clean).is_symlink():
        raise ValueError(f"Run '{clean}' was not found.")
    if not (target / "results.json").is_file() and not (target / "batch.json").is_file():
        raise ValueError(f"'{clean}' is not a QAlprit run folder.")

    doomed = [target]
    if (target / "batch.json").is_file():
        for sibling in res_dir.iterdir():
            if sibling == target or not sibling.is_dir() or sibling.is_symlink():
                continue
            if sibling.name.startswith(f"{clean}_") and (sibling / "results.json").is_file():
                doomed.append(sibling)
    deleted: list[str] = []
    for folder in doomed:
        shutil.rmtree(folder)
        deleted.append(folder.name)
    return {"ok": True, "deleted": deleted}


def delete_workspace_app(project_root: Path, rel_path: str) -> dict[str, Any]:
    """Delete an uploaded app file (or .app bundle) from `apps/` or one of its subfolders."""
    apps_dir = (project_root / "apps").resolve()
    clean = (rel_path or "").replace("\\", "/").strip()
    if clean.startswith("apps/"):
        clean = clean[len("apps/"):]
    name = Path(clean).name
    if not name or name.startswith("."):
        raise ValueError("An app file name is required.")
    raw_target = apps_dir / clean
    target = raw_target.resolve()
    if raw_target.is_symlink() or not target.is_relative_to(apps_dir) or target == apps_dir or not target.exists():
        raise ValueError(f"App '{name}' was not found in apps/.")
    if target.is_dir():
        if target.suffix.lower() != ".app":
            raise ValueError(f"'{name}' is not an app bundle.")
        shutil.rmtree(target)
    else:
        if target.suffix.lower() not in _ALLOWED_APP_EXTS:
            raise ValueError(f"'{name}' is not an app file.")
        target.unlink()
    return {"ok": True, "deleted_path": f"apps/{target.relative_to(apps_dir).as_posix()}"}


def delete_screen_locator(project_root: Path, target: str) -> dict[str, Any]:
    """Remove one `screen.element` entry from screens/screens.yaml."""
    screen, _, key = (target or "").strip().partition(".")
    if not screen or not key:
        raise ValueError("Element name must look like 'screen.element'.")
    screens_path = project_root / "screens" / "screens.yaml"
    raw: dict[str, Any] = {}
    if screens_path.is_file():
        loaded = yaml.safe_load(screens_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    block = raw.get(screen)
    if not isinstance(block, dict) or key not in block:
        raise ValueError(f"Element '{target}' was not found.")
    del block[key]
    if not block:
        del raw[screen]
    ScreensCatalog(raw)
    screens_path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return {"ok": True, "deleted": f"{screen}.{key}"}


def delete_environment_entry(project_root: Path, env_name: str) -> dict[str, Any]:
    """Remove an environment from config/environments.yaml. The last one cannot be removed."""
    env_path = project_root / "config" / "environments.yaml"
    raw: dict[str, Any] = {}
    if env_path.is_file():
        loaded = yaml.safe_load(env_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    envs_block = raw.get("environments") if isinstance(raw.get("environments"), dict) else raw
    name = (env_name or "").strip()
    if name not in envs_block:
        raise ValueError(f"Environment '{name}' was not found.")
    if len(envs_block) <= 1:
        raise ValueError("Keep at least one environment. Add another before deleting this one.")
    del envs_block[name]
    env_path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    load_environments(env_path)
    return {"ok": True, "deleted": name}


def reveal_in_file_manager(project_root: Path, rel_path: str = "") -> dict[str, Any]:
    """Open the workspace directory, QAlprit data directory, or a workspace file in Explorer / Finder."""
    root = project_root.resolve()
    raw = (rel_path or "").strip()
    if raw == "@data_dir":
        from qalprit.paths import get_qalprit_data_dir

        target = get_qalprit_data_dir()
    else:
        cleaned = raw.lstrip("/\\")
        target = (root / cleaned).resolve() if cleaned else root
        if not target.is_relative_to(root):
            raise ValueError("Path escapes workspace directory.")
    if not target.exists():
        target.mkdir(parents=True, exist_ok=True) if not target.suffix else target.parent.mkdir(parents=True, exist_ok=True)

    if sys.platform == "win32":
        if target.is_file():
            subprocess.Popen(["explorer", "/select,", str(target)])
        else:
            subprocess.Popen(["explorer", str(target)])
    elif sys.platform == "darwin":
        if target.is_file():
            subprocess.Popen(["open", "-R", str(target)])
        else:
            subprocess.Popen(["open", str(target)])
    else:
        dir_target = target if target.is_dir() else target.parent
        subprocess.Popen(["xdg-open", str(dir_target)])

    return {"ok": True, "opened_path": str(target)}


def pick_folder(initial: str = "", prompt: str = "Choose a folder") -> dict[str, Any]:
    """Open the operating system's folder chooser on this machine and return the chosen path.

    The Workbench server runs on the user's own computer, so the dialog appears on their screen
    whether they use the desktop window or a browser tab.
    """
    start = Path(initial).expanduser() if initial.strip() else Path.home()
    while not start.is_dir() and start != start.parent:
        start = start.parent
    try:
        if sys.platform == "darwin":
            cmd = [
                "osascript",
                "-e", "on run argv",
                "-e", f'set f to choose folder with prompt "{prompt}" default location (POSIX file (item 1 of argv))',
                "-e", "return POSIX path of f",
                "-e", "end run",
                str(start),
            ]
        elif sys.platform.startswith("win"):
            script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
                f"$d.Description = '{prompt}'; $d.SelectedPath = $args[0]; "
                "if ($d.ShowDialog() -eq 'OK') { $d.SelectedPath }"
            )
            cmd = ["powershell", "-NoProfile", "-STA", "-Command", script, str(start)]
        elif shutil.which("zenity"):
            cmd = ["zenity", "--file-selection", "--directory", f"--title={prompt}", f"--filename={start}/"]
        elif shutil.which("kdialog"):
            cmd = ["kdialog", "--getexistingdirectory", str(start), "--title", prompt]
        else:
            raise ValueError("No folder chooser is available here. Type the folder path instead.")
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": True, "cancelled": True, "path": ""}
    except OSError as exc:
        raise ValueError(f"Could not open the folder chooser ({exc}). Type the folder path instead.") from exc
    chosen = done.stdout.strip()
    if done.returncode != 0 or not chosen:
        return {"ok": True, "cancelled": True, "path": ""}
    return {"ok": True, "cancelled": False, "path": str(Path(chosen).resolve())}


def update_storage_preferences(current_workspace: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Save user-approved storage directories / system SDK preference and ensure workspace folders."""
    from qalprit.desktop import ensure_workspace
    from qalprit.doctor import discover_system_software
    from qalprit.paths import save_user_settings

    updates: dict[str, Any] = {}
    if "data_dir" in payload:
        raw_data = str(payload.get("data_dir") or "").strip()
        if raw_data:
            data_path = Path(raw_data).expanduser().resolve()
            data_path.mkdir(parents=True, exist_ok=True)
            updates["data_dir"] = str(data_path)
        else:
            updates["data_dir"] = ""

    new_workspace = current_workspace.resolve()
    if "workspace_dir" in payload:
        raw_ws = str(payload.get("workspace_dir") or "").strip()
        if raw_ws:
            new_workspace = ensure_workspace(Path(raw_ws).expanduser().resolve())
            updates["workspace_dir"] = str(new_workspace)
        else:
            updates["workspace_dir"] = ""

    if "prefer_existing_system_sdk" in payload:
        updates["prefer_existing_system_sdk"] = bool(payload.get("prefer_existing_system_sdk"))
    if "show_device_window" in payload:
        updates["show_device_window"] = bool(payload.get("show_device_window"))

    saved = save_user_settings(updates)
    from qalprit.desktop import _enclosing_git_root

    return {
        "ok": True,
        "settings": saved,
        "workspace_dir": str(new_workspace),
        "inside_git_repo": _enclosing_git_root(new_workspace) is not None,
        "preflight": discover_system_software(new_workspace),
    }


def run_workspace_validation(
    project_root: Path,
    *,
    suite: str | None = None,
    env_name: str | None = None,
    platform: str | None = None,
    app_path_str: str = "",
) -> dict[str, Any]:
    """Run static validation over specs/flows/screens/env and serialize issues."""
    resolved_app: Path | None = None
    if app_path_str.strip():
        cand = Path(app_path_str.strip())
        resolved_app = cand if cand.is_absolute() else (project_root / cand)
    res = validate_project(
        project_root,
        env_name=env_name or None,
        suite=suite or None,
        platform=platform or None,
        app_path=resolved_app,
    )
    return {
        "ok": res.ok,
        "specs_count": len(res.specs),
        "flows_count": len(res.flows),
        "errors": [{"location": i.location, "message": i.message} for i in res.errors],
        "warnings": [{"location": i.location, "message": i.message} for i in res.warnings],
    }


def journey_workflow_datasets(project_root: Path, spec: Any) -> DatasetBundle | None:
    """Data rows of the workflow a journey runs, when it runs exactly one workflow that has rows."""
    names: list[str] = []
    for step in [*getattr(spec, "setup", []), *getattr(spec, "steps", []), *getattr(spec, "teardown", [])]:
        if getattr(step, "type", "") == "run_flow":
            name = str((step.params or {}).get("flow") or "").strip()
            if name and name not in names:
                names.append(name)
    with_rows = [b for b in (load_datasets(project_root, "flow", n) for n in names) if b.rows]
    return with_rows[0] if len(with_rows) == 1 else None


_MISSING_VAR_RE = re.compile(r"Missing environment variable '\$\{([^}]+)\}'")


def explain_validation_errors(errors: list[Any], env_name: str, limit: int = 4) -> str:
    """Turn validation errors into a short message that says what to fix.

    Missing ``${variable}`` errors are grouped into one line that names the test files and
    the two places a value can come from. Other errors are listed once each.
    """
    missing: list[str] = []
    sources: list[str] = []
    other: list[str] = []
    for err in errors:
        msg = str(getattr(err, "message", err))
        m = _MISSING_VAR_RE.search(msg)
        if m:
            if m.group(1) not in missing:
                missing.append(m.group(1))
            stem = Path(str(getattr(err, "file", "") or "")).stem
            if stem and stem not in sources:
                sources.append(stem)
        elif msg not in other:
            other.append(msg)
    lines: list[str] = []
    if missing:
        names = ", ".join("${" + v + "}" for v in missing)
        where = " and ".join(sources[:3]) if sources else "This test"
        verb = "uses" if len(sources) <= 1 else "use"
        lines.append(
            f"{where} {verb} {names}, but nothing gives {'it' if len(missing) == 1 else 'them'} a value. "
            f"Add a data row for it under Variables & datasets, "
            f"or add {'it' if len(missing) == 1 else 'them'} to the '{env_name}' environment in Settings."
        )
    lines.extend(other[:limit])
    if len(other) > limit:
        lines.append(f"...and {len(other) - limit} more.")
    return "\n".join(lines) or "The tests did not pass validation."


class RunJobManager:
    """Thread-safe coordinator for runs started from the QAlprit Workbench UI."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._active_mgr: AppiumManager | None = None
        self._worker: threading.Thread | None = None
        self._started_monotonic: float | None = None
        self._results_dir: Path | None = None
        self._state: dict[str, Any] = {
            "running": False,
            "run_id": "",
            "status": "idle",
            "phase": "Idle",
            "progress_pct": 0,
            "steps": None,
            "elapsed_sec": 0.0,
            "logs": [],
            "report_url": "",
            "summary": None,
            "error": "",
            "error_detail": "",
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            elapsed = self._state["elapsed_sec"]
            if self._state["running"] and self._started_monotonic is not None:
                elapsed = round(time.monotonic() - self._started_monotonic, 1)
            return {
                "running": self._state["running"],
                "run_id": self._state["run_id"],
                "status": self._state["status"],
                "phase": self._state["phase"],
                "progress_pct": self._state["progress_pct"],
                "steps": dict(self._state["steps"]) if self._state.get("steps") else None,
                "elapsed_sec": elapsed,
                "logs": list(self._state["logs"]),
                "report_url": self._state["report_url"],
                "summary": self._state["summary"],
                "error": self._state["error"],
                "error_detail": self._state.get("error_detail", ""),
            }

    def latest_screenshot(self) -> Path | None:
        """Newest step screenshot of the current or last run, for the live view on the run card."""
        with self._lock:
            run_id = self._state["run_id"]
            root = self._results_dir
        if not run_id or root is None or not root.is_dir():
            return None
        newest: tuple[float, Path] | None = None
        # A dataset batch writes each row into <run id>_<nn>_<row>, so look at those folders too.
        for run_dir in root.glob(f"{glob_escape(run_id)}*"):
            shots = run_dir / "screenshots"
            if not shots.is_dir():
                continue
            for png in shots.rglob("*.png"):
                if png.name.endswith("_REF.png"):
                    continue
                try:
                    mtime = png.stat().st_mtime
                except OSError:
                    continue
                if newest is None or mtime > newest[0]:
                    newest = (mtime, png)
        return newest[1] if newest else None

    def clear(self) -> dict[str, Any]:
        """Hide a finished, stopped or failed run from the Workbench. A running job is left alone."""
        with self._lock:
            if self._state["running"]:
                return {"ok": False, "running": True}
            self._state = {
                "running": False,
                "run_id": "",
                "status": "idle",
                "phase": "Idle",
                "progress_pct": 0,
                "steps": None,
                "elapsed_sec": 0.0,
                "logs": [],
                "report_url": "",
                "summary": None,
                "error": "",
                "error_detail": "",
            }
            self._started_monotonic = None
        return {"ok": True, "running": False}

    def log_text(self) -> tuple[str, str]:
        """Return (file name, text) for the last run's log, with the full error detail at the end."""
        st = self.status()
        run_id = st["run_id"] or "run"
        lines = [
            "QAlprit run log",
            f"Run: {st['run_id'] or '-'}",
            f"Status: {st['status']}",
            f"Elapsed: {st['elapsed_sec']} s",
            "",
            *st["logs"],
        ]
        if st["error"]:
            lines += ["", "Error:", st["error"]]
        if st["error_detail"]:
            lines += ["", "Error details:", st["error_detail"]]
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", run_id)
        return f"qalprit-{safe}.log", "\n".join(lines) + "\n"

    def _append_log(self, line: str) -> None:
        with self._lock:
            self._state["logs"].append(line)

    def _set_progress(self, phase: str, pct: int) -> None:
        with self._lock:
            if self._state["status"] != "stopping":
                self._state["phase"] = phase
            self._state["progress_pct"] = max(0, min(100, pct))

    def _on_step_progress(self, event: dict[str, Any], row_index: int = 1, row_total: int = 1, row_name: str = "") -> None:
        """Keep the step counts for the progress bar. The bar covers every test and data row in the run."""
        fraction = (row_index - 1 + float(event.get("run_fraction") or 0.0)) / max(1, row_total)
        with self._lock:
            if not self._state["running"]:
                return
            self._state["steps"] = {**event, "row_index": row_index, "row_total": row_total, "row_name": row_name}
            # A block adds steps and a retry starts over, so never let the bar move back.
            # 100 is kept for a run whose report is ready.
            self._state["progress_pct"] = max(self._state["progress_pct"], min(99, int(fraction * 100)))

    def stop(self) -> dict[str, Any]:
        """Request cancellation of the active test run and stop Appium if active."""
        with self._lock:
            if not self._state["running"]:
                return {"ok": True, "running": False, "status": self._state["status"]}
            self._cancel_event.set()
            BROKER.abort()
            self._state["status"] = "stopping"
            self._state["phase"] = "Stopping"
            run_id = self._state["run_id"]
            self._state["logs"].append(f"[{run_id}] Stop requested by user — halting test run...")
            mgr, worker = self._active_mgr, self._worker

        def _force() -> None:
            # The run stops at its next device command. One that hangs is cut off by closing Appium.
            if worker is not None:
                worker.join(timeout=3.0)
                if not worker.is_alive():
                    return
            # Until the run ends, so a server that was still starting is closed as well.
            while mgr is not None:
                try:
                    mgr.__exit__(None, None, None)
                except Exception:
                    pass
                if worker is None:
                    return
                worker.join(timeout=1.0)
                if not worker.is_alive():
                    return

        threading.Thread(target=_force, name="qalprit-stop-run", daemon=True).start()
        return {"ok": True, "running": True, "status": "stopping"}

    def start(self, project_root: Path, results_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
        platform = str(payload.get("platform") or "android").lower()
        default_dev = "ios_simulator" if platform == "ios" else "android_emulator"
        device_profile = str(payload.get("device_profile") or default_dev)
        env_name = str(payload.get("env_name") or "qa")
        suite = str(payload.get("suite") or "").strip() or None
        spec_id = str(payload.get("spec_id") or "").strip() or None
        flow_name = str(payload.get("flow_name") or "").strip() or None
        retries = max(0, int(payload.get("retries") or 0))
        dry_run = bool(payload.get("dry_run", False))
        raw_redact = payload.get("redact_screenshots")
        redact_override: bool | None = None if raw_redact is None else bool(raw_redact)
        screenshot_mode = normalize_screenshot_mode(payload.get("screenshots"))
        reset_override = str(payload.get("reset_mode") or "").strip() or None
        ai_review_after = bool(payload.get("ai_review"))
        ai_provider = str(payload.get("ai_provider") or "").strip() or None

        def _ai_review(target_dir: Path) -> None:
            """Optional AI check after a run. Its failure never changes the run's result."""
            from qalprit.ai_review import review_run_dir

            self._set_progress("Checking screenshots with AI", self.status()["progress_pct"])
            # In its own thread, so Stop does not wait for the AI provider.
            box: dict[str, Any] = {}

            def _review() -> None:
                try:
                    box["out"] = review_run_dir(project_root, target_dir, provider=ai_provider)
                except Exception as exc:
                    box["error"] = exc

            th = threading.Thread(target=_review, name="qalprit-ai-check", daemon=True)
            th.start()
            while th.is_alive():
                if self._cancel_event.is_set():
                    self._append_log("AI check left unfinished. The test results are saved.")
                    return
                th.join(timeout=0.25)
            if "error" in box:
                self._append_log(f"AI check skipped: {box['error']}")
                return
            out = box["out"]
            for t in out.get("tests") or []:
                fails = sum(1 for v in (t.get("steps") or {}).values() if v.get("verdict") == "fail")
                note = f" ({t['error']})" if t.get("error") else ""
                self._append_log(f"AI check {t['id']}: {len(t.get('steps') or {})} step(s) checked, {fails} flagged{note}.")
        run_datasets = bool(payload.get("run_datasets", False))
        requested_dataset_names = [
            str(n).strip() for n in (payload.get("dataset_names") or []) if str(n).strip()
        ]
        app_raw = str(payload.get("app_path") or "").strip()

        resolved_app: Path | None = None
        if app_raw:
            cand = Path(app_raw)
            resolved_app = cand if cand.is_absolute() else (project_root / cand)
            resolved_app = resolved_app.resolve()

        val = validate_project(
            project_root,
            env_name=env_name,
            suite=None if flow_name else suite,
            platform=platform,
            app_path=resolved_app if not dry_run else None,
            spec_id=None if flow_name else spec_id,
            flow_name=flow_name,
        )
        if not val.ok:
            raise ValueError(explain_validation_errors(val.errors, env_name))
        profile = _resolve_device_profile(val.devices, device_profile, platform)
        env_cfg = val.environments[env_name]
        specs: list[TestSpec] = list(val.specs)
        if not specs:
            if spec_id:
                raise ValueError(f"Journey '{spec_id}' did not match platform '{platform}' or suite '{suite or 'all'}'.")
            all_specs, _ = load_specs(project_root / "specs")
            flows_map, _ = load_flows(project_root / "flows")
            if all_specs:
                other_plat = [
                    f"{s.id} [{','.join(s.platforms)}]"
                    for s in all_specs
                    if (not suite or s.suite == suite) and platform not in s.platforms
                ]
                if other_plat:
                    sample = ", ".join(other_plat[:4])
                    flow_hint = (
                        f" Or pick a saved Workflow ({len(flows_map)} in flows/)."
                        if flows_map
                        else ""
                    )
                    raise ValueError(
                        f"No matching test journeys found for platform '{platform}' in suite '{suite or 'all'}'. "
                        f"Found {len(other_plat)} journey(s) targeting other platforms: {sample}. "
                        f"Enable '{platform}' in Step 3 Target Platforms or switch Platform above.{flow_hint}"
                    )
                other_suites = sorted({s.suite for s in all_specs if suite and s.suite != suite})
                if other_suites:
                    raise ValueError(
                        f"No matching test journeys found in suite '{suite}' for platform '{platform}'. "
                        f"Found journeys in suite(s): {', '.join(other_suites)}. Clear Suite Filter to run all suites."
                    )
            if flows_map:
                raise ValueError(
                    f"No test journeys found in specs/. Select a saved Workflow ({len(flows_map)} available in Step 4) "
                    "or create a Test Journey in Step 3."
                )
            raise ValueError("No matching test journeys found to run. Record a Workflow in Step 2 or create a Test Journey in Step 3.")

        if resolved_app is None and not dry_run:
            # No app file: run against the app already installed on the device.
            problems = installed_app_problems(specs, val.flows, env_cfg, platform, reset_override or "")
            if problems:
                raise ValueError("Cannot run without an app file. " + " ".join(problems))

        app_note = ""
        if not dry_run:
            env_cfg, app_note = env_for_app_file(env_cfg, resolved_app, platform)

        dataset_bundle: DatasetBundle | None = None
        selected_rows: list[DatasetRow] = []
        if run_datasets or requested_dataset_names:
            ds_kind: str = "flow" if flow_name else "spec"
            ds_target: str = flow_name or (spec_id or (specs[0].id if len(specs) == 1 else ""))
            if ds_target:
                dataset_bundle = load_datasets(project_root, ds_kind, ds_target)  # type: ignore[arg-type]
                if ds_kind == "spec" and not dataset_bundle.rows:
                    # A journey without rows of its own uses the rows of the one workflow it runs.
                    spec_obj = next((s for s in specs if s.id == ds_target), None)
                    flow_bundle = journey_workflow_datasets(project_root, spec_obj) if spec_obj else None
                    if flow_bundle is not None:
                        dataset_bundle = flow_bundle
                if requested_dataset_names:
                    wanted = set(requested_dataset_names)
                    selected_rows = [r for r in dataset_bundle.rows if r.name in wanted]
                else:
                    selected_rows = [r for r in dataset_bundle.rows if r.selected]
            if (run_datasets or requested_dataset_names) and not selected_rows:
                raise ValueError(f"No selected datasets found for '{ds_target}'. Select at least one dataset row or import a CSV.")

        if dry_run:
            return {
                "dry_run": True,
                "platform": platform,
                "device_profile": device_profile,
                "env_name": env_name,
                "spec_id": spec_id or "",
                "flow_name": flow_name or "",
                "dataset_count": len(selected_rows),
                "datasets": [r.name for r in selected_rows],
                "specs": [
                    {
                        "id": s.id,
                        "title": s.title,
                        "suite": s.suite,
                        "reset": reset_override or s.reset,
                        "steps": len(s.steps),
                    }
                    for s in specs
                ],
            }

        is_batch = len(selected_rows) > 0
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("A test run is already in progress. Wait for completion before starting another.")
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            run_id = f"{stamp}_batch" if is_batch else f"{stamp}_{platform}_{env_name}"
            self._cancel_event.clear()
            self._active_mgr = None
            self._started_monotonic = time.monotonic()
            self._results_dir = results_dir
            init_msg = (
                f"[{run_id}] Validated {len(selected_rows)} dataset(s) for {flow_name or spec_id or suite}. Starting Appium session..."
                if is_batch
                else f"[{run_id}] Validated {len(specs)} journey(s). Starting Appium session..."
            )
            self._state = {
                "running": True,
                "run_id": run_id,
                "status": "running",
                "phase": "Starting Appium",
                "progress_pct": 0,
                "steps": None,
                "elapsed_sec": 0.0,
                "logs": [init_msg] + ([f"[{run_id}] {app_note}"] if app_note else []),
                "report_url": "",
                "summary": None,
                "error": "",
                "error_detail": "",
            }

        def _worker() -> None:
            run_dir = results_dir / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            appium_log_path = run_dir / "appium.log"
            masker = val.env_ctx.masker if val.env_ctx else None
            shared_driver: Any = None

            @contextmanager
            def _close_shared() -> Iterator[None]:
                # A batch keeps one session open. Close it before Appium, also when the run is stopped.
                nonlocal shared_driver
                try:
                    yield
                finally:
                    if shared_driver is not None:
                        try:
                            shared_driver.quit()
                        except Exception:
                            pass
                        shared_driver = None

            try:
                mgr = AppiumManager(log_path=appium_log_path, masker=masker)
                with self._lock:
                    self._active_mgr = mgr
                with mgr, _close_shared():
                    if self._cancel_event.is_set():
                        raise InterruptedError("Stopped by user.")
                    if is_batch:
                        batch_t0 = time.monotonic()
                        child_entries: list[dict[str, Any]] = []
                        total_passed = 0
                        total_failed = 0
                        total_skipped = 0
                        total_ds = len(selected_rows)
                        secret_cols = dataset_bundle.secret_columns if dataset_bundle else []
                        target_label = flow_name or (spec_id or (specs[0].id if specs else "batch"))
                        for idx, row in enumerate(selected_rows, start=1):
                            if self._cancel_event.is_set():
                                raise InterruptedError("Stopped by user.")
                            pct = min(99, int((idx - 1) / max(1, total_ds) * 100))
                            self._set_progress(f"Dataset {idx}/{total_ds}: {row.name}", pct)
                            self._append_log(f"[{run_id}] Running dataset {idx}/{total_ds}: '{row.name}'...")
                            resolved_ds_vars = resolve_dataset_vars(
                                row,
                                val.env_ctx,  # type: ignore[arg-type]
                                secret_cols,
                                extra_env_vars=env_cfg.as_env_vars(),
                            )
                            sub_id = f"{run_id}_{idx:02d}_{_safe_slug(row.name, 'row')}"
                            sub_dir = results_dir / sub_id
                            sub_dir.mkdir(parents=True, exist_ok=True)
                            runner = TestRunner(
                                driver_factory=lambda auto_accept: create_appium_driver(
                                    mgr.url,
                                    profile,
                                    env_cfg,
                                    app_path=resolved_app,
                                    auto_accept_alerts=auto_accept,
                                ),
                                profile=profile,
                                profile_name=device_profile,
                                env_name=env_name,
                                env_cfg=env_cfg,
                                env_ctx=val.env_ctx,  # type: ignore[arg-type]
                                screens=val.screens,  # type: ignore[arg-type]
                                flows=val.flows,
                                run_dir=sub_dir,
                                project_root=project_root,
                                run_id=sub_id,
                                app_path=resolved_app,
                                suite=f"workflow:{flow_name}" if flow_name else (suite or "all"),
                                tags=[],
                                retries=retries,
                                redact_screenshots=redact_override,
                                screenshots=screenshot_mode,
                                dataset_vars=resolved_ds_vars,
                                batch_id=run_id,
                                dataset_name=row.name,
                                dataset_expected=row.expected,
                                reset_override=reset_override,
                                should_stop=self._cancel_event.is_set,
                                on_progress=lambda ev, i=idx, name=row.name: self._on_step_progress(ev, i, total_ds, name),
                            )
                            sub_res = runner.run(
                                specs,
                                appium_log_rel=None,
                                existing_driver=shared_driver,
                                close_driver=False,
                            )
                            shared_driver = runner._last_driver
                            if sub_res.interrupted and self._cancel_event.is_set():
                                raise InterruptedError("Stopped by user.")
                            write_results_json(sub_res, sub_dir / "results.json", masker=masker)
                            generate_reports(sub_res, sub_dir, masker=masker)
                            if ai_review_after:
                                _ai_review(sub_dir)
                            sub_status = (
                                "failed"
                                if sub_res.summary.failed > 0
                                else ("skipped" if sub_res.summary.skipped == sub_res.summary.total else "passed")
                            )
                            if sub_status == "passed":
                                total_passed += 1
                            elif sub_status == "failed":
                                total_failed += 1
                            else:
                                total_skipped += 1
                            first_err = next((t.failure_reason for t in sub_res.tests if t.failure_reason), "")
                            child_entries.append(
                                {
                                    "run_id": sub_id,
                                    "dir_name": sub_id,
                                    "dataset_name": row.name,
                                    "dataset_expected": row.expected,
                                    "status": sub_status,
                                    "duration_ms": sub_res.summary.duration_ms,
                                    "error": first_err or "",
                                }
                            )
                        batch_summary = {
                            "total": total_ds,
                            "passed": total_passed,
                            "failed": total_failed,
                            "skipped": total_skipped,
                            "duration_ms": int((time.monotonic() - batch_t0) * 1000),
                        }
                        self._set_progress("Generating Batch Report", 99)
                        generate_batch_report(
                            {
                                "batch_id": run_id,
                                "target_label": target_label,
                                "target_kind": "flow" if flow_name else "spec",
                                "environment": env_name,
                                "platform": platform,
                                "device_name": profile.device_name,
                                "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                "summary": batch_summary,
                                "runs": child_entries,
                            },
                            run_dir,
                            masker=masker,
                        )
                        summary = batch_summary
                        report_url = f"/results/{run_id}/batch_report.html"
                    else:
                        self._set_progress("Executing Tests", 0)
                        self._append_log(f"[{run_id}] Appium ready at {mgr.url}. Executing tests...")
                        runner = TestRunner(
                            driver_factory=lambda auto_accept: create_appium_driver(
                                mgr.url,
                                profile,
                                env_cfg,
                                app_path=resolved_app,
                                auto_accept_alerts=auto_accept,
                            ),
                            profile=profile,
                            profile_name=device_profile,
                            env_name=env_name,
                            env_cfg=env_cfg,
                            env_ctx=val.env_ctx,  # type: ignore[arg-type]
                            screens=val.screens,  # type: ignore[arg-type]
                            flows=val.flows,
                            run_dir=run_dir,
                            project_root=project_root,
                            run_id=run_id,
                            app_path=resolved_app,
                            suite=f"workflow:{flow_name}" if flow_name else (suite or "all"),
                            tags=[],
                            retries=retries,
                            redact_screenshots=redact_override,
                            screenshots=screenshot_mode,
                            reset_override=reset_override,
                            should_stop=self._cancel_event.is_set,
                            on_progress=self._on_step_progress,
                        )
                        run_result = runner.run(
                            specs,
                            appium_log_rel="appium.log" if appium_log_path.exists() else None,
                        )
                        if self._cancel_event.is_set():
                            raise InterruptedError("Stopped by user.")
                        self._set_progress("Generating Report", 99)
                        write_results_json(run_result, run_dir / "results.json", masker=masker)
                        generate_reports(run_result, run_dir, masker=masker)
                        if ai_review_after:
                            _ai_review(run_dir)
                        summary = run_result.summary.model_dump()
                        report_url = f"/results/{run_id}/report.html"
                self._append_log(
                    f"[{run_id}] Finished: {summary['passed']} passed, {summary['failed']} failed, {summary['skipped']} skipped."
                )
                with self._lock:
                    elapsed = round(time.monotonic() - (self._started_monotonic or time.monotonic()), 1)
                    self._state["running"] = False
                    self._state["status"] = "completed"
                    self._state["phase"] = "Completed"
                    self._state["steps"] = None
                    self._state["progress_pct"] = 100
                    self._state["elapsed_sec"] = elapsed
                    self._state["summary"] = summary
                    self._state["report_url"] = report_url
            except (InterruptedError, KeyboardInterrupt):
                self._append_log(f"[{run_id}] Stopped by user.")
                with self._lock:
                    elapsed = round(time.monotonic() - (self._started_monotonic or time.monotonic()), 1)
                    self._state["running"] = False
                    self._state["status"] = "stopped"
                    self._state["phase"] = "Stopped"
                    self._state["elapsed_sec"] = elapsed
            except Exception as exc:
                was_stopped = self._cancel_event.is_set()
                msg = masker.mask(str(exc)) if masker else str(exc)
                # The banner and log get one readable line. The full driver text stays behind
                # "Show details" in the Workbench and in appium.log.
                short = friendly_error(msg)
                self._append_log(
                    f"[{run_id}] Stopped by user." if was_stopped else f"[{run_id}] ERROR: {short}"
                )
                with self._lock:
                    elapsed = round(time.monotonic() - (self._started_monotonic or time.monotonic()), 1)
                    self._state["running"] = False
                    self._state["elapsed_sec"] = elapsed
                    if was_stopped:
                        self._state["status"] = "stopped"
                        self._state["phase"] = "Stopped"
                    else:
                        self._state["status"] = "error"
                        self._state["phase"] = "Error"
                        self._state["error"] = short
                        self._state["error_detail"] = msg if short != msg else ""
            finally:
                with self._lock:
                    self._active_mgr = None

        t = threading.Thread(target=_worker, daemon=True)
        self._worker = t
        t.start()
        return {"dry_run": False, "started": True, "run_id": run_id}
