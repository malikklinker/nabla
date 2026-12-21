# Nabla language server

From a trusted checkout, run `./nabla lsp` or give your editor the absolute path to the driver with argument `lsp`. The driver builds the compiler once. Restart the server after changing the compiler itself. Requirements match the bootstrap build plus Python 3.8 or newer. No extra Python packages are needed.

## Neovim 0.11+

Use an absolute path to your trusted checkout. This configuration only starts the server for Nabla files.

```lua
vim.filetype.add({ extension = { nbl = "nabla" } })
vim.lsp.config("nabla", {
  cmd = { "/absolute/path/to/nabla/nabla", "lsp" },
  filetypes = { "nabla" },
  root_markers = { ".git" },
  workspace_required = false,
})
vim.lsp.enable("nabla")
```

Open a file containing `fn main() -> i64 := 1`. The missing semicolon should produce a diagnostic at the end. Choose **Insert missing semicolon** and the diagnostic should clear before saving. This quick fix requires a client supporting versioned document edits. The server offers it only for compiler-reported missing semicolons in the current document and only if the edited buffer passes a fresh frontend check.

## Scope

The server negotiates full text synchronization and publishes versioned diagnostics for open and changed documents. Closing clears them. Each check passes the unsaved buffer with resolved imports to the second-generation frontend on stdin. Generated C is discarded. No program from the editor is linked or executed. The frontend currently stops at the first error and accepts up to 1 MiB. Checks run sequentially with a five-second timeout. GCC-only diagnostics are unavailable.

A local file can import saved siblings with `use lib;`. Other URI schemes and remote authorities cannot read imports. Each check uses the latest text of the document being checked and reads its dependencies from disk. Save dependency changes and edit or reopen the importing file to refresh it. Only a document declaring `module name;` may omit `main` in the editor.

The 1 MiB limit covers the whole import graph. Selection ranges and diagnostics use the open document's coordinates. A compiler error within an imported file marks the corresponding direct `use` and reports the dependency filename and zero-based byte offset. The diagnostic also links to the exact imported range through related information.

GitHub Linguist reads `.gitattributes` to highlight Nabla as Rust. Local editors manage highlighting separately. VS Code can use `"files.associations": {"*.nbl": "rust"}` for temporary coloring, though this may activate Rust tooling. A client for the Nabla server should select files by extension if using that association.

## Expand selection

On a successful check, the server caches compiler expression spans for the current document version. In a client supporting `textDocument/selectionRange`, expand the selection at 2 in `1 + 2 * 3` to select 2, then the product, then the sum. Edits with errors and document close invalidate the cached tree. Positions outside expressions return a collapsed range.

## Go to definition

After a successful frontend check, use `textDocument/definition` on a function call, a type name (including either side of a typed error return), a qualified enum variant or a use of a match payload binding. For example, in `Fault.Bad(x) => x`, selecting `Bad` opens its enum declaration and selecting the final `x` opens the binding for that arm. This also works inside nested matches and for bindings introduced by `Ok` and `Err`.

Navigation scans the checked source snapshots in declaration order. It relies on the compiler rejecting shadowing of live declarations. A check failure disables navigation until the next successful check. Function parameters and generic type parameters remain visible through the function body. Local bindings end at their closing brace. In `map<i64>(x, |value| value + bias)`, the use of `value` links to its closure parameter and `bias` links to its enclosing binding. In `identity<Box>(value)`, each name opens its own declaration, including imported declarations. Record fields and implicit result constructors have no targets yet.

## Extending the server

Keep language knowledge in the compiler. The adapter in `analyze` requests structured diagnostics with NABLA_DIAGNOSTICS and uses the shared decoder in tools/diagnostics.py. It converts both endpoints of each primary and related span from UTF-8 bytes to UTF-16 using the original source snapshots. Help appears in the diagnostic message. The compiler sends parent-first span records over stderr when NABLA_REPORT_SPANS is set. Use compiler symbol information for future hover, local navigation and proof goals. Avoid maintaining a separate grammar in Python.

Run `./nabla test` to exercise a framed session with the actual compiler. When adding features, extend `test_server.py` before advertising new capabilities.
