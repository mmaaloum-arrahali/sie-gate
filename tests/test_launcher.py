"""Execute the Windows launchers against isolated applications and downloads."""
from __future__ import annotations

import contextlib
import ctypes
import functools
import http.server
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell.exe")


@unittest.skipUnless(os.name == "nt" and POWERSHELL, "Windows PowerShell required")
class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="SIE launcher ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "espace d'essai & consultant"
        self.root.mkdir()
        self.root = self.root.resolve()
        self.env = os.environ.copy()
        self.env.update(
            IPBOX_TEST_ROOT=str(self.root),
            IPBOX_TEST_HELPER=str(ROOT / "outils" / "launcher.ps1"),
            IPBOX_TEST_PYTHON=sys.executable,
            PATH=str(Path(sys.executable).parent) + os.pathsep + self.env.get("PATH", ""),
        )

    def powershell(self, command):
        return subprocess.run(
            [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
             "$ErrorActionPreference='Stop'; . $env:IPBOX_TEST_HELPER; " + command],
            env=self.env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40,
        )

    def invoke_application(self, mode="Launch"):
        return self.powershell(
            "$runtime = @{Executable=$env:IPBOX_TEST_PYTHON; Arguments=@()}; "
            f"exit (Invoke-IPBoxApplication -Root $env:IPBOX_TEST_ROOT -Runtime $runtime -Mode {mode})"
        )

    def test_failed_diagnostic_displays_failed_step_details_and_journal_without_starting(self):
        (self.root / "main.py").write_text(
            "import pathlib, sys\n"
            "if '--launch-check' in sys.argv: sys.exit(0)\n"
            "if '--diagnostic' in sys.argv:\n"
            " print('[BLOQUANT] Base locale : disque inaccessible, accès refusé', file=sys.stderr)\n"
            " sys.exit(6)\n"
            "pathlib.Path('unexpected-start').touch()\n", encoding="utf-8"
        )
        result = self.invoke_application()
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("Diagnostic initial", output)
        self.assertIn("Base locale : disque inaccessible, accès refusé", output)
        self.assertIn(str(self.root / "data" / "logs" / "launcher.log"), output)
        self.assertFalse((self.root / "unexpected-start").exists())
        self.assertIn("disque inaccessible", (self.root / "data/logs/launcher.log").read_text("utf-8"))

    def test_successful_diagnostic_starts_application_from_its_directory(self):
        (self.root / "main.py").write_text(
            "import pathlib, sys\n"
            "if '--launch-check' in sys.argv: sys.exit(0)\n"
            "if '--diagnostic' in sys.argv:\n"
            " print('[AVERTISSEMENT] Fichier ancien absent', file=sys.stderr)\n"
            "else:\n"
            " pathlib.Path('started').write_text('consultant', encoding='utf-8')\n"
            " print('Application ouverte')\n", encoding="utf-8"
        )
        result = self.invoke_application()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / "started").read_text("utf-8"), "consultant")
        self.assertIn("[AVERTISSEMENT] Fichier ancien absent", result.stdout)

    def test_launch_checks_existing_service_before_any_database_diagnostic(self):
        (self.root / "main.py").write_text(
            "import pathlib, sys\n"
            "if '--launch-check' in sys.argv:\n"
            " print('[BLOQUANT] Ancien service ouvert : http://127.0.0.1:8765 PID 12345')\n"
            " sys.exit(3)\n"
            "pathlib.Path('unexpected-database-or-launch').touch()\n", encoding="utf-8"
        )
        result = self.invoke_application()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.root / 'unexpected-database-or-launch').exists())
        self.assertIn('Ancien service ouvert', result.stdout)
        self.assertIn('12345', result.stdout)
        self.assertIn('Verification du service actif', result.stdout)

    def test_launch_check_then_diagnostic_then_start_order(self):
        (self.root / "main.py").write_text(
            "import pathlib, sys\n"
            "with pathlib.Path('call-order').open('a') as log:\n"
            " log.write(('check' if '--launch-check' in sys.argv else 'diagnostic' "
            "if '--diagnostic' in sys.argv else 'start') + '\\n')\n", encoding="utf-8"
        )
        result = self.invoke_application()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / 'call-order').read_text().splitlines(),
                         ['check', 'diagnostic', 'start'])

    def test_verification_preserves_failure_exit_code_and_details(self):
        (self.root / "main.py").write_text(
            "import sys\n"
            "print('Controle metier : dossier invalide')\n"
            "sys.exit(7 if '--verify' in sys.argv else 9)\n", encoding="utf-8"
        )
        result = self.invoke_application("Verify")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dossier invalide", result.stdout + result.stderr)

    def test_real_interpreter_passes_validation(self):
        result = self.powershell(
            "if (Test-IPBoxPython -Executable $env:IPBOX_TEST_PYTHON -LogPath "
            "(Join-Path $env:IPBOX_TEST_ROOT 'probe.log')) { exit 0 }; exit 1"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_incompatible_or_empty_interpreter_is_rejected_even_with_zero_exit_code(self):
        for response in ("", "IPBOX_PYTHON_READY:3.9"):
            with self.subTest(response=response):
                fake = self.root / "python incompatible.cmd"
                fake.write_text("@echo off\n" + (f"echo {response}\n" if response else "") + "exit /b 0\n")
                self.env["IPBOX_TEST_FAKE"] = str(fake)
                result = self.powershell(
                    "if (Test-IPBoxPython -Executable $env:IPBOX_TEST_FAKE -LogPath "
                    "(Join-Path $env:IPBOX_TEST_ROOT 'probe.log')) { exit 0 }; exit 2"
                )
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_embedded_path_configuration_allows_real_interpreter_to_import_application(self):
        # A BOM in ._pth hides the stdlib and makes Python fail before main.py.
        runtime = self.root / "embedded"
        runtime.mkdir()
        installation = Path(sys.base_prefix)
        shutil.copy2(sys.executable, runtime / "python.exe")
        for dll in installation.glob("*.dll"):
            shutil.copy2(dll, runtime / dll.name)
        (self.root / "application_probe.py").write_text("VALUE = 'ROOT_IMPORT_OK'\n", encoding="utf-8")
        self.env.update(IPBOX_TEST_PTH=str(runtime / f"python{sys.version_info.major}{sys.version_info.minor}._pth"),
                        IPBOX_TEST_STDLIB=str(installation / "Lib"))
        result = self.powershell(
            "Set-IPBoxPythonPath -Path $env:IPBOX_TEST_PTH -ApplicationRoot $env:IPBOX_TEST_ROOT "
            "-StdlibPath $env:IPBOX_TEST_STDLIB; "
            "& (Join-Path $env:IPBOX_TEST_ROOT 'embedded/python.exe') -c "
            "'import application_probe; print(application_probe.VALUE)'; exit $LASTEXITCODE"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("ROOT_IMPORT_OK", result.stdout)

    @contextlib.contextmanager
    def downloads(self):
        class Handler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                if self.path == "/unavailable":
                    self.send_error(503, "Controlled download failure")
                else:
                    super().do_GET()

        handler = functools.partial(Handler, directory=str(self.root))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def install(self, url):
        self.env["IPBOX_TEST_URL"] = url
        return self.powershell(
            "try { Install-IPBoxPython -Root $env:IPBOX_TEST_ROOT "
            "-DownloadUri $env:IPBOX_TEST_URL "
            "-LogPath (Join-Path $env:IPBOX_TEST_ROOT 'prepare.log'); exit 0 } "
            "catch { Write-Host $_.Exception.Message; exit 3 }"
        )

    def test_download_failure_names_step_url_and_http_error(self):
        with self.downloads() as url:
            result = self.install(url + "/unavailable")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 3, output)
        self.assertIn("Telechargement", output)
        self.assertIn("/unavailable", output)
        self.assertIn("503", output)

    def test_corrupt_archive_is_reported_and_existing_runtime_is_preserved(self):
        runtime = self.root / "runtime/python"
        runtime.mkdir(parents=True)
        (runtime / "existing.txt").write_text("preserved")
        (self.root / "python.zip").write_bytes(b"this is not a ZIP")
        with self.downloads() as url:
            result = self.install(url + "/python.zip")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 3, output)
        self.assertIn("Validation de l'archive", output)
        self.assertEqual((runtime / "existing.txt").read_text(), "preserved")
        self.assertFalse(list((self.root / "runtime").glob(".python-*")))

    def test_archive_traversal_is_rejected_before_extraction(self):
        with zipfile.ZipFile(self.root / "python.zip", "w") as archive:
            archive.writestr("../escaped.txt", "unsafe")
        with self.downloads() as url:
            result = self.install(url + "/python.zip")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("Validation de l'archive", result.stdout + result.stderr)
        self.assertFalse((self.root / "runtime/escaped.txt").exists())
        self.assertFalse((self.root / "escaped.txt").exists())

    def test_archive_missing_python_files_is_rejected(self):
        with zipfile.ZipFile(self.root / "python.zip", "w") as archive:
            archive.writestr("readme.txt", "not a Python distribution")
        with self.downloads() as url:
            result = self.install(url + "/python.zip")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("python.exe", result.stdout + result.stderr)

    def test_unusable_downloaded_interpreter_is_never_published(self):
        with zipfile.ZipFile(self.root / "python.zip", "w") as archive:
            for name in ("python.exe", "python312.dll", "python312.zip", "python312._pth"):
                archive.writestr(name, "invalid executable")
        with self.downloads() as url:
            result = self.install(url + "/python.zip")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 3, output)
        self.assertIn("Validation de l'interpreteur", output)
        self.assertFalse((self.root / "runtime/python").exists())

    def test_valid_download_is_installed_after_real_interpreter_validation(self):
        installation = Path(sys.base_prefix)
        with zipfile.ZipFile(self.root / "python.zip", "w") as archive:
            archive.write(sys.executable, "python.exe")
            for dll in installation.glob("*.dll"):
                archive.write(dll, dll.name)
            # Run the real locally available interpreter with its standard library.
            archive.writestr(f"python{sys.version_info.major}{sys.version_info.minor}._pth",
                             f"{installation / 'Lib'}\n{installation / 'DLLs'}\n.\n{self.root}\nimport site\n")
            for name in ("python312.dll", "python312.zip", "python312._pth"):
                if name not in archive.namelist():
                    archive.writestr(name, "layout fixture")
        with self.downloads() as url:
            result = self.install(url + "/python.zip")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.root / "runtime/python/python.exe").is_file())
        self.assertFalse(list((self.root / "runtime").glob(".python-*")))

    def test_installation_move_waits_for_transient_windows_directory_lock(self):
        source = self.root / "component pending"
        source.mkdir()
        (source / "checked.txt").write_text("validated")
        self.env["IPBOX_TEST_MOVE_SOURCE"] = str(source)
        self.env["IPBOX_TEST_MOVE_DESTINATION"] = str(self.root / "component ready")
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                                      ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        kernel.CreateFileW.restype = ctypes.c_void_p
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.CreateFileW(str(source), 0x80000000, 3, None, 3, 0x02000000, None)
        self.assertNotEqual(handle, ctypes.c_void_p(-1).value)
        released = threading.Event()
        ready = self.root / "move-ready"

        def unlock():
            deadline = time.monotonic() + 10
            while not ready.exists() and not released.wait(.02):
                if time.monotonic() > deadline:
                    break
            if not released.wait(.8):
                kernel.CloseHandle(handle)
                released.set()

        unlocker = threading.Thread(target=unlock, daemon=True)
        unlocker.start()
        try:
            result = self.powershell(
                "[IO.File]::WriteAllText((Join-Path $env:IPBOX_TEST_ROOT 'move-ready'), 'ready'); "
                "Move-IPBoxRuntimeDirectory -Source $env:IPBOX_TEST_MOVE_SOURCE "
                "-Destination $env:IPBOX_TEST_MOVE_DESTINATION"
            )
        finally:
            if not released.is_set():
                kernel.CloseHandle(handle)
                released.set()
            unlocker.join(timeout=3)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / "component ready/checked.txt").read_text(), "validated")

    def test_batch_launchers_handle_spaces_apostrophes_and_failure_status(self):
        tools = self.root / "outils"
        tools.mkdir()
        for source in (ROOT / "LANCER_IPBOX.bat", ROOT / "outils/VERIFIER_APPLICATION.bat", ROOT / "outils/launcher.ps1"):
            if source.exists():
                shutil.copy2(source, tools / source.name if source.parent.name == "outils" else self.root / source.name)
        (self.root / "main.py").write_text(
            "import sys\nprint('Etape controlee : echec detaille')\nsys.exit(8)\n", encoding="utf-8"
        )
        for script in (self.root / "LANCER_IPBOX.bat", tools / "VERIFIER_APPLICATION.bat"):
            with self.subTest(script=script.name):
                result = subprocess.run(
                    [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", "call", str(script)],
                    cwd=self.root, env=self.env, input="\n", capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=40,
                )
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("echec detaille", result.stdout + result.stderr)
                self.assertIn("launcher.log", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
