# Pilot proposal — exact integer dot product

This experiment uses concrete dimensions inferred from literals. It does not decide the final syntax, type system or backend.

The mathematical operation takes two vectors of the same length N and returns the sum of pairwise products. Each input element is a signed 32-bit integer. N ranges from 0 through 16. The empty sum is zero.

Build dot.cpp as a standalone executable. Pass two command-line arguments, each a comma-separated list. An empty argument represents an empty vector. A nonempty element consists of an optional minus sign followed by one or more ASCII decimal digits. Leading zeros are decimal. Reject whitespace, plus signs, empty elements, trailing junk and out-of-range values.

1. Validate arity, syntax, element range and length limits first. Any violation prints "invalid input" followed by a newline to stderr and exits 2.
2. Infer both lengths. Unequal lengths print "shape mismatch" followed by a newline to stderr and exit 3. No arithmetic on elements may occur before this check succeeds.
3. Accumulate exact products in index order. Print the exact sum in canonical decimal with a newline to stdout and exit 0.

Leave the other stream empty in each case. For this pilot use the GCC or Clang signed __int128 extension. Widen before multiplying. Each absolute product is at most 2^62, so every partial sum has magnitude at most 2^66. This bound is specific to the pilot.
