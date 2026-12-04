"""Reader and writer for original PC HyperBowl Arcade Edition asset streams."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
from enum import IntFlag
from pathlib import Path
import struct

import numpy as np


class DatError(ValueError):
    """A truncation, unsupported record, or inconsistent resource reference."""


class NodeType(IntFlag):
    NODE = 1
    OBJECT = 2
    GROUP = 4
    LIGHT = 16


CORNER = np.dtype([
    ("position", "<u2"), ("uv", "<u2"), ("normal", "<u2"),
    ("reserved", "<u2"), ("argb", "<u4"),
])
_U32 = struct.Struct("<I")
_U16 = struct.Struct("<H")
_PLAYBACK = struct.Struct("<fBBfBfiifBf")
_TRACK_TAIL = struct.Struct("<IfB")
_LIGHT = struct.Struct("<B16fB")
_MATERIAL_PROPERTIES = struct.Struct("<7fB2f")
_MATERIAL_TAIL = struct.Struct("<fB3fB")


def _decode_lzss(data: bytes, size: int) -> bytes:
    window = bytearray(b" " * 4096)
    cursor = 0xFEE
    output = bytearray()
    offset = 0
    while offset < len(data):
        flags = data[offset]
        offset += 1
        for bit in range(8):
            if offset == len(data):
                break
            if flags & (1 << bit):
                value = data[offset]
                offset += 1
                output.append(value)
                window[cursor] = value
                cursor = (cursor + 1) & 4095
            else:
                if offset + 2 > len(data):
                    raise DatError("Truncated LZSS match")
                low, high = data[offset:offset + 2]
                offset += 2
                start = low | ((high & 240) << 4)
                for step in range((high & 15) + 3):
                    value = window[(start + step) & 4095]
                    output.append(value)
                    window[cursor] = value
                    cursor = (cursor + 1) & 4095
            if len(output) > size:
                raise DatError("LZSS data expands past its declared size")
    if len(output) != size:
        raise DatError(f"LZSS declared {size} bytes and decoded {len(output)}")
    return bytes(output)


@dataclass(eq=False, slots=True)
class Blob:
    header: bytes
    data: bytes

    def quantized(self, count: int, components: int) -> np.ndarray:
        minimum, maximum = struct.unpack("<2f", self.header)
        values = np.frombuffer(self.data, dtype="<u2").reshape(count, components)
        return minimum + values.astype(np.float32) * ((maximum - minimum) / 65535.0)

    @classmethod
    def from_quantized(cls, values: np.ndarray) -> Blob:
        """Quantize an array with the engine's single range for all components."""
        values = np.asarray(values, dtype="<f4")
        minimum = float(values.min()) if values.size else 0.0
        maximum = float(values.max()) if values.size else 0.0
        if not np.isfinite([minimum, maximum]).all():
            raise DatError("Quantized vectors must be finite")
        if minimum == maximum:
            encoded = np.zeros(values.shape, dtype="<u2")
        else:
            scaled = (values.astype(np.float64) - minimum) * (65535.0 / (maximum - minimum))
            encoded = np.rint(scaled).astype("<u2")
        return cls(struct.pack("<2f", minimum, maximum), encoded.tobytes())


@dataclass(eq=False, slots=True)
class Audio:
    pcm_size: int
    wave_format: tuple[int, ...]
    payload: bytes

    @property
    def codec(self) -> int:
        return self.payload[0]

    def pcm(self) -> bytes:
        """Decode the original PCM samples, including the game's μ-law variant."""
        stored = self.payload[1:]
        if self.codec == 0:
            if len(stored) != self.pcm_size:
                raise DatError("Inconsistent raw PCM size")
            return stored
        bits_per_sample = self.wave_format[5]
        if bits_per_sample == 8:
            return _decode_lzss(stored, self.pcm_size)
        if bits_per_sample != 16 or self.codec not in (1, 2):
            raise DatError(f"Unsupported sound encoding {self.codec} / {bits_per_sample} bits")
        if self.codec == 2:
            stored = _decode_lzss(stored, self.pcm_size // 2)
        if 2 * len(stored) != self.pcm_size:
            raise DatError("Inconsistent μ-law sample count")
        codes = np.frombuffer(stored, dtype="u1") ^ 255
        exponent = (codes >> 4) & 7
        offsets = np.array([0, 132, 396, 924, 1980, 4092, 8316, 16764], dtype=np.int32)
        magnitude = offsets[exponent] + ((codes & 15).astype(np.int32) << (exponent + 3))
        return np.where(codes & 128, -magnitude, magnitude).astype("<i2").tobytes()


@dataclass(eq=False, slots=True)
class TextureImage:
    alpha: int
    mip_count: int
    blob: Blob


@dataclass(eq=False, slots=True)
class Texture:
    flags: bytes
    legacy_fields: tuple[int, int, int]
    width: int
    height: int
    value: float
    image: TextureImage | None
    next_frame: Texture | None

    def mipmaps(self) -> list[np.ndarray]:
        """Decode the RGBA8888 mip chain. Returned arrays can be edited."""
        if self.image is None:
            return []
        width, height = self.width, self.height
        if not (1 <= width <= 256 and 1 <= height <= 256):
            raise DatError(f"Unsupported texture dimensions {width}x{height}")
        size, stored_size, codec = struct.unpack("<IIB", self.image.blob.header)
        stored = self.image.blob.data
        if stored_size != len(stored):
            raise DatError("Inconsistent texture payload size")
        if codec == 3:
            pixels = _decode_lzss(stored, size)
        elif codec == 0 and size == stored_size:
            pixels = stored
        else:
            raise DatError(f"Unsupported texture encoding {codec}")
        count = self.image.mip_count
        full_count = min(width, height).bit_length()
        if count == 0xFFFFFFFF:
            count = full_count
        if not 1 <= count <= full_count:
            raise DatError(f"Invalid mip count {count} for {width}x{height}")
        levels = []
        offset = 0
        for level in range(count):
            w, h = width >> level, height >> level
            size = h * w * 4
            if offset + size > len(pixels):
                raise DatError("Truncated RGBA mip chain")
            levels.append(np.frombuffer(bytearray(pixels[offset:offset + size]), "u1").reshape(h, w, 4))
            offset += size
        return levels

    def replace_mipmaps(self, levels: list[np.ndarray]) -> None:
        """Store supplied RGBA8888 levels using the game's raw texture codec."""
        if not levels or np.ndim(levels[0]) != 3:
            raise DatError("Supply at least one H×W×4 RGBA level")
        height, width, _ = np.shape(levels[0])
        if not (1 <= width <= 256 and 1 <= height <= 256 and
                len(levels) <= min(width, height).bit_length()):
            raise DatError("Invalid texture dimensions or mip count")
        payload = bytearray()
        has_alpha = False
        for level, pixels in enumerate(levels):
            pixels = np.asarray(pixels)
            if pixels.dtype != np.uint8 or pixels.shape != (height >> level, width >> level, 4):
                raise DatError(f"Invalid RGBA array for mip {level}")
            payload.extend(pixels.tobytes())
            has_alpha |= bool(np.any(pixels[:, :, 3] != 255))
        # The executable allocates this capacity even for shortened mip chains.
        payload.extend(bytes(width * height * 16 // 3 + 1 - len(payload)))
        self.width, self.height = width, height
        self.flags = bytes((int(has_alpha), self.flags[1]))
        self.image = TextureImage(1, len(levels), Blob(
            struct.pack("<IIB", len(payload), len(payload), 0), bytes(payload),
        ))


@dataclass(eq=False, slots=True)
class TextureSlot:
    texture: Texture | None
    next_slot: TextureSlot | None


@dataclass(eq=False, slots=True)
class Material:
    legacy_fields: tuple[int, int]
    texture: Texture | None
    texture_slots: tuple[TextureSlot | None, TextureSlot | None]
    properties: tuple[float | int, ...]
    name: str
    colors: np.ndarray
    extra: tuple[float | int, ...]

    @property
    def diffuse(self) -> np.ndarray:
        return self.colors[0]

    @property
    def emission(self) -> np.ndarray:
        return self.colors[1]

    @property
    def specular(self) -> np.ndarray:
        return self.colors[2]

    @property
    def shininess(self) -> float:
        return self.extra[0]


@dataclass(eq=False, slots=True)
class Polygon:
    normal: np.ndarray
    flags: int
    plane: float
    legacy_pointer: int
    corners: np.ndarray
    material: Material | None


@dataclass(eq=False, slots=True)
class Mesh:
    stored_ref_count: int
    name: str
    positions: np.ndarray
    uv_count: int
    normal_count: int
    quantized_uvs: Blob
    quantized_normals: Blob
    polygons: list[Polygon]
    bounds: np.ndarray
    radius: float

    @property
    def uvs(self) -> np.ndarray:
        return self.quantized_uvs.quantized(self.uv_count, 2)

    @property
    def normals(self) -> np.ndarray:
        return self.quantized_normals.quantized(self.normal_count, 3)

    def recompute_bounds(self) -> None:
        """Update the engine's axis-aligned bounds and origin-based radius."""
        if len(self.positions):
            self.bounds = np.stack((self.positions.min(axis=0), self.positions.max(axis=0)))
            self.radius = float(np.linalg.norm(self.positions, axis=1).max())
        else:
            self.bounds = np.zeros((2, 3), dtype="<f4")
            self.radius = 0.0


@dataclass(eq=False, slots=True)
class AnimationTrack:
    stored_ref_count: int
    translation_bounds: np.ndarray
    keys: np.ndarray
    visibility_bits: bytes
    frame_count: int
    duration: float
    flags: int

    @property
    def rotations(self) -> np.ndarray:
        """Frame quaternions in XYZW order."""
        return self.keys[:, [1, 2, 3, 0]].astype(np.float32) / 32767.0

    @property
    def translations(self) -> np.ndarray:
        minimum, maximum = self.translation_bounds
        return minimum + (maximum - minimum) * (self.keys[:, 4:].astype(np.float32) / 32767.0)


@dataclass(eq=False, slots=True)
class Playback:
    # Mixed-width fields, including four individual boolean bytes.
    seconds_per_frame: float
    loop: int
    flag_1: int
    elapsed: float
    enabled: int
    duration_override: float
    first_frame: int
    last_frame: int
    time_at_end: float
    frozen: int
    time_at_start: float
    track: AnimationTrack | None


@dataclass(eq=False, slots=True)
class Node:
    tag: NodeType
    name: str
    flags_before: bytes
    matrices: np.ndarray
    number: int
    animation: AnimationTrack | None
    playback: Playback
    flags_after: bytes
    mesh_flags: int = 0
    mesh: Mesh | None = None
    light_fields: tuple[float, ...] | None = None
    children: list[Node | None] = field(default_factory=list)
    offset: int = 0

    @property
    def matrix(self) -> np.ndarray:
        """Editable local transform, indexed by row and column."""
        return self.matrices[0]

    def walk(self):
        yield self
        for child in self.children:
            if child is not None:
                yield from child.walk()


@dataclass(eq=False, slots=True)
class ObjectRecord:
    marker: int
    node: Node | None


Resource = Mesh | AnimationTrack | Material | Texture | TextureSlot
_WAVE = struct.Struct("<HHIIHHH")


@dataclass(eq=False, slots=True)
class Pack:
    audio: list[Audio]
    records: list[ObjectRecord]
    size: int
    used_size: int
    resources: dict[int, Resource]
    common: Pack | None = None

    @property
    def roots(self) -> list[Node]:
        return [record.node for record in self.records if record.node is not None]

    def walk(self):
        for root in self.roots:
            yield from root.walk()

    def to_bytes(self) -> bytes:
        """Serialize from the object graph, padding to at least the original size."""
        writer = _Writer(self.common)
        for audio in self.audio:
            writer.audio(audio)
        for record in self.records:
            writer.u32(record.marker)
            if record.marker == 2:
                writer.node(record.node)
            elif record.marker != 0 or record.node is not None:
                raise DatError(f"Inconsistent load record with marker {record.marker}")
        writer.buffer.extend(bytes(max(0, self.size - len(writer.buffer))))
        return bytes(writer.buffer)

    def write(self, path: str | Path) -> None:
        Path(path).write_bytes(self.to_bytes())


class _Reader:
    def __init__(self, data: bytes, common: Pack | None):
        self.data = data
        self.offset = 0
        self.common = common
        self.resources = dict(common.resources) if common else {}

    def fail(self, message):
        return DatError(f"At {self.offset:#x}: {message}")

    def take(self, size):
        end = self.offset + size
        if size < 0 or end > len(self.data):
            raise self.fail(f"Need {size} bytes")
        start, self.offset = self.offset, end
        return self.data[start:end]

    def unpack(self, layout):
        return layout.unpack(self.take(layout.size))

    def u8(self):
        return self.take(1)[0]

    def u16(self):
        return self.unpack(_U16)[0]

    def u32(self):
        return self.unpack(_U32)[0]

    def array(self, dtype, *shape):
        dtype = np.dtype(dtype)
        count = int(np.prod(shape))
        return np.frombuffer(bytearray(self.take(dtype.itemsize * count)), dtype).reshape(shape)

    def name(self):
        length = self.u32()
        if not length:
            return ""
        value = self.take(length + 1)
        if value[-1] != 0 or b"\0" in value[:-1]:
            raise self.fail("Invalid string terminator")
        return value[:-1].decode("latin-1")

    def blob(self):
        header_size, stored_size = self.u32(), self.u32()
        return Blob(self.take(header_size), self.take(stored_size))

    def audio(self):
        blob = self.blob()
        pcm_size, stored_size = struct.unpack_from("<2I", blob.header)
        if stored_size != len(blob.data) or not blob.data:
            raise self.fail("Inconsistent audio payload size")
        return Audio(pcm_size, _WAVE.unpack_from(blob.header, 8), blob.data)

    def ref(self, resource_type, read):
        index = self.u32()
        if index in self.resources:
            resource = self.resources[index]
            if not isinstance(resource, resource_type):
                raise self.fail(f"Reference {index} does not resolve to {resource_type.__name__}")
            return resource
        expected = len(self.resources) + 1
        if index != expected:
            hint = " (a level requires its matching common.dat)" if self.common is None else ""
            raise self.fail(f"Expected resource {expected}, got {index}{hint}")
        # Reserve the ID before reading embedded dependency definitions.
        self.resources[index] = None
        resource = read()
        self.resources[index] = resource
        return resource

    def present(self, width=4):
        flag = self.u8() if width == 1 else self.u32()
        if flag not in (0, 1):
            raise self.fail(f"Unexpected presence flag {flag}")
        return flag

    def optional(self, resource_type, read, width=4):
        return self.ref(resource_type, read) if self.present(width) else None

    def texture(self):
        flags = self.take(2)
        legacy = self.u32(), self.u32(), self.u32()
        width, height = self.u32(), self.u32()
        value = self.array("<f4", 1)[0]
        image = None
        if self.present():
            image = TextureImage(self.u32(), self.u32(), self.blob())
        next_frame = self.optional(Texture, self.texture)
        return Texture(flags, legacy, width, height, value, image, next_frame)

    def slot(self):
        return TextureSlot(
            self.optional(Texture, self.texture),
            self.optional(TextureSlot, self.slot),
        )

    def material(self):
        legacy = self.u32(), self.u32()
        texture = self.optional(Texture, self.texture)
        slots = tuple(self.optional(TextureSlot, self.slot) for _ in range(2))
        properties = self.unpack(_MATERIAL_PROPERTIES)
        name = self.name()
        colors = self.array("<f4", 3, 4)
        return Material(legacy, texture, slots, properties, name, colors, self.unpack(_MATERIAL_TAIL))

    def mesh(self):
        ref_count = self.u32()
        name = self.name()
        position_count, uv_count, normal_count = self.u32(), self.u32(), self.u32()
        positions = self.array("<f4", position_count, 3)
        uvs, normals = self.blob(), self.blob()
        count, size = self.u32(), self.u32()
        polygon_reader = _Reader(self.take(size), None)
        polygons = []
        for _ in range(count):
            corner_count = polygon_reader.u32()
            polygon = Polygon(
                polygon_reader.array("<f4", 3),
                polygon_reader.u32(),
                polygon_reader.array("<f4", 1)[0],
                polygon_reader.u32(),
                polygon_reader.array(CORNER, corner_count),
                self.optional(Material, self.material, 1),
            )
            polygons.append(polygon)
        if polygon_reader.offset != size:
            raise self.fail("Polygon count does not consume the polygon buffer")
        bounds = self.array("<f4", 2, 3)
        radius = self.array("<f4", 1)[0]
        return Mesh(ref_count, name, positions, uv_count, normal_count, uvs, normals, polygons, bounds, radius)

    def animation(self):
        ref_count = self.u32()
        bounds = self.array("<f4", 2, 3)
        count = self.u32()
        keys = self.array("<i2", count, 7)
        bits = self.take((count + 7) // 8)
        return AnimationTrack(ref_count, bounds, keys, bits, *self.unpack(_TRACK_TAIL))

    def node(self):
        offset = self.offset
        tag = NodeType(self.u8())
        if not tag:
            return None
        child_count, mesh_flags, mesh, light = 0, 0, None, None
        if tag & NodeType.GROUP:
            child_count = self.u16()
        elif tag & NodeType.LIGHT:
            light = self.unpack(_LIGHT)
        elif tag & NodeType.OBJECT:
            mesh_flags = self.u8()
            if mesh_flags & 0x80:
                mesh = self.ref(Mesh, self.mesh)
        elif not tag & NodeType.NODE:
            raise self.fail(f"Unsupported node tag {int(tag):#x}")

        name = self.name()
        flags_before = self.take(3)
        matrices = self.array("<f4", 4, 4, 4)
        number = self.u32()
        animation = self.optional(AnimationTrack, self.animation)
        playback = Playback(*self.unpack(_PLAYBACK), self.optional(AnimationTrack, self.animation))
        flags_after = self.take(5)
        children = [self.node() for _ in range(child_count)]
        return Node(tag, name, flags_before, matrices, number, animation, playback, flags_after,
                    mesh_flags, mesh, light, children, offset)

    def pack(self, is_common):
        audio = []
        if is_common:
            # The shipped common scene loads PCM sound records before its first object.
            while self.data.startswith(b"\x1a\x00\x00\x00", self.offset):
                audio.append(self.audio())
        records = []
        last_nonzero = len(self.data.rstrip(b"\x00"))
        while self.offset < last_nonzero:
            marker = self.u32()
            if marker not in (0, 2):
                raise self.fail(f"Unexpected object marker {marker}")
            records.append(ObjectRecord(marker, self.node() if marker == 2 else None))
        return Pack(audio, records, len(self.data), self.offset, self.resources, self.common)


class _Writer:
    def __init__(self, common):
        self.buffer = bytearray()
        self.indices = {}
        if common is not None:
            # As when loading the game, the common definitions occupy the first IDs.
            common_writer = _Writer(None)
            for record in common.records:
                if record.marker == 2:
                    common_writer.node(record.node)
            self.indices = common_writer.indices

    def pack(self, layout, *values):
        self.buffer.extend(layout.pack(*values))

    def u8(self, value):
        self.buffer.append(value)

    def u16(self, value):
        self.pack(_U16, value)

    def u32(self, value):
        self.pack(_U32, value)

    def array(self, array, dtype, *shape):
        array = np.asarray(array, dtype=dtype)
        if array.shape != shape:
            raise DatError(f"Expected array shape {shape}, got {array.shape}")
        self.buffer.extend(array.tobytes())

    def name(self, name):
        value = name.encode("latin-1")
        if b"\0" in value:
            raise DatError("Names cannot contain a NUL")
        self.u32(len(value))
        if value:
            self.buffer.extend(value)
            self.u8(0)

    def blob(self, blob):
        self.u32(len(blob.header))
        self.u32(len(blob.data))
        self.buffer.extend(blob.header)
        self.buffer.extend(blob.data)

    def audio(self, audio):
        header = struct.pack("<II", audio.pcm_size, len(audio.payload)) + _WAVE.pack(*audio.wave_format)
        self.blob(Blob(header, audio.payload))

    def ref(self, record, write):
        if record in self.indices:
            self.u32(self.indices[record])
        else:
            index = len(self.indices) + 1
            self.indices[record] = index
            self.u32(index)
            write(record)

    def optional(self, resource, write, width=4):
        put_flag = self.u8 if width == 1 else self.u32
        put_flag(int(resource is not None))
        if resource is not None:
            self.ref(resource, write)

    def texture(self, texture):
        self.buffer.extend(texture.flags)
        for value in (*texture.legacy_fields, texture.width, texture.height):
            self.u32(value)
        self.array([texture.value], "<f4", 1)
        self.u32(int(texture.image is not None))
        if texture.image is not None:
            self.u32(texture.image.alpha)
            self.u32(texture.image.mip_count)
            self.blob(texture.image.blob)
        self.optional(texture.next_frame, self.texture)

    def slot(self, slot):
        self.optional(slot.texture, self.texture)
        self.optional(slot.next_slot, self.slot)

    def material(self, material):
        for value in material.legacy_fields:
            self.u32(value)
        self.optional(material.texture, self.texture)
        for slot in material.texture_slots:
            self.optional(slot, self.slot)
        self.pack(_MATERIAL_PROPERTIES, *material.properties)
        self.name(material.name)
        self.array(material.colors, "<f4", 3, 4)
        self.pack(_MATERIAL_TAIL, *material.extra)

    def mesh(self, mesh):
        self.u32(mesh.stored_ref_count)
        self.name(mesh.name)
        self.u32(len(mesh.positions))
        self.u32(mesh.uv_count)
        self.u32(mesh.normal_count)
        self.array(mesh.positions, "<f4", len(mesh.positions), 3)
        self.blob(mesh.quantized_uvs)
        self.blob(mesh.quantized_normals)
        self.u32(len(mesh.polygons))
        self.u32(sum(28 + 12 * len(p.corners) for p in mesh.polygons))
        for polygon in mesh.polygons:
            self.u32(len(polygon.corners))
            self.array(polygon.normal, "<f4", 3)
            self.u32(polygon.flags)
            self.array([polygon.plane], "<f4", 1)
            self.u32(polygon.legacy_pointer)
            self.array(polygon.corners, CORNER, len(polygon.corners))
        for polygon in mesh.polygons:
            self.optional(polygon.material, self.material, 1)
        self.array(mesh.bounds, "<f4", 2, 3)
        self.array([mesh.radius], "<f4", 1)

    def animation(self, track):
        self.u32(track.stored_ref_count)
        self.array(track.translation_bounds, "<f4", 2, 3)
        count = len(track.keys)
        self.u32(count)
        self.array(track.keys, "<i2", count, 7)
        if len(track.visibility_bits) != (count + 7) // 8:
            raise DatError("Animation bitset length does not match the key count")
        self.buffer.extend(track.visibility_bits)
        self.pack(_TRACK_TAIL, track.frame_count, track.duration, track.flags)

    def node(self, node):
        if node is None:
            self.u8(0)
            return
        self.u8(int(node.tag))
        if node.tag & NodeType.GROUP:
            self.u16(len(node.children))
        elif node.tag & NodeType.LIGHT:
            self.pack(_LIGHT, *node.light_fields)
        elif node.tag & NodeType.OBJECT:
            self.u8((node.mesh_flags & 0x7F) | (0x80 if node.mesh is not None else 0))
            if node.mesh is not None:
                self.ref(node.mesh, self.mesh)
        self.name(node.name)
        if len(node.flags_before) != 3 or len(node.flags_after) != 5:
            raise DatError(f"Wrong flag width for node {node.name!r}")
        if node.children and not node.tag & NodeType.GROUP:
            raise DatError(f"Only groups can have children: {node.name!r}")
        self.buffer.extend(node.flags_before)
        self.array(node.matrices, "<f4", 4, 4, 4)
        self.u32(node.number)
        self.optional(node.animation, self.animation)
        p = node.playback
        self.pack(_PLAYBACK, p.seconds_per_frame, p.loop, p.flag_1, p.elapsed, p.enabled,
                  p.duration_override, p.first_frame, p.last_frame, p.time_at_end, p.frozen,
                  p.time_at_start)
        self.optional(p.track, self.animation)
        self.buffer.extend(node.flags_after)
        for child in node.children:
            self.node(child)


def parse_dat(data: bytes, *, common: Pack | None = None, is_common: bool | None = None) -> Pack:
    """Parse bytes. Level streams inherit the reference table from common.dat."""
    if is_common is None:
        is_common = data.startswith(b"\x1a\0\0\0")
    if common is not None and is_common:
        raise DatError("The common pack cannot inherit another pack")
    if len(data) < 4:
        raise DatError("Truncated pack")
    return _Reader(data, common).pack(is_common)


def _short_repr(self) -> str:
    """Bounded repr. The default dataclass repr walks shared scene graphs, meshes and blobs, and
    printing one Node (e.g. in a pytest failure) consumed many GB of RAM."""
    parts = []
    for key in ("name", "tag", "width", "height", "marker"):
        value = getattr(self, key, None)
        if value is not None:
            parts.append(f"{key}={value!r}")
    for key in ("children", "polygons", "roots", "records"):
        value = getattr(self, key, None)
        if value is not None:
            parts.append(f"{key}=<{len(value)}>")
    for key in ("positions", "data"):
        value = getattr(self, key, None)
        if value is not None:
            parts.append(f"{key}=<{len(value)}>")
    return f"{type(self).__name__}({', '.join(parts)})"


for _cls in (Blob, Audio, TextureImage, Texture, TextureSlot, Material, Polygon, Mesh,
             AnimationTrack, Playback, Node, ObjectRecord, Pack):
    _cls.__repr__ = _short_repr


def read_dat(path: str | Path, *, common: Pack | str | Path | None = None) -> Pack:
    """Read a pack and automatically load a sibling common.dat for level files."""
    path = Path(path)
    data = path.read_bytes()
    if data.startswith(b"\x1a\0\0\0"):
        return parse_dat(data, is_common=True)
    if common is None:
        sibling = path.with_name("common.dat")
        if sibling.is_file() and path.resolve() != sibling.resolve():
            common = sibling
    if isinstance(common, (str, Path)):
        common = parse_dat(Path(common).read_bytes(), is_common=True)
    return parse_dat(data, common=common)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("info", "list", "export"):
        sub = commands.add_parser(command)
        sub.add_argument("file", type=Path)
        sub.add_argument("--common", type=Path, help="Override the sibling common.dat")
    commands.choices["list"].add_argument("--all", action="store_true", help="Include descendants")
    export = commands.choices["export"]
    export.add_argument("-o", "--output", type=Path)
    export.add_argument("--object", help="Select a named root or descendant")
    args = parser.parse_args()
    try:
        pack = read_dat(args.file, common=args.common)
        if args.command == "info":
            inherited = len(pack.common.resources) if pack.common else 0
            counts = Counter(type(record).__name__ for index, record in pack.resources.items()
                             if index > inherited)
            print(f"{args.file.name} ({pack.size:,} bytes, {pack.size - pack.used_size:,} padding)")
            print(f"{len(pack.records)} load records, {len(pack.roots)} roots, "
                  f"{sum(1 for _ in pack.walk())} nodes, {len(pack.audio)} sounds")
            print(", ".join(f"{count} {kind}" for kind, count in sorted(counts.items())))
        elif args.command == "list":
            for node in pack.walk() if args.all else pack.roots:
                print(f"{node.offset:#010x}  {node.name}")
        else:
            from .export import export_glb

            out = args.output or args.file.with_suffix(".glb")
            summary = export_glb(pack, out, object_name=args.object)
            print(f"{out} ({summary.nodes} nodes, {summary.meshes} meshes, "
                  f"{summary.triangles} triangles, {summary.textures} textures)")
    except (ValueError, OSError, struct.error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
