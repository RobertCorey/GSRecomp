"""Leaving the installed app and coming back to it.

  run.py android app [PACKAGE]                PACKAGE: io.github.robertcorey.gsrecomp, if not given

Unlike the other parts this one tests the app itself, on the device's screen: the app must be installed, with the game its window opens
with (The Broken Seal, on a fresh install) built in it. It starts that game a few times, saves nothing, and closes the app at the end."""
import re
import time

import build
from android import shell

CLASSES = "io.github.shmargus.gsrecomp"


def wait(what, found, limit=60):
    end = time.time() + limit
    while True:
        value = found()
        if value:
            return value
        if time.time() > end:
            raise build.Failed(f"{what}: not after {limit} s")
        time.sleep(0.5)


class App:
    def __init__(self, package):
        self.package = package

    def icon(self):
        """What a home screen sends when the icon is tapped."""
        shell(f"am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -f 0x10200000 -n {self.package}/{CLASSES}.LauncherActivity")

    def front(self):
        """(name, record) of the app's activity that has the screen, or None."""
        m = re.search(r"topResumedActivity=ActivityRecord\{(\w+) \S+ (\S+)/\S*?(\w+) ", shell("dumpsys activity activities"))
        return (m[3], m[1]) if m and m[2] == self.package else None

    def wait_front(self, name, limit=60):
        return wait(f"{name} in front", lambda: (f := self.front()) and f[0] == name and f, limit)

    def pid(self, part):
        return shell(f"pidof {self.package}{part} || true")

    def frames(self):
        """How many pictures the game's window has shown: it is not black and stuck."""
        layers = [l for l in shell("dumpsys SurfaceFlinger --list").splitlines() if "GameActivity" in l and "SurfaceView" in l and "BLAST" in l]
        name = re.sub(r"^RequestedLayerState\{(.*?#\d+).*", r"\1", layers[-1]) if layers else ""
        times = shell(f"dumpsys SurfaceFlinger --latency '{name}'").splitlines()[1:] if name else []
        return max((int(t.split()[1]) for t in times if len(t.split()) == 3 and int(t.split()[1]) < 1 << 62), default=0)

    def playing(self, limit=60):
        self.wait_front("GameActivity", limit)
        first = wait("a picture from the game", self.frames, limit)
        wait("another picture from the game", lambda: self.frames() > first, limit)
        return self.front()[1], self.pid(":game")

    def play(self):
        """Starts the chosen game from the collection window."""
        self.wait_front("CollectionActivity")
        time.sleep(8)                                       # it takes no key while it opens
        shell("input keyevent ENTER")
        return self.playing(120)


def home(app):
    shell("input keyevent HOME")
    wait("the home screen", lambda: not app.front())
    time.sleep(3)


def main(argv):
    app = App(argv[0] if argv else "io.github.robertcorey.gsrecomp")
    if f"package:{app.package}" not in shell("pm list packages").split():
        raise build.Unable(f"{app.package} is not installed on the device")
    failed = 0

    def check(name, test):
        nonlocal failed
        try:
            test()
            print(f"ok   {name}", flush=True)
        except build.Failed as e:
            failed += 1
            print(f"FAIL {name}: {e}", flush=True)
            shell(f"am force-stop {app.package}")
            app.icon()

    def same_game(leave):
        def test():
            game = app.playing() if app.front() and app.front()[0] == "GameActivity" else app.play()
            leave()
            app.icon()
            now = app.playing()
            if now != game:
                raise build.Failed(f"another game is running: {game} before, {now} now")
        return test

    def lock():
        shell("input keyevent SLEEP")
        time.sleep(5)
        shell("input keyevent WAKEUP")
        shell("wm dismiss-keyguard")

    def ended():
        if not (app.front() and app.front()[0] == "GameActivity"):
            app.play()
        home(app)
        shell(f"am kill {app.package}")
        wait("the game's end", lambda: not app.pid(":game"))
        app.icon()
        app.play()                                          # from the collection window, not by itself

    shell(f"am force-stop {app.package}")
    app.icon()
    check("home, then the icon", same_game(lambda: home(app)))
    check("home for a minute, then the icon", same_game(lambda: (home(app), time.sleep(60))))
    check("locked and unlocked", same_game(lock))
    check("ended by Android in the background", ended)
    shell(f"am force-stop {app.package}")
    return 1 if failed else 0
