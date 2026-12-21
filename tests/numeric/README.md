Run `./nabla test` from the repository root with Python 3.6+ available.
The generator pairs boundary values and mixed bit patterns for addition,
subtraction, multiplication, precedence, grouping and left association.
Python computes each expression exactly. Reducing once modulo 2^64 is
equivalent to reducing after every addition, subtraction and multiplication.

Each compiled program prints the expression and all 64 result bits. This
avoids truncation to the exit status. The bit printer itself relies on
signed comparison and wrapping addition, so failures across many expressions
can also indicate a problem in those operations.
