"""Run from the repository root. Uses the pinned two-generation native build."""
from dataclasses import dataclass, field
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
MIN, MAX = -(2**63), 2**63 - 1


@dataclass(eq=False)
class State:
    capacity: int = 0
    items: list = field(default_factory=list)
    pin: object = None


@dataclass(eq=False)
class View:
    state: State
    start: int
    count: int
    pinned: bool = False


def model(budget, program):
    # Use replacement lists and Python object identity, no word encoding,
    # revision numbers, signed pin serials or copies of unused capacity.
    a, b = State(), State()
    saved = a
    view = pin = prior = View(a, 0, 0)
    remaining = budget

    def step(op, *args):
        nonlocal a, b, saved, view, pin, prior, remaining
        if op == 'E':
            target, n, fill = args
            cap = max(target, a.capacity)
            if not (0 <= target*8 <= MAX and 0 <= n*8 <= MAX):
                return 'I'
            if n > cap:
                return 'F'
            if (cap, n) != (a.capacity, len(a.items)):
                if a.pin:
                    return 'P'
                cost = 8 * cap if cap != a.capacity else 0
                if cost > remaining:
                    return 'F'
                remaining -= cost
                a = State(cap, a.items[:n] + [fill] * (n - len(a.items)))
        elif op in ('A', 'W'):
            state = saved if op == 'A' else a
            i, value = args
            if state not in (a, b):
                return 'S'
            if not 0 <= i < len(state.items):
                return 'B'
            state.items[i] = value
            return '0'
        elif op in ('V', 'P'):
            start, count = args
            if not 0 <= start <= start + count <= len(a.items):
                return 'B'
            if op == 'V':
                view = View(a, start, count)
            elif a.pin:
                return 'P'
            else:
                pin = a.pin = View(a, start, count, True)
        elif op in ('L', 'T', 'R'):
            v = {'L': pin, 'T': view, 'R': prior}[op]
            if v.state not in (a, b) or (v.pinned and v.state.pin is not v):
                return 'S'
            i, = args
            return str(v.state.items[v.start+i]) if 0 <= i < v.count else 'B'
        elif op in ('O', 'D'):
            if op == 'D':
                prior = pin
            if prior.state.pin is not prior:
                return 'S'
            prior.state.pin = None
            return '0'
        elif op == 'C':
            saved = a
        elif op == 'S':
            a, b = b, a
        else:
            raise ValueError(op)
        return ''

    for op, *args in program:
        result = step(op, *args)
        row = [op + ('abc' if op == 'E' else '') + result, 40 + budget - remaining]
        for state in (a, b):
            row.extend([state.capacity, len(state.items), *state.items])
        yield ' '.join(map(str, row)) + '\n'


def programs():
    init = [('E', 3, 2, MIN), ('W', 1, MAX), ('C',), ('V', 1, 1)]
    # Pin or track the same range across an edit. Repeat after an explicit end.
    for target, n in [(0, 1), (0, 3), (3, 2), (4, 2), (4, 4), (4, 1), (0, 4)]:
        for budget in [55, 56]:
            edit = ('E', target, n, -7)
            yield budget, init + [edit, ('T', 0), ('A', 0, 12), ('V', 1, 1), ('T', 0)]
            yield budget, init + [('P', 1, 1), edit, ('L', 0), ('D',), ('L', 0),
                                  ('T', 0), edit, ('T', 0), ('V', 1, 1), ('T', 0)]
    yield 24, init + [('P', 0, 2), ('P', 1, 1), ('A', 1, -13), ('T', 0), ('L', 1),
                      ('D',), ('P', 0, 2), ('R', 0), ('O',), ('E', 0, 0, 0), ('D',),
                      ('E', 0, 0, 0), ('E', 0, 2, 12), ('T', 0), ('A', -1, 2)]
    yield 0, [('E', 0, 0, 7), ('V', 0, 0), ('T', 0), ('P', 0, 0),
              ('E', 1, 1, 1), ('D',), ('E', 1, 1, 1), ('T', 0)]
    # Fail a five-word reserve, write via the original descriptor, then
    # spend the entire remaining budget on a smaller successful retry.
    yield 48, [('E', 2, 2, -1), ('C',), ('V', 0, 2), ('E', 5, 2, 0),
               ('T', 0), ('A', 0, 8), ('T', 0), ('E', 4, 2, 0), ('T', 0),
               ('A', 0, 9), ('E', 0, 4, 23), ('V', 0, 4), ('T', 0), ('T', 3)]
    yield 48, init + [('E', 4, 4, 1), ('T', 0), ('A', 0, MAX), ('S',), ('E', 3, 3, MIN),
                      ('T', 0), ('A', 1, 0), ('T', 0), ('S',), ('E', 0, 3, MIN)]
    for x in [MIN, -1, 0, 1, 2, 3, 4, 2**60-1, 2**60, 2**61, MAX]:
        yield 64, init + [('V', x, 0), ('V', 0, x), ('T', x), ('W', x, 0),
                          ('E', x, 2, MAX), ('E', 0, x, MIN), ('T', 0)]
    # Distinct prefixes make copy direction and fill boundaries observable.
    for length in range(6):
        for budget in (63, 64):
            yield budget, [('E', 3, 3, 8), ('W', 0, MIN), ('W', 2, MAX),
                           ('E', 5, length, -3), ('E', 0, 5, 1)]


def word(n):
    return n.to_bytes(8, 'big', signed=True)


def replay(exe, budget, program, expected=None):
    data = word(budget) + b''.join(op.encode() + b''.join(map(word, args))
                                    for op, *args in program)
    if expected is None:
        expected = ''.join(model(budget, program))
    compare(exe, data, expected, (budget, program))


def compare(exe, data, expected, label):
    result = subprocess.run([exe], input=data, capture_output=True, timeout=10)
    if result.returncode or result.stderr or result.stdout != expected.encode():
        raise AssertionError((exe, label, result.returncode, result.stderr, result.stdout, expected))


def samples(exe):
    count = 0
    for budget, reserve, chunk, data in product(
            [0, 3, 5, 6, 10, 16], [0, 2, 3], [0, 1, 2, 4],
            [b'', bytes(3), bytes([1, 0, 2, 3]), bytes([255, 0, 1, 0, 127, 128, 2])]):
        kept = [x for x in data if x]
        extra = max(0, len(kept) - reserve)
        expected = 'full\n'
        if chunk or not extra:
            steps = (extra + chunk - 1) // chunk if extra else 0
            cost = (steps + 1)*reserve + chunk*steps*(steps+1)//2
            if cost <= budget:
                expected = f'{len(kept)} {reserve + steps*chunk} {sum(x*x for x in kept)}\n'
        raw = bytes([budget, reserve, chunk]) + data
        compare(exe, raw, expected, raw)
        count += 1
    return count


def check_types(work, compiler):
    for expr, code in [('fixed_length(s)', 'E020'), ('window_length(v)', 'E020'),
                       ('bytes_resize(s, 0)', 'E020'), ('s.data', 'E113'), ('v.view', 'E113')]:
        bad = work / 'bad.nbl'
        bad.write_text(f'use series;\nfn bad(s: Series, v: Lens) -> i64 := {expr};\nfn main() -> i64 := 0;')
        result = subprocess.run([sys.executable, 'tools/modules.py', '--check', compiler, bad],
                                capture_output=True, text=True, timeout=10)
        if result.returncode != 1 or f'error[{code}]' not in result.stderr:
            raise AssertionError((expr, result.stderr))


def controls(work, compiler):
    # With equal arguments or equal series contents, only the effect order
    # or the identity of the blocked series distinguishes these valid edits.
    setup = [('E', 2, 2, 2), ('S',), ('E', 2, 2, 2), ('P', 0, 2), ('L', 1)]
    program = setup + [('E', 0, 1, 1)]
    normal = ''.join(model(32, program))
    replay(Path(str(compiler) + '.probe'), 32, program)
    # After equal setup, redirecting the pin leaves the selected series
    # free, equivalent here to swapping just before the final edit.
    swapped = list(model(32, setup + [('S',), program[-1]]))
    source = (HERE / 'probe.nbl').read_text()
    for old, new, expected in [
        ('mark(97, operand()), mark(98, operand())', 'mark(98, operand()), mark(97, operand())',
         normal.replace('abc', 'bac')),
        ('series_pin(a,', 'series_pin(b,', ''.join(swapped[:-2] + swapped[-1:])),
    ]:
        if source.count(old) != 1 or expected == normal:
            raise AssertionError(old)
        edit = work / 'edit.nbl'
        edit.write_text(source.replace(old, new))
        obj = work / 'edit.c'
        with obj.open('wb') as out:
            subprocess.run([sys.executable, 'tools/modules.py', '--compile', compiler, edit],
                           stdout=out, check=True)
        exe = work / 'edit'
        subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-fwrapv', '-O1',
                        '-include', 'bootstrap/runtime.h', obj, '-o', exe], check=True)
        replay(exe, 32, program, expected)


def check(work):
    shutil.copy(HERE.parent / 'fixed-view' / 'words.nbl', work)
    for name in ['series', 'native', 'probe']:
        shutil.copy(HERE / f'{name}.nbl', work)
    subprocess.run(['bash', HERE.parent / 'scalar-mlir' / 'first.sh', work, 'statements'], check=True)
    for name in ['native', 'probe']:
        if (work / f'first.{name}.c').read_bytes() != (work / f'second.{name}.c').read_bytes():
            raise AssertionError(f'generations disagree on {name}')
    cases = list(programs())
    for gen in ['first', 'second']:
        for budget, program in cases:
            replay(work / f'{gen}.probe', budget, program)
        count = samples(work / f'{gen}.native')
        check_types(work, work / gen)
        controls(work, work / gen)
        print(f'{gen}: {count} sample streams, {len(cases)} sequences, 5 rejections, 2 controls matched')


if __name__ == '__main__':
    with TemporaryDirectory() as directory:
        check(Path(directory))
