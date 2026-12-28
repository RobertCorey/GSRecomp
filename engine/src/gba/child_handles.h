// child_handles.h: which of this program's files and pipes a program it
// starts takes along.
//
// Windows hands a child every handle marked inheritable, or none. The C and
// C++ libraries open files inheritable, so a compiler started while a save was
// being written kept that file open until it had finished compiling. The save
// could not be put in its place meanwhile, and was lost when the game ended
// (seen in The Lost Age, December 2026). With this the child gets the handles
// named here and no other.
#pragma once

#ifdef _WIN32
#include <windows.h>

#include <algorithm>
#include <initializer_list>
#include <vector>

namespace gba {

class ChildHandles {
public:
    explicit ChildHandles(std::initializer_list<HANDLE> handles) {
        // An empty entry or the same handle twice makes Windows refuse the list.
        for (const HANDLE h : handles)
            if (h && h != INVALID_HANDLE_VALUE && std::find(handles_.begin(), handles_.end(), h) == handles_.end())
                handles_.push_back(h);
        SIZE_T size = 0;
        InitializeProcThreadAttributeList(nullptr, 1, 0, &size);
        memory_.resize(size);
        const auto list = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(memory_.data());
        if (handles_.empty() || !InitializeProcThreadAttributeList(list, 1, 0, &size)) return;
        list_ = list;
        ready_ = UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, handles_.data(),
                                           handles_.size() * sizeof(HANDLE), nullptr, nullptr) != 0;
    }
    ~ChildHandles() { if (list_) DeleteProcThreadAttributeList(list_); }
    ChildHandles(const ChildHandles&) = delete;
    ChildHandles& operator=(const ChildHandles&) = delete;

    // For CreateProcess: `startup` in its extended form (STARTUPINFOEXA or W),
    // `flags` with what says so. Should the list not be made, the child is
    // started as before, with everything.
    template <typename StartupEx>
    void give(StartupEx& startup, DWORD& flags) const {
        if (!ready_) return;
        startup.StartupInfo.cb = sizeof(startup);
        startup.lpAttributeList = list_;
        flags |= EXTENDED_STARTUPINFO_PRESENT;
    }

private:
    std::vector<HANDLE> handles_;
    std::vector<unsigned char> memory_;
    LPPROC_THREAD_ATTRIBUTE_LIST list_ = nullptr;
    bool ready_ = false;
};

}  // namespace gba
#endif
