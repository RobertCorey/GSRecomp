# The original ROM on an emulator, for the tests only. MGBA is a checkout of mgba-emu/mgba (MPL 2.0), which __init__.py fetches.
cmake_minimum_required(VERSION 3.20)
project(OriginalConsole C)
foreach(off USE_LUA USE_EDITLINE USE_ELF USE_FREETYPE USE_JSON_C USE_LIBZIP USE_MINIZIP USE_LZMA USE_PNG USE_SQLITE3 USE_ZLIB USE_FFMPEG
        USE_EPOXY USE_DISCORD_RPC ENABLE_SCRIPTING ENABLE_GDB_STUB ENABLE_DEBUGGERS BUILD_QT BUILD_SDL BUILD_GL BUILD_GLES2 BUILD_GLES3
        BUILD_LTO BUILD_SHARED M_CORE_GB)
    set(${off} OFF CACHE BOOL "" FORCE)
endforeach()
set(LIBMGBA_ONLY ON CACHE BOOL "" FORCE)
set(BUILD_STATIC ON CACHE BOOL "" FORCE)
add_subdirectory("${MGBA}" mgba)
get_target_property(defines mgba COMPILE_DEFINITIONS)
add_executable(console console.c)
# Also those that mGBA sets for its folder: without USE_PTHREADS its structures with a lock are smaller here than in the library.
get_directory_property(more DIRECTORY "${MGBA}" COMPILE_DEFINITIONS)
target_compile_definitions(console PRIVATE ${defines} ${more})
target_include_directories(console PRIVATE "${MGBA}/include")
target_link_libraries(console PRIVATE mgba)
