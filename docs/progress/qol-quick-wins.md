# Editor quick wins
- Undo History uses the document stack directly. The dock starts hidden.
- Camera bookmarks share the saved camera pose format. Changing a bookmark dirties the project and supports undo.
- Measure draws an unsnapped two-point ruler. Size comes from ball_c in common.dat or the scale reference (0.774 units).
- The spawn advisory walks actual level meshes, independently of viewport visibility, with edited transforms,
  geometry removals and the same ordered solidity overrides as export. Static centre-ray distances are
  approximate. High Seas uses an indexed parent model for its rocking ship.
- Checked retail lane data in the editor model. Classic's centre ray hits laine_one about 0.42 units below.
  The common.dat ball measures 0.77468 units across. No game launches or installs.
- Full offscreen suite: 133 passed, 1 skipped (core OpenGL context), 258 subtests passed. Also rendered the
  ruler into a Qt image and loaded an older project with no bookmarks. Physical display appearance unverified.
