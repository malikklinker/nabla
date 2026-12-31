"""Private parser event bridge for the bounded statement experiment."""
from dataclasses import dataclass
import os
import shutil
import subprocess

from check import HERE, ROOT


def prepare_probe(tmp, *, words=False):
    # Instrument Nabla source, never generated C. Fail on missing/ambiguous
    # anchors instead of falling back to parsing tokens or generated output.
    shutil.copytree(ROOT / "compiler", tmp / "compiler")

    def before(module, anchor, hook):
        path = tmp / "compiler" / (module + ".nbl")
        text = path.read_text()
        if text.count(anchor) != 1:
            raise ValueError(f"check parser event site in {module}: {anchor}")
        path.write_text(text.replace(anchor, hook + "\n" + anchor))

    (tmp / "probe.nbl").write_text("""use compiler.program;
fn main() -> i64 {
    stage(1);
    return compile_program(Backend.Native);
}
""")
    before("program", "let constant = starts", '''
        if (!starts("fn") || word(at(2))) { fail("expected only functions"); }''')
    before("program", "let formal = type_parameter", '''
    if (at(0) == 60) { fail("expected concrete function"); }''')
    before("templates", "begin_body(symbols,result);", '''
    if (at(0) != 123) { fail("expected block"); }
    stage(0); emit("fn"); event_binding(symbols,slot);''')
    before("templates", "emit_name(symbols,arg);",
           'stage(0); emit("param"); event_binding(symbols,arg);')
    before("expressions", "left = node(tree,ExprVariable,start,end);", '''
        stage(0); emit("resolve "); decimal(start); put(32);
        decimal(symbol_start(symbols,slot)); put(10); stage(1);''')
    before("lower", "fn lower(", (HERE / "events.nbl").read_text())
    hook = "event_node(tree,entry);"
    if words:
        # slot zero means resolve() chose a runtime intrinsic. Record its
        # checked callee span separately from the extent of the whole call.
        before("expressions", "left = node(tree,ExprCall,start,0);",
               'if (slot) { fail("expected storage intrinsic"); }')
        hook = """if (entry.tag == ExprCall) {
            if (entry.result || entry.extra) { fail("expected plain i64 call"); }
            stage(0); emit("call"); event_fields(entry.start,entry.end,entry.payload);
        } else { event_node(tree,entry); }"""
        before("statements", "let ignored = expression(",
               'stage(0); emit("discard"); event_fields(start,start,0);')
    before("lower", "let tag = entry.tag;", hook)

    # A simple statement must claim its own expression. Even an empty
    # unsupported statement (e.g. a zero-argument defer) cannot disappear.
    before("statements", "if (simple_statement(", '''
        stage(0); emit("simple"); event_fields(cursor(),cursor(),0);''')
    before("statements", "emit_name(symbols,slot);", '''
        stage(0); if (immutable) { emit("let"); } else { emit("var"); }
        event_fields(symbol_start(symbols,slot),symbol_end(symbols,slot),0);''')
    before("statements", "if (native) { name(); }", '''
        stage(0); emit("set"); event_fields(cursor(),after_name(),symbol_start(symbols,slot));''')
    before("statements", "let returned = match output",
           'stage(0); emit("return"); event_fields(cursor(),cursor(),0);')
    before("statements", "begin_region(symbols,tree,result);", 'fail("unsupported region");')
    before("statements", "if (loop) {\n                    enter_loop", '''
        stage(0);
        if (loop) { emit("while"); event_fields(cursor(),cursor() + 5,0); }
        else { emit("if"); event_fields(cursor(),cursor() + 2,0); }''')
    before("statements", 'emit("else ");',
           'stage(0); emit("else"); event_fields(cursor(),cursor(),depth);')
    before("statements", "if (!exits_all && !depth)", '''
        stage(0); emit("end"); event_fields(cursor(),cursor() + 1,depth);''')


@dataclass(frozen=True)
class Expr:
    op: str
    start: int
    end: int
    value: int
    children: tuple = ()


@dataclass(frozen=True)
class Statement:
    kind: str
    start: int
    target: int
    rhs: Expr


@dataclass(frozen=True)
class Branch:
    start: int
    test: Expr
    yes: tuple[Statement, ...]
    no: tuple[Statement, ...] | None


@dataclass(frozen=True)
class Loop:
    start: int
    test: Expr
    body: tuple["Statement | Branch | Loop", ...]


@dataclass(frozen=True)
class Function:
    name: str
    start: int
    params: tuple[int, ...]
    before: tuple[Statement, ...]
    loop: Loop
    after: tuple[Statement, ...]
    return_start: int
    result: Expr


PREDICATES = {"==": "eq", "!=": "ne", "<": "slt", "<=": "sle", ">": "sgt", ">=": "sge"}
ARITHMETIC = {"+": "addi", "-": "subi", "*": "muli"}


def capture(probe, source, *, words=False):
    process = subprocess.run([probe], input=source, capture_output=True,
                             env=dict(os.environ, NABLA_LIBRARY="1"))
    if process.returncode == 1:
        raise ValueError(process.stderr.decode(errors="replace").rstrip())
    process.check_returncode()
    # Copy facts by value. Neither tree offsets nor symbol slots survive
    # their next reset. Declaration offsets identify bindings in this input.
    events = []
    resolved = {}
    for line in process.stdout.decode("ascii").splitlines():
        kind, *args = line.split()
        if kind == "resolve":
            use, declaration = map(int, args)
            resolved[use] = declaration
        else:
            start, end, value = map(int, args)
            events.append((kind, start, end, value))
    events.reverse()

    def take(*kinds):
        if not events or events[-1][0] not in kinds:
            raise ValueError(f"expected {kinds}, found {events[-1:]}")
        return events.pop()

    calls = {"bytes_new": 1, "load64": 2, "store64": 3} if words else {}

    def expr():
        op, start, end, value = take("group", "read", "literal", "call", *ARITHMETIC, *PREDICATES)
        if op == "call":
            name = source[start:value].decode("ascii")
            if name not in calls:
                raise ValueError(f"unsupported call {name} at byte {start}")
            return Expr(name, start, end, value, tuple(expr() for _ in range(calls[name])))
        if op == "group":
            return expr()
        if op == "read":
            value = resolved[start]
        children = () if op in ("read", "literal") else (expr(), expr())
        return Expr(op, start, end, value, children)

    def block(depth, arm=False):
        statements = []
        result = None
        has_control = False
        while events and events[-1][0] != "end":
            if result:
                raise ValueError("expected only a final return")
            kind, start, _, _ = take("simple", "while", "if")
            # At most one structured statement per block. A diamond
            # belongs to the innermost loop and both arms fall through.
            if kind == "if":
                if not depth or arm or has_control:
                    raise ValueError("expected one if in the innermost loop")
                test = expr()
                yes, _ = block(depth + 1, arm=True)
                no = None
                if events and events[-1][0] == "else":
                    take("else")
                    no, _ = block(depth + 1, arm=True)
                statements.append(Branch(start, test, yes, no))
                has_control = True
                continue
            if kind == "while":
                if depth == 2 or arm or has_control:
                    raise ValueError("expected one outer and at most one inner loop")
                test = expr()
                body, _ = block(depth + 1)
                loop = Loop(start, test, body)
                check_bound(loop, statements)
                statements.append(loop)
                has_control = True
                continue
            kind, lhs, _, ref = take("var", "let", "set", "return", "discard")
            if kind == "return":
                if depth:
                    raise ValueError("return inside loop")
                result = start, expr()
            else:
                target = ref if kind == "set" else lhs
                statements.append(Statement(kind, start, target, expr()))
        if take("end")[3] != depth:
            raise ValueError("unexpected block depth")
        return tuple(statements), result

    functions = []
    while events:
        _, start, end, _ = take("fn")
        name = source[start:end].decode("ascii")
        params = []
        while events and events[-1][0] == "param":
            params.append(take("param")[1])
        if len(params) not in ((5, 9) if words else (2,)):
            raise ValueError(f"{name}: unexpected parameter count {len(params)}")
        statements, result = block(0)
        index = next((i for i, s in enumerate(statements) if isinstance(s, Loop)), None)
        if index is None or not result:
            raise ValueError("expected a loop and a final return")
        functions.append(Function(name, start, tuple(params), statements[:index], statements[index],
                                  statements[index + 1:], *result))
    if not functions:
        raise ValueError("expected functions")
    return tuple(functions)


def check_bound(loop, before):
    # Only the counter is constrained. Check the reaching initialization
    # and the unique write in the body, regardless of statement position.
    def pair(node, op, low, high):
        if node.op == op:
            left, right = node.children
            if left.op == "read" and right.op == "literal" and low <= right.value <= high:
                return left.value
        raise ValueError(f"expected bounded counter {op} at byte {node.start}")

    counter = pair(loop.test, ">", 0, 16)
    init = next((s.rhs for s in reversed(before) if s.target == counter), None)
    if not init or init.op != "*":
        raise ValueError("missing counter guard")
    seed, guard = init.children
    if seed.op != "read" or pair(guard, "<", 1, 17) != seed.value:
        raise ValueError("inconsistent counter guard")
    # The decrement must execute once per iteration, never in a child
    # that might run zero or many times. Reject all child writes too.
    def assigns(statement):
        if isinstance(statement, Branch):
            return any(assigns(s) for s in statement.yes + (statement.no or ()))
        if isinstance(statement, Loop):
            return any(assigns(s) for s in statement.body)
        return statement.target == counter

    writes = []
    for statement in loop.body:
        if not assigns(statement):
            continue
        if isinstance(statement, Loop):
            raise ValueError("inner write to outer counter")
        if isinstance(statement, Branch):
            raise ValueError("conditional write to loop counter")
        writes.append(statement.rhs)
    if len(writes) != 1 or pair(writes[0], "-", 1, 16) != counter:
        raise ValueError("expected one counter decrement")
