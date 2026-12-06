#!/usr/bin/env python3
"""Build-time ARM64-only hardening for the pinned Tauri Control Panel gitlink.

The upstream Panel only publishes windows-x64-installer update assets. When
the native ARM64 build is running, never advertise/download/execute x64
installers or attempt an incompatible in-place core replacement.

This intentionally modifies only a disposable CI checkout of the pinned
submodule, NOT the upstream repository and NOT the Sunshine source code.
"""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("Usage: python scripts/arm64_gui_compat_patch.py <gui-submodule-root>")

root = Path(sys.argv[1]).resolve()
path = root / "src-tauri" / "src" / "update.rs"
if not path.is_file():
    raise SystemExit(f"Required GUI source missing: {path}")

data = path.read_text(encoding="utf-8")


def replace_once(old: str, new: str, label: str):
    global data
    n = data.count(old)
    if n != 1:
        raise RuntimeError(f"{label}: unexpected GUI update.rs version: expected 1 anchor, found {n}")
    data = data.replace(old, new, 1)


replace_once(
    '''fn preferred_asset_type() -> &'static str {
    // The Panel only supports the Windows Installer update flow. Portable
    // archives may remain in metadata for other consumers, but are never
    // selected or downloaded here.
    "windows-x64-installer"
}''',
    '''fn preferred_asset_type() -> &'static str {
    // Native ARM64 portable Sunshine has no compatible signed x64 installer.
    // Never advertise x64 installers in its update UI.
    #[cfg(target_arch = "aarch64")]
    { "windows-arm64-installer-unavailable" }
    #[cfg(not(target_arch = "aarch64"))]
    { "windows-x64-installer" }
}''',
    "asset selection architecture guard",
)

replace_once(
    '''fn run_installer_and_wait(state: &UpdaterHelperState) -> Result<i32, String> {
    use std::os::windows::process::CommandExt;''',
    '''fn run_installer_and_wait(state: &UpdaterHelperState) -> Result<i32, String> {
    #[cfg(target_arch = "aarch64")]
    {
        let _ = state;
        return Err("ARM64 portable build: x64 installer auto-update is disabled".to_string());
    }
    #[cfg(not(target_arch = "aarch64"))]
    {
        use std::os::windows::process::CommandExt;''',
    "installer execution architecture guard open",
)

replace_once(
    '''    Ok(status.code().unwrap_or(-1))
}

#[cfg(target_os = "windows")]
fn write_updater_result(''',
    '''        Ok(status.code().unwrap_or(-1))
    }
}

#[cfg(target_os = "windows")]
fn write_updater_result(''',
    "installer execution architecture guard close",
)

replace_once(
    '''pub async fn download_update(
    url: String,
    fallback_url: Option<String>,
    filename: String,
    expected_size: Option<u64>,
    expected_sha256: Option<String>,
    asset_type: Option<String>,
    target_version: Option<String>,
    only_source: Option<String>,
    app_handle: AppHandle,
) -> Result<serde_json::Value, DownloadCommandError> {
    validate_download_url(&url, Some(&filename))''',
    '''pub async fn download_update(
    url: String,
    fallback_url: Option<String>,
    filename: String,
    expected_size: Option<u64>,
    expected_sha256: Option<String>,
    asset_type: Option<String>,
    target_version: Option<String>,
    only_source: Option<String>,
    app_handle: AppHandle,
) -> Result<serde_json::Value, DownloadCommandError> {
    #[cfg(target_arch = "aarch64")]
    {
        let _ = (
            &url,
            &fallback_url,
            &filename,
            &expected_size,
            &expected_sha256,
            &asset_type,
            &target_version,
            &only_source,
            &app_handle,
        );
        return Err(DownloadCommandError::new(
            DownloadErrorCode::FilePreparationFailed,
            "ARM64 portable build: installer updates are not supported".to_string(),
        ));
    }
    #[cfg(not(target_arch = "aarch64"))]
    validate_download_url(&url, Some(&filename))''',
    "installer download architecture guard",
)

path.write_text(data, encoding="utf-8", newline="\n")
print("Applied ARM64-only GUI updater safety guards to pinned Control Panel checkout")
