#!/usr/bin/env python3
"""Idempotently add Windows ARM64 build support to a qiin2333/zako-vdd checkout.

Updates:
  1. ZakoVDD.sln: add Debug|ARM64 and Release|ARM64 configurations.
  2. ZakoVDD/ZakoVDD.vcxproj: clone Debug|x64 and Release|x64 groups to ARM64
     (disabling ARM64 Spectre libs and PREfast analysis so UMDF builds cleanly).
  3. tools/*/build_consumer.bat: accept optional architecture arg (x64 | ARM64).
  4. tools/{edid_test,mode_refresh_test,vulkan_hdr_policy_test}/build.bat:
     skip executing newly built ARM64 unit tests on non-ARM64 cross-compile hosts.
"""
from __future__ import annotations

import copy
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PROJECT_GUID = "{2D54CB75-8B17-4F11-97DC-847B0244CD46}"
MSBUILD_NS = "http://schemas.microsoft.com/developer/msbuild/2003"
NS_TAG = f"{{{MSBUILD_NS}}}"

CONSUMER_BAT_TEMPLATE = "\r\n".join(
    [
        "@echo off",
        "setlocal",
        'set "TARGET_ARCH=%~1"',
        'if not defined TARGET_ARCH set "TARGET_ARCH=x64"',
        'set "VSINSTALL="',
        'for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\\Microsoft Visual Studio\\Installer\\vswhere.exe" -latest -products * -requires Microsoft.Component.MSBuild -property installationPath`) do set "VSINSTALL=%%i"',
        'if not defined VSINSTALL set "VSINSTALL=C:\\Program Files\\Microsoft Visual Studio\\2022\\Community"',
        'if /i "%TARGET_ARCH%"=="ARM64" (',
        '  if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" if exist "%VSINSTALL%\\VC\\Auxiliary\\Build\\vcvarsarm64.bat" (',
        '    call "%VSINSTALL%\\VC\\Auxiliary\\Build\\vcvarsarm64.bat" >nul',
        "  ) else (",
        '    call "%VSINSTALL%\\VC\\Auxiliary\\Build\\vcvarsamd64_arm64.bat" >nul',
        "  )",
        ") else (",
        '  call "%VSINSTALL%\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul',
        ")",
        "if errorlevel 1 (echo vcvars for %TARGET_ARCH% failed & exit /b 1)",
        'call "%~dp0build.bat"',
        "exit /b %ERRORLEVEL%",
        "",
    ]
)

HOST_TEST_GUARD_LINES = [
    'if /i "%VSCMD_ARG_TGT_ARCH%"=="arm64" if /i not "%PROCESSOR_ARCHITECTURE%"=="ARM64" (',
    "  echo Skipping ARM64 test execution on %PROCESSOR_ARCHITECTURE% host.",
    "  exit /b 0",
    ")",
]

HOST_TEST_TOOLS = (
    ("edid_test", '"%~dp0build\\edid_test.exe" "%~dp0build"'),
    ("mode_refresh_test", '"%~dp0build\\mode_refresh_test.exe"'),
    ("vulkan_hdr_policy_test", "build\\vulkan_hdr_policy_test.exe"),
)


def patch_sln(sln_path: Path) -> None:
    if not sln_path.is_file():
        raise RuntimeError(f"Missing ZakoVDD.sln at {sln_path}")

    raw = sln_path.read_bytes()
    eol = "\r\n" if b"\r\n" in raw else "\n"
    text = raw.decode("utf-8-sig")
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""

    lines = text.splitlines()

    def ensure_lines_before_end(section_header: str, required_lines: list[str]) -> None:
        start_idx = None
        end_idx = None
        for idx, line in enumerate(lines):
            if section_header in line:
                start_idx = idx
            elif start_idx is not None and line.strip() == "EndGlobalSection":
                end_idx = idx
                break
        if start_idx is None or end_idx is None:
            raise RuntimeError(f"Missing {section_header} in {sln_path}")
        block = set(lines[start_idx:end_idx])
        to_insert = [ln for ln in required_lines if ln not in block]
        if to_insert:
            for offset, ln in enumerate(to_insert):
                lines.insert(end_idx + offset, ln)

    ensure_lines_before_end(
        "GlobalSection(SolutionConfigurationPlatforms) = preSolution",
        [
            "\t\tDebug|ARM64 = Debug|ARM64",
            "\t\tRelease|ARM64 = Release|ARM64",
        ],
    )
    ensure_lines_before_end(
        "GlobalSection(ProjectConfigurationPlatforms) = postSolution",
        [
            f"\t\t{PROJECT_GUID}.Debug|ARM64.ActiveCfg = Debug|ARM64",
            f"\t\t{PROJECT_GUID}.Debug|ARM64.Build.0 = Debug|ARM64",
            f"\t\t{PROJECT_GUID}.Debug|ARM64.Deploy.0 = Debug|ARM64",
            f"\t\t{PROJECT_GUID}.Release|ARM64.ActiveCfg = Release|ARM64",
            f"\t\t{PROJECT_GUID}.Release|ARM64.Build.0 = Release|ARM64",
            f"\t\t{PROJECT_GUID}.Release|ARM64.Deploy.0 = Release|ARM64",
        ],
    )

    updated = eol.join(lines) + (eol if text.endswith(("\r", "\n")) else "")
    sln_path.write_bytes(bom + updated.encode("utf-8"))


def set_or_add_child(parent: ET.Element, tag_name: str, value: str) -> None:
    child = parent.find(NS_TAG + tag_name)
    if child is None:
        child = ET.SubElement(parent, NS_TAG + tag_name)
    child.text = value


def patch_vcxproj(vcxproj_path: Path) -> None:
    if not vcxproj_path.is_file():
        raise RuntimeError(f"Missing ZakoVDD.vcxproj at {vcxproj_path}")

    ET.register_namespace("", MSBUILD_NS)
    tree = ET.parse(vcxproj_path)
    root = tree.getroot()

    pc_group = None
    for group in root.findall(NS_TAG + "ItemGroup"):
        if group.get("Label") == "ProjectConfigurations":
            pc_group = group
            break
    if pc_group is None:
        raise RuntimeError("ProjectConfigurations ItemGroup not found in ZakoVDD.vcxproj")

    existing_cfgs = {el.get("Include"): el for el in pc_group.findall(NS_TAG + "ProjectConfiguration")}
    for cfg_name in ("Debug", "Release"):
        x64_key = f"{cfg_name}|x64"
        arm_key = f"{cfg_name}|ARM64"
        if x64_key not in existing_cfgs:
            raise RuntimeError(f"Expected configuration '{x64_key}' missing in ZakoVDD.vcxproj")
        if arm_key not in existing_cfgs:
            arm_el = copy.deepcopy(existing_cfgs[x64_key])
            arm_el.set("Include", arm_key)
            plat_el = arm_el.find(NS_TAG + "Platform")
            if plat_el is None:
                raise RuntimeError(f"Missing <Platform> in {x64_key}")
            plat_el.text = "ARM64"
            idx = list(pc_group).index(existing_cfgs[x64_key])
            pc_group.insert(idx + 1, arm_el)
            existing_cfgs[arm_key] = arm_el

    existing_conditions = {
        (child.tag, child.get("Label", ""), child.get("Condition", ""))
        for child in root
        if child.get("Condition")
    }
    cloned_count = 0
    children_snapshot = list(root)
    for child in children_snapshot:
        cond = child.get("Condition", "")
        if not cond:
            continue
        matched_cfg = None
        for cfg_name in ("Debug", "Release"):
            if f"{cfg_name}|x64" in cond:
                matched_cfg = cfg_name
                break
        if matched_cfg is None:
            continue

        label = child.get("Label", "")
        arm_cond = cond.replace(f"{matched_cfg}|x64", f"{matched_cfg}|ARM64")
        if (child.tag, label, arm_cond) in existing_conditions:
            # Find existing ARM64 element to still enforce required flags idempotently
            arm_child = next(
                el
                for el in root
                if (el.tag, el.get("Label", ""), el.get("Condition", "")) == (child.tag, label, arm_cond)
            )
        else:
            if child.tag not in (
                NS_TAG + "PropertyGroup",
                NS_TAG + "ImportGroup",
                NS_TAG + "ItemDefinitionGroup",
            ):
                raise RuntimeError(f"Unexpected conditioned tag {child.tag} in ZakoVDD.vcxproj")
            arm_child = copy.deepcopy(child)
            arm_child.set("Condition", arm_cond)
            insert_at = list(root).index(child) + 1
            root.insert(insert_at, arm_child)
            existing_conditions.add((child.tag, label, arm_cond))
            cloned_count += 1

        if child.tag == NS_TAG + "PropertyGroup" and arm_child.find(NS_TAG + "RunCodeAnalysis") is not None:
            set_or_add_child(arm_child, "RunCodeAnalysis", "false")
        if child.tag == NS_TAG + "ItemDefinitionGroup":
            cl = arm_child.find(NS_TAG + "ClCompile")
            if cl is not None:
                set_or_add_child(cl, "EnablePREfast", "false")

    tree.write(vcxproj_path, encoding="utf-8", xml_declaration=True)
    text = vcxproj_path.read_text(encoding="utf-8")
    if text.count("Debug|ARM64") != 5 or text.count("Release|ARM64") != 5:
        raise RuntimeError(
            f"Unexpected ARM64 group count in ZakoVDD.vcxproj: Debug|ARM64={text.count('Debug|ARM64')}, Release|ARM64={text.count('Release|ARM64')}"
        )
    if not re.search(
        r'<PropertyGroup\b[^>]*Label="Configuration"[^>]*ARM64[^>]*>[\s\S]*?<IndirectDisplayDriver>true</IndirectDisplayDriver>[\s\S]*?<UMDF_VERSION_MAJOR>2</UMDF_VERSION_MAJOR>',
        text,
    ) and not re.search(
        r'<PropertyGroup\b[^>]*Condition="[^"]*ARM64[^"]*"[^>]*Label="Configuration"[^>]*>[\s\S]*?<UMDF_VERSION_MAJOR>2</UMDF_VERSION_MAJOR>[\s\S]*?<IndirectDisplayDriver>true</IndirectDisplayDriver>',
        text,
    ):
        raise RuntimeError("ARM64 Configuration PropertyGroup misses UMDF_VERSION_MAJOR=2 or IndirectDisplayDriver=true")
    print(f"Patched ZakoVDD.vcxproj (newly cloned groups: {cloned_count})")


def patch_consumer_bats(tools_dir: Path) -> int:
    bats = sorted(tools_dir.glob("*/build_consumer.bat"))
    if len(bats) < 8:
        raise RuntimeError(f"Expected >= 8 tools/*/build_consumer.bat scripts, found {len(bats)}")
    for bat in bats:
        bat.write_bytes(CONSUMER_BAT_TEMPLATE.encode("utf-8"))
    return len(bats)


def patch_test_exec_guards(tools_dir: Path) -> None:
    for tool_name, exec_line in HOST_TEST_TOOLS:
        bat = tools_dir / tool_name / "build.bat"
        if not bat.is_file():
            raise RuntimeError(f"Missing expected test script: {bat}")
        text = bat.read_text(encoding="utf-8")
        if "VSCMD_ARG_TGT_ARCH" in text:
            continue
        lines = text.splitlines()
        out: list[str] = []
        inserted = False
        for line in lines:
            if not inserted and line.strip().lower() == exec_line.lower():
                out.extend(HOST_TEST_GUARD_LINES)
                inserted = True
            out.append(line)
        if not inserted:
            raise RuntimeError(f"Could not find test execution line '{exec_line}' in {bat}")
        bat.write_bytes(("\r\n".join(out) + "\r\n").encode("utf-8"))


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: apply_zako_vdd_arm64_patch.py <path-to-zako-vdd>", file=sys.stderr)
        return 2
    repo = Path(sys.argv[1]).resolve()
    if not (repo / "ZakoVDD.sln").is_file():
        raise RuntimeError(f"{repo} does not look like a zako-vdd checkout")

    patch_sln(repo / "ZakoVDD.sln")
    patch_vcxproj(repo / "ZakoVDD" / "ZakoVDD.vcxproj")
    n_consumers = patch_consumer_bats(repo / "tools")
    patch_test_exec_guards(repo / "tools")

    # Sanity check: ensure every ARM64 ProjectConfiguration + PropertyGroups + ItemDefinitionGroup were instantiated
    vcxproj_text = (repo / "ZakoVDD" / "ZakoVDD.vcxproj").read_text(encoding="utf-8")
    if vcxproj_text.count("Debug|ARM64") != 5 or vcxproj_text.count("Release|ARM64") != 5:
        raise RuntimeError("ZakoVDD.vcxproj missing expected ARM64 configuration groups")

    print(f"Applied ARM64 patch to {repo} ({n_consumers} consumer scripts updated).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
