#pragma once
// The jump of a looping recording. The second pass seldom continues the wave
// of the first to the dot, and a hard cut then ticks. So what would have come
// after the jump fades out over the first hundredth of a second after it.
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace gbarecomp {

class LoopSeam {
public:
    // How much to blend, never more than the loop is long or than the file
    // holds after the jump. 0: the recording ends there, so the cut stays.
    static std::size_t frames(std::uint32_t rate, std::uint64_t loop_from,
                              std::uint64_t loop_to, std::uint64_t file_frames) {
        return static_cast<std::size_t>(std::min<std::uint64_t>(rate / 100u,
            std::min(loop_from - loop_to, file_frames - loop_from)));
    }

    // `tail`: what the recording holds after the jump, interleaved.
    void set(std::vector<std::int16_t> tail, std::size_t channels) {
        tail_ = std::move(tail);
        channels_ = channels;
        at_ = tail_.size();
    }
    void clear() { set({}, 1); }

    void jumped() { at_ = 0; }

    // The next frames as they are played; changes only those after a jump.
    void apply(std::int16_t* out, std::size_t frames) {
        const std::size_t total = tail_.size() / channels_;
        for (std::size_t i = 0; i < frames && at_ < tail_.size(); ++i) {
            const auto in = static_cast<std::int64_t>(at_ / channels_ + 1);
            const auto all = static_cast<std::int64_t>(total + 1);
            for (std::size_t c = 0; c < channels_; ++c, ++at_) {
                std::int16_t& s = out[i * channels_ + c];
                s = static_cast<std::int16_t>((s * in + tail_[at_] * (all - in)) / all);
            }
        }
    }

private:
    std::vector<std::int16_t> tail_;
    std::size_t channels_ = 1;
    std::size_t at_ = 0;
};

}  // namespace gbarecomp
