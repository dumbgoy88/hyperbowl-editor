# Viewport and outliner controls

- Added viewport-local camera presets and visibility actions to the View menu. Rendering, picking, transform handles and framing share the visible instance set.
- Visibility clears when opening a document. Isolate requires at least one selected viewport instance.
- Added case-insensitive outliner filtering with expanded ancestors and dock-local Ctrl+F. Clearing the filter restores the previous expansion state.
- Full suite with retail HB_DATA under the 3 GiB cap passed 54 tests and 251 subtests. One test skipped because its separate local original-game fixtures were absent. The outliner focus test emitted a Qt deprecation warning for its window-activation helper.
