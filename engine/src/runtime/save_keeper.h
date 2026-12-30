// What the save files hold, and what goes into them next (runtime.cpp
// flush_save). No other engine code, so it is tested without a game.
#pragma once
#include <cstdint>
#include <optional>
#include <utility>
#include <vector>

namespace gbarecomp {

// The save memory whole: the cartridge's chip and the battery extension.
struct SaveImage {
    std::vector<std::uint8_t> cartridge, extension;
    bool operator==(const SaveImage&) const = default;
};

// Puts into `disk`, and into `seen`, each file the game saved, copied or
// erased since `seen`, once it is whole in `now`; leaves every other file.
// True when a file has all its parts but they do not look like one save's.
// `settled`: nothing has moved for a while, so such a file is taken as it is.
using MergeSaves = bool (*)(SaveImage& disk, SaveImage& seen, const SaveImage& now, bool settled);
// Whether there is any file in it, be it a damaged one.
using HoldsSaves = bool (*)(const SaveImage& files);

class SaveKeeper {
public:
    struct Step {
        SaveImage disk, seen;   // what the files should hold, and what of the game's view is then in them
        bool waiting = false;   // ask again soon, even if the game writes nothing more
    };

    // merge nullptr: the files get the game's view as it is.
    SaveKeeper(SaveImage files, MergeSaves merge, HoldsSaves holds)
        : merge_(merge), holds_(holds), disk_(files), seen_(std::move(files)) {}

    // regular: called again about a second of play after the last such call,
    // so that a save memory that has not moved since is at rest.
    // unknown: the disk has files that were not there at the start.
    Step next(SaveImage now, bool regular, bool unknown = false) {
        if (!merge_) return {now, now, false};
        const bool settled = regular && last_ == now;
        const auto merged = [&] {
            Step s{disk_, seen_, false};
            s.waiting = merge_(s.disk, s.seen, now, settled);
            return s;
        };
        Step step = merged();
        // The first file saved or erased since a savestate, and the disk has
        // none that is newer: the savestate's others go along, or they would
        // be lost with the game. Kept in seen_, in case a write fails.
        if (step.seen != seen_ && seen_ != disk_ && !unknown && !holds_(disk_)) {
            seen_ = disk_;
            step = merged();
        }
        if (!step.waiting) last_.reset();
        else if (regular) last_ = std::move(now);
        return step;
    }
    // Whether the file has to be written for this step. Without merging it
    // always is, as it may not exist yet.
    bool cartridge_changed(const Step& s) const { return !merge_ || s.disk.cartridge != disk_.cartridge; }
    bool extension_changed(const Step& s) const { return !merge_ || s.disk.extension != disk_.extension; }
    // Once it is written, or did not have to be.
    void cartridge_done(const Step& s) { disk_.cartridge = s.disk.cartridge; seen_.cartridge = s.seen.cartridge; }
    void extension_done(const Step& s) { disk_.extension = s.disk.extension; seen_.extension = s.seen.extension; }

    // A savestate put other files, perhaps older ones, into the save memory.
    void state_loaded(SaveImage brought) {
        seen_ = std::move(brought);
        last_.reset();
    }
    const SaveImage& on_disk() const { return disk_; }

private:
    MergeSaves merge_;
    HoldsSaves holds_;
    SaveImage disk_, seen_;
    std::optional<SaveImage> last_;
};

}  // namespace gbarecomp
