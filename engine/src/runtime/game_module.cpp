// game_module.cpp -- the way in when a game's engine is a plug-in
// (GoldenSunEngine.dll, TLAEngine.dll) run by a player program
// (player_main.cpp; one window for both games).
//
// window_in: a window the game opens into instead of making its own (null:
// make one). window_out: when not null, the game leaves its window open when
// it ends and hands it back here, for the next game.
#include <cstdio>

#include "game_exit.h"
#include "host_window.h"

// The game's runner.
#if defined(_WIN32)
// Not called main there (CMakeLists.txt): GCC begins every main with a call
// that runs the static constructors. A DLL ran them when it was loaded, and
// with mingw-w64 14 (MSYS2, December 2026) they then ran a second time: each
// global object was made twice, and freed twice when the game closed.
int gsr_runner_main(int argc, char** argv);
#else
extern "C" int main(int argc, char** argv);
#endif

extern "C"
#if defined(_WIN32)
__declspec(dllexport)
#endif
int gsr_game_main(int argc, char** argv, void* window_in, void** window_out) {
    gbarecomp::HostWindow::give_window(window_in);
    gbarecomp::HostWindow::keep_window_on_close(window_out != nullptr);
#if defined(_WIN32)
    const int code = gsr_runner_main(argc, argv);
#else
    const int code = main(argc, argv);
#endif
    gbarecomp::run_game_exit();
    std::fflush(stdout);
    std::fflush(stderr);
    if (window_out) *window_out = gbarecomp::HostWindow::take_kept_window();
    return code;
}
