import ctypes
import getpass
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import gspread
from google.oauth2.service_account import Credentials


# =========================
# GOOGLE SHEETS
# =========================
SHEET_ID = "17o838XdrcTNY_6l16KyW3e_mIoyrDXVwRiehzBNLRJ0"
WORKSHEET_NAME = "registry"          # если лист называется иначе — поменяй
SERVICE_ACCOUNT_FILENAME = "service_account.json"
# =========================


# =========================
# LOCAL FILES
# =========================
APP_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "bginfo_agent"
APP_DIR.mkdir(parents=True, exist_ok=True)

LOCAL_CACHE_ID = APP_DIR / "device_id.txt"
STATE_FILE = APP_DIR / "wallpaper_state.json"
OUT_WALLPAPER = APP_DIR / "bginfo_wallpaper.bmp"
# =========================


# =========================
# WINDOWS API
# =========================
SPI_SETDESKWALLPAPER = 20
SPIF_UPDATEINIFILE = 0x01
SPIF_SENDCHANGE = 0x02
# =========================


def resource_path(rel_name: str) -> str:
    """
    Путь к ресурсу:
    - обычный запуск: рядом со скриптом
    - PyInstaller onefile: внутри _MEIPASS
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return str(Path(base) / rel_name)
    return str(Path(__file__).resolve().parent / rel_name)


def get_computer_name() -> str:
    return os.environ.get("COMPUTERNAME") or socket.gethostname()


def get_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "N/A"


def get_macs_from_ipconfig() -> list[str]:
    """
    Получаем MAC-адреса через ipconfig /all (без админ-прав).
    """
    try:
        cp = subprocess.run(
            ["ipconfig", "/all"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=10
        )
        text = cp.stdout or ""
        macs = re.findall(r"(?i)\b([0-9a-f]{2}(?:-[0-9a-f]{2}){5})\b", text)
        return sorted({m.lower().replace("-", ":") for m in macs})
    except Exception:
        return []


def read_machine_guid() -> str | None:
    """
    Читаем MachineGuid из HKLM.
    Обычно доступно без админа, но может быть ограничено политиками.
    """
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as k:
            v, _ = winreg.QueryValueEx(k, "MachineGuid")
            v = (v or "").strip()
            return v if v else None
    except Exception:
        return None


def build_device_key() -> str:
    """
    Надёжный ключ: SHA256( MachineGuid + '|' + sorted(MACs) ).
    Если MachineGuid недоступен → fallback на MAC-only.
    """
    mg = (read_machine_guid() or "").lower().strip()
    macs = get_macs_from_ipconfig()

    mac_blob = ",".join(macs) if macs else "no-mac"

    if mg:
        raw = f"{mg}|{mac_blob}"
    else:
        raw = f"no-machineguid|{mac_blob}"

    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sheets_client():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    sa_path = resource_path(SERVICE_ACCOUNT_FILENAME)
    creds = Credentials.from_service_account_file(sa_path, scopes=scopes)
    return gspread.authorize(creds)


def get_or_create_worksheet(gc):
    """
    Открываем таблицу по SHEET_ID.
    Создаём лист/заголовки, если их нет.
    Колонки: ID | device_key
    """
    sh = gc.open_by_key(SHEET_ID)

    try:
        ws = sh.worksheet(WORKSHEET_NAME)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=WORKSHEET_NAME, rows=2000, cols=2)

    headers = ws.row_values(1)
    if headers != ["ID", "device_key"]:
        ws.update("A1:B1", [["ID", "device_key"]])

    return ws


def read_cached_id() -> int | None:
    try:
        if LOCAL_CACHE_ID.exists():
            v = LOCAL_CACHE_ID.read_text(encoding="utf-8").strip()
            return int(v) if v else None
    except Exception:
        return None
    return None


def write_cached_id(v: int) -> None:
    LOCAL_CACHE_ID.write_text(str(v), encoding="utf-8")


def allocate_or_get_id_from_sheet() -> int | None:
    """
    1) если есть локальный кэш → вернуть
    2) иначе:
       - найти device_key → вернуть ID
       - иначе → max(ID)+1 → append → вернуть
    Если Google недоступен и кэша нет → None
    """
    cached = read_cached_id()
    if cached:
        return cached

    device_key = build_device_key()

    try:
        gc = sheets_client()
        ws = get_or_create_worksheet(gc)

        try:
            cell = ws.find(device_key, in_column=2)
        except gspread.exceptions.CellNotFound:
            cell = None

        if cell:
            existing_id = int(ws.cell(cell.row, 1).value)
            write_cached_id(existing_id)
            return existing_id

        ids = ws.col_values(1)[1:]
        max_id = 0
        for v in ids:
            try:
                n = int(v)
                if n > max_id:
                    max_id = n
            except Exception:
                pass

        new_id = max_id + 1
        ws.append_row([new_id, device_key], value_input_option="RAW")
        write_cached_id(new_id)
        return new_id

    except Exception:
        return None


def get_current_wallpaper_path() -> str | None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            value, _ = winreg.QueryValueEx(key, "WallPaper")
            value = (value or "").strip()
            return value if value else None
    except Exception:
        return None


def set_wallpaper(path: Path) -> None:
    ctypes.windll.user32.SystemParametersInfoW(
        SPI_SETDESKWALLPAPER,
        0,
        str(path),
        SPIF_UPDATEINIFILE | SPIF_SENDCHANGE
    )


def safe_open_image(path_str: str):
    try:
        p = Path(path_str)
        if p.exists():
            return Image.open(p).convert("RGB")
    except Exception:
        return None
    return None


def build_text(device_id: int | None) -> str:
    did = str(device_id) if device_id is not None else "N/A"
    return (
        f"ID:   {did}\n"
        f"User: {getpass.getuser()}\n"
        f"PC:   {get_computer_name()}\n"
        f"IP:   {get_ip()}\n"
        f"Upd:  {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    )


def make_wallpaper_from_current(out_path: Path, device_id: int | None) -> None:
    current = get_current_wallpaper_path()
    img = safe_open_image(current) if current else None

    target_w, target_h = get_primary_screen_size()

    if img is None:
        img = Image.new("RGB", (target_w, target_h), (0, 0, 0))
    else:
        # Stretch: без сохранения пропорций, ровно в размер экрана
        img = img.resize((target_w, target_h), Image.LANCZOS).convert("RGB")

    text = build_text(device_id)

    try:
        font = ImageFont.truetype("consola.ttf", 22)
    except Exception:
        font = ImageFont.load_default()

    draw = ImageDraw.Draw(img)
    bbox = draw.multiline_textbbox((0, 0), text, font=font, spacing=6)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    # ВАЖНО: безопасный отступ, чтобы не исчезало при Fill/Fit в Windows
    # (если хочешь ближе к краю — уменьши, но риск обрезки вырастет)
    safe_margin = max(20, int(min(target_w, target_h) * 0.04))  # ~4% (обычно 40-80px)

    x = target_w - tw - safe_margin
    y = safe_margin

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    rect_pad = 8
    od.rounded_rectangle(
        (x - rect_pad, y - rect_pad, x + tw + rect_pad, y + th + rect_pad),
        radius=12,
        fill=(0, 0, 0, 140),
    )

    img_rgba = Image.alpha_composite(img.convert("RGBA"), overlay)

    ImageDraw.Draw(img_rgba).multiline_text(
        (x, y),
        text,
        font=font,
        fill=(255, 220, 0, 255),
        spacing=6
    )

    img_rgba.convert("RGB").save(out_path, "BMP")





def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def needs_update(state: dict, current_wallpaper: str | None, force_every_minutes: int) -> bool:
    last_ours = state.get("last_set_wallpaper")
    last_force = state.get("last_force_update_iso")

    user_changed = bool(current_wallpaper) and bool(last_ours) and (current_wallpaper.lower() != last_ours.lower())

    force_due = True
    if last_force:
        try:
            dt = datetime.fromisoformat(last_force)
            force_due = datetime.now() - dt >= timedelta(minutes=force_every_minutes)
        except Exception:
            force_due = True

    never_ran = not last_ours
    return never_ran or user_changed or force_due


def main_loop(check_every_seconds: int = 300, force_every_minutes: int = 60) -> None:
    state = load_state()

    device_id = allocate_or_get_id_from_sheet()

    while True:
        current = get_current_wallpaper_path()

        if needs_update(state, current, force_every_minutes):
            make_wallpaper_from_current(OUT_WALLPAPER, device_id)
            set_wallpaper(OUT_WALLPAPER)

            state["last_set_wallpaper"] = str(OUT_WALLPAPER)
            state["last_force_update_iso"] = datetime.now().isoformat(timespec="seconds")
            save_state(state)

        time.sleep(check_every_seconds)

def get_primary_screen_size() -> tuple[int, int]:
    """
    Размер основного экрана (а не виртуального рабочего стола).
    Это гарантирует, что картинка будет под тот экран, где пользователь видит обои.
    """
    user32 = ctypes.windll.user32
    w = int(user32.GetSystemMetrics(0))  # SM_CXSCREEN
    h = int(user32.GetSystemMetrics(1))  # SM_CYSCREEN
    return w, h



if __name__ == "__main__":
    main_loop(check_every_seconds=300, force_every_minutes=60)
