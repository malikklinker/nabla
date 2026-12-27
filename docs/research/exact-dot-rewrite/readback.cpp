// Optional LLVM 19 readback for the single, uninstrumented @blocked fixture.
#include "readback.h"
#include "mlir/Parser/Parser.h"
#include <cstdlib>

using namespace mlir;

namespace {
static void require(bool ok, StringRef shape) {
  if (!ok) {
    llvm::errs() << "unsupported: " << shape << "\n";
    std::exit(2);
  }
}
} // namespace

int main(int argc, char **argv) {
  require(argc == 2, "usage: readback FILE");
  MLIRContext context;
  context.loadDialect<arith::ArithDialect, func::FuncDialect,
                      memref::MemRefDialect, scf::SCFDialect>();
  auto module = parseSourceFile<ModuleOp>(argv[1], &context); // verifies
  if (!module)
    return 3;
  require(module->getOperation()->getDiscardableAttrDictionary().empty(),
          "extra attributes");
  require(llvm::hasSingleElement(*module->getBody()), "single @blocked function");
  StringRef edge = inspectBlocked(*module);
  if (!edge.empty()) {
    llvm::outs() << "different edge: " << edge << "\n";
    return 1;
  }
  llvm::outs() << "match\n";
}
