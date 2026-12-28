// Where a tracker opens the first time, as a desktop window of its own (tracker_window.h). No ImGui here: tests/cpp/tracker_place_test.cpp.
#pragma once
#include <algorithm>

namespace gsr::tracker_window {

struct Rect {
    float x = 0, y = 0, w = 0, h = 0;
    bool holds(const Rect& r) const { return r.x >= x && r.y >= y && r.x + r.w <= x + w && r.y + r.h <= y + h; }
    bool meets(const Rect& r) const { return x < r.x + r.w && r.x < x + w && y < r.y + r.h && r.y < y + h; }
};

constexpr float kGap = 8.0f;

// Right of the game where there is room, else left of it, never over the `other` tracker if the screen has a place beside it, and no
// larger than the screen. On a small screen it covers a part of the game sooner than leaving the screen.
inline Rect first_place(const Rect& screen, const Rect& game, float w, float h, const Rect* other) {
    w = std::min(w, screen.w);
    h = std::min(h, screen.h);
    const auto on_screen = [&](float x, float y) {
        return Rect{std::clamp(x, screen.x, screen.x + screen.w - w), std::clamp(y, screen.y, screen.y + screen.h - h), w, h};
    };
    const float right = game.x + game.w + kGap, left = game.x - kGap - w;
    const Rect right_of_game{right, on_screen(right, game.y).y, w, h}, left_of_game{left, right_of_game.y, w, h};
    const auto free = [&](const Rect& r) { return screen.holds(r) && !(other && r.meets(*other)); };
    if (free(right_of_game)) return right_of_game;
    if (other) {
        const Rect beside[] = {{other->x, other->y + other->h + kGap, w, h},                                 // below it, right of it
                               {other->x + other->w + kGap, on_screen(0, other->y).y, w, h}};
        for (const Rect& r : beside)
            if (free(r) && !r.meets(game)) return r;
    }
    if (free(left_of_game)) return left_of_game;
    if (other) {                                              // over the game, but not over the other one
        const float y = on_screen(0, other->y).y;
        for (const Rect& r : {on_screen(screen.x + screen.w, y), Rect{other->x - kGap - w, y, w, h}, on_screen(screen.x, y),
                              on_screen(other->x, screen.y + screen.h), on_screen(other->x, screen.y)})
            if (free(r)) return r;
    }
    return on_screen(right, game.y);
}

}  // namespace gsr::tracker_window
