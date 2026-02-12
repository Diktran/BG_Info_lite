import os
from pathlib import Path
import re


def find_rustdesk_config():
    possible_paths = [
        # User-mode
#        "C:\Windows\ServiceProfiles\LocalService\AppData\Roaming\RuDesktop\config"
        Path(os.environ.get("WINDIR", "")) / "ServiceProfiles" / "LocalService" / "AppData" / "Roaming" / "RuDesktop" / "config"
#       Path(os.environ.get("LOCALAPPDATA", "")) / "RustDesk" / "config",

        # Service-mode
#        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "RustDesk",
#        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "RustDesk" / "config",
    ]
    print (possible_paths)
    for base in possible_paths:
        if base.exists():
            for file in base.glob("*.toml"):
                return file

    return None


def extract_id_from_file(path: Path):
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r'id\s*=\s*"(.*?)"', content)
        if match:
            return match.group(1)
    except Exception:
        pass
    return None


def get_rustdesk_id():
    config_file = find_rustdesk_config()

    if not config_file:
        return None

    return extract_id_from_file(config_file)


if __name__ == "__main__":
    rid = get_rustdesk_id()
    print("RustDesk ID:", rid if rid else "Not found")
