// Optional LLVM 19 readback for the single, uninstrumented @blocked fixture.
#include "mlir/Dialect/Arith/IR/Arith.h"
#include "mlir/Dialect/Func/IR/FuncOps.h"
#include "mlir/Dialect/MemRef/IR/MemRef.h"
#include "mlir/Dialect/SCF/IR/SCF.h"
#include "mlir/IR/BuiltinOps.h"
#include "mlir/Parser/Parser.h"
#include <cstdlib>

using namespace mlir;

static void require(bool ok, StringRef shape) {
  if (!ok) {
    llvm::errs() << "unsupported: " << shape << "\n";
    std::exit(2);
  }
}

// Consume the whole body in order, including its terminator. Never search
// for a plausible operation in a different region or skip intervening code.
struct Body {
  Block::iterator pos, end;
  explicit Body(Block &block) : pos(block.begin()), end(block.end()) {}

  template <class Op> Op take() {
    require(pos != end && isa<Op>(*pos), Op::getOperationName());
    return cast<Op>(*pos++);
  }

  Value constant(Type type, int64_t n) {
    auto op = take<arith::ConstantOp>();
    require(op.getType() == type && op.getValue() == IntegerAttr::get(type, n),
            "constant");
    return op;
  }

  scf::ForOp loop(Value start, Value end, Value step) {
    auto op = take<scf::ForOp>();
    require(op.getLowerBound() == start && op.getUpperBound() == end &&
                op.getStep() == step && op.getNumResults() == 1 &&
                op.getResult(0).getType().isSignlessInteger(128),
            "loop bounds or carried type");
    return op;
  }

  Value load(Value buffer, Value index) {
    auto op = take<memref::LoadOp>();
    require(op.getMemRef() == buffer && op.getIndices().front() == index &&
                !op.getNontemporal(),
            "load");
    return op;
  }
};

static bool pair(Value a, Value b, Value x, Value y) {
  return (a == x && b == y) || (a == y && b == x);
}

int main(int argc, char **argv) {
  require(argc == 2, "usage: readback FILE");
  MLIRContext context;
  context.loadDialect<arith::ArithDialect, func::FuncDialect,
                      memref::MemRefDialect, scf::SCFDialect>();
  auto module = parseSourceFile<ModuleOp>(argv[1], &context); // verifies
  if (!module)
    return 3;
  module->walk([](Operation *op) {
    require(op->getDiscardableAttrDictionary().empty(), "extra attributes");
  });
  auto fn = module->lookupSymbol<func::FuncOp>("blocked");
  require(llvm::hasSingleElement(*module->getBody()) && fn &&
              llvm::hasSingleElement(fn.getBody()) && fn.getNumArguments() == 2 &&
              !fn.getArgAttrsAttr() && !fn.getResAttrsAttr() &&
              fn.getNumResults() == 1 && fn.getResultTypes()[0].isSignlessInteger(128),
          "single @blocked function");
  auto a = fn.getArgument(0), b = fn.getArgument(1);
  auto type = dyn_cast<MemRefType>(a.getType());
  require(type && type == b.getType() && type.getRank() == 1 &&
              type.hasStaticShape() && type.getDimSize(0) <= 16 &&
              type.getElementType().isSignlessInteger(32) &&
              type.getLayout().isIdentity() && !type.getMemorySpace(),
          "pilot buffers");

  Body entry(fn.front());
  Type index = IndexType::get(&context);
  Value start = entry.constant(index, 0);
  Value one = entry.constant(index, 1);
  Value four = entry.constant(index, 4);
  auto n = entry.take<memref::DimOp>();
  require(n.getSource() == a && n.getIndex() == start, "extent");
  Value zero = entry.constant(IntegerType::get(&context, 128), 0);
  auto outer = entry.loop(start, n, four);
  require(outer.getInitArgs().front() == zero, "outer init");
  auto ret = entry.take<func::ReturnOp>();

  Body block(*outer.getBody());
  Value base = outer.getInductionVar();
  auto limit = block.take<arith::AddIOp>();
  auto end = block.take<arith::MinUIOp>();
  require(pair(limit.getLhs(), limit.getRhs(), base, four) &&
              pair(end.getLhs(), end.getRhs(), limit, n),
          "clipped block end");
  auto inner = block.loop(base, end, one);
  auto combine = block.take<arith::AddIOp>();
  auto finish = block.take<scf::YieldOp>();

  Body term(*inner.getBody());
  Value i = inner.getInductionVar();
  Value x = term.load(a, i), y = term.load(b, i);
  auto left = term.take<arith::ExtSIOp>();
  auto right = term.take<arith::ExtSIOp>();
  auto product = term.take<arith::MulIOp>();
  auto update = term.take<arith::AddIOp>();
  auto yield = term.take<scf::YieldOp>();
  for (Value v : ValueRange{left, right, product, update, combine})
    require(v.getType() == zero.getType(), "i128 arithmetic");
  for (auto flags : {limit.getOverflowFlags(), product.getOverflowFlags(),
                     update.getOverflowFlags(), combine.getOverflowFlags()})
    require(flags == arith::IntegerOverflowFlags::none, "overflow flags");

  // Report structural differences only after recognizing the entire shape.
  auto edge = [](bool matches, StringRef name) {
    if (!matches) {
      llvm::outs() << "different edge: " << name << "\n";
      std::exit(1);
    }
  };
  Value local = inner.getRegionIterArgs().front();
  Value acc = outer.getRegionIterArgs().front();
  edge(inner.getInitArgs().front() == zero, "inner init");
  edge(pair(left.getIn(), right.getIn(), x, y), "extensions");
  edge(pair(product.getLhs(), product.getRhs(), left, right), "multiply");
  edge(pair(update.getLhs(), update.getRhs(), local, product), "inner update");
  edge(yield.getOperand(0) == update, "inner yield");
  edge(pair(combine.getLhs(), combine.getRhs(), acc, inner.getResult(0)),
       "combine");
  edge(finish.getOperand(0) == combine, "outer yield");
  edge(ret.getOperand(0) == outer.getResult(0), "return");
  llvm::outs() << "match\n";
}
