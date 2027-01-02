Golden Sun Recompiled
=====================

Native PC versions of Golden Sun (The Broken Seal) and Golden Sun: The Lost
Age, made from your own cartridge ROMs.

This is an unofficial build from a fork: github.com/RobertCorey/GSRecomp
The original project, and nearly all of the work, is by Shmargus:
github.com/Shmargus/GSRecomp
The engine is by Matthew Stan, free for noncommercial use under the PolyForm
Noncommercial License 1.0.0 (licenses/ENGINE_LICENSE.txt). Not made or
approved by Shmargus, Nintendo or Camelot. Please don't sell it, and don't
report this build's problems to Shmargus.

Which download
--------------
Windows    windows-x64.zip       64-bit Windows 10 or newer
Mac        macos-arm64.zip       Apple Silicon (M1 or newer), macOS 13.3 or newer
Linux      linux-v*.zip          Most PCs; glibc 2.38 or newer, such as Ubuntu 24.04
Linux      linux-arm64.zip       The same for 64-bit ARM computers
Android    android-arm64.apk     64-bit ARM, Android 9 or newer, OpenGL ES 3.1

Installing
----------
Windows    Unzip the whole folder, then open GoldenSunLauncher.exe. If Windows
           says it protected your PC, choose More info, then Run anyway.
Mac        Unzip, move the app to Applications and open it. macOS blocks it
           once: go to System Settings, Privacy & Security, Open Anyway.
Linux      Unzip the whole folder, then open GoldenSunLauncher.
Android    Open the APK and allow your browser or file app to install it. It
           installs beside the original project's app and shares no saves
           with it.

Starting
--------
Start GoldenSunLauncher (GoldenSunLauncher.exe on Windows) and click The
Broken Seal or The Lost Age. On first play, accept the preparation prompt and
choose your own matching USA/Europe ROM. Preparation happens once; later
selections start the game directly. New releases are offered before starting
either game. Choose Install update to download, verify and install the new
version, or Open GitHub to get it yourself. The launcher reopens when the
update finishes. Your ROMs, saves, controls, settings and music are kept.
At each start the launcher asks GitHub for this fork's newest release. It
sends nothing about you or your ROMs, and works without internet too.
Automatic updates on Linux use curl, sha256sum and unzip.

On Linux you need a 64-bit system with SDL2 and OpenGL (both come with
SteamOS and most desktop distributions). If the launcher does not open,
install your distribution's SDL2 package (libsdl2-2.0-0 on Debian/Ubuntu,
sdl2 on Arch, SDL2 on Fedora). Choosing your ROM uses the desktop's own file
chooser, zenity or kdialog; most desktops have one of them.

On a Mac, the launcher offers to install Apple's Command Line Tools if they are
missing; they build the game code. Your files are in
~/Library/Application Support/Golden Sun Recompiled (Open files folder in the
launcher's settings). To update, download the new version and replace the app.

Settings
--------
The gold cogwheel in the launcher, and F1 in the game.
Controls: use Controller and Alternate to bind the D-pad and stick together.
Hotkeys: bind Soft Reset to return to the current game's title screen. Soft
Reset keeps disk saves; unsaved progress is lost.

Music mods
----------
Recordings in the Music folder can replace the games' music. See
Music/README.txt.

Folders
-------
ROMs       Selected .gba files are copied here.
Saves      Saves and savestates. Existing matching .sav files and
           savestates are copied in; the originals are kept. Conflicting
           imports are kept in Saves/Imported.
Controls   Keyboard, controller and hotkey bindings, shared by both games.
Music      Music mods (optional).
games      Each game's engine, tools and other settings. Keep it beside the
           launcher.

This download contains no game code, ROM, BIOS or generated game library.
Everything from the games comes from your ROMs, on your computer.

Problems? Press F12 in the game right after it happens; the launcher packs a
bug report. It is about this build, so please don't send it to the original
project. This build's page: https://github.com/RobertCorey/GSRecomp
