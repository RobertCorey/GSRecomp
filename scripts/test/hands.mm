// Loaded into a game or the launcher under test (window.py: DYLD_INSERT_LIBRARIES, and HANDS=program=port,program=port). Hands on its window: key
// presses, clicks and window buttons as macOS itself hands them over, and a controller that SDL cannot tell from a
// plugged-in one. Eyes on the game's memory and on what the window shows. One command a line, one answer a line.
#import <AppKit/AppKit.h>
#import <Carbon/Carbon.h>
#include <SDL.h>
#include <dlfcn.h>
#include <mach/mach_time.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <algorithm>
#include <atomic>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
// Programs without SDL that the launcher starts (the game builder) load this file too.
#pragma weak SDL_GetError
#pragma weak SDL_GetGlobalMouseState
#pragma weak SDL_GetKeyboardFocus
#pragma weak SDL_GetRendererOutputSize
#pragma weak SDL_GetWindowFlags
#pragma weak SDL_GetWindowFromID
#pragma weak SDL_GetWindowPosition
#pragma weak SDL_GetWindowSize
#pragma weak SDL_GetWindowSizeInPixels
#pragma weak SDL_JoystickAttachVirtual
#pragma weak SDL_JoystickDetachVirtual
#pragma weak SDL_JoystickGetDeviceInstanceID
#pragma weak SDL_JoystickInstanceID
#pragma weak SDL_JoystickOpen
#pragma weak SDL_JoystickSetVirtualAxis
#pragma weak SDL_JoystickSetVirtualButton
#pragma weak SDL_NumJoysticks
#pragma weak SDL_OpenAudioDevice
#pragma weak SDL_ShowSimpleMessageBox
#pragma weak SDL_RenderGetLogicalSize
#pragma weak SDL_RenderGetScale
#pragma weak SDL_RenderGetViewport
#pragma weak SDL_RenderPresent
#pragma weak SDL_RenderReadPixels
#pragma weak SDL_RenderSetLogicalSize
#pragma weak SDL_RenderSetScale
#pragma weak SDL_RenderSetViewport

static NSWindow* window() {
    for (NSWindow* w in NSApp.windows) if (w.frame.size.width > 200 && !w.sheet && [w.className hasPrefix:@"SDL"]) return w;
    return nil;
}
static SDL_Window* sdl_window() {
    for (Uint32 i = 1; i < 40; ++i) if (SDL_Window* w = SDL_GetWindowFromID(i)) return w;
    return nullptr;
}

// ---- the program's own SDL calls that pass through here --------------------
static std::string picture_path;
static std::atomic<long> presents{0}, late{0};
static std::atomic<double> longest{0}, last_present{0};
static double now() { return CACurrentMediaTime(); }
static void frame(double from) {
    const double t = now(), before = last_present.exchange(t);
    if (before > 0) { if (t - before > longest) longest = t - before; if (t - before > 0.034) ++late; }
    ++presents;
}
static void save_picture(SDL_Renderer* r) {
    if (picture_path.empty()) return;
    int w = 0, h = 0; SDL_GetRendererOutputSize(r, &w, &h);
    std::vector<unsigned char> rgb(size_t(w) * h * 3);
    // The whole window, not the part the game's own scaling leaves of it.
    float sx, sy; int lw, lh; SDL_RenderGetScale(r, &sx, &sy); SDL_RenderGetLogicalSize(r, &lw, &lh);
    SDL_Rect view; SDL_RenderGetViewport(r, &view);
    SDL_RenderSetLogicalSize(r, 0, 0); SDL_RenderSetScale(r, 1, 1); SDL_RenderSetViewport(r, nullptr);
    const int bad = SDL_RenderReadPixels(r, nullptr, SDL_PIXELFORMAT_RGB24, rgb.data(), w * 3);
    if (lw) SDL_RenderSetLogicalSize(r, lw, lh); else { SDL_RenderSetScale(r, sx, sy); SDL_RenderSetViewport(r, &view); }
    if (!bad) if (FILE* f = fopen((picture_path + ".part").c_str(), "wb")) {
        fprintf(f, "P6 %d %d 255\n", w, h); fwrite(rgb.data(), 1, rgb.size(), f); fclose(f);
        rename((picture_path + ".part").c_str(), picture_path.c_str());
    }
    picture_path.clear();
}
// A turbo button: down for one picture out of so many.
static void key(int code, bool down, bool repeat);
static std::atomic<int> turbo_left{0}; static int turbo_key, turbo_every, turbo_at;
static void turbo() {
    if (turbo_left <= 0) return;
    if (turbo_at == 0) key(turbo_key, true, false);
    if (turbo_at == 1) { key(turbo_key, false, false); --turbo_left; }
    turbo_at = (turbo_at + 1) % turbo_every;
}
static void render_present(SDL_Renderer* r) { save_picture(r); SDL_RenderPresent(r); frame(0); turbo(); }
#define SWAP(mine, theirs) __attribute__((used, section("__DATA,__interpose"))) static const struct { const void *a, *b; } \
    swap_##theirs = {(const void*)mine, (const void*)theirs};
SWAP(render_present, SDL_RenderPresent)
// The menu asks where the pointer is on the whole screen: ours, once it has been moved.
static std::atomic<double> mouse_x{-1}, mouse_y{-1};
static Uint32 mouse_state(int* x, int* y) {
    int a, b; const Uint32 buttons = SDL_GetGlobalMouseState(&a, &b);
    if (mouse_x >= 0) if (SDL_Window* w = sdl_window()) { SDL_GetWindowPosition(w, &a, &b); a += int(mouse_x); b += int(mouse_y); }
    if (x) *x = a; if (y) *y = b;
    return buttons;
}
SWAP(mouse_state, SDL_GetGlobalMouseState)
// What it plays: the left side of the last minute at most, since "sound 1".
static std::mutex heard_lock; static std::vector<int16_t> heard; static bool listening; static SDL_AudioSpec sound; static SDL_AudioCallback sound_from;
static void sound_out(void* user, Uint8* out, int n) {
    sound_from(user, out, n);
    std::lock_guard<std::mutex> hold(heard_lock);
    if (!listening || heard.size() > size_t(sound.freq) * 60) return;
    const int16_t* v = reinterpret_cast<int16_t*>(out);
    for (int i = 0; i < n / 2; i += sound.channels) heard.push_back(v[i]);
}
static SDL_AudioDeviceID open_audio(const char* device, int capture, const SDL_AudioSpec* want, SDL_AudioSpec* got, int changes) {
    if (capture || !want->callback || want->format != AUDIO_S16SYS || !got) return SDL_OpenAudioDevice(device, capture, want, got, changes);
    SDL_AudioSpec mine = *want; sound_from = want->callback; mine.callback = sound_out;
    const SDL_AudioDeviceID id = SDL_OpenAudioDevice(device, capture, &mine, got, changes);
    sound = *got; got->callback = want->callback;
    return id;
}
SWAP(open_audio, SDL_OpenAudioDevice)

// A message box would wait for the person at this Mac: a game's goes to its log (HANDS_BOX=log), as if closed at once.
static int message_box(Uint32 flags, const char* title, const char* text, SDL_Window* above) {
    if (!getenv("HANDS_BOX")) return SDL_ShowSimpleMessageBox(flags, title, text, above);
    fprintf(stderr, "[box] %s: %s\n", title, text);
    return 0;
}
SWAP(message_box, SDL_ShowSimpleMessageBox)

// A slow disk: a new file takes this many ms to get into its place.
static std::atomic<int> slow{0};
static int slow_rename(const char* from, const char* to) { if (slow) usleep(slow * 1000); return rename(from, to); }
SWAP(slow_rename, rename)

// ---- commands ---------------------------------------------------------------
static SDL_Joystick* pad; static std::vector<SDL_Joystick*> pads;
static NSEventModifierFlags held_mods;

static void key(int code, bool down, bool repeat) {
    struct { int code; NSEventModifierFlags flag; } mods[] = {
        {kVK_Command, NSEventModifierFlagCommand | 0x8}, {kVK_Shift, NSEventModifierFlagShift | 0x2}, {kVK_RightShift, NSEventModifierFlagShift | 0x4},
        {kVK_Option, NSEventModifierFlagOption | 0x20}, {kVK_Control, NSEventModifierFlagControl | 0x1}};
    NSEventType type = down ? NSEventTypeKeyDown : NSEventTypeKeyUp;
    for (auto& m : mods) if (m.code == code) { held_mods = down ? held_mods | m.flag : held_mods & ~m.flag; type = NSEventTypeFlagsChanged; }
    UniChar text[4] = {0}; UniCharCount n = 0; UInt32 dead = 0;
    if (type != NSEventTypeFlagsChanged)
        if (auto data = (CFDataRef)TISGetInputSourceProperty(TISCopyCurrentASCIICapableKeyboardLayoutInputSource(), kTISPropertyUnicodeKeyLayoutData))
            UCKeyTranslate((const UCKeyboardLayout*)CFDataGetBytePtr(data), code, kUCKeyActionDown, 0, LMGetKbdType(), kUCKeyTranslateNoDeadKeysMask, &dead, 4, &n, text);
    NSString* s = [NSString stringWithCharacters:text length:n];
    [NSApp postEvent:[NSEvent keyEventWithType:type location:NSZeroPoint modifierFlags:held_mods timestamp:now() windowNumber:window().windowNumber
        context:nil characters:s charactersIgnoringModifiers:s isARepeat:repeat keyCode:code] atStart:NO];
}
static void mouse(NSEventType type, double x, double y) {
    NSWindow* w = window(); mouse_x = x; mouse_y = y;
    [NSApp postEvent:[NSEvent mouseEventWithType:type location:NSMakePoint(x, w.contentView.frame.size.height - y) modifierFlags:0 timestamp:now()
        windowNumber:w.windowNumber context:nil eventNumber:0 clickCount:1 pressure:type == NSEventTypeLeftMouseDown] atStart:NO];
}
static std::string f(const char* form, ...) {
    char b[600]; va_list a; va_start(a, form); vsnprintf(b, sizeof b, form, a); va_end(a); return b;
}
// The words and buttons of a question the program itself asks, and an answer to it.
static void words(NSView* v, std::string& out, const std::string& answer) {
    if ([v isKindOfClass:NSButton.class]) {
        const std::string t = ((NSButton*)v).title.UTF8String ?: "";
        out += "[" + t + "] ";
        if (!answer.empty() && t == answer) [(NSButton*)v performSelector:@selector(performClick:) withObject:nil afterDelay:0 inModes:@[NSModalPanelRunLoopMode, NSDefaultRunLoopMode]];
    } else if ([v isKindOfClass:NSTextField.class]) out += std::string(((NSTextField*)v).stringValue.UTF8String ?: "") + " | ";
    for (NSView* c in v.subviews) words(c, out, answer);
}
static std::string act(const std::string& line) {
    char what[32] = ""; double a = 0, b = 0, c = 0;
    sscanf(line.c_str(), "%31s %lf %lf %lf", what, &a, &b, &c);
    const std::string w = what;
    if (w == "read") {
        const unsigned at = unsigned(a); const bool work = (at >> 24) == 2;
        auto** ram = (uint8_t**)dlsym(RTLD_DEFAULT, work ? "g_fast_ewram" : "g_fast_iwram");
        if (!ram || !*ram) return "error no memory";
        std::string out = "ok ";
        for (int i = 0; i < b; ++i) out += f("%02x", (*ram)[(at + i) & (work ? 0x3FFFF : 0x7FFF)]);
        return out;
    }
    if (w == "watch") {                                     // every bit seen in a halfword while so many milliseconds pass
        auto** ram = (uint8_t**)dlsym(RTLD_DEFAULT, "g_fast_iwram");
        if (!ram || !*ram) return "error no memory";
        uint16_t seen = 0; const double end = now() + b / 1000;
        while (now() < end) { seen |= *(volatile uint16_t*)(*ram + (unsigned(a) & 0x7FFF)); usleep(300); }
        return f("ok %u", seen);
    }
    if (w == "presses") {                                   // how often a halfword went from nothing to something since the last question
        static std::atomic<int> count{0}; static std::atomic<unsigned> where{0};
        auto** ram = (uint8_t**)dlsym(RTLD_DEFAULT, "g_fast_iwram");
        if (!ram || !*ram) return "error no memory";
        if (!where.exchange(unsigned(a) & 0x7FFF)) std::thread([ram] {
            for (bool was = true;; usleep(300)) { const bool is = *(volatile uint16_t*)(*ram + where) != 0; count += is && !was; was = is; }
        }).detach();
        return f("ok %d", count.exchange(0));
    }
    if (w == "turbo") { turbo_key = int(a); turbo_every = int(c); turbo_at = 0; turbo_left = int(b); return "ok"; }
    if (w == "cycles") { auto* n = (unsigned long long*)dlsym(RTLD_DEFAULT, "g_runtime_cycles"); return n ? f("ok %llu", *n) : "error no counter"; }
    if (w == "frames") {                                    // pictures shown so far, late ones and the longest gap since the last question
        const double gap = longest.exchange(0); const long l = late.exchange(0);
        return f("ok %ld %ld %.4f", presents.load(), l, gap);
    }
    if (w == "picture") { picture_path = line.substr(8); picture_path.erase(picture_path.find_last_not_of("\r\n") + 1); return "ok"; }
    if (w == "error") return std::string("ok ") + SDL_GetError();
    if (w == "dialog") {
        std::string answer = line.size() > 7 ? line.substr(7) : "", out;
        answer.erase(answer.find_last_not_of("\r\n") + 1);
        NSWindow* asks = NSApp.modalWindow;                 // SDL hangs its boxes on the window
        if (asks.attachedSheet) asks = asks.attachedSheet;
        if (asks) words(asks.contentView, out, answer);
        std::replace(out.begin(), out.end(), '\n', ' ');
        return "ok " + out;
    }
    NSWindow* win = window(); SDL_Window* sdl = sdl_window();
    if (!win || !sdl) return "error no window";
    if (w == "key") { key(int(a), b != 0, c != 0); return "ok"; }
    if (w == "move") { mouse(NSEventTypeMouseMoved, a, b); return "ok"; }
    if (w == "press") { mouse(c != 0 ? NSEventTypeLeftMouseDown : NSEventTypeLeftMouseUp, a, b); return "ok"; }
    if (w == "drag") { mouse(NSEventTypeLeftMouseDragged, a, b); return "ok"; }
    if (w == "pad") {
        if (a) {
            const int i = SDL_JoystickAttachVirtual(SDL_JOYSTICK_TYPE_GAMECONTROLLER, SDL_CONTROLLER_AXIS_MAX, SDL_CONTROLLER_BUTTON_MAX, 0);
            if (i < 0) return std::string("error ") + SDL_GetError();
            pads.push_back(pad = SDL_JoystickOpen(i));
            for (int t : {4, 5}) SDL_JoystickSetVirtualAxis(pad, t, -32768);
        } else if (pad) {
            const int id = SDL_JoystickInstanceID(pad);
            for (int i = 0; i < SDL_NumJoysticks(); ++i) if (SDL_JoystickGetDeviceInstanceID(i) == id) { SDL_JoystickDetachVirtual(i); break; }
            pads.erase(std::find(pads.begin(), pads.end(), pad));
            pad = pads.empty() ? nullptr : pads.back();
        }
        return f("ok %d", SDL_NumJoysticks());
    }
    if (w == "use") { pad = pads.at(size_t(a)); return "ok"; }  // of several controllers, the one that "button", "axis" and "pad 0" mean
    if (w == "button") return SDL_JoystickSetVirtualButton(pad, int(a), Uint8(b)) ? "error" : "ok";
    if (w == "axis") return SDL_JoystickSetVirtualAxis(pad, int(a), Sint16(b)) ? "error" : "ok";
    if (w == "window") {
        int x, y, pw, ph; SDL_GetWindowSize(sdl, &x, &y); SDL_GetWindowSizeInPixels(sdl, &pw, &ph);
        const Uint32 flags = SDL_GetWindowFlags(sdl);
        return f("ok w=%d h=%d pw=%d ph=%d full=%d native=%d focus=%d shown=%d mini=%d seen=%d id=%ld x=%d y=%d title=%s", x, y, pw, ph, (flags & SDL_WINDOW_FULLSCREEN) != 0,
                 (win.styleMask & NSWindowStyleMaskFullScreen) != 0, SDL_GetKeyboardFocus() == sdl, int(win.visible), int(win.miniaturized),
                 (win.occlusionState & NSWindowOcclusionStateVisible) != 0, long(win.windowNumber), int(win.frame.origin.x), int(win.frame.origin.y), win.title.UTF8String);
    }
    // The window's own buttons and edges.
    if (w == "wheel") {
        const CGEventRef e = CGEventCreateScrollWheelEvent(nullptr, kCGScrollEventUnitLine, 1, int(a));
        [win.contentView scrollWheel:[NSEvent eventWithCGEvent:e]]; CFRelease(e); return "ok";  // sendEvent goes by where the real pointer is
    }
    if (w == "size") { NSRect r = [win frameRectForContentRect:NSMakeRect(0, 0, a, b)]; r.origin = NSMakePoint(win.frame.origin.x, NSMaxY(win.frame) - r.size.height); [win setFrame:r display:YES]; return "ok"; }
    if (w == "green") { [win toggleFullScreen:nil]; return "ok"; }
    if (w == "zoom") { [win performZoom:nil]; return "ok"; }
    if (w == "mini") { a ? [win miniaturize:nil] : [win deminiaturize:nil]; return "ok"; }
    if (w == "hide") { a ? [NSApp hide:nil] : [NSApp unhideWithoutActivation]; return "ok"; }
    if (w == "focus") { a ? [win becomeKeyWindow] : [win resignKeyWindow]; return "ok"; }
    if (w == "close") { [win performClose:nil]; return "ok"; }
    if (w == "quit") { [NSApp terminate:nil]; return "ok"; }  // Command-Q and the Dock's Quit
    if (w == "stall") { [NSThread sleepForTimeInterval:a]; return "ok"; }
    if (w == "sound") {                                     // 1: listen from now on; a file: what was heard goes there; answers samples a second
        std::lock_guard<std::mutex> hold(heard_lock);
        std::string to = line.substr(6); to.erase(to.find_last_not_of("\r\n") + 1);
        listening = to == "1";
        if (!listening) { FILE* o = fopen(to.c_str(), "wb"); if (!o) return "error file"; fwrite(heard.data(), 2, heard.size(), o); fclose(o); }
        heard.clear();
        return f("ok %d", sound.freq);
    }
    if (w == "slow") { slow = int(a); return "ok"; }
    return "error unknown";
}

__attribute__((constructor)) static void start() {
    const std::string all = getenv("HANDS") ? getenv("HANDS") : "", me = std::string(getprogname()) + "=";
    const auto at = all.find(me); if (at == std::string::npos) return;
    std::thread([p = atoi(all.c_str() + at + me.size())] {
        int s = socket(AF_INET, SOCK_STREAM, 0), one = 1; setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
        sockaddr_in at{}; at.sin_family = AF_INET; at.sin_port = htons(p); at.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        if (bind(s, (sockaddr*)&at, sizeof at) || listen(s, 4)) return;
        for (;;) {
            const int c = accept(s, nullptr, nullptr); if (c < 0) return;
            FILE* in = fdopen(c, "r"); char l[600];
            while (fgets(l, sizeof l, in)) {
                __block std::string r; const std::string line = l;
                // What only looks must answer while the program is stuck; the rest is done where macOS would do it.
                if (!line.compare(0, 4, "read") || !line.compare(0, 5, "watch") || !line.compare(0, 6, "cycles") || !line.compare(0, 6, "frames")) r = act(line);
                else dispatch_sync(dispatch_get_main_queue(), ^{ @autoreleasepool { r = act(line); } });
                r += "\n"; write(c, r.data(), r.size());
            }
            fclose(in);
        }
    }).detach();
}
