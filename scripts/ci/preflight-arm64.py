#!/usr/bin/env python3
"""Local zero-dependency preflight validator for Windows ARM64 builds.

Run before pushing to arm64-main so workflow, CMake, C++ ARM64/libc++,
Panel Rust aarch64 patch, and Web UI issues are caught in seconds locally:
    py -3 scripts/ci/preflight-arm64.py
"""
from __future__ import annotations

import json
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class CheckContext:
    def __init__(self) -> None:
        self.failures: list[str] = []

    def fail(self, stage: str, message: str) -> None:
        self.failures.append(f"[{stage}] {message}")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def strip_c_comments_preserve_lines(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    in_line_comment = False
    in_block_comment = False
    in_string: str | None = None

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                out.append("\n")
            else:
                out.append(" ")
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                out.append("  ")
                i += 2
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                out.append(" ")
                i += 1
            continue

        if in_string is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == in_string:
                in_string = None
            i += 1
            continue

        if ch in ('"', "'"):
            in_string = ch
            out.append(ch)
            i += 1
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            out.append("  ")
            i += 2
            continue

        if ch == "/" and nxt == "*":
            in_block_comment = True
            out.append("  ")
            i += 2
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def join_preprocessor_lines(lines: list[str]) -> list[tuple[int, str]]:
    joined: list[tuple[int, str]] = []
    i = 0
    while i < len(lines):
        start_no = i + 1
        line = lines[i]
        while line.rstrip().endswith("\\") and i + 1 < len(lines):
            line = line.rstrip()[:-1] + " " + lines[i + 1].lstrip()
            i += 1
        joined.append((start_no, line))
        i += 1
    return joined


def is_x86_guard_expr(expr: str) -> bool:
    positive_x86 = bool(
        re.search(
            r"\b(?:_M_X64|_M_AMD64|__x86_64__|_M_IX86|__i386|STBI_SSE2|STBI__X64_TARGET|STBI__X86_TARGET)\b",
            expr,
        )
    )
    not_arm64 = bool(
        re.search(r"!\s*defined\s*\(\s*_M_ARM64\s*\)", expr)
        and re.search(r"!\s*defined\s*\(\s*__aarch64__\s*\)", expr)
    )
    if re.search(r"!\s*defined\s*\(\s*(?:_M_X64|_M_AMD64|__x86_64__|_M_IX86|__i386)\s*\)", expr):
        positive_x86 = False
    return positive_x86 or not_arm64


def is_arm64_guard_expr(expr: str) -> bool:
    return bool(
        re.search(r"defined\s*\(\s*(?:_M_ARM64|__aarch64__)\s*\)", expr)
        and not re.search(r"!\s*defined\s*\(\s*(?:_M_ARM64|__aarch64__)\s*\)", expr)
    )


def stage_workflows(ctx: CheckContext) -> None:
    stage = "Stage 1: Workflows & LF"
    workflows_dir = ROOT / ".github" / "workflows"
    arm_wf = workflows_dir / "release-windows-arm64.yml"
    if not arm_wf.is_file():
        ctx.fail(stage, "Missing .github/workflows/release-windows-arm64.yml")
        return

    for wf in sorted(workflows_dir.glob("*.yml")):
        if wf.name == "release-windows-arm64.yml":
            continue
        content = read_text(wf)
        m = re.search(r"(?m)^on:\s*(.*?)(?=^[A-Za-z0-9_-]+:|\Z)", content, flags=re.S)
        if not m:
            ctx.fail(stage, f"{wf.name}: missing top-level on: section")
            continue
        on_block = m.group(1)
        for bad in ("push:", "pull_request:", "schedule:", "pull_request_target:"):
            if re.search(rf"(?m)^\s+{re.escape(bad)}", on_block):
                ctx.fail(stage, f"{wf.name}: upstream auto-trigger '{bad}' is still enabled")

    wf_text = read_text(arm_wf)
    if re.search(r"\$\{\{[^}]*(?<![.\w])inputs\.", wf_text):
        ctx.fail(stage, "release-windows-arm64.yml uses bare inputs.* instead of github.event.inputs.*")

    if wf_text.count("${{") != wf_text.count("}}"):
        ctx.fail(stage, "release-windows-arm64.yml has unbalanced '${{' and '}}' delimiters")

    referenced_files = [
        "scripts/ci/init-submodules.sh",
        "scripts/ci/foundation-ui.sha",
        "scripts/check-arm64-pe.py",
        "scripts/arm64_gui_compat_patch.py",
        "scripts/vdd/apply_zako_vdd_arm64_patch.py",
        "scripts/woa/install-signed-arm64-drivers.ps1",
        "src_assets/windows/misc/vdd/vdd-device-helper.ps1",
        "README-WOA-ARM64.md",
        ".node-version",
    ]
    for rel in referenced_files:
        if not (ROOT / rel).is_file():
            ctx.fail(stage, f"Referenced file missing: {rel}")

    lf_checked = [
        ".github/workflows/release-windows-arm64.yml",
        "scripts/check-arm64-pe.py",
        "scripts/arm64_gui_compat_patch.py",
        "scripts/vdd/apply_zako_vdd_arm64_patch.py",
        "scripts/ci/init-submodules.sh",
        "scripts/ci/preflight-arm64.py",
        "scripts/woa/install-signed-arm64-drivers.ps1",
        "src_assets/windows/misc/vdd/vdd-device-helper.ps1",
        "third_party/licenses/manifest.json",
        "README-WOA-ARM64.md",
    ]
    for rel in lf_checked:
        p = ROOT / rel
        if p.is_file() and b"\r\n" in p.read_bytes():
            ctx.fail(stage, f"{rel} contains CRLF (\\r\\n); must use LF (\\n)")


def stage_cmake(ctx: CheckContext) -> None:
    stage = "Stage 2: CMake & Packaging"
    init_sh = read_text(ROOT / "scripts/ci/init-submodules.sh")
    if "windows-arm64" not in init_sh or "dist/Windows-ARM64" not in init_sh:
        ctx.fail(stage, "scripts/ci/init-submodules.sh lacks windows-arm64 profile")

    proj_opts = read_text(ROOT / "cmake/targets/project_options.cmake")
    if not re.search(r"if\(NOT CMAKE_SYSTEM_PROCESSOR MATCHES \"\^\(ARM64\|aarch64\)\$\"\)\s*target_link_options\([^\n]*-static", proj_opts):
        ctx.fail(stage, "cmake/targets/project_options.cmake does not guard -static for ARM64")

    win_defs = read_text(ROOT / "cmake/compile_definitions/windows.cmake")
    for lib in ("libstdc++.a", "libwinpthread.a"):
        if lib not in win_defs:
            ctx.fail(stage, f"cmake/compile_definitions/windows.cmake missing {lib}")
    if not re.search(r"if\(NOT CMAKE_SYSTEM_PROCESSOR MATCHES \"\^\(ARM64\|aarch64\)\$\"\)[\s\S]*?libstdc\+\+\.a[\s\S]*?libwinpthread\.a", win_defs):
        ctx.fail(stage, "cmake/compile_definitions/windows.cmake does not guard libstdc++.a/libwinpthread.a behind ARM64 check")

    win_deps = read_text(ROOT / "cmake/dependencies/windows.cmake")
    if "minhook-detours" not in win_deps or "minhook-detours.ARM64.Release.dll" not in win_deps:
        ctx.fail(stage, "cmake/dependencies/windows.cmake lacks minhook-detours ARM64 config")

    common_deps = read_text(ROOT / "cmake/dependencies/common.cmake")
    if "dist/Windows-ARM64" not in common_deps or 'set(FFMPEG_PLATFORM_LIBRARIES mfplat ole32 strmiids mfuuid vpl)' not in common_deps:
        ctx.fail(stage, "cmake/dependencies/common.cmake lacks ARM64 FFMPEG_PREPARED_BINARIES or FFMPEG_PLATFORM_LIBRARIES")

    pkg_common = read_text(ROOT / "cmake/packaging/common.cmake")
    if "aarch64-pc-windows-msvc/release" not in pkg_common:
        ctx.fail(stage, "cmake/packaging/common.cmake lacks aarch64-pc-windows-msvc/release in _candidate_gui_dirs")

    fetch_drv = read_text(ROOT / "cmake/packaging/FetchDriverDeps.cmake")
    if "zakovdd-arm64.zip" not in fetch_drv or "_nefcon_arch" not in fetch_drv or '"ARM64"' not in fetch_drv:
        ctx.fail(stage, "cmake/packaging/FetchDriverDeps.cmake lacks ARM64 zakovdd-arm64.zip or ARM64 nefconw.exe selection")

    lic_script = ROOT / "scripts/ci/check-third-party-licenses.py"
    for pin_val in ("zakovdd-arm64.zip", "zakovdd.zip"):
        proc = subprocess.run(
            [sys.executable, str(lic_script), "--root", str(ROOT), "--pin", f"VDD_DRIVER_ASSET_NAME={pin_val}"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            ctx.fail(stage, f"check-third-party-licenses.py failed for {pin_val}: {(proc.stdout + proc.stderr).strip()}")

    wf_text = read_text(ROOT / ".github/workflows/release-windows-arm64.yml")
    if "build-vdd-arm64" not in wf_text or "needs: [build-core-arm64, build-gui-arm64, build-vdd-arm64]" not in wf_text:
        ctx.fail(stage, "release-windows-arm64.yml must wire build-vdd-arm64 into package-and-release")
    if "-DSUNSHINE_ENABLE_TRAY=ON" in wf_text and "-DSUNSHINE_REQUIRE_TRAY=OFF" in wf_text and "-DFETCH_GUI=OFF" in wf_text:
        if not re.search(r"if\(SUNSHINE_ENABLE_TRAY AND NOT SUNSHINE_ENABLE_LEGACY_TRAY AND SUNSHINE_REQUIRE_TRAY\)", pkg_common):
            ctx.fail(stage, "cmake/packaging/common.cmake fails configure when ENABLE_TRAY=ON and REQUIRE_TRAY=OFF")

    ninja_match = re.search(r"ninja\s+(?:-k\s+\d+\s+)?-C\s+build-arm64\s+([^\n;|]+)", wf_text)
    if not ninja_match:
        ctx.fail(stage, "Could not locate ninja build target line in release-windows-arm64.yml")
        return

    raw_tokens = re.sub(r"\d*>&\d+", "", ninja_match.group(1)).strip().split()
    targets = [tok for tok in raw_tokens if not tok.startswith("-") and re.match(r"^[A-Za-z0-9_.-]+$", tok)]
    cmake_texts = read_text(ROOT / "CMakeLists.txt") + "\n" + read_text(ROOT / "tools/CMakeLists.txt")
    for p in (ROOT / "cmake").rglob("*.cmake"):
        cmake_texts += "\n" + read_text(p)

    for target in targets:
        if not re.search(rf"add_executable\s*\(\s*{re.escape(target)}\b", cmake_texts):
            ctx.fail(stage, f"Ninja target '{target}' has no add_executable({target} ...) definition")


def extract_atomic_types(line: str) -> list[str]:
    types: list[str] = []
    for m in re.finditer(r"\bstd::atomic\s*<", line):
        depth = 1
        i = m.end()
        start = i
        while i < len(line) and depth > 0:
            ch = line[i]
            if ch == "<":
                depth += 1
            elif ch == ">":
                depth -= 1
                if depth == 0:
                    types.append(line[start:i].strip())
                    break
            i += 1
    return types


def expand_type_aliases(type_expr: str, aliases: dict[str, set[str]], seen: set[str] | None = None) -> str:
    seen = set() if seen is None else set(seen)
    expanded = [type_expr]
    for tok in re.findall(r"[A-Za-z_]\w*", type_expr):
        if tok in aliases and tok not in seen:
            seen.add(tok)
            for rhs in sorted(aliases[tok]):
                expanded.append(rhs)
                expanded.append(expand_type_aliases(rhs, aliases, seen))
    return " ".join(expanded)


def stage_cpp(ctx: CheckContext) -> None:
    stage = "Stage 3: C++ ARM64 & libc++"
    re_reg = re.compile(r"(?:\.|->)\s*(?:Rip|Rsp|Rbp|Eip|Esp)\b")
    re_simd_hdr = re.compile(r"#\s*include\s*<(?:immintrin|emmintrin|xmmintrin|smmintrin|avxintrin|cpuid)\.h>")
    re_simd_call = re.compile(r"\b(?:_mm_[a-z0-9_]+|_mm256_[a-z0-9_]+|__cpuid)\s*\(")
    re_non_triv_atomic = re.compile(r"\b(?:std::)?(?:shared_ptr|weak_ptr|unique_ptr|string|vector|optional)\b")
    re_atomic_free = re.compile(r"\bstd::atomic_(?:load|store|exchange|compare_exchange_weak|compare_exchange_strong)(?:_explicit)?\s*\(")
    re_tostr_epoch = re.compile(r"std::to_string\s*\([^;\n]*\.time_since_epoch\(\)\.count\(\)\s*\)")
    re_raw_lwt_epoch = re.compile(r"last_write_time\([^;\n]*\)\.time_since_epoch\(\)\.count\(\)")
    re_clock_cast = re.compile(r"\bclock_cast\s*<")
    re_using_alias = re.compile(r"^\s*using\s+([A-Za-z_]\w*)\s*=\s*([^;]+);")
    re_typedef_alias = re.compile(r"^\s*typedef\s+(.+?)\s+([A-Za-z_]\w*)\s*;")

    scan_files: list[Path] = []
    for base in (ROOT / "src", ROOT / "tools"):
        for ext in ("*.cpp", "*.h", "*.hpp", "*.inc"):
            scan_files.extend(base.rglob(ext))
    scan_files = sorted(set(scan_files))

    parsed_files: list[tuple[Path, str, list[tuple[int, str]]]] = []
    aliases: dict[str, set[str]] = {}
    for path in scan_files:
        rel = path.relative_to(ROOT).as_posix()
        cleaned = strip_c_comments_preserve_lines(read_text(path))
        joined = join_preprocessor_lines(cleaned.splitlines())
        parsed_files.append((path, rel, joined))
        for _, line in joined:
            m_using = re_using_alias.match(line)
            if m_using:
                aliases.setdefault(m_using.group(1), set()).add(m_using.group(2).strip())
            m_td = re_typedef_alias.match(line)
            if m_td and "(" not in m_td.group(1):
                aliases.setdefault(m_td.group(2), set()).add(m_td.group(1).strip())

    cleaned_by_rel = {rel: "\n".join(line for _, line in joined) for _, rel, joined in parsed_files}
    path_by_rel = {rel: path.resolve() for path, rel, _ in parsed_files}
    sys_inc_by_rel: dict[str, set[str]] = {}
    loc_deps_by_rel: dict[str, list[str]] = {}
    root_resolved = ROOT.resolve()
    for rel, txt in cleaned_by_rel.items():
        sys_inc_by_rel[rel] = set(re.findall(r"#\s*include\s*<([^>]+)>", txt))
        deps: list[str] = []
        p_res = path_by_rel[rel]
        for loc in re.findall(r'#\s*include\s*"([^"]+)"', txt):
            for cand in ((p_res.parent / loc).resolve(), (root_resolved / loc).resolve()):
                if cand.is_file():
                    try:
                        crel = cand.relative_to(root_resolved).as_posix()
                    except ValueError:
                        break
                    if crel in cleaned_by_rel:
                        deps.append(crel)
                    break
        loc_deps_by_rel[rel] = deps

    transitive_cache: dict[str, set[str]] = {}

    def get_transitive_sys_includes(rel_key: str) -> set[str]:
        if rel_key in transitive_cache:
            return transitive_cache[rel_key]
        seen_rels: set[str] = {rel_key}
        queue = [rel_key]
        res: set[str] = set()
        while queue:
            cur = queue.pop()
            res |= sys_inc_by_rel.get(cur, set())
            for dep in loc_deps_by_rel.get(cur, ()):
                if dep not in seen_rels:
                    seen_rels.add(dep)
                    queue.append(dep)
        transitive_cache[rel_key] = res
        return res

    std_hdr_checks = [
        ("std::vector", "vector", re.compile(r"\bstd::vector\s*<")),
        ("std::optional", "optional", re.compile(r"\bstd::optional\s*<")),
        ("std::variant", "variant", re.compile(r"\bstd::variant\s*<")),
        ("std::array", "array", re.compile(r"\bstd::array\s*<")),
        ("std::deque", "deque", re.compile(r"\bstd::deque\s*<")),
        ("std::map", "map", re.compile(r"\bstd::(?:multi)?map\s*<")),
        ("std::unordered_map", "unordered_map", re.compile(r"\bstd::unordered_(?:multi)?map\s*<")),
        ("std::set", "set", re.compile(r"\bstd::(?:multi)?set\s*<")),
        ("std::unordered_set", "unordered_set", re.compile(r"\bstd::unordered_(?:multi)?set\s*<")),
        ("std::function", "functional", re.compile(r"\bstd::function\s*<")),
        ("std::shared_ptr/unique_ptr/weak_ptr", "memory", re.compile(r"\bstd::(?:shared_ptr|unique_ptr|weak_ptr)\s*<")),
        ("std::mutex", "mutex", re.compile(r"\bstd::(?:recursive_)?mutex\b")),
        ("std::shared_mutex", "shared_mutex", re.compile(r"\bstd::shared_mutex\b")),
        ("std::atomic", "atomic", re.compile(r"\bstd::atomic\b")),
        ("std::thread", "thread", re.compile(r"\bstd::(?:j)?thread\b")),
        ("std::condition_variable", "condition_variable", re.compile(r"\bstd::condition_variable\b")),
        ("std::filesystem", "filesystem", re.compile(r"\bstd::filesystem::")),
        ("std::span", "span", re.compile(r"\bstd::span\s*<")),
    ]

    for _, rel, joined in parsed_files:
        if not rel.endswith(".inc"):
            txt = cleaned_by_rel[rel]
            incs = get_transitive_sys_includes(rel)
            missing = [f"{lbl} (<{hdr}>)" for lbl, hdr, pat in std_hdr_checks if hdr not in incs and pat.search(txt)]
            if missing:
                ctx.fail(stage, f"{rel}: uses standard library symbol without direct/project-transitive include: {', '.join(missing)}")
        # Stack entries: (kind: 'x86' | 'arm64' | 'other', in_else: bool)
        stack: list[list[str | bool]] = []
        for line_no, line in joined:
            stripped = line.strip()
            if stripped.startswith("#"):
                m_if = re.match(r"^#\s*(if|ifdef|ifndef)\b(.*)$", stripped)
                m_elif = re.match(r"^#\s*elif\b(.*)$", stripped)
                m_else = re.match(r"^#\s*else\b", stripped)
                m_endif = re.match(r"^#\s*endif\b", stripped)

                if m_if:
                    kw, expr = m_if.group(1), m_if.group(2)
                    if kw == "ifdef":
                        expr = f"defined({expr.strip()})"
                    elif kw == "ifndef":
                        expr = f"!defined({expr.strip()})"
                    kind = "x86" if is_x86_guard_expr(expr) else ("arm64" if is_arm64_guard_expr(expr) else "other")
                    stack.append([kind, False])
                elif m_elif and stack:
                    expr = m_elif.group(1)
                    stack[-1][0] = "x86" if is_x86_guard_expr(expr) else ("arm64" if is_arm64_guard_expr(expr) else "other")
                    stack[-1][1] = False
                elif m_else and stack:
                    stack[-1][1] = True
                elif m_endif and stack:
                    stack.pop()

                # Still check unguarded SIMD #include directives
                if not any((f[0] == "x86" and not f[1]) or (f[0] == "arm64" and f[1]) for f in stack):
                    if re_simd_hdr.search(line):
                        ctx.fail(stage, f"{rel}:{line_no}: unguarded x86 SIMD header: {stripped}")
                continue

            in_x86_only = any((f[0] == "x86" and not f[1]) or (f[0] == "arm64" and f[1]) for f in stack)

            if not in_x86_only:
                if re_reg.search(line):
                    ctx.fail(stage, f"{rel}:{line_no}: unguarded x86 CONTEXT register: {stripped}")
                if re_simd_call.search(line):
                    ctx.fail(stage, f"{rel}:{line_no}: unguarded x86 intrinsic: {stripped}")

            for atomic_inner in extract_atomic_types(line):
                resolved = expand_type_aliases(atomic_inner, aliases)
                if re_non_triv_atomic.search(resolved):
                    ctx.fail(stage, f"{rel}:{line_no}: std::atomic<{atomic_inner}> wraps non-trivially-copyable type (breaks libc++): {stripped}")
            if re_atomic_free.search(line):
                ctx.fail(stage, f"{rel}:{line_no}: deprecated std::atomic_* free function on shared_ptr: {stripped}")
            if re_tostr_epoch.search(line) and "duration_cast<" not in line and "static_cast<" not in line:
                ctx.fail(stage, f"{rel}:{line_no}: uncast time_since_epoch().count() in std::to_string (libc++ __int128 hazard): {stripped}")
            if re_raw_lwt_epoch.search(line) and "duration_cast<" not in line and "static_cast<" not in line:
                ctx.fail(stage, f"{rel}:{line_no}: uncast last_write_time().time_since_epoch().count() (libc++ __int128 hazard): {stripped}")
            if re_clock_cast.search(line):
                ctx.fail(stage, f"{rel}:{line_no}: std::chrono::clock_cast unsupported under MSYS2 libc++: {stripped}")

    publish_cpp = read_text(ROOT / "src/platform/windows/publish.cpp")
    if re.search(r"L##\w+##sv", publish_cpp):
        ctx.fail(stage, "src/platform/windows/publish.cpp: L##...##sv wide/narrow token-pasting breaks Clang C++23")
    mingw_stack: list[bool] = []
    for line_no, line in enumerate(strip_c_comments_preserve_lines(publish_cpp).splitlines(), 1):
        s = line.strip()
        if s.startswith("#"):
            if re.match(r"^#\s*ifndef\s+__MINGW32__\b", s) or re.match(r"^#\s*if\s+!defined\(\s*__MINGW32__\s*\)", s):
                mingw_stack.append(True)
            elif re.match(r"^#\s*(?:if|ifdef|ifndef)\b", s):
                mingw_stack.append(False)
            elif re.match(r"^#\s*endif\b", s) and mingw_stack:
                mingw_stack.pop()
            continue
        if "DNS_SERVICE_REGISTER_COMPLETE" in s and not any(mingw_stack):
            ctx.fail(stage, f"src/platform/windows/publish.cpp:{line_no}: DNS_SERVICE_REGISTER_COMPLETE must stay inside #ifndef __MINGW32__")

    audio_cpp = read_text(ROOT / "src/platform/windows/audio.cpp")
    if not re.search(r"#ifdef STEAM_DRIVER_SUBDIR[\s\S]*?STEAM_AUDIO_DRIVER_PATH", audio_cpp):
        ctx.fail(stage, "src/platform/windows/audio.cpp: STEAM_AUDIO_DRIVER_PATH not guarded by #ifdef STEAM_DRIVER_SUBDIR")

    config_cpp = read_text(ROOT / "src/config.cpp")
    amf_pos = config_cpp.find("#include <AMF/")
    ns_pos = config_cpp.find("namespace config")
    if amf_pos == -1 or ns_pos == -1 or amf_pos > ns_pos:
        ctx.fail(stage, "src/config.cpp: #include <AMF/...> must precede namespace config")

    video_h = read_text(ROOT / "src/video.h")
    m_base = re.search(r"struct\s+encode_session_t\s*\{(.*?)\n\s*\};", video_h, flags=re.S)
    m_inc = read_text(ROOT / "src/platform/windows/native_mft_sunshine.inc")
    if not m_base:
        ctx.fail(stage, "src/video.h: struct encode_session_t not found")
    else:
        pure_virtuals = re.findall(r"virtual\s+[\w:<>\s*&]+\s+(\w+)\s*\([^)]*\)\s*=\s*0\s*;", m_base.group(1))
        for fn in pure_virtuals:
            if not re.search(rf"\b{re.escape(fn)}\s*\([^)]*\)\s*(?:const\s*)?override\b", m_inc):
                ctx.fail(stage, f"native_mft_sunshine.inc misses override for pure virtual encode_session_t::{fn}")

    video_cpp = read_text(ROOT / "src/video.cpp")
    for token in ("&mf_native_encoder", "&mediafoundation"):
        if token not in video_cpp:
            ctx.fail(stage, f"src/video.cpp missing {token} registration")

    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts/telemetry/error_code_catalogue.py"), str(ROOT / "src")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        ctx.fail(stage, f"error_code_catalogue.py failed ({proc.returncode}): {proc.stderr.strip()}")


def scan_rust_file(ctx: CheckContext, stage: str, rel: str, raw_text: str) -> None:
    cleaned = strip_c_comments_preserve_lines(raw_text)
    lines = cleaned.splitlines()
    re_rip = re.compile(r"\.\s*(?:Rip|Rsp|Rbp)\b")
    re_arch_x64 = re.compile(r"\b(?:core|std)::arch::x86_64\b")
    re_rtl = re.compile(r"windows::.*Rtl(?:LookupFunctionEntry|VirtualUnwind)\b")

    brace_depth = 0
    x86_brace_depths: list[int] = []
    pending_x86_cfg = False
    in_x86_stmt = False

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if re.match(r"^#\s*\[cfg\([^\]]*(?:target_arch\s*=\s*\"x86_64\"|not\(\s*target_arch\s*=\s*\"aarch64\"\s*\))", stripped):
            pending_x86_cfg = True
            continue

        if pending_x86_cfg and stripped:
            open_delta = stripped.count("{") - stripped.count("}")
            if open_delta > 0:
                x86_brace_depths.append(brace_depth + 1)
                pending_x86_cfg = False
            elif stripped.startswith("use ") or ";" in stripped:
                in_x86_stmt = True
                pending_x86_cfg = False
            else:
                in_x86_stmt = True
                pending_x86_cfg = False

        in_x86 = in_x86_stmt or bool(x86_brace_depths)

        if not in_x86:
            if re_rip.search(line):
                ctx.fail(stage, f"{rel}:{idx}: unguarded x86 register field in Rust: {stripped}")
            if re_arch_x64.search(line):
                ctx.fail(stage, f"{rel}:{idx}: unguarded core/std::arch::x86_64: {stripped}")
            if re_rtl.search(line):
                ctx.fail(stage, f"{rel}:{idx}: unguarded windows-rs Rtl unwind import/call: {stripped}")

        brace_depth += line.count("{") - line.count("}")
        while x86_brace_depths and brace_depth < x86_brace_depths[-1]:
            x86_brace_depths.pop()
        if in_x86_stmt and ";" in line:
            in_x86_stmt = False


def stage_panel(ctx: CheckContext) -> None:
    stage = "Stage 4: Panel Rust & Node"
    panel = ROOT / "src_assets/common/sunshine-control-panel"
    pkg_json_path = panel / "package.json"
    update_rs = panel / "src-tauri/src/update.rs"
    crash_win_rs = panel / "src-tauri/src/crash/win.rs"
    for p in (pkg_json_path, panel / "src-tauri/Cargo.toml", update_rs, crash_win_rs):
        if not p.is_file():
            ctx.fail(stage, f"Panel submodule file missing: {p.relative_to(ROOT).as_posix()}")
            return

    pkg = json.loads(read_text(pkg_json_path))
    panel_node = pkg.get("engines", {}).get("node", "")
    wf_text = read_text(ROOT / ".github/workflows/release-windows-arm64.yml")
    m_node = re.search(r"Setup Node\.js 24 for Panel[\s\S]*?node-version:\s*'([^']+)'", wf_text)
    if not m_node or m_node.group(1) != panel_node:
        ctx.fail(stage, f"Panel workflow node-version ({m_node.group(1) if m_node else 'missing'}) != package.json engines.node ({panel_node})")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        tmp_update = tmp_root / "src-tauri/src/update.rs"
        tmp_crash = tmp_root / "src-tauri/src/crash/win.rs"
        tmp_update.parent.mkdir(parents=True, exist_ok=True)
        tmp_crash.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(update_rs, tmp_update)
        shutil.copy2(crash_win_rs, tmp_crash)

        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/arm64_gui_compat_patch.py"), str(tmp_root)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            ctx.fail(stage, f"arm64_gui_compat_patch.py dry-run failed: {proc.stdout} {proc.stderr}".strip())
            return

        patched_map = {
            update_rs.resolve(): read_text(tmp_update),
            crash_win_rs.resolve(): read_text(tmp_crash),
        }

        for rs_root in (panel / "src-tauri/src", panel / "native-plugins"):
            if not rs_root.exists():
                continue
            for rs in sorted(rs_root.rglob("*.rs")):
                content = patched_map.get(rs.resolve()) or read_text(rs)
                scan_rust_file(ctx, stage, rs.relative_to(ROOT).as_posix(), content)

    git_status = subprocess.run(
        ["git", "-C", str(panel), "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    if git_status.returncode == 0 and git_status.stdout.strip():
        ctx.fail(stage, f"Panel submodule working tree is dirty:\n{git_status.stdout.strip()}")


def stage_webui_and_scripts(ctx: CheckContext) -> None:
    stage = "Stage 5: Web UI & Python"
    for rel in (
        "src_assets/common/assets/web/configs/tabs/display/DisplayEncoding.vue",
        "src_assets/common/assets/web/utils/shellLive.js",
    ):
        txt = read_text(ROOT / rel)
        for token in ("mf_native", "mediafoundation"):
            if token not in txt:
                ctx.fail(stage, f"{rel} missing '{token}'")

    for rel in (
        "scripts/check-arm64-pe.py",
        "scripts/arm64_gui_compat_patch.py",
        "scripts/vdd/apply_zako_vdd_arm64_patch.py",
        "scripts/ci/preflight-arm64.py",
    ):
        try:
            py_compile.compile(str(ROOT / rel), doraise=True)
        except py_compile.PyCompileError as exc:
            ctx.fail(stage, f"{rel}: syntax error: {exc}")

    vdd_helper = read_text(ROOT / "src_assets/windows/misc/vdd/vdd-device-helper.ps1")
    if "TrustedPublisher" not in vdd_helper:
        ctx.fail(stage, "src_assets/windows/misc/vdd/vdd-device-helper.ps1 must import ZakoVDD.cer into TrustedPublisher")

    with tempfile.TemporaryDirectory() as tmp:
        z_tmp = Path(tmp)
        (z_tmp / "ZakoVDD").mkdir()
        (z_tmp / "ZakoVDD.sln").write_text(
            "\n".join(
                [
                    "Microsoft Visual Studio Solution File, Format Version 12.00",
                    "Global",
                    "\tGlobalSection(SolutionConfigurationPlatforms) = preSolution",
                    "\t\tDebug|x64 = Debug|x64",
                    "\t\tRelease|x64 = Release|x64",
                    "\tEndGlobalSection",
                    "\tGlobalSection(ProjectConfigurationPlatforms) = postSolution",
                    "\t\t{2D54CB75-8B17-4F11-97DC-847B0244CD46}.Debug|x64.ActiveCfg = Debug|x64",
                    "\t\t{2D54CB75-8B17-4F11-97DC-847B0244CD46}.Release|x64.ActiveCfg = Release|x64",
                    "\tEndGlobalSection",
                    "EndGlobal",
                ]
            ),
            encoding="utf-8",
        )
        (z_tmp / "ZakoVDD/ZakoVDD.vcxproj").write_text(
            """<?xml version="1.0" encoding="utf-8"?>
<Project DefaultTargets="Build" xmlns="http://schemas.microsoft.com/developer/msbuild/2003">
  <ItemGroup Label="ProjectConfigurations">
    <ProjectConfiguration Include="Debug|x64"><Configuration>Debug</Configuration><Platform>x64</Platform></ProjectConfiguration>
    <ProjectConfiguration Include="Release|x64"><Configuration>Release</Configuration><Platform>x64</Platform></ProjectConfiguration>
  </ItemGroup>
  <PropertyGroup Label="PropertySheets" Condition="'$(Configuration)|$(Platform)'=='Debug|x64'"><DriverTargetPlatform>Universal</DriverTargetPlatform></PropertyGroup>
  <PropertyGroup Label="PropertySheets" Condition="'$(Configuration)|$(Platform)'=='Release|x64'"><DriverTargetPlatform>Universal</DriverTargetPlatform></PropertyGroup>
  <PropertyGroup Condition="'$(Configuration)|$(Platform)'=='Debug|x64'" Label="Configuration"><UMDF_VERSION_MAJOR>2</UMDF_VERSION_MAJOR><IndirectDisplayDriver>true</IndirectDisplayDriver></PropertyGroup>
  <PropertyGroup Condition="'$(Configuration)|$(Platform)'=='Release|x64'" Label="Configuration"><UMDF_VERSION_MAJOR>2</UMDF_VERSION_MAJOR><IndirectDisplayDriver>true</IndirectDisplayDriver></PropertyGroup>
  <PropertyGroup Condition="'$(Configuration)|$(Platform)'=='Debug|x64'"><RunCodeAnalysis>true</RunCodeAnalysis></PropertyGroup>
  <PropertyGroup Condition="'$(Configuration)|$(Platform)'=='Release|x64'"><RunCodeAnalysis>true</RunCodeAnalysis></PropertyGroup>
  <ItemDefinitionGroup Condition="'$(Configuration)|$(Platform)'=='Debug|x64'"><ClCompile><EnablePREfast>true</EnablePREfast></ClCompile></ItemDefinitionGroup>
  <ItemDefinitionGroup Condition="'$(Configuration)|$(Platform)'=='Release|x64'"><ClCompile><EnablePREfast>true</EnablePREfast></ClCompile></ItemDefinitionGroup>
</Project>
""",
            encoding="utf-8",
        )
        tools_root = z_tmp / "tools"
        for t in ("edid_test", "mode_refresh_test", "vulkan_hdr_policy_test", "vulkan_hdr_probe", "vulkan_hdr_bridge", "vdd_command", "desktop_hdr_capture", "vdd_capture_test"):
            (tools_root / t).mkdir(parents=True)
            (tools_root / t / "build_consumer.bat").write_text("@echo off\r\n", encoding="utf-8")
        (tools_root / "edid_test" / "build.bat").write_text('"%~dp0build\\edid_test.exe" "%~dp0build"\r\n', encoding="utf-8")
        (tools_root / "mode_refresh_test" / "build.bat").write_text('"%~dp0build\\mode_refresh_test.exe"\r\n', encoding="utf-8")
        (tools_root / "vulkan_hdr_policy_test" / "build.bat").write_text("build\\vulkan_hdr_policy_test.exe\r\n", encoding="utf-8")
        for run_idx in range(2):
            p_res = subprocess.run(
                [sys.executable, str(ROOT / "scripts/vdd/apply_zako_vdd_arm64_patch.py"), str(z_tmp)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            if p_res.returncode != 0:
                ctx.fail(stage, f"apply_zako_vdd_arm64_patch.py run #{run_idx + 1} failed: {(p_res.stdout + p_res.stderr).strip()}")
                break
        patched_v = (z_tmp / "ZakoVDD/ZakoVDD.vcxproj").read_text(encoding="utf-8")
        if patched_v.count("Debug|ARM64") != 5 or patched_v.count("Release|ARM64") != 5:
            ctx.fail(stage, "apply_zako_vdd_arm64_patch.py did not emit 5 Debug|ARM64 and 5 Release|ARM64 blocks")
        consumer_bat = (tools_root / "edid_test" / "build_consumer.bat").read_text(encoding="utf-8")
        if "vcvarsall.bat" not in consumer_bat or "else (" in consumer_bat:
            ctx.fail(stage, "apply_zako_vdd_arm64_patch.py emitted broken cmd.exe if/else in build_consumer.bat")


def main() -> int:
    ctx = CheckContext()
    stages = [
        ("Stage 1: Workflows & LF", stage_workflows),
        ("Stage 2: CMake & Packaging", stage_cmake),
        ("Stage 3: C++ ARM64 & libc++", stage_cpp),
        ("Stage 4: Panel Rust & Node", stage_panel),
        ("Stage 5: Web UI & Python", stage_webui_and_scripts),
    ]
    for name, fn in stages:
        before = len(ctx.failures)
        fn(ctx)
        status = "PASS" if len(ctx.failures) == before else "FAIL"
        print(f"[{status}] {name}")

    if ctx.failures:
        print("\nPreflight failures:")
        for item in ctx.failures:
            print(f"  - {item}")
        return 1

    print("\nALL 5 PREFLIGHT STAGES PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
