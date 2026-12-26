#pragma once

// Sprites of the summons in views wider than the console's.

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <vector>

#include "field_scene.h"

// Sprites that lie off the console's screen in a battle, as they were in the
// frame before.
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
// Those that drift are kept (Azul, who slows down beside the screen), and the
// fighters too: a close camera leaves them standing off the screen.
inline void tla_battle_sprite_margins(gsr::FieldScene& scene,
                                      gsr::SceneMargins& margins,
                                      TlaBattleRest* rest) {
    constexpr int kStill = 4, kRow = 9;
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
            margins.object_repeat[slot][0] != 0 ||
            (o.x + o.width > 0 && o.x < 240 && o.y + o.height > 0 && o.y < 160))
            continue;
        TlaBattleRest::Sprite s{o.x, o.y, o.width, o.height,
                                static_cast<int>(o.tile), 0, true};
        for (const auto& p : rest->sprites) {
            if (p.tile != s.tile || p.width != s.width || p.height != s.height) continue;
            const int moved = std::max(std::abs(p.x - s.x), std::abs(p.y - s.y));
            if (moved == 0) {
                s.still = p.still + (next ? 1 : 0);
                s.stopped = p.stopped;
                break;
            }
            // The camera may nudge one that has stopped. One that slows down
            // moves by single pixels before it ever rests.
            if (moved == 1) {
                s.stopped = p.stopped && p.still > 0;
                if (s.stopped) s.still = p.still;
            }
        }
        now.push_back(s);
        if (s.stopped && s.still >= kStill) o.parked = true;
    }
    rest->sprites = std::move(now);
    rest->frame = scene.frame;
}
