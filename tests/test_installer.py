"""Tests for the Windows PowerShell installer.

The installer's functions are loaded in library mode in temporary PowerShell
processes. Network downloads and uv calls are replaced with local fakes, and
PATH tests use in-memory registry overrides so the developer's real user PATH,
installed tools, and configuration are never touched.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALLER = REPO_ROOT / "installer" / "install.ps1"


def _find_powershell() -> str | None:
    if os.name != "nt":
        return None
    for name in ("powershell.exe", "powershell", "pwsh.exe", "pwsh"):
        found = shutil.which(name)
        if found:
            return found
    candidate = (
        Path(os.environ.get("SystemRoot", r"C:\Windows"))
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    )
    return str(candidate) if candidate.is_file() else None


POWERSHELL = _find_powershell()


def _ps_quote(value: object) -> str:
    return str(value).replace("'", "''")


def _library_prefix() -> str:
    return "$env:HASHCODE_INSTALLER_LIBRARY = '1'\n" f". '{_ps_quote(INSTALLER)}'\n"


def _run_ps(
    script: str,
    *,
    extra_env: dict[str, str | None] | None = None,
    cwd: Path | None = None,
    library: bool = True,
) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(prefix="hashcode-ps-") as directory:
        script_path = Path(directory) / "test.ps1"
        header = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
            "$OutputEncoding = [System.Text.Encoding]::UTF8\n"
            "$ErrorActionPreference = 'Stop'\n"
        )
        body = (_library_prefix() if library else "") + script
        script_path.write_text(header + body + "\n", encoding="utf-8-sig")
        env = os.environ.copy()
        env.pop("HASHCODE_VERSION", None)
        env.pop("HASHCODE_UV_VERSION", None)
        if extra_env:
            for key, value in extra_env.items():
                if value is None:
                    env.pop(key, None)
                else:
                    env[key] = value
        return subprocess.run(
            [
                POWERSHELL,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
            ],
            cwd=str(cwd or REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )


def _lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    return [
        line.strip()
        for line in result.stdout.splitlines()
        if line.strip() and not line.startswith("#< CLIXML")
    ]


def _values(result: subprocess.CompletedProcess[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in _lines(result):
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


@unittest.skipUnless(
    os.name == "nt" and POWERSHELL and INSTALLER.is_file(),
    "installer tests require Windows and Windows PowerShell/PowerShell",
)
class InstallerLibraryTests(unittest.TestCase):
    def _ps(self, script: str, **kwargs) -> subprocess.CompletedProcess[str]:
        return _run_ps(script, **kwargs)

    def _ok(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(
            result.returncode,
            0,
            msg=f"PowerShell failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
        )

    def test_installer_parses_with_powershell_parser(self) -> None:
        result = self._ps(
            f"$tokens = $null\n"
            f"$errors = $null\n"
            f"[System.Management.Automation.Language.Parser]::ParseFile("
            f"'{_ps_quote(INSTALLER)}', [ref]$tokens, [ref]$errors) | Out-Null\n"
            f"if ($errors.Count -gt 0) {{\n"
            f"    $errors | ForEach-Object {{ Write-Output ('PARSE_ERROR: ' + $_.Message) }}\n"
            f"    exit 3\n"
            f"}}\n"
            f"Write-Output 'PARSE_OK'\n",
            library=False,
        )
        self._ok(result)
        self.assertIn("PARSE_OK", result.stdout)

    def test_architecture_detection_and_uv_assets(self) -> None:
        result = self._ps(
            "Write-Output ('amd64=' + (Get-WindowsArchitecture -Architecture 'AMD64' -NativeArchitecture ''))\n"
            "Write-Output ('native_x64=' + (Get-WindowsArchitecture -Architecture 'x86' -NativeArchitecture 'AMD64'))\n"
            "Write-Output ('arm64=' + (Get-WindowsArchitecture -Architecture 'ARM64' -NativeArchitecture ''))\n"
            "Write-Output ('x86=' + (Get-WindowsArchitecture -Architecture 'x86' -NativeArchitecture ''))\n"
            "Write-Output ('empty=' + (Get-WindowsArchitecture -Architecture '' -NativeArchitecture ''))\n"
            "Write-Output ('asset_x64=' + (Get-UvReleaseAssetName -Architecture 'x64'))\n"
            "Write-Output ('asset_arm64=' + (Get-UvReleaseAssetName -Architecture 'arm64'))\n"
            "try { Get-UvReleaseAssetName -Architecture 'x86' | Out-Null; Write-Output 'asset_bad=NO_THROW' }\n"
            "catch { Write-Output ('asset_bad=THREW:' + $_.Exception.Message) }\n"
        )
        self._ok(result)
        values = _values(result)
        self.assertEqual(values["amd64"], "x64")
        self.assertEqual(values["native_x64"], "x64")
        self.assertEqual(values["arm64"], "arm64")
        self.assertEqual(values["x86"], "unsupported")
        self.assertEqual(values["empty"], "unsupported")
        self.assertEqual(values["asset_x64"], "uv-x86_64-pc-windows-msvc.zip")
        self.assertEqual(values["asset_arm64"], "uv-aarch64-pc-windows-msvc.zip")
        self.assertTrue(values["asset_bad"].startswith("THREW:"))
        self.assertIn("Unsupported Windows architecture", values["asset_bad"])

    def test_python_version_compatibility_and_missing_python(self) -> None:
        missing = Path(tempfile.gettempdir()) / "hashcode-no-python-here.exe"
        result = self._ps(
            "Write-Output ('compat_314=' + (Test-CompatiblePythonVersion '3.14.0'))\n"
            "Write-Output ('compat_313=' + (Test-CompatiblePythonVersion '3.13.9'))\n"
            "Write-Output ('compat_4=' + (Test-CompatiblePythonVersion '4.0.0'))\n"
            "Write-Output ('compat_short=' + (Test-CompatiblePythonVersion '3.14'))\n"
            "Write-Output ('compat_bad=' + (Test-CompatiblePythonVersion 'not-a-version'))\n"
            "Write-Output ('compat_empty=' + (Test-CompatiblePythonVersion ''))\n"
            f"$found = Test-PythonExecutable -Executable '{_ps_quote(sys.executable)}'\n"
            "Write-Output ('discovered=' + $found)\n"
            f"$missing = Test-PythonExecutable -Executable '{_ps_quote(missing)}'\n"
            "Write-Output ('missing_empty=' + [string]::IsNullOrWhiteSpace($missing))\n"
            "$none = Find-CompatiblePython -CandidateCommands @('hashcode-missing-python-xyz')\n"
            "Write-Output ('none_empty=' + [string]::IsNullOrWhiteSpace($none))\n"
        )
        self._ok(result)
        values = _values(result)
        self.assertEqual(values["compat_314"], "True")
        self.assertEqual(values["compat_313"], "False")
        self.assertEqual(values["compat_4"], "True")
        self.assertEqual(values["compat_short"], "True")
        self.assertEqual(values["compat_bad"], "False")
        self.assertEqual(values["compat_empty"], "False")
        self.assertTrue(Path(values["discovered"]).is_file())
        self.assertEqual(
            Path(values["discovered"]).resolve(), Path(sys.executable).resolve()
        )
        self.assertEqual(values["missing_empty"], "True")
        self.assertEqual(values["none_empty"], "True")

    def test_path_merge_is_idempotent_and_preserves_unrelated_entries(self) -> None:
        result = self._ps(
            "Write-Output ('merge_empty=' + (Merge-PathEntry -PathValue '' -Entry 'C:\\Tools\\hashcode'))\n"
            "Write-Output ('merge_trailing=' + (Merge-PathEntry -PathValue 'C:\\A;' -Entry 'C:\\B'))\n"
            "Write-Output ('merge_normal=' + (Merge-PathEntry -PathValue 'C:\\A;C:\\B' -Entry 'C:\\C'))\n"
            "Write-Output ('merge_case=' + (Merge-PathEntry -PathValue 'C:\\Windows\\System32;\"C:\\Tools\\hashcode\\\"' -Entry 'c:\\tools\\hashcode'))\n"
            "Write-Output ('contains_blank=' + (Test-PathListContains -PathValue 'C:\\A' -Entry ''))\n"
            "$script:registryPath = 'C:\\Windows\\System32;C:\\Existing'\n"
            "$script:setCalls = 0\n"
            "function Get-UserRegistryPathEntry {\n"
            "    return [pscustomobject]@{ RawPath = $script:registryPath; ValueKind = [Microsoft.Win32.RegistryValueKind]::ExpandString }\n"
            "}\n"
            "function Set-UserRegistryPathEntry {\n"
            "    param([string]$Value, [Microsoft.Win32.RegistryValueKind]$ValueKind = [Microsoft.Win32.RegistryValueKind]::ExpandString)\n"
            "    $script:registryPath = $Value\n"
            "    $script:setCalls++\n"
            "}\n"
            "$env:Path = 'C:\\Windows\\System32'\n"
            "$first = Add-UserPathEntry -Directory 'C:\\Tools\\hashcode'\n"
            "$second = Add-UserPathEntry -Directory 'C:\\Tools\\hashcode'\n"
            "$third = Add-UserPathEntry -Directory 'C:\\Tools\\hashcode\\'\n"
            "Write-Output ('add_first=' + $first)\n"
            "Write-Output ('add_second=' + $second)\n"
            "Write-Output ('add_third=' + $third)\n"
            "Write-Output ('registry=' + $script:registryPath)\n"
            "Write-Output ('process=' + $env:Path)\n"
            "Write-Output ('set_calls=' + $script:setCalls)\n"
            "$script:registryPath = ''\n"
            "$env:Path = ''\n"
            "$emptyChanged = Add-UserPathEntry -Directory 'C:\\Tools\\hashcode'\n"
            "Write-Output ('empty_add=' + $emptyChanged)\n"
            "Write-Output ('empty_registry=' + $script:registryPath)\n"
        )
        self._ok(result)
        values = _values(result)
        self.assertEqual(values["merge_empty"], "C:\\Tools\\hashcode")
        self.assertEqual(values["merge_trailing"], "C:\\A;C:\\B")
        self.assertEqual(values["merge_normal"], "C:\\A;C:\\B;C:\\C")
        self.assertEqual(
            values["merge_case"], 'C:\\Windows\\System32;"C:\\Tools\\hashcode\\"'
        )
        self.assertEqual(values["contains_blank"], "False")
        self.assertEqual(values["add_first"], "True")
        self.assertEqual(values["add_second"], "False")
        self.assertEqual(values["add_third"], "False")
        self.assertEqual(
            values["registry"],
            "C:\\Windows\\System32;C:\\Existing;C:\\Tools\\hashcode",
        )
        self.assertEqual(values["process"], "C:\\Windows\\System32;C:\\Tools\\hashcode")
        self.assertEqual(values["set_calls"], "1")
        self.assertEqual(values["empty_add"], "True")
        self.assertEqual(values["empty_registry"], "C:\\Tools\\hashcode")

    def test_sha256_verification_accepts_known_hash_and_rejects_others(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hashcode-sha-") as directory:
            sample = Path(directory) / "sample.bin"
            sample.write_bytes(b"abc")
            known = hashlib.sha256(b"abc").hexdigest()
            result = self._ps(
                f"$file = '{_ps_quote(sample)}'\n"
                f"Write-Output ('hash=' + (Get-Sha256Hex -FilePath $file))\n"
                f"Assert-FileSha256 -FilePath $file -ExpectedSha256 '{known}'\n"
                "Write-Output 'valid=OK'\n"
                f"Assert-FileSha256 -FilePath $file -ExpectedSha256 '{known}  uv.zip'\n"
                "Write-Output 'valid_suffix=OK'\n"
                f"try {{ Assert-FileSha256 -FilePath $file -ExpectedSha256 ('0' * 64); Write-Output 'wrong=NO_THROW' }}\n"
                "catch { Write-Output ('wrong=THREW:' + $_.Exception.Message) }\n"
                f"try {{ Assert-FileSha256 -FilePath $file -ExpectedSha256 ''; Write-Output 'empty=NO_THROW' }}\n"
                "catch { Write-Output 'empty=THREW' }\n"
                f"try {{ Assert-FileSha256 -FilePath $file -ExpectedSha256 'not-a-hash'; Write-Output 'bad=NO_THROW' }}\n"
                "catch { Write-Output 'bad=THREW' }\n"
            )
        self._ok(result)
        values = _values(result)
        self.assertEqual(values["hash"], known)
        self.assertEqual(values["valid"], "OK")
        self.assertEqual(values["valid_suffix"], "OK")
        self.assertTrue(values["wrong"].startswith("THREW:SHA-256 checksum mismatch"))
        self.assertEqual(values["empty"], "THREW")
        self.assertEqual(values["bad"], "THREW")

    def test_uv_download_verifies_checksum_before_installing(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hashcode-uv-install-") as directory:
            base = Path(directory)
            archive = base / "uv.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("uv.exe", "fake-uv-binary")
                bundle.writestr("uvx.exe", "fake-uvx-binary")
            checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
            good_install = base / "good"
            bad_install = base / "bad"

            def mock_body(checksum_value: str) -> str:
                return (
                    "$script:requests = @()\n"
                    "function Invoke-WebRequest {\n"
                    "    param([string]$Uri, [string]$OutFile, [switch]$UseBasicParsing)\n"
                    "    $script:requests += $Uri\n"
                    "    if ($Uri.EndsWith('.sha256')) {\n"
                    f"        return [pscustomobject]@{{ Content = '{checksum_value}' }}\n"
                    "    }\n"
                    "    if ($OutFile) {\n"
                    f"        Copy-Item -LiteralPath '{_ps_quote(archive)}' -Destination $OutFile\n"
                    "    }\n"
                    "}\n"
                )

            good = self._ps(
                mock_body(checksum)
                + f"$env:UV_INSTALL_DIR = '{_ps_quote(good_install)}'\n"
                "$result = Install-Uv -Architecture 'x64' -RequestedUvVersion '0.13.7'\n"
                "Write-Output ('result=' + $result)\n"
                "Write-Output ('uv_exists=' + (Test-Path -LiteralPath (Join-Path $env:UV_INSTALL_DIR 'uv.exe')))\n"
                "Write-Output ('uvx_exists=' + (Test-Path -LiteralPath (Join-Path $env:UV_INSTALL_DIR 'uvx.exe')))\n"
                "Write-Output ('uv_content=' + (Get-Content -Raw -LiteralPath (Join-Path $env:UV_INSTALL_DIR 'uv.exe')).Trim())\n"
                "Write-Output ('requests=' + ($script:requests -join ','))\n"
            )
            self._ok(good)
            values = _values(good)
            expected_asset = (
                "https://github.com/astral-sh/uv/releases/download/0.13.7/"
                "uv-x86_64-pc-windows-msvc.zip"
            )
            self.assertEqual(
                Path(values["result"]).resolve(),
                (good_install / "uv.exe").resolve(),
            )
            self.assertEqual(values["uv_exists"], "True")
            self.assertEqual(values["uvx_exists"], "True")
            self.assertEqual(values["uv_content"], "fake-uv-binary")
            self.assertEqual(
                values["requests"].split(","),
                [expected_asset, expected_asset + ".sha256"],
            )

            bad = self._ps(
                mock_body("0" * 64)
                + f"$env:UV_INSTALL_DIR = '{_ps_quote(bad_install)}'\n"
                "try { Install-Uv -Architecture 'arm64' -RequestedUvVersion '0.13.7' | Out-Null; Write-Output 'bad=NO_THROW' }\n"
                "catch { Write-Output ('bad=THREW:' + $_.Exception.Message) }\n"
                "Write-Output ('bad_uv_exists=' + (Test-Path -LiteralPath (Join-Path $env:UV_INSTALL_DIR 'uv.exe')))\n"
                "Write-Output ('requests=' + ($script:requests -join ','))\n"
                "$script:requests = @()\n"
                "try { Install-Uv -Architecture 'x64' -RequestedUvVersion '1.0;calc' | Out-Null; Write-Output 'invalid=NO_THROW' }\n"
                "catch { Write-Output ('invalid=THREW:' + $_.Exception.Message) }\n"
                "Write-Output ('invalid_requests=' + $script:requests.Count)\n"
            )
            self._ok(bad)
            bad_values = _values(bad)
            self.assertTrue(bad_values["bad"].startswith("THREW:"))
            self.assertIn("SHA-256 checksum mismatch", bad_values["bad"])
            self.assertEqual(bad_values["bad_uv_exists"], "False")
            self.assertIn(
                "https://github.com/astral-sh/uv/releases/download/0.13.7/"
                "uv-aarch64-pc-windows-msvc.zip",
                bad_values["requests"],
            )
            self.assertTrue(bad_values["invalid"].startswith("THREW:"))
            self.assertIn("Invalid uv version", bad_values["invalid"])
            self.assertEqual(bad_values["invalid_requests"], "0")

    def test_clean_uv_command_scrubs_index_environment_and_restores_it(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hashcode-fake-uv-") as directory:
            fake_uv = Path(directory) / "uv.cmd"
            fake_uv.write_text(
                "@echo off\r\n"
                "if defined UV_INDEX_URL echo LEAK_INDEX_URL\r\n"
                "if defined UV_INDEX_CUSTOM echo LEAK_INDEX_CUSTOM\r\n"
                "if defined UV_FIND_LINKS echo LEAK_FIND_LINKS\r\n"
                "if defined UV_NO_INDEX echo LEAK_NO_INDEX\r\n"
                "if defined UV_NO_SOURCES echo LEAK_NO_SOURCES\r\n"
                "if defined UV_CONFIG_FILE echo LEAK_CONFIG_FILE\r\n"
                "if defined UV_TOOL_DIR echo TOOL_DIR=%UV_TOOL_DIR%\r\n"
                "echo clean-output\r\n"
                "echo warning-line 1>&2\r\n"
                "exit /b 3\r\n",
                encoding="ascii",
            )
            result = self._ps(
                "$env:UV_INDEX_URL = 'https://evil.example/simple'\n"
                "$env:UV_INDEX_CUSTOM = 'https://evil.example/custom'\n"
                "$env:UV_FIND_LINKS = 'C:\\untrusted'\n"
                "$env:UV_NO_INDEX = '1'\n"
                "$env:UV_NO_SOURCES = '1'\n"
                "$env:UV_CONFIG_FILE = 'C:\\untrusted\\uv.toml'\n"
                "$env:UV_TOOL_DIR = 'C:\\Users\\Test\\uv\\tools'\n"
                "$env:KEEP_ME = 'keep-me'\n"
                f"$output = @(Invoke-CleanUvCommand -UvPath '{_ps_quote(fake_uv)}' -Arguments @('tool', 'dir') -Capture)\n"
                "$exitCode = $script:LastCommandExitCode\n"
                "Write-Output ('exit=' + $exitCode)\n"
                "Write-Output ('output=' + (($output | ForEach-Object { $_.ToString().Trim() }) -join '|'))\n"
                "Write-Output ('index_restored=' + $env:UV_INDEX_URL)\n"
                "Write-Output ('custom_restored=' + $env:UV_INDEX_CUSTOM)\n"
                "Write-Output ('find_links_restored=' + $env:UV_FIND_LINKS)\n"
                "Write-Output ('no_index_restored=' + $env:UV_NO_INDEX)\n"
                "Write-Output ('no_sources_restored=' + $env:UV_NO_SOURCES)\n"
                "Write-Output ('config_restored=' + $env:UV_CONFIG_FILE)\n"
                "Write-Output ('tool_dir_kept=' + $env:UV_TOOL_DIR)\n"
                "Write-Output ('keep_me=' + $env:KEEP_ME)\n"
                "Write-Output ('eap=' + $ErrorActionPreference)\n"
            )
        self._ok(result)
        values = _values(result)
        self.assertEqual(values["exit"], "3")
        output = values["output"]
        self.assertIn("clean-output", output)
        self.assertIn("warning-line", output)
        self.assertIn("TOOL_DIR=C:\\Users\\Test\\uv\\tools", output)
        for leaked in (
            "LEAK_INDEX_URL",
            "LEAK_INDEX_CUSTOM",
            "LEAK_FIND_LINKS",
            "LEAK_NO_INDEX",
            "LEAK_NO_SOURCES",
            "LEAK_CONFIG_FILE",
        ):
            self.assertNotIn(leaked, output)
        self.assertEqual(values["index_restored"], "https://evil.example/simple")
        self.assertEqual(values["custom_restored"], "https://evil.example/custom")
        self.assertEqual(values["find_links_restored"], "C:\\untrusted")
        self.assertEqual(values["no_index_restored"], "1")
        self.assertEqual(values["no_sources_restored"], "1")
        self.assertEqual(values["config_restored"], "C:\\untrusted\\uv.toml")
        self.assertEqual(values["tool_dir_kept"], "C:\\Users\\Test\\uv\\tools")
        self.assertEqual(values["keep_me"], "keep-me")
        self.assertEqual(values["eap"], "Stop")

    def test_install_hashcode_tool_builds_official_install_commands(self) -> None:
        result = self._ps(
            "$script:captured = @()\n"
            "$script:shouldFail = $false\n"
            "function Invoke-CleanUvCommand {\n"
            "    param([string]$UvPath, [string[]]$Arguments, [switch]$Capture)\n"
            "    $script:captured = @($Arguments)\n"
            "    if ($script:shouldFail) { $script:LastCommandExitCode = 5 } else { $script:LastCommandExitCode = 0 }\n"
            "}\n"
            "$latest = Install-HashCodeTool -UvPath 'C:\\Tools\\uv.exe' -PythonPath 'C:\\Python314\\python.exe' -RequestedVersion ''\n"
            "Write-Output ('latest_package=' + $latest)\n"
            "Write-Output ('latest_args=' + ($script:captured -join ' '))\n"
            "$pinned = Install-HashCodeTool -UvPath 'C:\\Tools\\uv.exe' -PythonPath 'C:\\Python314\\python.exe' -RequestedVersion 'v1.2.3'\n"
            "Write-Output ('pinned_package=' + $pinned)\n"
            "Write-Output ('pinned_args=' + ($script:captured -join ' '))\n"
            "$script:shouldFail = $true\n"
            "try { Install-HashCodeTool -UvPath 'C:\\Tools\\uv.exe' -PythonPath 'C:\\Python314\\python.exe' -RequestedVersion '' | Out-Null; Write-Output 'fail=NO_THROW' }\n"
            "catch { Write-Output ('fail=THREW:' + $_.Exception.Message) }\n"
            "$script:shouldFail = $false\n"
            "$script:captured = @()\n"
            "try { Install-HashCodeTool -UvPath 'C:\\Tools\\uv.exe' -PythonPath 'C:\\Python314\\python.exe' -RequestedVersion '1.0;calc' | Out-Null; Write-Output 'invalid=NO_THROW' }\n"
            "catch { Write-Output ('invalid=THREW:' + $_.Exception.Message) }\n"
            "Write-Output ('invalid_uv_called=' + $script:captured.Count)\n"
        )
        self._ok(result)
        values = _values(result)
        self.assertEqual(values["latest_package"], "hashcode-cli")
        self.assertEqual(
            values["latest_args"].split(" "),
            [
                "tool",
                "install",
                "--force",
                "--no-config",
                "--upgrade",
                "--python",
                "C:\\Python314\\python.exe",
                "--default-index",
                "https://pypi.org/simple",
                "hashcode-cli",
            ],
        )
        self.assertEqual(values["pinned_package"], "hashcode-cli==1.2.3")
        self.assertEqual(
            values["pinned_args"].split(" "),
            [
                "tool",
                "install",
                "--force",
                "--no-config",
                "--python",
                "C:\\Python314\\python.exe",
                "--default-index",
                "https://pypi.org/simple",
                "hashcode-cli==1.2.3",
            ],
        )
        self.assertTrue(values["fail"].startswith("THREW:"))
        self.assertIn("uv exit code 5", values["fail"])
        self.assertTrue(values["invalid"].startswith("THREW:"))
        self.assertIn("Invalid HashCode version", values["invalid"])
        self.assertEqual(values["invalid_uv_called"], "0")

    def test_find_uv_prefers_path_then_local_install(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hashcode-uv-find-") as directory:
            base = Path(directory)
            profile = base / "profile"
            local_bin = profile / ".local" / "bin"
            local_bin.mkdir(parents=True)
            local_uv = local_bin / "uv.exe"
            local_uv.write_text("fake", encoding="ascii")

            path_dir = base / "pathbin"
            path_dir.mkdir()
            path_uv = path_dir / "uv.exe"
            path_uv.write_text("fake", encoding="ascii")
            empty_path = base / "empty"
            empty_path.mkdir()

            local_result = self._ps(
                f"$env:USERPROFILE = '{_ps_quote(profile)}'\n"
                f"$env:PATH = '{_ps_quote(empty_path)}'\n"
                "$env:CARGO_HOME = ''\n"
                "Write-Output ('found=' + (Find-UvCommand))\n"
            )
            self._ok(local_result)
            self.assertEqual(
                Path(_values(local_result)["found"]).resolve(),
                local_uv.resolve(),
            )

            path_result = self._ps(
                f"$env:USERPROFILE = '{_ps_quote(base / 'other-profile')}'\n"
                f"$env:PATH = '{_ps_quote(path_dir)}'\n"
                "Write-Output ('found=' + (Find-UvCommand))\n"
            )
            self._ok(path_result)
            self.assertEqual(
                Path(_values(path_result)["found"]).resolve(),
                path_uv.resolve(),
            )

    def test_full_install_flow_is_verified_and_reports_path_status(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hashcode-install-flow-") as directory:
            base = Path(directory)
            bin_dir = base / "bin"
            bin_dir.mkdir()
            fake_exe = bin_dir / "hashcode.exe"
            result = self._ps(
                "$source = @'\n"
                "using System;\n"
                "public class Program {\n"
                "    public static int Main(string[] args) {\n"
                '        if (args.Length == 1 && args[0] == "--version") {\n'
                '            Console.WriteLine("hashcode 0.1.0");\n'
                "            return 0;\n"
                "        }\n"
                '        if (args.Length == 1 && args[0] == "--help") {\n'
                '            Console.WriteLine("usage: hashcode [--version] <command>");\n'
                '            Console.WriteLine("  setup      configure API keys");\n'
                '            Console.WriteLine("  update     update HashCode");\n'
                '            Console.WriteLine("  uninstall  remove HashCode");\n'
                "            return 0;\n"
                "        }\n"
                "        return 2;\n"
                "    }\n"
                "}\n"
                "'@\n"
                f"Add-Type -TypeDefinition $source -OutputAssembly '{_ps_quote(fake_exe)}' -OutputType ConsoleApplication\n"
                "$script:uvCalls = @()\n"
                "$script:addCalls = 0\n"
                "$script:addReturn = $true\n"
                "function Find-CompatiblePython { return '"
                + _ps_quote(sys.executable)
                + "' }\n"
                "function Find-UvCommand { return 'C:\\Fake\\uv.exe' }\n"
                "function Invoke-CleanUvCommand {\n"
                "    param([string]$UvPath, [string[]]$Arguments, [switch]$Capture)\n"
                "    $script:uvCalls += ,(@($Arguments) -join ' ')\n"
                "    $script:LastCommandExitCode = 0\n"
                "    if ($Capture) { return @('') }\n"
                "}\n"
                "function Get-UvToolBinDirectory { param([string]$UvPath) return '"
                + _ps_quote(bin_dir)
                + "' }\n"
                "function Add-UserPathEntry { param([string]$Directory) $script:addCalls++; return $script:addReturn }\n"
                "$skipExit = Invoke-HashCodeInstall -RequestedVersion '' -RequestedUvVersion '0.13.7' -SkipUserPathUpdate\n"
                "Write-Output ('skip_exit=' + $skipExit)\n"
                "Write-Output ('skip_add_calls=' + $script:addCalls)\n"
                "Write-Output ('skip_uv_calls=' + ($script:uvCalls -join ' || '))\n"
                "$script:uvCalls = @()\n"
                "$script:addReturn = $true\n"
                "$firstExit = Invoke-HashCodeInstall\n"
                "Write-Output ('first_exit=' + $firstExit)\n"
                "Write-Output ('first_add_calls=' + $script:addCalls)\n"
                "$script:addReturn = $false\n"
                "$secondExit = Invoke-HashCodeInstall\n"
                "Write-Output ('second_exit=' + $secondExit)\n"
                "Write-Output ('second_add_calls=' + $script:addCalls)\n"
                "Write-Output ('second_uv_calls=' + ($script:uvCalls -join ' || '))\n"
            )
        self._ok(result)
        values = _values(result)
        self.assertEqual(values["skip_exit"], "0")
        self.assertEqual(values["skip_add_calls"], "0")
        skip_calls = values["skip_uv_calls"].split(" || ")
        self.assertEqual(skip_calls[0], "--version")
        self.assertIn("tool install --force --no-config", skip_calls[1])
        self.assertIn("--default-index https://pypi.org/simple", skip_calls[1])
        self.assertTrue(skip_calls[1].endswith("hashcode-cli"))
        self.assertEqual(values["first_exit"], "0")
        self.assertEqual(values["second_exit"], "0")
        self.assertEqual(values["first_add_calls"], "1")
        self.assertEqual(values["second_add_calls"], "2")
        second_calls = values["second_uv_calls"].split(" || ")
        self.assertEqual(len(second_calls), 4)
        self.assertTrue(all("http://" not in call for call in second_calls))
        text = result.stdout
        self.assertIn("HashCode installed successfully: hashcode 0.1.0", text)
        self.assertIn("Next steps:", text)
        self.assertIn("hashcode setup", text)
        self.assertIn("hashcode --version | hashcode --help", text)
        self.assertIn(f"Added {bin_dir} to the user PATH", text)
        self.assertIn(f"Tool directory is already on PATH: {bin_dir}", text)


@unittest.skipUnless(
    os.name == "nt" and POWERSHELL and INSTALLER.is_file(),
    "installer tests require Windows and Windows PowerShell/PowerShell",
)
class InstallerTopLevelTests(unittest.TestCase):
    def test_file_invocation_reports_unsupported_architecture_with_exit_code_one(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="hashcode-top-level-") as directory:
            env = os.environ.copy()
            env.pop("HASHCODE_INSTALLER_LIBRARY", None)
            env.pop("HASHCODE_VERSION", None)
            env.pop("PROCESSOR_ARCHITEW6432", None)
            env["PROCESSOR_ARCHITECTURE"] = "x86"
            result = subprocess.run(
                [
                    POWERSHELL,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(INSTALLER),
                ],
                cwd=directory,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
        combined = result.stdout + "\n" + result.stderr
        self.assertEqual(result.returncode, 1, msg=combined)
        self.assertIn("HashCode installation failed:", combined)
        self.assertIn("Unsupported Windows architecture", combined)

    def test_iex_invocation_reports_failure_without_exiting_the_terminal(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(prefix="hashcode-iex-") as directory:
            wrapper = Path(directory) / "iex-wrapper.ps1"
            wrapper.write_text(
                "$ErrorActionPreference = 'Stop'\n"
                "try {\n"
                f"    $code = Get-Content -Raw -LiteralPath '{_ps_quote(INSTALLER)}'\n"
                "    Invoke-Expression $code\n"
                "    Write-Output 'IEX_RETURNED'\n"
                "} catch {\n"
                "    Write-Output ('CAUGHT=' + $_.Exception.Message)\n"
                "}\n"
                "Write-Output 'SESSION_ALIVE'\n",
                encoding="utf-8-sig",
            )
            env = os.environ.copy()
            env.pop("HASHCODE_INSTALLER_LIBRARY", None)
            env.pop("HASHCODE_VERSION", None)
            env.pop("PROCESSOR_ARCHITEW6432", None)
            env["PROCESSOR_ARCHITECTURE"] = "x86"
            result = subprocess.run(
                [
                    POWERSHELL,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(wrapper),
                ],
                cwd=directory,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertIn("CAUGHT=", result.stdout)
        self.assertIn("Unsupported Windows architecture", result.stdout)
        self.assertIn("SESSION_ALIVE", result.stdout)
        self.assertNotIn("IEX_RETURNED", result.stdout)

    def test_file_invocation_reports_missing_python_with_clear_error(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hashcode-no-python-") as directory:
            empty_path = Path(directory) / "empty-path"
            empty_path.mkdir()
            env = os.environ.copy()
            env.pop("HASHCODE_INSTALLER_LIBRARY", None)
            env.pop("HASHCODE_VERSION", None)
            env.pop("PROCESSOR_ARCHITEW6432", None)
            env["PROCESSOR_ARCHITECTURE"] = "AMD64"
            env["PATH"] = str(empty_path)
            result = subprocess.run(
                [
                    POWERSHELL,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(INSTALLER),
                ],
                cwd=directory,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
        combined = result.stdout + "\n" + result.stderr
        self.assertEqual(result.returncode, 1, msg=combined)
        self.assertIn("HashCode installation failed:", combined)
        self.assertIn("Python 3.14 or newer was not found", combined)
        self.assertIn("python.org/downloads/windows", combined)


if __name__ == "__main__":
    unittest.main()
