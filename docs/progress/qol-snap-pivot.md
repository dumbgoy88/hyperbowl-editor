# Joining pieces exactly

The toolbar rotation angle is stored in QSettings. Verified restoration in a second editor window.

Local Move and Scale use the last individually selected piece for their handle directions. Focused drag tests passed.

Shared rotation composes world-space rotations and updates positions. Each origin keeps positions fixed. A Classic export test compares reparsed, baked geometry and normals against a manually moved and rotated group.
