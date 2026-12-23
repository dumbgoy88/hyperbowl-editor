"""Open the editor on a real stage, optionally select/move a node, screenshot the window, and quit.

    PYTHONPATH=editor:tools python tools/editor_shot.py out.png [--scene 1] [--select a_pin_1_10] [--move 0 0 0]

Uses the real GPU. A window appears briefly and takes keyboard focus, so on KDE run it on a virtual display instead
(tools/offscreen.sh python tools/editor_shot.py ...). Data dir: $HB_DATA or the local disc copy.
"""
import argparse
import os
from pathlib import Path
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--scene", type=int, default=1)
    parser.add_argument("--select")
    parser.add_argument("--move", type=float, nargs=3)
    parser.add_argument("--texture", nargs=2, metavar=("MATERIAL", "IMAGE"))
    parser.add_argument("--record", help="select the first script record with this label")
    parser.add_argument("--frame-all", action="store_true", help="frame the whole stage")
    parser.add_argument("--add", nargs="+", metavar="KIND", help="add primitives at the camera focus")
    parser.add_argument("--tab", help="raise the dock with this title, e.g. 'Stage Settings'")
    parser.add_argument("--expand", help="expand this node first, then --select one of its parts")
    parser.add_argument("--prefab", nargs=4, action="append", metavar=("SCENE", "PATH", "X", "Z"),
                        help="place a prefab (scene 0-6, node path) dropped onto the surface at x, z")
    parser.add_argument("--size", type=int, nargs=2, default=(1600, 1000), metavar=("W", "H"))
    parser.add_argument("--delay", type=int, default=2500, help="ms before the grab")
    args = parser.parse_args()
    data = Path(os.environ.get("HB_DATA", Path.home() / "Games/Hyperbowl/disc/HyperSrc/Data"))

    from hbeditor.model.backend import BACKENDS
    from hbeditor.model.native_nodes import NodeEdit
    from hbeditor.views.window import MainWindow

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.workflow.confirm_discard = lambda: True
    window.resize(*args.size)
    window.show()
    document = window.document
    document.open(BACKENDS["native"].open_stage(data, args.scene))
    window.viewport.gl.view_start()
    if args.expand:
        key = next(k for k, v in document.node_items().items() if v.label == args.expand)
        document.expand_node(key)
    if args.select:
        hits = {k: v for k, v in document.node_items().items() if v.label == args.select}
        if not hits:
            sys.exit(f"no node {args.select!r}")
        key, item = next(iter(hits.items()))
        document.select({key})
        if args.move:
            x, y, z = (p + d for p, d in zip(item.pivot, args.move))
            document.set_node_edits({item.path: NodeEdit(item.path, (x, y, z))}, "Move")
        if args.texture:
            from io import BytesIO

            from PIL import Image
            buffer = BytesIO()
            Image.open(args.texture[1]).convert("RGBA").save(buffer, "PNG")
            document.set_texture(args.texture[0], buffer.getvalue(), "Replace")
        QTimer.singleShot(800, lambda: window.viewport.gl.frame())

    if args.record:
        record = next(r for r in document.stage.records if r.label == args.record)
        document.select({record.id})
    if args.add:
        for i, kind in enumerate(args.add):
            key = document.add_primitive(kind, (i * 3.5 - 5, 1.0, 8.0), (2., 2., 2.), "a_clay_tone_v1v1")
        document.select(set())
    if args.prefab:
        def place():
            from hbeditor.viewport.raycast import cast
            for scene, path, x, z in args.prefab:
                hit = cast(document, window.viewport.gl.visible_items(), (float(x), 500., float(z)), (0., -1., 0.))
                y = float(hit[0][1]) if hit else 0.
                document.add_prefab(int(scene), path, (float(x), y, float(z)))
            window.viewport.gl.frame()
        QTimer.singleShot(400, place)
    if args.frame_all:
        QTimer.singleShot(900, lambda: window.viewport.gl.frame(False))
    if args.tab:
        from PySide6.QtWidgets import QDockWidget
        dock = next(d for d in window.findChildren(QDockWidget) if d.windowTitle() == args.tab)
        QTimer.singleShot(300, dock.raise_)

    def grab():
        window.grab().save(str(args.out))
        import resource
        rss = int(open("/proc/self/statm").read().split()[1]) * 4096 >> 20
        print(args.out, f"rss={rss}MB peak={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >> 10}MB")
        app.quit()

    QTimer.singleShot(args.delay, grab)
    app.exec()


if __name__ == "__main__":
    main()
