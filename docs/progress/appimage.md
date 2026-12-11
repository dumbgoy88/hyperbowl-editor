# Linux AppImage

- 2026-12-10 · Shared the configured game-root lookup between launchers. Added a subprocess environment test for Wine launches inside and outside the bundle.
- Built with CPython 3.12.15, PySide6 Essentials 6.8.3 and a checksum-locked x86-64 wheel set. The Qt allowlists include XCB, Wayland client integrations, SVG and OpenGL. The desktop thumbnail is a 256 px rendering of the repository SVG.
- Two builds produced 68,839,928 bytes each and SHA-256 `c3614459794216370256b96366fde975ef8345d43b3f19e17e05fcde71ac2381`. Scanning version requirements on every bundled shared object with `readelf --version-info` found a maximum of `GLIBC_2.28`.
- Both direct and extract-and-run launches stayed in the Qt event loop until the six-second offscreen timeout (exit 124). The extracted interpreter imported hbtools, NumPy, OpenGL.GL, PIL.Image and the editor, and located the prefab catalog. XCB and Wayland each created an OpenGL 4.6 context and loaded the SVG image reader on the build host.
- The repository's partial retail fixtures lacked the assets for the original-corpus test. Using a verified local CD image extracted to the ignored cache, the offscreen suite passed 126 tests and skipped the core OpenGL test. All test launches used a temporary home.
- Full XCB rerun with the same disc fixtures and isolated home: 127 passed, 1 Qt deprecation warning in 51.98 s. Cross-distribution execution and actual Wine game launch remain untested.
