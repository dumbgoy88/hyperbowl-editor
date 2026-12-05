"""Small textured previews of pack nodes, drawn on the CPU (QPainter, painter's algorithm) and cached on disk.

Each face is filled with its texture sampled at the face centre (or the material colour) and Lambert
shading, from a fixed three-quarter view. Good enough to recognise a prop at 96-256 px, and needs no GL.
"""
import hashlib
import os
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPolygonF, QTransform

VERSION = 3
LIGHT = np.array([.45, .8, .4]) / np.linalg.norm([.45, .8, .4])


def cache_dir() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "hyperbowl-editor" / "thumbnails"


def cache_key(pack_file: Path | None, path: str, size: int) -> str:
    stamp = ""
    if pack_file is not None:
        try:
            info = pack_file.stat()
            stamp = f"{pack_file.name}:{info.st_size}:{info.st_mtime_ns}"
        except OSError:
            pass
    return hashlib.sha1(f"{VERSION}|{stamp}|{path}|{size}".encode()).hexdigest()


def _qimage(array: np.ndarray) -> QImage:
    rgba = np.ascontiguousarray(array if array.shape[2] == 4 else
                                np.dstack([array, np.full(array.shape[:2], 255, np.uint8)]))
    h, w = rgba.shape[:2]
    return QImage(rgba.data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()


def faces(node, world: np.ndarray):
    """Yield (world corners (n, 3), world face normal, rgb 0..1, texture QImage | None, texels (n, 2) | None)."""
    from .native_mesh import geometry
    from .native_textures import image_texture

    textures: dict[int, tuple] = {}
    for mesh, matrix in geometry(node, world):
        positions = np.asarray(mesh.positions, np.float64) @ matrix[:3, :3].T + matrix[:3, 3]
        normal_matrix = np.linalg.pinv(matrix[:3, :3]).T
        uvs = mesh.uvs
        for polygon in mesh.polygons:
            corners = polygon.corners
            points = positions[corners["position"]]
            if len(points) < 3 or not np.isfinite(points).all():
                continue
            material = polygon.material
            rgb = np.array([.62, .66, .71])
            image = qimage = None
            if material is not None:
                rgb = np.clip(np.asarray(material.colors[0, :3], np.float64), 0, 1)
                key = id(material)
                if key not in textures:
                    textures[key] = (None, None)
                    texture = image_texture(material)
                    if texture is not None:
                        try:
                            levels = texture.mipmaps()
                            small = next((m for m in levels if max(m.shape[:2]) <= 128), levels[-1])
                            textures[key] = (small, _qimage(small))
                        except Exception:  # noqa: BLE001 - a broken texture only loses its colour
                            pass
                image, qimage = textures[key]
            texels = None
            if image is not None and len(uvs) and (corners["uv"] < len(uvs)).all():
                h, w = image.shape[:2]
                face_uvs = np.asarray(uvs[corners["uv"]], np.float64)
                u, v = face_uvs.mean(0)
                rgb = image[int((v % 1.) * h) % h, int((u % 1.) * w) % w, :3] / 255.
                texels = face_uvs * (w, h)
            normal = normal_matrix @ np.asarray(polygon.normal, np.float64)
            yield points, normal, rgb, (qimage if texels is not None else None), texels


def _affine(texels: np.ndarray, screen: np.ndarray) -> QTransform | None:
    """QTransform mapping the first three texel corners onto their screen positions."""
    source = np.column_stack([texels[:3], np.ones(3)])
    if abs(np.linalg.det(source)) < 1e-9:
        return None
    (m11, m21, dx), (m12, m22, dy) = np.linalg.solve(source, screen[:3]).T
    return QTransform(m11, m12, m21, m22, dx, dy)


def render(node, world: np.ndarray, size: int = 128, background=(0, 0, 0, 0)) -> QImage:
    """A size x size preview of `node` (world = its world matrix)."""
    return render_faces(list(faces(node, world)), size, background)


def render_faces(polys: list, size: int = 128, background=(0, 0, 0, 0), cull_back: bool = True) -> QImage:
    """A size x size preview of faces as yielded by `faces` (points, normal, rgb, texture, texels)."""
    scale = 2  # draw at 2x, then downsample: cheap anti-aliasing without polygon seams
    image = QImage(size * scale, size * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(*background))
    if not polys:
        return image.scaled(size, size)
    yaw, pitch = np.radians(35.), np.radians(24.)
    ry = np.array([[np.cos(yaw), 0, -np.sin(yaw)], [0, 1, 0], [np.sin(yaw), 0, np.cos(yaw)]])
    rx = np.array([[1, 0, 0], [0, np.cos(pitch), -np.sin(pitch)], [0, np.sin(pitch), np.cos(pitch)]])
    view = rx @ ry
    every = np.concatenate([p[0] for p in polys])
    centre = (every.min(0) + every.max(0)) / 2
    projected = (every - centre) @ view.T
    extent = max(float(np.abs(projected[:, :2]).max()), 1e-6)
    pixels = size * scale
    fit = (pixels / 2 - 4 * scale) / extent
    textured = len(polys) <= 1500  # brush-mapped textures; very dense models use one sample per face
    drawn = []
    front = [(view @ normal)[2] >= 0 for _, normal, *_ in polys]
    cull = cull_back and any(front)  # a card seen only from behind is drawn two-sided rather than blank
    for (points, normal, rgb, texture, texels), facing in zip(polys, front):
        view_points = (points - centre) @ view.T
        if cull and not facing:
            continue  # back face: the game culls these (e.g. the blue backs of sprite cards)
        length = np.linalg.norm(normal)
        shade = .45 + .55 * abs(float(normal @ LIGHT) / length) if length > 0 else .7
        screen = np.column_stack([pixels / 2 + view_points[:, 0] * fit, pixels / 2 - view_points[:, 1] * fit])
        drawn.append((float(view_points[:, 2].mean()), screen, rgb, shade, texture, texels))
    drawn.sort(key=lambda entry: entry[0])  # far first
    painter = QPainter(image)
    painter.setPen(Qt.PenStyle.NoPen)
    for _, screen, rgb, shade, texture, texels in drawn:
        polygon = QPolygonF([QPointF(x, y) for x, y in screen])
        mapping = _affine(texels, screen) if textured and texture is not None else None
        if mapping is None:
            painter.setBrush(QColor.fromRgbF(*np.clip(rgb * shade, 0, 1)))
            painter.drawPolygon(polygon)
            continue
        brush = QBrush(texture)
        brush.setTransform(mapping)
        painter.setBrush(brush)
        painter.drawPolygon(polygon)
        if shade < .99:
            # darken only where the texture is opaque (keeps cut-out holes clear)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
            painter.setBrush(QColor(0, 0, 0, int(255 * (1 - shade))))
            painter.drawPolygon(polygon)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    painter.end()
    return image.scaled(size, size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def thumbnail(pack, path: str, pack_file: Path | None, size: int = 128) -> QImage:
    """Cached preview of the node at `path` in `pack`."""
    target = cache_dir() / f"{cache_key(pack_file, path, size)}.png"
    if target.is_file():
        image = QImage(str(target))
        if not image.isNull():
            return image
    from .native_nodes import find, world_matrix
    node = find(pack, path)
    if node is None:
        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        return image
    image = render(node, world_matrix(pack, path), size)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(str(target))
    except OSError:
        pass
    return image
