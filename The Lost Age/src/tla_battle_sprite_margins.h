#pragma once

// Sprites of the summons in views wider than the console's.

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <vector>

#include "field_scene.h"

// Sprites that lie off the console's screen in a battle, and small ones on it,
// as they were in the frame before.
struct TlaBattleRest {
    struct Sprite {
        int x, y, width, height, tile;
        int still;     // frames it has not moved
        bool stopped;  // it came to rest from a run
    };
    std::vector<Sprite> sprites;
    std::uint64_t frame = 0;
};

// Daedalus's forest is a row of 32x32 sprites as long as the console's screen
// is wide. The game shows that it goes round: its last sprite has the first
// one's picture. The margins go on with it.
//
// His rockets stop dead once they are off the screen, since the game has no
// more use for them, and three puffs of smoke stood in the left margin until
// the summon was over. A sprite that ran there and has stopped is left out.
// Those that drift are kept (Azul, who slows down beside the screen), and so
// is what is large and was never seen running: the wing of Eclipse's dragon,
// or a fighter whom a close camera leaves standing off the screen.
inline void tla_battle_sprite_margins(gsr::FieldScene& scene,
                                      gsr::SceneMargins& margins,
                                      TlaBattleRest* rest) {
    constexpr int kStill = 12, kRow = 9;
    constexpr int kRun = 24;  // a step; the pieces of a large figure lie 32 apart
    if (scene.video_mode != 1) {
        if (rest) rest->sprites.clear();
        return;
    }
    for (int slot = 0; slot < gsr::FieldScene::kObjects; ++slot) {
        const auto& first = scene.objects[slot];
        if (!first.present || first.parked || first.window || first.affine ||
            first.width != 32 || first.height != 32 || first.x > 0) continue;
        int slots[kRow] = {slot}, found = 1;
        for (int i = 1; i < kRow; ++i)
            for (int s = 0; s < gsr::FieldScene::kObjects; ++s) {
                const auto& o = scene.objects[s];
                if (!o.present || o.parked || o.window || o.affine ||
                    o.width != 32 || o.height != 32 || o.y != first.y ||
                    o.x != first.x + 32 * i || o.palette != first.palette ||
                    o.priority != first.priority) continue;
                slots[i] = s;
                ++found;
                break;
            }
        if (found != kRow || first.x + 32 * kRow < 240 ||
            scene.objects[slots[kRow - 1]].tile != first.tile ||
            scene.objects[slots[1]].tile == first.tile) continue;
        // The last one is the first one again.
        for (int i = 0; i < kRow - 1; ++i)
            margins.object_repeat[slots[i]] = {32 * (kRow - 1), 0};
    }
    if (!rest) return;
    const bool next = scene.frame != rest->frame;
    std::vector<TlaBattleRest::Sprite> now;
    for (int slot = 0; slot < gsr::FieldScene::kObjects; ++slot) {
        auto& o = scene.objects[slot];
        if (!o.present || o.parked || o.window || o.affine ||
            margins.object_repeat[slot][0] != 0) continue;
        const bool shown = o.x + o.width > 0 && o.x < 240 &&
                           o.y + o.height > 0 && o.y < 160;
        const bool small = std::max(o.width, o.height) <= 16;
        // A petal may stop with its first step off the screen. Of anything
        // larger that might be the camera's move and not its own.
        if (shown && !small) continue;
        TlaBattleRest::Sprite s{o.x, o.y, o.width, o.height,
                                static_cast<int>(o.tile), 0, false};
        // The one it was in the frame before: the nearest of its size. The
        // picture may be another, since petals and bats turn as they fly.
        const TlaBattleRest::Sprite* was = nullptr;
        int moved = kRun + 1;
        for (const auto& p : rest->sprites) {
            if (p.width != s.width || p.height != s.height) continue;
            const int far = std::max(std::abs(p.x - s.x), std::abs(p.y - s.y));
            if (far > moved || (far == moved && (!was || p.tile != s.tile))) continue;
            moved = far;
            was = &p;
        }
        if (!was) {
            // Petals and bats wait their turn just off the screen.
            if (small && !shown) s.still = kStill, s.stopped = true;
        } else if (moved > 1 || (moved == 1 && small)) {
            s.stopped = true;  // it runs
        } else if (moved == 1) {
            // The camera may nudge one that has stopped. One that slows down
            // moves by single pixels before it ever rests.
            s.stopped = was->stopped && was->still > 0;
            if (s.stopped) s.still = was->still;
        } else {
            s.still = was->still + (next ? 1 : 0);
            s.stopped = was->stopped;
        }
        now.push_back(s);
        if (!shown && s.stopped && s.still >= kStill) o.parked = true;
    }
    rest->sprites = std::move(now);
    rest->frame = scene.frame;
}
