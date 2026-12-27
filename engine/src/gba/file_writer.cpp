#include "file_writer.h"

#include "file_replace.h"
#include "game_exit.h"

#include <condition_variable>
#include <cstdio>
#include <deque>
#include <mutex>
#include <system_error>
#include <thread>

namespace gba {
namespace {

struct Writer {
    std::mutex mutex;
    std::condition_variable work, idle;
    std::deque<std::shared_ptr<FileWrite>> queue;   // the first is being written
    std::thread thread;
    bool stop = false;
};
// Never destroyed: a file may be given while the program ends.
Writer& writer() {
    static Writer* w = new Writer;
    return *w;
}

void write(FileWrite& file) {
    file.ok = replace_file(file.path, file.bytes.data(), file.bytes.size(), &file.error);
    if (!file.ok && file.settings) std::fprintf(stderr, "[settings] %s\n", file.error.c_str());
}

void run(Writer& w) {
    std::unique_lock lock(w.mutex);
    for (;;) {
        w.work.wait(lock, [&] { return w.stop || !w.queue.empty(); });
        if (w.queue.empty()) return;                // stopped, and nothing is left
        const auto file = w.queue.front();
        lock.unlock();
        write(*file);
        lock.lock();
        w.queue.pop_front();
        file->done = true;
        if (w.queue.empty()) w.idle.notify_all();
    }
}

void finish() {
    Writer& w = writer();
    {
        std::lock_guard lock(w.mutex);
        w.stop = true;
    }
    w.work.notify_all();
    if (w.thread.joinable()) w.thread.join();
    std::lock_guard lock(w.mutex);
    for (; !w.queue.empty(); w.queue.pop_front()) { // given after the thread's last look
        write(*w.queue.front());
        w.queue.front()->done = true;
    }
    w.idle.notify_all();
    w.stop = false;                                 // the next game in this program starts it again
}

void add(Writer& w, std::unique_lock<std::mutex>& lock, const std::shared_ptr<FileWrite>& file) {
    if (!w.thread.joinable()) {
        try {
            w.thread = std::thread(run, std::ref(w));
            gbarecomp::at_game_exit(finish);
        } catch (const std::system_error&) {        // no thread to be had: here and now
            lock.unlock();
            write(*file);
            file->done = true;
            return;
        }
    }
    w.queue.push_back(file);
    w.work.notify_one();
}

}  // namespace

FileWriteRef write_file_later(std::filesystem::path path, std::vector<std::uint8_t> bytes) {
    const auto file = std::make_shared<FileWrite>();
    file->path = std::move(path);
    file->bytes = std::move(bytes);
    Writer& w = writer();
    std::unique_lock lock(w.mutex);
    add(w, lock, file);
    return file;
}

void write_settings_later(const std::filesystem::path& path, const std::string& text) {
    Writer& w = writer();
    std::unique_lock lock(w.mutex);
    if (w.queue.size() > 1 && w.queue.back()->settings && w.queue.back()->path == path) {
        w.queue.back()->bytes.assign(text.begin(), text.end());
        return;
    }
    const auto file = std::make_shared<FileWrite>();
    file->path = path;
    file->bytes.assign(text.begin(), text.end());
    file->settings = true;
    add(w, lock, file);
}

std::optional<std::string> waiting_text(const std::filesystem::path& path) {
    Writer& w = writer();
    std::lock_guard lock(w.mutex);
    for (auto it = w.queue.rbegin(); it != w.queue.rend(); ++it)
        if ((*it)->path == path) return std::string((*it)->bytes.begin(), (*it)->bytes.end());
    return std::nullopt;
}

void wait_for_files() {
    Writer& w = writer();
    std::unique_lock lock(w.mutex);
    w.idle.wait(lock, [&] { return w.queue.empty(); });
}

}  // namespace gba
