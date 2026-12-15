"""Drive the installed debug APK using actual Android accessibility and input."""
import pathlib
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PKG = "com.villacomputer.app.debug"
ERROR = "Gib eine vollständige HTTPS-Adresse ohne Pfad, Zusätze oder Zugangsdaten ein."
INVALID = "http://example.test"


def adb(*args, binary=False):
    return subprocess.check_output(
        ["adb", "-s", "emulator-5554", *args], timeout=30, text=not binary
    )


def snapshot(out, name):
    remote = "/data/local/tmp/villa-settings.xml"
    adb("shell", "uiautomator", "dump", remote)
    data = adb("exec-out", "cat", remote, binary=True)
    (out / f"{name}.xml").write_bytes(data)
    return [n for n in ET.fromstring(data).iter("node") if n.get("package") == PKG]


def bounds(node):
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds", "")))
    if x2 <= x1 or y2 <= y1:
        raise ValueError("Empty UI bounds")
    return x1, y1, x2, y2


def tap(node):
    x1, y1, x2, y2 = bounds(node)
    adb("shell", "input", "tap", str((x1+x2)//2), str((y1+y2)//2))


def required(nodes, attribute, value):
    matches = [n for n in nodes if n.get(attribute) == value]
    if len(matches) != 1:
        raise ValueError(f"Expected one visible node for {attribute}={value!r}")
    return matches[0]


def wait_until(out, name, attribute, value):
    for _ in range(6):
        try:
            return required(snapshot(out, name), attribute, value)
        except ValueError:
            time.sleep(1)
    raise RuntimeError(f"No visible {value!r} in {name}")


def find_scrolling(out, name, attribute, value):
    for _ in range(12):
        nodes = snapshot(out, name)
        x1, y1, x2, y2 = bounds(required(nodes, "resource-id", "villa-settings"))
        try:
            match = required(nodes, attribute, value)
            _, top, _, bottom = bounds(match)
            if top > y1 + 4 and bottom < y2 - 4:
                return match
        except ValueError:
            pass
        h = y2-y1
        x = str((x1+x2)//2)
        adb("shell", "input", "swipe", x, str(y1+int(h*.84)), x, str(y1+int(h*.43)), "450")
    raise RuntimeError(f"Did not find fully visible {value!r} in {name}")


def open_settings(out, name):
    tap(wait_until(out, name, "content-desc", "Einstellungen"))
    wait_until(out, name, "resource-id", "villa-settings")


def screenshot(out, name):
    png = adb("exec-out", "screencap", "-p", binary=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError(f"Missing screenshot {name}")
    (out / f"{name}.png").write_bytes(png)


def replace_address(field, original):
    # Ctrl+A was timing/IME dependent in the emulator: insertions could land
    # inside the existing URL. Move to the end and delete the known ASCII
    # value explicitly, then let the caller verify the exact replacement.
    if not original.startswith("https://") or not original.isascii() or not 1 <= len(original) <= 512:
        raise RuntimeError("Missing or unusable initial HTTPS configuration")
    tap(field)
    adb("shell", "input", "keyevent", "KEYCODE_MOVE_END")
    adb("shell", "input", "keyevent", *(["KEYCODE_DEL"] * len(original)))
    adb("shell", "input", "text", INVALID)


def main(out):
    open_settings(out, "settings")
    field = find_scrolling(out, "address-before", "resource-id", "backend-address")
    original = field.get("text", "")
    replace_address(field, original)
    # Only the actual editable field can prove replacement before touching Save.
    edited = wait_until(out, "address-edited", "text", INVALID)
    if edited.get("resource-id") != "backend-address":
        raise RuntimeError("The Android input did not replace the field with the exact offline test address")
    adb("shell", "input", "keyevent", "KEYCODE_BACK")
    tap(find_scrolling(out, "address-save", "resource-id", "connection-check"))
    # The field and button are adjacent; use one short reverse scroll if the
    # keyboard resize has left the supporting text clipped above the fold.
    nodes = snapshot(out, "address-rejected")
    if not any(n.get("text") == ERROR for n in nodes):
        x1, y1, x2, y2 = bounds(required(nodes, "resource-id", "villa-settings"))
        x, h = str((x1+x2)//2), y2-y1
        adb("shell", "input", "swipe", x, str(y1+h//3), x, str(y1+h//2), "350")
    wait_until(out, "address-rejected", "text", ERROR)
    screenshot(out, "address-rejected")
    adb("shell", "am", "force-stop", PKG)
    adb("shell", "am", "start", "-W", "-n", f"{PKG}/com.villacomputer.app.MainActivity")
    open_settings(out, "settings-after-restart")
    restored = find_scrolling(out, "address-after-restart", "resource-id", "backend-address")
    if restored.get("text") != original:
        raise RuntimeError("Rejected address replaced saved configuration")
    sync = find_scrolling(out, "guest-sync-ready", "resource-id", "connection-sync")
    tap(sync)
    wait_until(out, "guest-sync-rejected", "text", "Sync fehlgeschlagen: Anmeldung erforderlich.")
    screenshot(out, "guest-sync-rejected")
    find_scrolling(out, "guest-sync-queue", "text", "Offene Sync-Warteschlange")
    required(snapshot(out, "guest-sync-queue"), "text", "0 Aktion(en)")
    print("Offline guest sync: login required and queue still empty.")
    print("Offline settings: HTTP rejected inline; original address unchanged after restart.")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
