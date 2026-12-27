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
#include <set>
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
    std::set<std::filesystem::path> dropped;        // settings given up, as the file changed meanwhile
    std::thread thread;
    bool stop = false;
};
// Never destroyed: a file may be given while the program ends.
Writer& writer() {
    static Writer* w = new Writer;
    return *w;
}

// For settings it answers what the file held before: what another program
// writes while this fails is not what they started from.
Held write(FileWrite& file) {
    Held before = file.settings ? held(file.path) : Held{};
    file.ok = replace_file(file.path, file.bytes.data(), file.bytes.size(), &file.error);
    return before;
}

// Somebody else wrote the file since, or it was on a drive that is back: what
// failed did not start from what it holds now, and must not replace it.
bool changed(const Held& was, const Held& now) {
    return was.there ? was.read && now.read && now.text != was.text : now.there;
}

// With the lock held, after a settings file was written or not, and with what
// it held before. A newer version makes the failed one void.
void settings_written(Writer& w, const std::shared_ptr<FileWrite>& file, Held now) {
    w.dropped.erase(file->path);
    if (file->ok) {
        w.failed.erase(file->path);
        return;
    }
    const auto old = w.failed.find(file->path);
    if (old != w.failed.end() && old->second.file == file) {
        ++old->second.tries;
        return;
    }
    std::fprintf(stderr, "[settings] %s\n", file->error.c_str());
    w.failed[file->path] = {file, 1, std::move(now)};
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
        const Held was = now->second.was;
        w.queue.push_front(file);                   // whoever waits for the files waits for this too
        lock.unlock();
        const bool outdated = changed(was, held(file->path));
        if (outdated) std::fprintf(stderr, "[settings] %s has changed meanwhile and is left as it is\n", file->path.string().c_str());
        else write(*file);
        lock.lock();
        w.queue.pop_front();
        if (outdated) w.failed.erase(file->path), w.dropped.insert(file->path);
        else settings_written(w, file, was);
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
        Held now = write(*file);
        lock.lock();
        w.queue.pop_front();
        file->done = true;
        if (file->settings) settings_written(w, file, std::move(now));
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
        Held now = write(*file);
        file->done = true;
        if (file->settings) settings_written(w, file, std::move(now));
    }
    w.failed.clear();
    w.dropped.clear();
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
            Held now = write(*file);
            file->done = true;
            lock.lock();
            if (file->settings) settings_written(w, file, std::move(now));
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
    std::unique_lock lock(w.mutex);
    for (auto it = w.queue.rbegin(); it != w.queue.rend(); ++it)
        if ((*it)->path == path) return std::string((*it)->bytes.begin(), (*it)->bytes.end());
    const auto it = w.failed.find(path);
    if (it == w.failed.end()) return std::nullopt;
    const auto [file, tries, was] = it->second;
    lock.unlock();                                  // the disk may be slow
    if (!changed(was, held(path))) return std::string(file->bytes.begin(), file->bytes.end());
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
    const bool failed = w.failed.erase(path) != 0, dropped = w.dropped.erase(path) != 0;
    return !failed && !dropped;
}

}  // namespace gba
