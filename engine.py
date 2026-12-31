#!/usr/bin/env python3
"""Install or remove a custom UI font for Counter-Strike 2 (Linux and Windows).

    python3 engine.py MyFont.ttf          install
    python3 engine.py MyFont.ttf --scale 1.1
                              size multiplier: 1.0 is default, try 0.9-1.15
    python3 engine.py --restore           revert to the stock configuration
    python3 engine.py --cs2-path DIR ...  if auto-detection fails or finds several
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

GAME_FONTS = Path("game/csgo/panorama/fonts")
CONF_D = Path("game/core/panorama/fonts/conf.d")
FONTS_CONF = GAME_FONTS / "fonts.conf"
REPL_CONF = CONF_D / "42-repl-global.conf"

BEGIN = "<!-- BEGIN cs2_font.py -->"
END = "<!-- END cs2_font.py -->"
BLOCK_RE = re.compile(
    r"[ \t]*" + re.escape(BEGIN) + r".*?" + re.escape(END) + r"\r?\n?", re.S)

# Families the CS2 UI asks for. The custom font is put ahead of each one,
# so the original still supplies any glyph your font lacks.
# "Stratum2" is matched as a substring, which covers the HUD variants (Bold,
# Black, Monodigit, ForceStratum2 ...). The others are matched exactly.
REPLACED = ("Stratum2", "Arial", "Times New Roman", "Courier New")

WINDOWS = os.name == "nt"
DATA_HOME = Path((os.environ.get("LOCALAPPDATA") if WINDOWS
                  else os.environ.get("XDG_DATA_HOME"))
                 or Path.home() / ".local/share")
# Everything the app saves lives next to it, so deleting the folder removes it.
APP_DIR = Path(sys.executable if getattr(sys, "frozen", False)
               else __file__).resolve().parent
BACKUP_ROOT = APP_DIR / "data"


class Fail(Exception):
    pass


# ---------- locating CS2 ----------

def windows_steam_roots():
    import winreg
    found = []
    for hive, key, value in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE,
             r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(hive, key) as handle:
                found.append(Path(winreg.QueryValueEx(handle, value)[0]))
        except OSError:
            pass
    found.append(Path(r"C:\Program Files (x86)\Steam"))
    return list(dict.fromkeys(p.resolve() for p in found if p.is_dir()))


def steam_roots():
    if WINDOWS:
        return windows_steam_roots()
    home = Path.home()
    flatpak = home / ".var/app/com.valvesoftware.Steam"
    candidates = [
        DATA_HOME / "Steam",
        home / ".local/share/Steam",
        home / ".steam/steam",
        home / ".steam/root",
        home / ".steam/debian-installation",
        flatpak / ".local/share/Steam",
        flatpak / "data/Steam",
        flatpak / ".steam/steam",
        home / "snap/steam/common/.local/share/Steam",
    ]
    return list(dict.fromkeys(p.resolve() for p in candidates if p.is_dir()))


def libraries(root):
    yield root
    for vdf in (root / "steamapps/libraryfolders.vdf",
                root / "config/libraryfolders.vdf"):
        if vdf.is_file():
            text = vdf.read_text(encoding="utf-8", errors="replace")
            for match in re.finditer(r'"path"\s+"((?:\\.|[^"\\])*)"', text):
                yield Path(re.sub(r"\\(.)", r"\1", match.group(1)))


def is_cs2(path):
    return (path / FONTS_CONF).is_file() and (path / REPL_CONF).is_file()


def find_cs2(explicit):
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if not is_cs2(path):
            raise Fail(f"{path} does not contain {FONTS_CONF} and {REPL_CONF}")
        return path

    found = []
    for root in steam_roots():
        for library in libraries(root):
            path = library / "steamapps/common/Counter-Strike Global Offensive"
            if is_cs2(path) and path.resolve() not in found:
                found.append(path.resolve())
    if not found:
        raise Fail("CS2 not found. Pass --cs2-path "
                   "'/path/to/Counter-Strike Global Offensive'")
    if len(found) > 1:
        listing = "\n".join(f"  {p}" for p in found)
        raise Fail(f"Several installs found, choose one with --cs2-path:\n{listing}")
    return found[0]


def cs2_running():
    if WINDOWS:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq cs2.exe", "/NH"],
            capture_output=True, text=True, errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW)
        return "cs2.exe" in result.stdout.lower()
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            if comm.read_text().strip() == "cs2":
                return True
        except OSError:
            pass
    return False


# ---------- file helpers ----------

def read_text(path):
    # surrogateescape + bytes keeps encoding and line endings intact
    return path.read_bytes().decode("utf-8", "surrogateescape")


def write_atomic(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".cs2font-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        if path.exists():
            shutil.copymode(path, tmp)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def is_modified(path):
    return path.is_file() and BEGIN.encode() in path.read_bytes()


# ---------- backup and state ----------

def backup_dir(cs2):
    return BACKUP_ROOT / hashlib.sha256(str(cs2).encode()).hexdigest()[:12]


def load_state(backup):
    try:
        return json.loads((backup / "state.json").read_text())
    except FileNotFoundError:
        return {"added": {}}
    except (OSError, ValueError) as exc:
        raise Fail(f"Cannot read {backup / 'state.json'}: {exc}")


def save_state(backup, state):
    write_atomic(backup / "state.json", json.dumps(state, indent=2).encode())


def make_backup(cs2, backup, added):
    """latest/ follows the newest stock files; first/ is never overwritten."""
    for conf in (FONTS_CONF, REPL_CONF):
        if is_modified(cs2 / conf) and not (backup / "latest" / conf).is_file():
            raise Fail(f"{conf} is already modified and there is no backup. "
                       "Run Steam's 'Verify integrity of game files', then retry.")
    first_time = not (backup / "first").exists()
    for folder in (GAME_FONTS, CONF_D):
        for source in (cs2 / folder).rglob("*"):
            rel = source.relative_to(cs2)
            if not source.is_file() or str(rel) in added or is_modified(source):
                continue
            targets = [backup / "latest" / rel]
            if first_time:
                targets.append(backup / "first" / rel)
            for target in targets:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)


# ---------- font and XML ----------

def name_table_family(font, preferred=16):
    """Read the family name from the font itself (Windows has no fc-query)."""
    data = font.read_bytes()
    try:
        names = {}
        for i in range(struct.unpack_from(">H", data, 4)[0]):
            tag, _, start, _ = struct.unpack_from(">4sIII", data, 12 + i * 16)
            if tag != b"name":
                continue
            _, count, strings = struct.unpack_from(">HHH", data, start)
            for j in range(count):
                platform, _, lang, name_id, length, offset = struct.unpack_from(
                    ">6H", data, start + 6 + j * 12)
                if name_id not in (1, 16) or platform not in (1, 3):
                    continue
                begin = start + strings + offset
                text = data[begin:begin + length].decode(
                    "utf-16-be" if platform == 3 else "mac_roman", "replace")
                english = (platform, lang) in ((3, 0x409), (1, 0))
                rank = (not english, name_id != preferred, platform != 3)
                names.setdefault(rank, text)
        return names[min(names)]
    except (struct.error, KeyError, ValueError):
        raise Fail(f"Could not read a family name from {font}")


def font_family(font):
    if WINDOWS:
        return name_table_family(font)
    if not shutil.which("fc-query"):
        raise Fail("fc-query not found. Install your distro's fontconfig package.")
    result = subprocess.run(
        ["fc-query", "--index", "0",
         "--format", "%{family}\n%{familylang}\n", str(font)],
        capture_output=True, text=True)
    lines = result.stdout.splitlines()
    if result.returncode or not lines or not lines[0]:
        raise Fail(f"fc-query could not read a family name from {font}")
    # Fonts may list localised names; take the English one if there is one.
    names = re.split(r"(?<!\\),", lines[0])
    langs = lines[1].split(",") if len(lines) > 1 else []
    index = langs.index("en") if "en" in langs else 0
    name = names[index] if index < len(names) else names[0]
    return re.sub(r"\\(.)", r"\1", name)


def parses(text):
    try:
        ET.fromstring(text.encode("utf-8", "surrogateescape"))
        return True
    except ET.ParseError:
        return False


def add_block(text, body):
    """Replace any earlier block of ours with a new one before </fontconfig>."""
    clean = BLOCK_RE.sub("", text)
    end = clean.rfind("</fontconfig>")
    if end < 0:
        raise Fail("Config file has no </fontconfig> tag")
    newline = "\r\n" if "\r\n" in clean else "\n"
    block = newline.join([BEGIN, *body, END]) + newline
    head = clean[:end]
    if not head.endswith("\n"):
        head += newline
    result = head + block + clean[end:]
    if parses(clean) and not parses(result):
        raise Fail("Generated XML is invalid; nothing was changed")
    return result.encode("utf-8", "surrogateescape")


def replacement_rules(family):
    rules = []
    for old in REPLACED:
        compare = "contains" if old == "Stratum2" else "eq"
        rules += [
            '\t<match target="pattern">',
            f'\t\t<test name="family" compare="{compare}">'
            f'<string>{escape(old)}</string></test>',
            '\t\t<edit name="family" mode="prepend" binding="strong">',
            f'\t\t\t<string>{escape(family)}</string>',
            '\t\t</edit>',
            '\t</match>',
        ]
    return rules


def scale_rules(family, scale):
    """Multiply the rendered size of the custom font only."""
    if scale == 1:
        return []
    return [
        '\t<match target="font">',
        f'\t\t<test name="family"><string>{escape(family)}</string></test>',
        '\t\t<edit name="pixelsize" mode="assign">',
        f'\t\t\t<times><name>pixelsize</name><double>{scale}</double></times>',
        '\t\t</edit>',
        '\t</match>',
    ]


def scale_value(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}")
    if not 0.5 <= value <= 1.5:
        raise argparse.ArgumentTypeError("choose 0.5 to 1.5 (1.0 is default)")
    return value


# ---------- commands ----------

def install(cs2, font, scale):
    font = Path(font).expanduser().resolve()
    if not font.is_file() or font.suffix.lower() not in (".ttf", ".otf"):
        raise Fail(f"Not a .ttf or .otf file: {font}")
    family = font_family(font)

    backup = backup_dir(cs2)
    backup.mkdir(parents=True, exist_ok=True)
    state = load_state(backup)
    added = state["added"]

    rel = str(GAME_FONTS / font.name)
    dest = cs2 / rel
    if dest.exists() and rel not in added:
        raise Fail(f"{font.name} already exists in the game folder. "
                   "Rename your font file and retry.")

    make_backup(cs2, backup, added)

    # Build both configs before touching the game, so errors change nothing.
    new = {
        cs2 / FONTS_CONF: add_block(
            read_text(cs2 / FONTS_CONF),
            [f"\t<fontpattern>{escape(font.name)}</fontpattern>"]),
        cs2 / REPL_CONF: add_block(
            read_text(cs2 / REPL_CONF),
            replacement_rules(family) + scale_rules(family, scale)),
    }
    old = {path: path.read_bytes() for path in new}
    data = font.read_bytes()
    previous = dest.read_bytes() if dest.exists() else None

    added[rel] = hashlib.sha256(data).hexdigest()
    state["cs2"] = str(cs2)
    save_state(backup, state)  # recorded first, so --restore can find it
    try:
        write_atomic(dest, data)
        for path, content in new.items():
            write_atomic(path, content)
    except BaseException:
        for path, content in old.items():
            write_atomic(path, content)
        if previous is None:
            dest.unlink(missing_ok=True)
        else:
            write_atomic(dest, previous)
        raise

    # Drop fonts from earlier installs now that nothing refers to them.
    for other in [name for name in added if name != rel]:
        (cs2 / other).unlink(missing_ok=True)
        del added[other]
    save_state(backup, state)
    print(f"Installed '{family}' ({font.name}) "
          f"at scale {scale} (default 1.0)\nBackup: {backup}")


def restore(cs2):
    backup = backup_dir(cs2)
    if not (backup / "state.json").is_file():
        raise Fail(f"No backup for {cs2}. Nothing to restore.")
    state = load_state(backup)

    # A file without our marker was already reset by Steam: leave it, so an
    # old backup never overwrites a newer game file.
    pending = [c for c in (FONTS_CONF, REPL_CONF) if is_modified(cs2 / c)]
    missing = [c for c in pending if not (backup / "latest" / c).is_file()]
    if missing:
        raise Fail(f"Backup is missing {missing[0]}. "
                   "Use Steam's 'Verify integrity of game files'.")
    for conf in pending:
        write_atomic(cs2 / conf, (backup / "latest" / conf).read_bytes())

    # Put back stock files that have gone missing.
    for source in (backup / "latest").rglob("*"):
        target = cs2 / source.relative_to(backup / "latest")
        if source.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

    for rel, digest in state["added"].items():
        path = cs2 / rel
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            path.unlink()
    state["added"] = {}
    save_state(backup, state)
    print(f"Restored the default fonts. Backup kept at {backup}")


def main():
    parser = argparse.ArgumentParser(description="Custom CS2 font")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("font", nargs="?", help=".ttf or .otf file to install")
    action.add_argument("--restore", action="store_true", help="revert to default")
    parser.add_argument("--cs2-path", help="CS2 folder, if auto-detection fails")
    parser.add_argument("--scale", type=scale_value, default=1.0,
                        help="font size multiplier: 1.0 is default, "
                             "0.9-1.15 is sensible (limits 0.5-1.5)")
    args = parser.parse_args()
    try:
        cs2 = find_cs2(args.cs2_path)
        print(f"CS2: {cs2}")
        if cs2_running():
            raise Fail("Close CS2 first.")
        if args.restore:
            restore(cs2)
        else:
            install(cs2, args.font, args.scale)
    except (Fail, OSError) as exc:
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
