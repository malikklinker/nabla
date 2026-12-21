# Nabla language server

From a trusted checkout, run `./nabla lsp` or give your editor the absolute path to the driver with argument `lsp`. The driver builds the compiler once. Restart the server after changing the compiler itself. Requirements match the bootstrap build plus Python 3.6 or newer. No extra Python packages are needed.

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

Open a file containing `fn main() -> i64 := 1`. The missing semicolon should produce a diagnostic at the end. Add the semicolon and the diagnostic should clear before saving.

## Scope

The server negotiates full text synchronization and publishes versioned diagnostics for open and changed documents. Closing clears them. Each check passes the unsaved buffer directly to the second-generation frontend on stdin. Generated C is discarded. No program from the editor is linked or executed. The frontend currently stops at the first error and accepts up to 1 MiB. Checks run sequentially with a five-second timeout. GCC-only diagnostics are unavailable.

GitHub Linguist reads `.gitattributes` to highlight Nabla as Rust. Local editors manage highlighting separately. VS Code can use `"files.associations": {"*.nbl": "rust"}` for temporary coloring, though this may activate Rust tooling. A client for the Nabla server should select files by extension if using that association.

## Expand selection

On a successful check, the server caches compiler expression spans for the current document version. In a client supporting `textDocument/selectionRange`, expand the selection at 2 in `1 + 2 * 3` to select 2, then the product, then the sum. Edits with errors and document close invalidate the cached tree. Positions outside expressions return a collapsed range.

## Extending the server

Keep language knowledge in the compiler. The adapter in `analyze` currently reads the frontend's byte offset, converts it to UTF-16 and marks one character. The compiler sends parent-first span records over stderr when NABLA_REPORT_SPANS is set. Diagnostic ranges still use the cursor. Use compiler symbol information for future hover, navigation and proof goals. Avoid maintaining a separate grammar in Python.

Run `./nabla test` to exercise a framed session with the actual compiler. When adding features, extend `test_server.py` before advertising new capabilities.
