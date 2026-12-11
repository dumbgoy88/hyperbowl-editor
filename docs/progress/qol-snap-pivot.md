# Joining pieces exactly

The toolbar rotation angle is stored in QSettings. Verified restoration in a second editor window.

Local Move and Scale use the last individually selected piece for their handle directions. Focused drag tests passed.

Shared rotation composes world-space rotations and updates positions. Each origin keeps positions fixed. A Classic export test compares reparsed, baked geometry and normals against a manually moved and rotated group.

V-drag matches a selected vertex to a vertex within 12 logical pixels on another visible instance. The picker
caches projected vertices for the current camera and tests the ray through each candidate against transformed
triangles. This lets an exposed corner win even when a rear corner projects closer to the mouse. P uses an
unsnapped surface hit, or the same vertex picker while V is held. The custom pivot is session-only.

Verification on 2026-12-10:

- Full offscreen suite with disc data: 142 passed, 1 OpenGL-context skip, 258 subtests passed.
- X11: the OpenGL buffer/pick test and all eight joining tests passed. An additional automated OpenGL viewport
  drag matched corners of two native boxes and restored their original positions in one undo.
- Interactive feel on large imported scenes and in-game play remain unverified.
