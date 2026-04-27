import argparse
import os
import subprocess
import sys
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"
FRONTEND_DIST = FRONTEND_DIR / "dist" / "index.html"
NODE_MODULES_DIR = FRONTEND_DIR / "node_modules"


def resolve_python() -> str:
    bundled = BASE_DIR / ".conda" / "python.exe"
    if bundled.exists():
        return str(bundled)
    return sys.executable or "python"


def log(message: str):
    print(f"[launcher] {message}")


def run_command(command: list[str], cwd: Path):
    log(f"run: {' '.join(command)}")
    subprocess.run(command, cwd=str(cwd), check=True)


def ensure_frontend_built(force_build: bool = False):
    if not NODE_MODULES_DIR.exists():
        log("frontend dependencies missing, installing with npm.cmd install")
        run_command(["npm.cmd", "install"], FRONTEND_DIR)

    if force_build or not FRONTEND_DIST.exists():
        reason = "force rebuild requested" if force_build else "frontend dist missing"
        log(f"building frontend because {reason}")
        run_command(["npm.cmd", "run", "build"], FRONTEND_DIR)
    else:
        log("frontend dist already exists, skip build")


def collect_preflight() -> list[tuple[str, str]]:
    checks: list[tuple[str, str]] = []

    config_db = BASE_DIR / "config.db"
    data_db = BASE_DIR / "data.db"
    user_xlsx = BASE_DIR / "user.xlsx"
    accounts_xlsx = BASE_DIR / "accounts.xlsx"

    checks.append(("config.db", "ok" if config_db.exists() else "missing"))
    checks.append(("data.db", "ok" if data_db.exists() else "missing"))
    checks.append(("frontend dist", "ok" if FRONTEND_DIST.exists() else "missing"))
    checks.append(("excel fallback", "present" if user_xlsx.exists() or accounts_xlsx.exists() else "not found"))

    use_http_mode = os.getenv("USE_HTTP_MODE", "")
    enable_excel_fallback = os.getenv("ENABLE_EXCEL_FALLBACK", "")
    mumu_path = os.getenv("MUMU_PATH", "")
    device_serial = os.getenv("DEVICE_SERIAL", "")
    data_api_url = os.getenv("DATA_API_URL", "")

    checks.append(("USE_HTTP_MODE", use_http_mode or "not set"))
    checks.append(("ENABLE_EXCEL_FALLBACK", enable_excel_fallback or "not set"))
    checks.append(("DEVICE_SERIAL", "set" if device_serial else "not set"))
    checks.append(("DATA_API_URL", "set" if data_api_url else "not set"))
    checks.append(("MUMU_PATH", "ok" if mumu_path and Path(mumu_path).exists() else ("not set" if not mumu_path else "missing path")))

    return checks


def main():
    parser = argparse.ArgumentParser(description="Auto Huili launcher helper")
    parser.add_argument("--build-frontend", action="store_true", help="Install frontend deps and build dist when needed")
    parser.add_argument("--force-build", action="store_true", help="Always rebuild frontend")
    args = parser.parse_args()

    log(f"workspace: {BASE_DIR}")
    log(f"python: {resolve_python()}")

    for name, result in collect_preflight():
        log(f"{name}: {result}")

    if args.build_frontend or args.force_build:
        ensure_frontend_built(force_build=args.force_build)

    log("launcher check completed")


if __name__ == "__main__":
    main()
