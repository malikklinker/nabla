// Optional readback of short-circuit fixtures and bounded loops, LLVM 19.
#include "mlir/Analysis/CFGLoopInfo.h"
#include "mlir/Dialect/Arith/IR/Arith.h"
#include "mlir/Dialect/ControlFlow/IR/ControlFlowOps.h"
#include "mlir/Dialect/Func/IR/FuncOps.h"
#include "mlir/IR/BuiltinOps.h"
#include "mlir/Parser/Parser.h"
#include "llvm/ADT/DenseMap.h"
#include "llvm/ADT/DenseSet.h"
#include <cstdlib>
#include <functional>
#include <iostream>
#include <optional>

using namespace mlir;

// Independent successful-IO obligations from native.nbl and ordered.nbl.
// Keep the source separate from the candidate symbol (e.g. both vs eager).
struct Observation {
  std::string bytes;
  int64_t result;
};
struct Contract {
  StringRef source;
  Observation paths[2]; // zero, nonzero
};
const Contract contracts[] = {
    {"both", {{"", 0}, {"A", 0}}},
    {"either", {{"B", 0}, {"", 1}}},
    {"sequence", {{"B", 0}, {"AB", 0}}},
};

[[noreturn]] static void unsupported(StringRef why) {
  llvm::errs() << "outside experiment: " << why << "\n";
  std::exit(2);
}

// An absent integer denotes the original, arbitrary nonzero i64. Never
// approximate it by 1 when a call, comparison or return needs its bits.
using Scalar = std::optional<int64_t>;

struct State {
  Block *block = nullptr;
  SmallVector<unsigned> slots;

  void bind(Block *site, StringRef mapping) {
    block = site;
    SmallVector<StringRef> indices;
    mapping.split(indices, ',');
    if (indices.size() != site->getNumArguments())
      unsupported("state arity");
    llvm::DenseSet<unsigned> seen;
    for (StringRef field : indices) {
      unsigned index;
      if (field.getAsInteger(10, index) || index >= indices.size() ||
          !seen.insert(index).second ||
          !site->getArgument(index).getType().isSignlessInteger(64))
        unsupported("expected permutation of i64 state arguments");
      slots.push_back(index);
    }
  }

  void append(std::string &rows, ArrayRef<Scalar> incoming) const {
    for (unsigned index : slots)
      rows += std::to_string(*incoming[index]) + " ";
  }
};

struct Header : State {
  Block *initial = nullptr;
  Block *latch = nullptr;
  unsigned invocations = 0;
  unsigned iteration = 0;
  using State::bind;

  void bind(CFGLoop *loop, StringRef mapping) {
    Block *header = loop->getHeader();
    auto test = dyn_cast<cf::CondBranchOp>(header->getTerminator());
    initial = loop->getLoopPredecessor();
    latch = loop->getLoopLatch();
    if (!initial || !latch || !test || loop->getExitingBlock() != header ||
        !loop->contains(test.getTrueDest()) || loop->contains(test.getFalseDest()))
      unsupported("expected single-entry while with one backedge");
    bind(header, mapping);
  }
};

struct LoopTrace {
  Header outer, inner;
  State join;
  Block *decision = nullptr;
  Block *yes = nullptr;
  std::string rows;

  // Both straight-line arms must first converge at the same two-input
  // block inside the loop. Ignore intervening transfers of any width.
  void bindDiamond(CFGLoop *loop, StringRef slots, StringRef polarity) {
    auto test = cast<cf::CondBranchOp>(decision->getTerminator());
    if (!loop->contains(decision) || test.getTrueDest() == test.getFalseDest())
      unsupported("expected distinct arms in innermost loop");
    yes = polarity == "1" ? test.getTrueDest() : test.getFalseDest();
    auto converge = [&](Block *block) {
      llvm::DenseSet<Block *> seen;
      while (loop->contains(block) && block != loop->getHeader() &&
             block != decision && seen.insert(block).second) {
        if (!block->getSinglePredecessor())
          return block;
        auto br = dyn_cast<cf::BranchOp>(block->getTerminator());
        if (!br)
          break;
        block = br.getDest();
      }
      unsupported("expected a join before the backedge");
    };
    Block *merge = converge(test.getTrueDest());
    if (merge != converge(test.getFalseDest()) ||
        llvm::range_size(merge->getPredecessors()) != 2)
      unsupported("expected a single two-arm join");
    join.bind(merge, slots);
  }

  LoopTrace(func::FuncOp entry, StringRef mapping, bool nested, bool arms) {
    if (!entry || entry.isExternal())
      unsupported("missing entry");
    SmallVector<Block *> tests;
    for (Block &block : entry.getBody())
      if (isa<cf::CondBranchOp>(block.getTerminator()))
        tests.push_back(&block);
    if (!nested && !arms) {
      if (tests.size() > 1)
        unsupported("ambiguous loop header");
      if (tests.empty() || tests.front() == &entry.front())
        unsupported("missing loop header");
      outer.bind(tests.front(), mapping);
      return;
    }

    // Match by natural loop nesting, independent of printed labels, block
    // order, argument counts and the number of forwarding transfers.
    SmallVector<StringRef> maps;
    mapping.split(maps, '/');
    if (arms) {
      if ((maps.size() != 3 && maps.size() != 4) ||
          (maps.back() != "1" && maps.back() != "0"))
        unsupported("expected outer[/inner]/join/true-edge maps");
      nested = maps.size() == 4;
      if (tests.size() != (nested ? 3u : 2u))
        unsupported("expected one decision in addition to loop tests");
    } else if (tests.size() != 2 || maps.size() != 2) {
      unsupported("expected two loop tests and outer/inner maps");
    }
    DominanceInfo dom(entry);
    CFGLoopInfo loops(dom.getDomTree(&entry.getBody()));
    if (loops.getTopLevelLoops().size() != 1)
      unsupported("expected one outer loop");
    auto *loop = loops.getTopLevelLoops().front();
    if (nested && loop->getSubLoops().size() != 1)
      unsupported("expected one inner loop");
    outer.bind(loop, maps[0]);
    if (nested) {
      loop = loop->getSubLoops().front();
      inner.bind(loop, maps[1]);
    }
    if (!loop->isInnermost())
      unsupported("unexpected additional loop");
    if (arms) {
      for (Block *block : tests)
        if (block != outer.block && block != inner.block)
          decision = block;
      bindDiamond(loop, maps[maps.size() - 2], maps.back());
    }
  }

  void visit(Block *from, Block *dest, ArrayRef<Scalar> incoming) {
    if (from == decision)
      rows += dest == yes ? "3 1 " : "3 0 ";
    if (dest == join.block) {
      rows += "4 ";
      join.append(rows, incoming);
      return;
    }
    if (dest != outer.block && dest != inner.block)
      return;
    Header &h = dest == outer.block ? outer : inner;
    if (decision) {
      rows += dest == outer.block ? "1 " : "2 ";
    } else if (inner.block) {
      if (from == h.initial) {
        ++h.invocations;
        h.iteration = 0;
      } else if (from == h.latch && h.invocations) {
        ++h.iteration;
      } else {
        unsupported("unexpected loop entry");
      }
      rows += dest == outer.block ? "1 " : "2 ";
      rows += std::to_string(h.invocations - 1) + " " + std::to_string(h.iteration) + " ";
    }
    h.append(rows, incoming);
  }
};

struct Path {
  ModuleOp module;
  std::string bytes;
  unsigned budget; // operations across all calls on this path
  bool chain;
  LoopTrace *loop = nullptr; // Two concrete inputs and backedges.

  Scalar run(StringRef name, Scalar input, Scalar second = {}, bool helper = false) {
    unsigned arity = loop ? 2 : 1;
    auto fn = module.lookupSymbol<func::FuncOp>(name);
    if (!fn || fn.getNumArguments() != arity || fn.getNumResults() != 1 ||
        !fn.getArgumentTypes()[0].isSignlessInteger(64) ||
        (loop && !fn.getArgumentTypes()[1].isSignlessInteger(64)) ||
        !fn.getResultTypes()[0].isSignlessInteger(64) ||
        fn.getArgAttrsAttr() || fn.getResAttrsAttr() ||
        !fn->getDiscardableAttrDictionary().empty())
      unsupported("expected plain i64 function");
    // Block identity alone cannot distinguish a nested invocation.
    if (loop && helper && &fn.getBody() == loop->outer.block->getParent())
      unsupported("recursive loop entry");
    if (!loop && name == "n_put") {
      if (!fn.isExternal() || !fn.isPrivate() || !input)
        unsupported("expected external n_put with known byte");
      bytes.push_back(static_cast<unsigned char>(*input));
      return 0;
    }
    if (fn.isExternal())
      unsupported("unknown external call");

    // Verification supplies dominance, edge arity/types and call signatures.
    // Each invocation has its own bindings, even for repeated calls.
    llvm::DenseMap<Value, Scalar> values;
    values[fn.getArgument(0)] = input;
    if (loop)
      values[fn.getArgument(1)] = second;
    // All i1 values are concrete. Only an i64 can carry the unknown.
    auto read = [&](Value value) {
      auto it = values.find(value);
      if (it == values.end())
        unsupported("unbound SSA value");
      return it->second;
    };
    Block *block = &fn.front();
    llvm::DenseSet<Block *> seen;
    auto jump = [&](Block *dest, ValueRange args) {
      // A backedge assigns all block arguments simultaneously.
      SmallVector<Scalar> incoming;
      for (Value value : args)
        incoming.push_back(read(value));
      for (auto [arg, value] : llvm::zip_equal(dest->getArguments(), incoming))
        values[arg] = value;
      if (loop)
        loop->visit(block, dest, incoming);
      block = dest;
    };
    while ((loop && !helper) || seen.insert(block).second) {
      for (Operation &op : *block) {
        if (budget == 0)
          unsupported("path budget");
        --budget;
        if (!op.getDiscardableAttrDictionary().empty())
          unsupported("extra attributes");
        Scalar result;
        if (auto c = dyn_cast<arith::ConstantOp>(op)) {
          auto attr = dyn_cast<IntegerAttr>(c.getValue());
          if (c.getType().isSignlessInteger(1) && attr)
            result = attr.getValue().getZExtValue();
          else if (c.getType().isSignlessInteger(64) && attr)
            result = attr.getInt();
          else
            unsupported("expected i1 or i64 constant");
        } else if (loop && isa<arith::AddIOp, arith::SubIOp, arith::MulIOp>(op)) {
          // APInt truncates at 64 bits. Flags could produce poison instead.
          auto arithmetic = [&](auto binary, auto evaluate) {
            if (!binary.getType().isSignlessInteger(64) ||
                binary.getOverflowFlags() != arith::IntegerOverflowFlags::none)
              unsupported("expected wrapping i64 arithmetic");
            return evaluate(APInt(64, *read(binary.getLhs())),
                            APInt(64, *read(binary.getRhs()))).getSExtValue();
          };
          if (auto add = dyn_cast<arith::AddIOp>(op))
            result = arithmetic(add, std::plus<>());
          else if (auto sub = dyn_cast<arith::SubIOp>(op))
            result = arithmetic(sub, std::minus<>());
          else
            result = arithmetic(cast<arith::MulIOp>(op), std::multiplies<>());
        } else if (loop && isa<arith::CmpIOp>(op)) {
          auto cmp = cast<arith::CmpIOp>(op);
          if (!cmp.getLhs().getType().isSignlessInteger(64))
            unsupported("expected i64 comparison");
          result = arith::applyCmpPredicate(cmp.getPredicate(),
              APInt(64, *read(cmp.getLhs())), APInt(64, *read(cmp.getRhs())));
        } else if (auto cmp = dyn_cast<arith::CmpIOp>(op)) {
          using P = arith::CmpIPredicate;
          if ((cmp.getPredicate() != P::eq && cmp.getPredicate() != P::ne) ||
              read(cmp.getRhs()) != 0)
            unsupported("expected eq/ne against zero");
          // The only unknown is nonzero, so equality with zero is exact.
          bool zero = read(cmp.getLhs()) == 0;
          result = cmp.getPredicate() == P::eq ? zero : !zero;
        } else if (auto ext = dyn_cast<arith::ExtUIOp>(op)) {
          if (!ext.getIn().getType().isSignlessInteger(1) ||
              !ext.getType().isSignlessInteger(64))
            unsupported("expected i1 to i64");
          result = read(ext.getIn());
        } else if (auto both = dyn_cast<arith::AndIOp>(op)) {
          if (!both.getType().isSignlessInteger(1))
            unsupported("expected i1 AND");
          result = *read(both.getLhs()) & *read(both.getRhs());
        } else if (loop && isa<arith::OrIOp>(op)) {
          auto either = cast<arith::OrIOp>(op);
          if (!either.getType().isSignlessInteger(1))
            unsupported("expected i1 OR");
          result = *read(either.getLhs()) | *read(either.getRhs());
        } else if (auto call = dyn_cast<func::CallOp>(op)) {
          if (helper || call.getNumOperands() != arity || call.getNumResults() != 1)
            unsupported("call arity");
          if (chain && call.getCallee() != "n_put")
            unsupported("only n_put in generated chains");
          if (loop)
            result = run(call.getCallee(), read(call.getOperand(0)),
                         read(call.getOperand(1)), true);
          else
            result = run(call.getCallee(), read(call.getOperand(0)));
        } else if (auto br = dyn_cast<cf::CondBranchOp>(op)) {
          if (*read(br.getCondition()))
            jump(br.getTrueDest(), br.getTrueDestOperands());
          else
            jump(br.getFalseDest(), br.getFalseDestOperands());
          break;
        } else if (auto br = dyn_cast<cf::BranchOp>(op)) {
          jump(br.getDest(), br.getDestOperands());
          break;
        } else if (auto ret = dyn_cast<func::ReturnOp>(op)) {
          return read(ret.getOperand(0));
        } else {
          unsupported(op.getName().getStringRef());
        }
        values[op.getResult(0)] = result;
      }
    }
    unsupported("revisited block");
  }
};

int main(int argc, char **argv) {
  if (argc != 4) {
    llvm::errs() << "usage: validate FILE (SOURCE|--observe|--loop|--header=INDICES|--nested=OUTER/INNER|--arms=OUTER[/INNER]/JOIN/TRUE) ENTRY\n";
    return 2;
  }
  StringRef mapping(argv[2]);
  bool nested = mapping.consume_front("--nested=");
  bool arms = !nested && mapping.consume_front("--arms=");
  bool loop = nested || arms || mapping.consume_front("--header=");
  if (StringRef(argv[2]) == "--loop") {
    mapping = "0,1";
    loop = true;
  }
  bool observe = StringRef(argv[2]) == "--observe";
  auto contract = llvm::find_if(contracts, [&](const Contract &c) {
    return c.source == argv[2];
  });
  if (!loop && !observe && contract == std::end(contracts))
    unsupported("unknown source");

  MLIRContext context;
  context.loadDialect<arith::ArithDialect, cf::ControlFlowDialect,
                      func::FuncDialect>();
  auto module = parseSourceFile<ModuleOp>(argv[1], &context); // verifies on parse
  if (!module)
    return 2;
  if (!module->getOperation()->getDiscardableAttrDictionary().empty())
    unsupported("module attributes");

  if (loop) {
    LoopTrace trace(module->lookupSymbol<func::FuncOp>(argv[3]), mapping, nested, arms);
    int64_t x, y;
    while (std::cin >> std::ws && !std::cin.eof()) {
      if (!(std::cin >> x >> y))
        unsupported("expected signed input pair");
      // Bound even a corrupted cycle. Only the entry can call helpers.
      trace.outer.invocations = trace.inner.invocations = 0;
      Path path{*module, {}, (nested || arms) ? 8192u : 1024u, false, &trace};
      auto result = path.run(argv[3], x, y);
      trace.rows += std::to_string(*result) + "\n";
    }
    llvm::outs() << trace.rows;
    return 0;
  }

  bool mismatch = false;
  for (unsigned i : {0, 1}) {
    // Initial zero and return, then at most five operations per step
    // (compare, branch, constant, call, jump). No helper recursion here.
    Path path{*module, {}, observe ? 2u + 5 * 255 : 64u, observe};
    Scalar result = path.run(argv[3], i ? std::nullopt : Scalar(0));
    if (!result)
      unsupported("input-dependent return bits");
    if (observe) {
      // One field per byte, then the full signed result, even for silent paths.
      for (unsigned char byte : path.bytes)
        llvm::outs() << unsigned(byte) << ' ';
      llvm::outs() << *result << '\n';
      continue;
    }
    llvm::outs() << (i ? "nonzero" : "zero") << " \"";
    llvm::outs().write_escaped(path.bytes) << "\" " << *result << "\n";
    const auto &expected = contract->paths[i];
    mismatch |= path.bytes != expected.bytes || *result != expected.result;
  }
  if (!observe)
    llvm::outs() << (mismatch ? "mismatch\n" : "match\n");
  return mismatch ? 1 : 0;
}
