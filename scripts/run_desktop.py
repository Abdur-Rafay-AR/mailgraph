"""Desktop launcher: starts the local backend and launches the Electron desktop application window."""

import sys
import os
import subprocess
import time
import importlib.util
import shutil
import signal


def _check_prerequisites(frontend_dir):
    issues = []
    dist_index = os.path.join(frontend_dir, "dist", "index.html")
    electron_executable = os.path.join(
        frontend_dir,
        "node_modules",
        "electron",
        "dist",
        "electron.exe" if sys.platform == "win32" else "electron",
    )

    missing_modules = [
        module
        for module in ("uvicorn", "pydantic_settings")
        if importlib.util.find_spec(module) is None
    ]
    if missing_modules:
        issues.append(
            "Missing Python dependencies: "
            + ", ".join(missing_modules)
            + ". Install them with: python -m pip install -r requirements.txt"
        )

    if not os.path.isfile(electron_executable):
        issues.append(
            "Desktop dependencies are not installed. Run "
            "'npm install' from apps/desktop, then try again."
        )

    npm_cmd = "npm.cmd" if sys.platform == "win32" else "npm"
    if not os.path.isfile(dist_index):
        if not shutil.which(npm_cmd) or not shutil.which("node"):
            issues.append(
                "The desktop UI needs to be built, but Node.js and npm are not "
                "available. Install Node.js 18+ and try again."
            )

    if issues:
        for issue in issues:
            print(issue)
        return False, None
    return True, npm_cmd if not os.path.isfile(dist_index) else None


def _stop_process(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    frontend_dir = os.path.join(root_dir, "apps", "desktop")

    print("=" * 60)
    print("Launching MailGraph Desktop Application...")
    print("=" * 60)

    prerequisites_met, build_npm = _check_prerequisites(frontend_dir)
    if not prerequisites_met:
        return 1

    # 1. Start Python Backend
    backend_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "28491"
    ]
    print("-> Launching local backend service on 127.0.0.1:28491...")
    backend_proc = subprocess.Popen(backend_cmd, cwd=root_dir)
    electron_proc = None

    def shutdown(sig, frame):
        print("\nExiting desktop application...")
        _stop_process(electron_proc)
        _stop_process(backend_proc)
        raise SystemExit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        startup_deadline = time.monotonic() + 5
        while backend_proc.poll() is None and time.monotonic() < startup_deadline:
            time.sleep(0.1)

        if backend_proc.poll() is not None:
            print(
                "Backend failed to start. Check the error above and install "
                "the Python dependencies if needed."
            )
            return 1

        # 2. Check if dist exists, otherwise build it.
        if build_npm is not None:
            print("-> Building production desktop bundle...")
            subprocess.run([build_npm, "run", "build"], cwd=frontend_dir, check=True)

        # 3. Launch Electron window.
        print("-> Opening native desktop window...")
        desktop_env = os.environ.copy()
        desktop_env["MAILGRAPH_MODE"] = "desktop"
        desktop_env["NODE_ENV"] = "production"
        electron_executable = os.path.join(
            frontend_dir, "node_modules", "electron", "dist",
            "electron.exe" if sys.platform == "win32" else "electron",
        )
        electron_proc = subprocess.Popen(
            [electron_executable, "."], cwd=frontend_dir, env=desktop_env
        )
        electron_proc.wait()
    except KeyboardInterrupt:
        print("\nExiting desktop application...")
    finally:
        _stop_process(electron_proc)
        _stop_process(backend_proc)

    return 0

if __name__ == "__main__":
    sys.exit(main())
