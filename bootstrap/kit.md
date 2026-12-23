# Standalone Nabla bootstrap

On Linux with GCC, a POSIX shell and standard utilities, run these commands in this directory.

    sh rebuild.sh --verify
    echo 'fn main() -> i64 { return 0; }' | ./nablac > example.c
    cc -std=gnu11 -fwrapv -include runtime.h example.c -o example
    ./example
    echo 'fn main() -> i64 := 42;' | ./nabla-ir

The trusted seed is compiler.c plus runtime.h. Verification checks that the seed
regenerates itself from compiler.nbl, two successive generations agree on C,
and both generate identical C for the experimental scalar IR tool.
Rebuilding replaces the local executables `nablac` and `nabla-ir`. If either
name refers to a directory, the rebuild stops before installing either tool.

After editing compiler.nbl, run `sh rebuild.sh` to allow a new fixed point.
The original compiler.c stays unchanged. Both Nabla inputs are expanded
snapshots with shared code duplicated and form-feed file boundaries. Make
lasting changes in the modular checkout and export again to keep them in sync.
The tools read expanded source on stdin. Use the checkout for imports and
source-mapped diagnostics. Only compile trusted programs.
