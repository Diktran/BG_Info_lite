import os
import subprocess
import sys
from pathlib import Path
from datetime import datetime

TASK_NAME = "BGInfoAgent"
LOG_FILE = Path(os.environ.get("LOCALAPPDATA", ".")) / "bginfo_agent" / "install_log.txt"


def log(msg: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")


def resource_path(filename: str) -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / filename
    return Path(__file__).resolve().parent / filename


def startup_dir() -> Path:
    return Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs\Startup"


def create_startup_shortcut(target_exe: Path, shortcut_name: str = "BGInfoAgent.lnk") -> tuple[bool, str]:
    lnk = startup_dir() / shortcut_name
    lnk.parent.mkdir(parents=True, exist_ok=True)

    # Создаём .lnk через PowerShell
    ps = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy", "Bypass",
        "-Command",
        (
            "$WshShell = New-Object -ComObject WScript.Shell; "
            f"$Shortcut = $WshShell.CreateShortcut('{str(lnk)}'); "
            f"$Shortcut.TargetPath = '{str(target_exe)}'; "
            f"$Shortcut.WorkingDirectory = '{str(target_exe.parent)}'; "
            "$Shortcut.WindowStyle = 7; "
            "$Shortcut.Save();"
        )
    ]

    p = subprocess.run(ps, capture_output=True)
    if p.returncode != 0:
        return False, f"PowerShell shortcut create failed code={p.returncode}"
    return True, str(lnk)


def start_agent_now(agent_exe: Path) -> tuple[bool, str]:
    try:
        # DETACHED чтобы не зависеть от инсталлятора
        subprocess.Popen(
            [str(agent_exe)],
            cwd=str(agent_exe.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        )
        return True, "Agent started."
    except Exception as e:
        return False, f"Start failed: {e!r}"


def install_startup() -> tuple[bool, str]:
    agent = resource_path("bginfo_agent.exe")
    log(f"agent path: {agent}")

    if not agent.exists():
        log("agent exe not found")
        return False, f"bginfo_agent.exe not found: {agent}"

    ok, info = create_startup_shortcut(agent)
    log(f"create shortcut ok={ok} info={info}")
    if not ok:
        return False, info

    ok2, info2 = start_agent_now(agent)
    log(f"start agent ok={ok2} info={info2}")

    if ok2:
        return True, f"Installed to Startup: {info} + started now"
    return True, f"Installed to Startup: {info} (will start at next logon). Start-now failed: {info2}"


if __name__ == "__main__":
    ok, msg = install_startup()
    log(("SUCCESS: " if ok else "ERROR: ") + msg)
