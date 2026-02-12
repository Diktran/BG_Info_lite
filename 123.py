import ctypes
import getpass
import os
import socket
from pathlib import Path
from datetime import datetime

from PIL import Image, ImageDraw, ImageFont

SPI_SETDESKWALLPAPER = 20
SPIF_UPDATEINIFILE = 0x01
SPIF_SENDCHANGE = 0x02

OUT_WALLPAPER = Path(os.environ.get("LOCALAPPDATA", ".")) / "bginfo_py_wallpaper.bmp"
LOG_FILE = Path(os.environ.get("LOCALAPPDATA", ".")) / "bginfo_py_log.txt"


def log(msg: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")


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


def get_current_wallpaper_path() -> str | None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            value, _ = winreg.QueryValueEx(key, "WallPaper")
            value = (value or "").strip()
            return value if value else None
    except Exception as e:
        log(f"read wallpaper from registry failed: {e!r}")
        return None


def make_wallpaper(out_path: Path) -> None:
    # Берём текущие обои, если есть
    src = get_current_wallpaper_path()
    log(f"current wallpaper registry path: {src!r}")

    img = None
    if src:
        try:
            p = Path(src)
            if p.exists():
                img = Image.open(p).convert("RGB")
                log(f"opened current wallpaper image: {p} size={img.size}")
            else:
                log(f"registry wallpaper path does not exist: {p}")
        except Exception as e:
            log(f"failed to open current wallpaper: {e!r}")

    # Если не смогли открыть — делаем чёрный фон
    if img is None:
        img = Image.new("RGB", (1920, 1080), (0, 0, 0))
        log("using fallback black 1920x1080 image")

    text = (
        f"User: {getpass.getuser()}\n"
        f"PC:   {get_computer_name()}\n"
        f"IP:   {get_ip()}\n"
        f"Upd:  {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    )

    try:
        font = ImageFont.truetype("consola.ttf", 26)
    except Exception:
        font = ImageFont.load_default()
        log("consola.ttf not found, using default font")

    draw = ImageDraw.Draw(img)
    bbox = draw.multiline_textbbox((0, 0), text, font=font, spacing=6)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    # ЛЕВЫЙ ВЕРХ (для диагностики специально ставим туда, чтобы точно увидеть)
    x, y = 25, 25

    # Подложка
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle((x - 12, y - 12, x + tw + 12, y + th + 12), radius=12, fill=(0, 0, 0, 160))
    img_rgba = Image.alpha_composite(img.convert("RGBA"), overlay)

    # Текст
    ImageDraw.Draw(img_rgba).multiline_text((x, y), text, font=font, fill=(0, 255, 0, 255), spacing=6)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img_rgba.convert("RGB").save(out_path, "BMP")
    log(f"saved bmp: {out_path} exists={out_path.exists()} size={out_path.stat().st_size if out_path.exists() else 'N/A'}")


def set_wallpaper(path: Path) -> bool:
    ctypes.set_last_error(0)
    ok = ctypes.windll.user32.SystemParametersInfoW(
        SPI_SETDESKWALLPAPER,
        0,
        str(path),
        SPIF_UPDATEINIFILE | SPIF_SENDCHANGE
    )
    err = ctypes.get_last_error()
    log(f"SystemParametersInfoW returned: {ok} last_error={err}")
    return bool(ok)


def main() -> None:
    log("=== RUN ONCE START ===")
    make_wallpaper(OUT_WALLPAPER)
    ok = set_wallpaper(OUT_WALLPAPER)
    log(f"set wallpaper success={ok}")
    log("=== RUN ONCE END ===")


if __name__ == "__main__":
    main()
