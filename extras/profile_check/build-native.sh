#!/bin/sh
# macOS build, Zig 0.13.0. No external redistributable needed on Windows.
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
export ZIG_GLOBAL_CACHE_DIR="${ZIG_GLOBAL_CACHE_DIR:-$tmp/cache}"
export ZIG_LOCAL_CACHE_DIR="${ZIG_LOCAL_CACHE_DIR:-$tmp/local}"
zig="${ZIG:-zig}"
"$zig" build-exe -target x86-windows-gnu -O ReleaseSmall -lc -luser32 -lcomdlg32 -lgdi32 -lshell32 --subsystem windows -femit-bin="$tmp/check.exe" sid4_check.c
"$zig" cc -target x86-windows-gnu -DSID4_NATIVE_ENTRY -Oz -Wall -Wextra -Werror -std=c11 -c sid4_check.c -o "$tmp/check.obj"
printf '%s\n' 'LIBRARY msvcrt.dll' EXPORTS memcpy memset strchr strcmp strncmp wcschr wcslen > "$tmp/crt.def"
"$zig" dlltool -m i386 -d "$tmp/crt.def" -l "$tmp/crt.lib"
for name in kernel32 user32 comdlg32 gdi32 shell32; do
    lib=$(find "$ZIG_GLOBAL_CACHE_DIR/o" -name "$name.lib" -print -quit)
    cp "$lib" "$tmp/$name.lib"
done
"$zig" lld-link /machine:x86 /subsystem:windows,6.01 /dynamicbase /nxcompat /entry:start /nodefaultlib /out:SID4_Check.exe "$tmp/check.obj" "$tmp"/*.lib
