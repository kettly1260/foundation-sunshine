# windows specific dependencies

# Make sure MinHook is installed
if(CMAKE_SYSTEM_PROCESSOR MATCHES "^(ARM64|aarch64)$")
    # For Windows ARM64, use the minhook-detours compatibility shim.
    include(FetchContent)
    FetchContent_Declare(minhook-detours
            URL https://github.com/m417z/minhook-detours/releases/download/v1.0.6/minhook-detours-1.0.6.zip
            URL_HASH SHA256=E719959D824511E27395A82AEDA994CAAD53A67EE5894BA5FC2F4BF1FA41E38E)
    FetchContent_MakeAvailable(minhook-detours)
    add_library(minhook::minhook SHARED IMPORTED GLOBAL)
    set_target_properties(minhook::minhook PROPERTIES
            IMPORTED_LOCATION "${minhook-detours_SOURCE_DIR}/Release/minhook-detours.ARM64.Release.dll"
            IMPORTED_IMPLIB "${minhook-detours_SOURCE_DIR}/Release/minhook-detours.ARM64.Release.lib"
            INTERFACE_INCLUDE_DIRECTORIES "${minhook-detours_SOURCE_DIR}/src")
else()
    find_library(MINHOOK_LIBRARY libMinHook.a REQUIRED)
    find_path(MINHOOK_INCLUDE_DIR MinHook.h PATH_SUFFIXES include REQUIRED)

    add_library(minhook::minhook STATIC IMPORTED)
    set_property(TARGET minhook::minhook PROPERTY IMPORTED_LOCATION ${MINHOOK_LIBRARY})
    target_include_directories(minhook::minhook INTERFACE ${MINHOOK_INCLUDE_DIR})
endif()

include("${CMAKE_MODULE_PATH}/dependencies/Pyrowave_Sunshine.cmake")
