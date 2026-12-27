#include "file_writer.h"

#include "file_replace.h"
#include "game_exit.h"

#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <deque>
#include <fstream>
#include <iterator>
#include <map>
#include <mutex>
#include <system_error>
#include <thread>

namespace gba {
namespace {

// What a settings file held when it could not be written.
struct Held {
    bool there = false, read = false;
    std::string text;
};
Held held(const std::filesystem::path& path) {
    Held h;
    std::error_code ec;
    h.there = std::filesystem::exists(path, ec) || ec;
    if (!h.there || !std::filesystem::is_regular_file(path, ec)) return h;
    std::ifstream in(path, std::ios::binary);
    if (!in) return h;
    h.text.assign(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
    h.read = !in.bad();
    return h;
}

struct Writer {
    std::mutex mutex;
    std::condition_variable work, idle;
    std::deque<std::shared_ptr<FileWrite>> queue;   // the first is being written
    struct Failed { std::shared_ptr<FileWrite> file; int tries; Held was; };
    std::map<std::filesystem::path, Failed> failed; // settings to be tried again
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
}

// Somebody else wrote the file since, or it was on a drive that is back: what
// failed did not start from what it holds now, and must not replace it.
bool outdated(const Writer::Failed& failed) {
    const Held now = held(failed.file->path);
    return failed.was.there ? failed.was.read && now.read && now.text != failed.was.text : now.there;
}

// With the lock held, after a settings file was written or not. A newer
// version, waiting or failed, makes this one void.
void settings_written(Writer& w, const std::shared_ptr<FileWrite>& file) {
    const auto old = w.failed.find(file->path);
    const int tries = old != w.failed.end() && old->second.file == file ? old->second.tries + 1 : 1;
    if (file->ok) {
        w.failed.erase(file->path);
        return;
    }
    if (tries == 1) std::fprintf(stderr, "[settings] %s\n", file->error.c_str());
    w.failed[file->path] = {file, tries, old != w.failed.end() ? old->second.was : held(file->path)};
}

constexpr int kTries = 10;

bool more_to_try(const Writer& w) {
    for (const auto& [path, failed] : w.failed)
        if (failed.tries <= kTries) return true;
    return false;
}

// Once a second, and all of them at the end.
void try_failed(Writer& w, std::unique_lock<std::mutex>& lock, bool all) {
    std::vector<std::shared_ptr<FileWrite>> again;
    for (const auto& [path, failed] : w.failed)
        if (all || failed.tries <= kTries) again.push_back(failed.file);
    for (const auto& file : again) {
        const auto now = w.failed.find(file->path);
        if (now == w.failed.end() || now->second.file != file) continue;
        if (outdated(now->second)) {
            std::fprintf(stderr, "[settings] %s has changed meanwhile and is left as it is\n", file->path.string().c_str());
            w.failed.erase(now);
            continue;
        }
        w.queue.push_front(file);                   // whoever waits for the files waits for this too
        lock.unlock();
        write(*file);
        lock.lock();
        w.queue.pop_front();
        settings_written(w, file);
        if (w.queue.empty()) w.idle.notify_all();
    }
}

void run(Writer& w) {
    std::unique_lock lock(w.mutex);
    for (;;) {
        const auto wanted = [&] { return w.stop || !w.queue.empty(); };
        if (!more_to_try(w)) {
            w.work.wait(lock, wanted);
        } else if (!w.work.wait_for(lock, std::chrono::seconds(1), wanted)) {
            try_failed(w, lock, false);
            continue;
        }
        if (w.queue.empty()) {                      // stopped, and nothing is left
            try_failed(w, lock, true);
            w.failed.clear();
            return;
        }
        const auto file = w.queue.front();
        lock.unlock();
        write(*file);
        lock.lock();
        w.queue.pop_front();
        file->done = true;
        if (file->settings) settings_written(w, file);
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
        const auto file = w.queue.front();
        write(*file);
        file->done = true;
        if (file->settings) settings_written(w, file);
    }
    w.failed.clear();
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
            lock.lock();
            if (file->settings) settings_written(w, file);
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
    if (const auto it = w.failed.find(path); it != w.failed.end() && !outdated(it->second))
        return std::string(it->second.file->bytes.begin(), it->second.file->bytes.end());
    return std::nullopt;
}

void wait_for_files() {
    Writer& w = writer();
    std::unique_lock lock(w.mutex);
    w.idle.wait(lock, [&] { return w.queue.empty(); });
}

bool settings_arrived(const std::filesystem::path& path) {
    Writer& w = writer();
    std::unique_lock lock(w.mutex);
    w.idle.wait(lock, [&] { return w.queue.empty(); });
    return w.failed.erase(path) == 0;
}

}  // namespace gba
