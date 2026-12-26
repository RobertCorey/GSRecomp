// Runs a game on Android without the app, a window or Java: what `run.py android` starts on the phone or the emulator.
//
//   gsr_run GAME_LIBRARY [game arguments]
//
// Like the app's game process (launcher/android_main.cpp) it loads the game library, which brings the engine, and calls
// gsr_game_main on a thread with 16 MiB. The program ends when its input does, so no game outlives the test that started it.
//
// SDL can only draw through the app's Java half. The few SDL functions the engine calls to draw without a window
// (host_window.cpp, hidden_gl_context) are therefore answered here, with an OpenGL ES context of the phone's own graphics driver.
// Android resolves a library's calls in the program first, so the engine and the game are exactly the ones the app ships.
#include <EGL/egl.h>
#define SDL_MAIN_HANDLED
#include <SDL.h>
#include <dlfcn.h>
#include <pthread.h>
#include <unistd.h>
#include <string>

#include <cstdio>
#include <cstring>

namespace {
EGLContext context = EGL_NO_CONTEXT;
int window;  // stands for the window, never looked into

struct Run {
    int (*game_main)(int, char**, void*, void**);
    int argc;
    char** argv;
    int code;
};
}  // namespace

extern "C" {
int SDL_InitSubSystem(Uint32) { return 0; }
void SDL_QuitSubSystem(Uint32) {}
SDL_Window* SDL_CreateWindow(const char*, int, int, int, int, Uint32) { return reinterpret_cast<SDL_Window*>(&window); }
void* SDL_GL_GetProcAddress(const char* name) { return reinterpret_cast<void*>(eglGetProcAddress(name)); }
SDL_GLContext SDL_GL_GetCurrentContext() { return eglGetCurrentContext(); }

SDL_GLContext SDL_GL_CreateContext(SDL_Window*) {
    const EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    const EGLint wanted[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, 0x40 /* ES 3 */,
                             EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE};
    const EGLint size[] = {EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE}, version[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    EGLConfig config;
    EGLint count = 0;
    if (!eglInitialize(display, nullptr, nullptr) || !eglChooseConfig(display, wanted, &config, 1, &count) || !count) {
        SDL_SetError("EGL error 0x%x", eglGetError());
        return nullptr;
    }
    const EGLSurface surface = eglCreatePbufferSurface(display, config, size);
    context = eglCreateContext(display, config, EGL_NO_CONTEXT, version);
    if (!eglMakeCurrent(display, surface, surface, context)) {
        SDL_SetError("EGL error 0x%x", eglGetError());
        return nullptr;
    }
    const auto text = reinterpret_cast<const unsigned char* (*)(unsigned)>(eglGetProcAddress("glGetString"));
    std::fprintf(stderr, "[android] %s on %s\n", text(0x1F02), text(0x1F01));  // GL_VERSION, GL_RENDERER
    return context;
}
}

int main(int argc, char** argv) {
    void* game = argc > 1 ? dlopen(argv[1], RTLD_NOW | RTLD_LOCAL) : nullptr;
    Run run{game ? reinterpret_cast<int (*)(int, char**, void*, void**)>(dlsym(game, "gsr_game_main")) : nullptr, argc - 1, argv + 1, 1};
    if (!run.game_main) {
        std::fprintf(stderr, "[android] %s\n", argc > 1 ? dlerror() : "usage: gsr_run GAME_LIBRARY [game arguments]");
        return 127;
    }
    // The game keeps its options beside the program it is called as: in the folder of this run, not beside the library.
    char here[4096];
    std::string name = std::string(getcwd(here, sizeof here) ? here : ".") + "/game";
    argv[1] = name.data();
    pthread_t thread;
    pthread_create(&thread, nullptr, [](void*) -> void* {
        char bytes[64];
        while (read(0, bytes, sizeof bytes) > 0) {}
        _exit(130);
    }, nullptr);
    pthread_attr_t attributes;
    pthread_attr_init(&attributes);
    pthread_attr_setstacksize(&attributes, 16u << 20);
    pthread_create(&thread, &attributes, [](void* data) -> void* {
        auto* r = static_cast<Run*>(data);
        r->code = r->game_main(r->argc, r->argv, nullptr, nullptr);
        return nullptr;
    }, &run);
    pthread_join(thread, nullptr);
    std::fflush(nullptr);
    _exit(run.code);  // the other thread still waits for input
}
