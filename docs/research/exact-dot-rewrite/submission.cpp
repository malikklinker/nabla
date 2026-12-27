// Optional observer for the assembled CPU test, before the stock passes.
#include "readback.h"
#include "mlir/Pass/Pass.h"
#include "mlir/Tools/Plugins/PassPlugin.h"

namespace {
static void require(bool ok, StringRef shape) {
  if (!ok)
    throw shape;
}

struct ObserveBlocked : PassWrapper<ObserveBlocked, OperationPass<ModuleOp>> {
  MLIR_DEFINE_EXPLICIT_INTERNAL_INLINE_TYPE_ID(ObserveBlocked)
  StringRef getArgument() const final { return "observe-blocked"; }

  void runOnOperation() final {
    try {
      StringRef edge = inspectBlocked(getOperation());
      if (edge.empty())
        llvm::errs() << "match\n";
      else
        llvm::errs() << "different edge: " << edge << "\n";
    } catch (StringRef shape) {
      llvm::errs() << "unsupported: " << shape << "\n";
    }
    // All verified controls must reach the same downstream passes.
    markAllAnalysesPreserved();
  }
};
} // namespace

extern "C" mlir::PassPluginLibraryInfo mlirGetPassPluginInfo() {
  return {MLIR_PLUGIN_API_VERSION, "ObserveBlocked", "1",
          [] { mlir::PassRegistration<ObserveBlocked>(); }};
}
