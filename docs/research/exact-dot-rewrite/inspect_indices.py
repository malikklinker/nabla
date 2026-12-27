"""Print the verified blocked kernel and index changes for manual inspection."""
from difflib import unified_diff
from subprocess import run

from pairs import BLOCKED, WITNESS, controls


def verified(kernel):
    ty = f"memref<{len(WITNESS[0])}xi32>"
    source = kernel.replace("memref<2xi32>", ty)
    run(["mlir-opt", "-o", "/dev/null"], input=source, text=True, check=True)
    # Keep the submitted SSA names. Reprinting renumbers unrelated operations.
    return source.splitlines(keepends=True)


def main():
    original = verified(BLOCKED)
    print("".join(original))
    for name, kernel, _ in controls():
        change = unified_diff(original, verified(kernel), "blocked", name, n=1)
        print("".join(change))


if __name__ == "__main__":
    main()
