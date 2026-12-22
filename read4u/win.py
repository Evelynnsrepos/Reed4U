"""Windows: the highlighted text (copy it, read it, put the clipboard back), global hotkeys and a
tray icon. Windows has no "primary selection", so `r4u sel` presses Ctrl+C for you."""
import ctypes
import sys
import threading
import time

if sys.platform == "win32":
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]

CF_UNICODETEXT = 13
# (modifiers, key, command): Win+Shift+R like on Linux; Win+Alt+R is taken by the Xbox Game Bar.
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 1, 2, 4, 8, 0x4000
HOTKEYS = [(MOD_WIN | MOD_SHIFT, "R", "sel"), (MOD_WIN | MOD_CONTROL | MOD_SHIFT, "R", "clip")]


def _open_clipboard():
    for _ in range(20):  # another app may hold it for a moment
        if user32.OpenClipboard(None):
            return
        time.sleep(0.02)
    raise SystemExit("r4u: the clipboard is busy")


def get_clipboard() -> str | None:
    """Text on the clipboard, or None when it holds no text (an image, files...)."""
    _open_clipboard()
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def set_clipboard(text: str):
    data = ctypes.create_unicode_buffer(text)
    h = kernel32.GlobalAlloc(0x0002, ctypes.sizeof(data))  # GMEM_MOVEABLE
    ctypes.memmove(kernel32.GlobalLock(h), data, ctypes.sizeof(data))
    kernel32.GlobalUnlock(h)
    _open_clipboard()
    try:
        user32.EmptyClipboard()
        user32.SetClipboardData(CF_UNICODETEXT, h)  # the clipboard owns h now
    finally:
        user32.CloseClipboard()


def _key(vk: int, up: bool = False):
    user32.keybd_event(vk, 0, 2 if up else 0, 0)  # KEYEVENTF_KEYUP


def selection() -> str:
    """Copy the highlighted text with Ctrl+C, read it, then put the old clipboard text back."""
    # shortcut: only text is restored; an image on the clipboard is replaced. Use UI Automation's
    # TextPattern (no clipboard) if that bites.
    old = get_clipboard()
    # The hotkey's own keys are still down; Ctrl+C with Win or Shift held would be another shortcut.
    deadline = time.time() + 1
    while time.time() < deadline and any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x12, 0x5B, 0x5C)):
        time.sleep(0.01)
    seq = user32.GetClipboardSequenceNumber()
    _key(0x11), _key(0x43), _key(0x43, up=True), _key(0x11, up=True)  # Ctrl+C
    deadline = time.time() + 0.6
    while time.time() < deadline and user32.GetClipboardSequenceNumber() == seq:
        time.sleep(0.02)
    if user32.GetClipboardSequenceNumber() == seq:
        return ""  # nothing selected
    text = get_clipboard() or ""
    if old is not None:
        set_clipboard(old)
    return text


def run_hotkeys(act, ready: threading.Event | None = None):
    """Register the global hotkeys and call act(command) for each press. Blocks; run it in a thread."""
    msg = wintypes.MSG()
    for i, (mods, key, cmd) in enumerate(HOTKEYS):
        if not user32.RegisterHotKey(None, i, mods | MOD_NOREPEAT, ord(key)):
            print(f"r4u: hotkey for '{cmd}' is taken by another app", file=sys.stderr)
    if ready:
        ready.set()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312 and msg.wParam < len(HOTKEYS):  # WM_HOTKEY
            threading.Thread(target=act, args=(HOTKEYS[msg.wParam][2],), daemon=True).start()


def autostart(on: bool):
    """Start the tray at login (HKCU Run key), with pythonw so no console window shows."""
    import winreg
    from pathlib import Path
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                        winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "Read4U", 0, winreg.REG_SZ, f'"{pyw}" -m read4u.cli tray')
        else:
            try:
                winreg.DeleteValue(k, "Read4U")
            except FileNotFoundError:
                pass


def picture():
    """The icon: three sound bars."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=(167, 243, 201, 255))
    for i, h in enumerate((14, 30, 22)):
        d.rounded_rectangle((18 + i * 11, 32 - h // 2, 25 + i * 11, 32 + h // 2), 3, fill=(21, 19, 27, 255))
    return img


def tray(args: list[str]):
    """Tray icon + hotkeys: what the niri binds and the Noctalia/MRTHN-SHL button do on Linux."""
    if sys.platform != "win32":
        raise SystemExit("r4u: `r4u tray` is for Windows; on Linux use your shell's binds and bar button")
    if "--autostart" in args or "--no-autostart" in args:
        autostart("--autostart" in args)
        print("Read4U starts at login" if "--autostart" in args else "Read4U no longer starts at login")
        return
    import subprocess
    import pystray
    from . import cli, config, ui

    def act(cmd, **kw):
        try:
            if cmd in ("sel", "clip"):
                reply = cli.toggle(lambda: selection() if cmd == "sel" else (get_clipboard() or ""))
            else:
                reply = cli.request(cmd, **kw)
            if not reply.get("ok") and reply.get("error"):
                icon.notify(reply["error"], "Read4U")
        except Exception as e:  # a hotkey must never kill the tray
            icon.notify(str(e), "Read4U")

    def setup():
        subprocess.Popen([sys.executable, "-m", "read4u.cli", "setup"], creationflags=0x08000000)  # no console

    def pick(req):  # quick switch, same as `r4u use` / `r4u device`
        def go():
            try:
                ui.set_profiles(req)
            except (ValueError, SystemExit) as e:
                icon.notify(str(e), "Read4U")
            icon.update_menu()
        return go

    def now(key):
        cfg = config.load()
        return cfg.get("device", "auto") if key == "device" else config.label("live", cfg, "en")

    def voices():
        return [item(v, pick({"profiles": {"en": {"live": v}}}), checked=lambda _, v=v: now("voice") == v, radio=True)
                for v in config.load()["voices"]]

    def devices():
        names = {"auto": "Automatic", "gpu": "Graphics card", "cpu": "Processor (keeps the graphics card free)"}
        return [item(names[d], pick({"device": d}), checked=lambda _, d=d: now("device") == d, radio=True)
                for d in config.DEVICES]

    def quit_(icon_):
        try:
            cli.request("quit")
        except Exception:
            pass
        icon_.stop()

    item = pystray.MenuItem
    icon = pystray.Icon("read4u", picture(), "Read4U  (Win+Shift+R: read selection)", pystray.Menu(
        # no "Read selection" here: clicking the tray takes the focus, so there is nothing to copy
        item("Read clipboard", lambda: act("clip"), default=True),
        item("Pause", lambda: act("pause")),
        item("Resume", lambda: act("resume")),
        item("Stop", lambda: act("stop")),
        item("Next sentence", lambda: act("next")),
        item("Previous sentence", lambda: act("back")),
        item("Sleep timer", pystray.Menu(
            item("In 15 minutes", lambda: act("sleep", after=15)), item("In 30 minutes", lambda: act("sleep", after=30)),
            item("In an hour", lambda: act("sleep", after=60)), item("At the end of the chapter", lambda: act("sleep", after="end")),
            item("Off", lambda: act("sleep", after="off")))),
        pystray.Menu.SEPARATOR,
        item("Hotkey voice", pystray.Menu(voices)),
        item("Voices run on", pystray.Menu(devices)),
        item("Open Read4U…", setup),
        item("Quit", quit_)))
    threading.Thread(target=run_hotkeys, args=(act,), daemon=True).start()
    icon.run()
