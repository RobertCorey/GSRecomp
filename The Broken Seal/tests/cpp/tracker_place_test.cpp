// Where the two trackers open the first time as windows of their own (shared_game/tracker_place.h): on the screen, not over each other
// while there is any room for that, and beside the game where there is room; on many screens, in either order. No ROM, no window.
#include "../../../shared_game/tracker_place.h"

#include <cstdio>

using gsr::tracker_window::Rect;
using gsr::tracker_window::first_place;

int main() {
    int failed = 0, beside = 0;
    const Rect sizes[2][2] = {{{0, 0, 440, 412}, {0, 0, 380, 420}}, {{0, 0, 552, 654}, {0, 0, 380, 420}}};   // Djinn, Treasure; each game
    const Rect screens[] = {{0, 0, 1280, 680}, {0, 0, 1366, 728}, {0, 0, 1920, 1040}, {-1920, 40, 1920, 1040}, {0, 0, 2560, 1400}, {1920, 0, 3840, 2120},
                            {0, 0, 1280, 800}, {0, 0, 1024, 728}};
    const float games[][2] = {{720, 480}, {960, 640}, {1200, 800}, {480, 320}, {1280, 600}};
    for (const auto& s : screens)
        for (const auto& g : games)
            for (int at = 0; at < 3; ++at)                    // the game in the middle, in the corner, at the right edge
                for (const auto& size : sizes)
                    for (int order = 0; order < 2; ++order)
                        for (float scale : {1.0f, 1.5f}) {
                            const Rect& one = size[order], &two = size[1 - order];
                            const float room = s.w - g[0];
                            const Rect game{s.x + (at == 0 ? room / 2 : at == 1 ? 0 : room), s.y + (at == 0 ? (s.h - g[1]) / 2 : 0), g[0], g[1]};
                            const Rect a = first_place(s, game, one.w * scale, one.h * scale, nullptr);
                            const Rect b = first_place(s, game, two.w * scale, two.h * scale, &a);
                            const bool fits = std::max({a.x - s.x, s.x + s.w - a.x - a.w}) >= b.w + 8 ||
                                              std::max({a.y - s.y, s.y + s.h - a.y - a.h}) >= b.h + 8;
                            if (!s.holds(a) || !s.holds(b) || (fits && a.meets(b))) {
                                ++failed;
                                std::printf("FAIL screen %g x %g, game %g x %g at %g, %g: %g, %g, %g x %g and %g, %g, %g x %g\n", s.w, s.h, game.w, game.h,
                                            game.x, game.y, a.x, a.y, a.w, a.h, b.x, b.y, b.w, b.h);
                            }
                            beside += !a.meets(game) && !b.meets(game);
                            // Two of them and the game side by side: then nothing covers anything.
                            if (at == 1 && game.w + a.w + b.w + 24 <= s.w && (a.meets(game) || b.meets(game))) {
                                ++failed;
                                std::printf("FAIL the game is covered though there is room: screen %g, game %g\n", s.w, game.w);
                            }
                        }
    if (!beside) ++failed;
    std::printf("Where the trackers open: %s\n", failed ? "FAILED" : "ok");
    return failed ? 1 : 0;
}
