# Prefab catalog

Added a read-only scene survey covering common.dat and levels 1–6. It measures transformed vertices and combines bounds and triangle counts through each subtree. Paths retain the original child slot numbers, including gaps.

Curated 83 entries from the survey. The catalog uses individual cannons, a single high-detail pin, and trees or logs where the source offers a reusable subtree. Yosemite's standing trees are merged into grove meshes. Five entries carry an animation flag for tracks in the selected subtree. The shipped editor runs from the source tree, with its JSON under editor/hbeditor/data.

Verified both survey output modes across all 2,940 node occurrences. Catalog tests checked all 83 paths, exact node names, root uniqueness, and subtree animation flags against the disc copy. Full suite with HB_DATA: 52 passed, 1 skipped, 251 subtests passed. Without retail packs, the schema test passed and the path test skipped.
