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

crash_win_path = root / "src-tauri" / "src" / "crash" / "win.rs"
if not crash_win_path.is_file():
    raise SystemExit(f"Required GUI crash source missing: {crash_win_path}")

crash_data = crash_win_path.read_text(encoding="utf-8")


def replace_crash_once(old: str, new: str, label: str):
    global crash_data
    n = crash_data.count(old)
    if n != 1:
        raise RuntimeError(f"{label}: unexpected GUI crash/win.rs version: expected 1 anchor, found {n}")
    crash_data = crash_data.replace(old, new, 1)


replace_crash_once(
    '''use windows::Win32::System::Diagnostics::Debug::{
    AddVectoredExceptionHandler, CONTEXT, EXCEPTION_POINTERS, EXCEPTION_RECORD, MINIDUMP_EXCEPTION_INFORMATION, MiniDumpNormal,
    MiniDumpWithThreadInfo, MiniDumpWithUnloadedModules, MiniDumpWriteDump, RtlCaptureContext,
    RtlCaptureStackBackTrace, RtlLookupFunctionEntry, RtlVirtualUnwind, SetUnhandledExceptionFilter, UNW_FLAG_NHANDLER,
};''',
    '''use windows::Win32::System::Diagnostics::Debug::{
    AddVectoredExceptionHandler, CONTEXT, EXCEPTION_POINTERS, EXCEPTION_RECORD, MINIDUMP_EXCEPTION_INFORMATION, MiniDumpNormal,
    MiniDumpWithThreadInfo, MiniDumpWithUnloadedModules, MiniDumpWriteDump, RtlCaptureContext,
    RtlCaptureStackBackTrace, SetUnhandledExceptionFilter,
};
#[cfg(target_arch = "x86_64")]
use windows::Win32::System::Diagnostics::Debug::{RtlLookupFunctionEntry, RtlVirtualUnwind, UNW_FLAG_NHANDLER};

#[cfg(target_arch = "aarch64")]
#[link(name = "ntdll")]
unsafe extern "system" {
    fn RtlLookupFunctionEntry(control_pc: u64, image_base: *mut u64, history_table: *mut core::ffi::c_void) -> *mut core::ffi::c_void;
    fn RtlVirtualUnwind(
        handler_type: u32,
        image_base: u64,
        control_pc: u64,
        function_entry: *mut core::ffi::c_void,
        context_record: *mut CONTEXT,
        handler_data: *mut *mut core::ffi::c_void,
        establisher_frame: *mut u64,
        context_pointers: *mut core::ffi::c_void,
    ) -> *mut core::ffi::c_void;
}

#[cfg(target_arch = "x86_64")]
fn context_pc(ctx: &CONTEXT) -> u64 {
    ctx.Rip
}

#[cfg(target_arch = "aarch64")]
fn context_pc(ctx: &CONTEXT) -> u64 {
    ctx.Pc
}''',
    "crash win.rs imports and context_pc",
)

replace_crash_once(
    '''/// Frames of a context from the unwind data of the images; stops at a stack it cannot read.
fn unwind(mut ctx: CONTEXT, frames: &mut [Frame; FRAME_CAP]) -> usize {
    let mut n = 0;
    while n < FRAME_CAP {
        let pc = ctx.Rip;
        if pc == 0 {
            break;
        }
        frames[n] = resolve(pc);
        n += 1;
        if !readable(ctx.Rsp) {
            break;
        }
        // frames after the first are return addresses: look the function up one byte earlier
        let lookup = if n > 1 { pc - 1 } else { pc };
        let mut image_base = 0u64;
        // SAFETY: the lookup reads the images' unwind tables; the unwind stays inside the stack the check above found readable.
        unsafe {
            let entry = RtlLookupFunctionEntry(lookup, &mut image_base, None);
            if entry.is_null() {
                ctx.Rip = *(ctx.Rsp as *const u64);
                ctx.Rsp += 8;
            } else {
                let mut handler_data = core::ptr::null_mut();
                let mut frame_pointer = 0u64;
                RtlVirtualUnwind(UNW_FLAG_NHANDLER, image_base, lookup, entry, &mut ctx, &mut handler_data, &mut frame_pointer, None);
            }
        }
    }
    n
}''',
    '''/// Frames of a context from the unwind data of the images; stops at a stack it cannot read.
#[cfg(target_arch = "x86_64")]
fn unwind(mut ctx: CONTEXT, frames: &mut [Frame; FRAME_CAP]) -> usize {
    let mut n = 0;
    while n < FRAME_CAP {
        let pc = ctx.Rip;
        if pc == 0 {
            break;
        }
        frames[n] = resolve(pc);
        n += 1;
        if !readable(ctx.Rsp) {
            break;
        }
        // frames after the first are return addresses: look the function up one byte earlier
        let lookup = if n > 1 { pc - 1 } else { pc };
        let mut image_base = 0u64;
        // SAFETY: the lookup reads the images' unwind tables; the unwind stays inside the stack the check above found readable.
        unsafe {
            let entry = RtlLookupFunctionEntry(lookup, &mut image_base, None);
            if entry.is_null() {
                ctx.Rip = *(ctx.Rsp as *const u64);
                ctx.Rsp += 8;
            } else {
                let mut handler_data = core::ptr::null_mut();
                let mut frame_pointer = 0u64;
                RtlVirtualUnwind(UNW_FLAG_NHANDLER, image_base, lookup, entry, &mut ctx, &mut handler_data, &mut frame_pointer, None);
            }
        }
    }
    n
}

/// Frames of a context from the unwind data of the images; stops at a stack it cannot read.
#[cfg(target_arch = "aarch64")]
fn unwind(mut ctx: CONTEXT, frames: &mut [Frame; FRAME_CAP]) -> usize {
    let mut n = 0;
    while n < FRAME_CAP {
        let pc = ctx.Pc;
        if pc == 0 {
            break;
        }
        frames[n] = resolve(pc);
        n += 1;
        if !readable(ctx.Sp) {
            break;
        }
        // frames after the first are return addresses: look the function up one instruction earlier
        let lookup = if n > 1 && pc >= 4 { pc - 4 } else { pc };
        let mut image_base = 0u64;
        // SAFETY: the lookup reads the images' unwind tables; the unwind stays inside the stack the check above found readable.
        unsafe {
            let entry = RtlLookupFunctionEntry(lookup, &mut image_base, core::ptr::null_mut());
            if entry.is_null() {
                break;
            } else {
                let mut handler_data = core::ptr::null_mut();
                let mut frame_pointer = 0u64;
                RtlVirtualUnwind(0, image_base, lookup, entry, &mut ctx, &mut handler_data, &mut frame_pointer, core::ptr::null_mut());
                if ctx.Pc == pc {
                    break;
                }
            }
        }
    }
    n
}''',
    "crash win.rs unwind",
)

replace_crash_once(
    "    write_meta(stem.as_str(), kind, code, &[resolve(request.ctx.Rip)]);",
    "    write_meta(stem.as_str(), kind, code, &[resolve(context_pc(&request.ctx))]);",
    "crash win.rs write_reports pc",
)

replace_crash_once(
    "                request.rec.ExceptionAddress = request.ctx.Rip as *mut core::ffi::c_void;",
    "                request.rec.ExceptionAddress = context_pc(&request.ctx) as *mut core::ffi::c_void;",
    "crash win.rs report_and_die pc",
)

crash_win_path.write_text(crash_data, encoding="utf-8", newline="\n")
print("Applied ARM64-only crash unwind fixes to pinned Control Panel checkout")
