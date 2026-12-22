"""Media keys, headset buttons and the shell's media widget (MPRIS over D-Bus). Read4U only shows up as
a player while it reads, so your music keeps the keys the rest of the time."""
import asyncio

from dbus_fast import NameFlag, PropertyAccess, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, dbus_method, dbus_property

from . import config

POLL, LINGER = .25, 5  # seconds: how often to look, how long to stay after the last sentence


class Root(ServiceInterface):
    def __init__(self):
        super().__init__("org.mpris.MediaPlayer2")

    @dbus_method()
    def Raise(self):
        pass

    @dbus_method()
    def Quit(self):
        pass

    @dbus_property(PropertyAccess.READ)
    def CanQuit(self) -> "b":
        return False

    @dbus_property(PropertyAccess.READ)
    def CanRaise(self) -> "b":
        return False

    @dbus_property(PropertyAccess.READ)
    def HasTrackList(self) -> "b":
        return False

    @dbus_property(PropertyAccess.READ)
    def Identity(self) -> "s":
        return "Read4U"

    @dbus_property(PropertyAccess.READ)
    def DesktopEntry(self) -> "s":
        return "read4u"

    @dbus_property(PropertyAccess.READ)
    def SupportedUriSchemes(self) -> "as":
        return []

    @dbus_property(PropertyAccess.READ)
    def SupportedMimeTypes(self) -> "as":
        return []


class Player(ServiceInterface):
    def __init__(self, speaker):
        super().__init__("org.mpris.MediaPlayer2.Player")
        self.speaker = speaker

    @dbus_method()
    def Next(self):
        self.speaker.skip(1)

    @dbus_method()
    def Previous(self):
        self.speaker.skip(-1)

    @dbus_method()
    def Pause(self):
        self.speaker.pause()

    @dbus_method()
    def Play(self):
        self.speaker.resume()

    @dbus_method()
    def PlayPause(self):
        self.speaker.resume() if self.speaker.paused else self.speaker.pause()

    @dbus_method()
    def Stop(self):
        self.speaker.stop()

    @dbus_method()
    def Seek(self, offset: "x"):
        self.speaker.skip(1 if offset > 0 else -1)

    @dbus_method()
    def SetPosition(self, track: "o", position: "x"):
        pass

    @dbus_method()
    def OpenUri(self, uri: "s"):
        pass

    @dbus_property(PropertyAccess.READ)
    def PlaybackStatus(self) -> "s":
        return "Paused" if self.speaker.paused else "Playing" if self.speaker.speaking else "Stopped"

    @dbus_property()
    def Rate(self) -> "d":
        return self.speaker.speed

    @Rate.setter
    def Rate(self, value: "d"):
        if value > 0:  # 0 means pause to some clients, and MPRIS says to ignore it
            self.speaker.set_speed(value)

    @dbus_property(PropertyAccess.READ)
    def Metadata(self) -> "a{sv}":
        s = self.speaker.status()
        return {"mpris:trackid": Variant("o", f"/read4u/sentence/{s['i']}"),
                "xesam:title": Variant("s", s["current"]),
                "xesam:artist": Variant("as", ["Read4U"]),
                "xesam:album": Variant("s", s["title"])}

    @dbus_property()
    def Volume(self) -> "d":
        return 1.0

    @Volume.setter
    def Volume(self, value: "d"):
        pass

    @dbus_property(PropertyAccess.READ)
    def Position(self) -> "x":
        return 0

    @dbus_property(PropertyAccess.READ)
    def MinimumRate(self) -> "d":
        return .5

    @dbus_property(PropertyAccess.READ)
    def MaximumRate(self) -> "d":
        return 4.0

    @dbus_property(PropertyAccess.READ)
    def CanGoNext(self) -> "b":
        return True

    @dbus_property(PropertyAccess.READ)
    def CanGoPrevious(self) -> "b":
        return True

    @dbus_property(PropertyAccess.READ)
    def CanPlay(self) -> "b":
        return True

    @dbus_property(PropertyAccess.READ)
    def CanPause(self) -> "b":
        return True

    @dbus_property(PropertyAccess.READ)
    def CanSeek(self) -> "b":
        return False

    @dbus_property(PropertyAccess.READ)
    def CanControl(self) -> "b":
        return True


async def _serve(speaker):
    bus = await MessageBus().connect()
    player = Player(speaker)
    bus.export("/org/mpris/MediaPlayer2", Root())
    bus.export("/org/mpris/MediaPlayer2", player)
    # each app's own daemon (READ4U_APP) is a player of its own; bus names take no "-" and no leading digit
    name = "org.mpris.MediaPlayer2.read4u" + (f".app_{config.app().replace('-', '_')}" if config.app() else "")
    shown, last, idle = False, None, 0.0
    while bus.connected:
        await asyncio.sleep(POLL)
        idle = 0.0 if speaker.speaking else idle + POLL
        if speaker.speaking and not shown:
            await bus.request_name(name, NameFlag.REPLACE_EXISTING | NameFlag.ALLOW_REPLACEMENT)
            shown = True
        elif shown and idle >= LINGER:
            await bus.release_name(name)
            shown = False
        now = (player.PlaybackStatus, speaker.speed, speaker.current)
        if shown and now != last:
            player.emit_properties_changed({"PlaybackStatus": now[0], "Rate": now[1], "Metadata": player.Metadata})
        last = now


def run(speaker):
    try:
        asyncio.run(_serve(speaker))
    except Exception as e:  # no session bus, or a sandbox that blocks it: everything else still works
        print(f"read4ud: no media keys ({e})", flush=True)
