"""Optional patches to the game exe (`Hyperbowl_unpacked.exe`, SHA-256 below). Each is reversible and checked.

`seamless_camera`: the follow camera (CBallCamera, used when a stage sets `lock_forward 0`) keeps its yaw as a plain
angle and steps it toward the ball's heading, which lies in -180..180 degrees. When the ball's heading crosses
straight backwards it jumps from +179 to -179 and the camera swings the long way round. The patch wraps the
camera's yaw into -180..180 and turns it toward the heading the short way (in-game test 18). Code: the turning
step at 0x401EEE jumps to a cave in the `.ray` section (unused bytes after the rebuilt import table).
"""
from __future__ import annotations

import math
import struct

EXE_SHA256 = "7f431491233264250936897540e0b15ab15e9a209d03eb9e7a9758dfea8aa51a"
PATCHED_SHA256 = "143a8d0b9e219daa4dfe8664f8c9dc51a8b6e41c5761c6da536998e6a450e86f"  # seamless_camera on
BASE = 0x400000
HOOK = 0x401EEE          # cmp byte [ebp+0xc], bl ; jne 0x401f35  (5 bytes)
HOOK_BYTES = bytes.fromhex("385d0c7542")
SNAP = 0x401F35          # fstp [edi+0x298]: store the target angle as is
STEP = 0x401EF3          # the normal stepping code
CAVE = 0x570E80          # .ray section: zeros after the import table (ends at 0x570E72) and before the file ends
CAVE_SIZE = 0xB0
CONSTANTS = 0xA0         # pi, -pi, 2pi after the code


def _va_to_offset(data: bytes, va: int) -> int:
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    sections = struct.unpack_from("<H", data, pe + 6)[0]
    table = pe + 24 + struct.unpack_from("<H", data, pe + 20)[0]
    for i in range(sections):
        _, vsize, vaddr, rsize, raw = struct.unpack_from("<8sIIII", data, table + 40 * i)
        if vaddr <= va - BASE < vaddr + max(vsize, rsize):
            return raw + va - BASE - vaddr
    raise ValueError(f"address {va:#x} is not in the exe")


def _cave_code() -> bytes:
    """x87 code; on entry st0 = the ball's heading (radians), edi = the camera."""
    consts = CAVE + CONSTANTS
    pi, neg_pi, two_pi = consts, consts + 4, consts + 8
    yaw = b"\x98\x02\x00\x00"  # [edi+0x298]
    out = bytearray()
    labels: dict[str, int] = {}
    fixups: list[tuple[int, str, int]] = []  # (position of rel, label, size)

    def emit(code: bytes) -> None:
        out.extend(code)

    def jump(opcode: bytes, label: str) -> None:
        emit(opcode + b"\x00")
        fixups.append((len(out) - 1, label, 1))

    def wrap(tag: str) -> None:
        """Bring st0 into [-pi, pi]; NaN falls through untouched."""
        labels[f"{tag}hi"] = len(out)
        emit(b"\xd9\x05" + struct.pack("<I", pi))        # fld [pi]
        emit(b"\xd8\xd9")                                 # fcomp st(1)
        emit(b"\xdf\xe0")                                 # fnstsw ax
        emit(b"\x80\xe4\x45\x80\xfc\x01")                 # and ah,45h ; cmp ah,1  (pi < x)
        jump(b"\x75", f"{tag}lo")                         # jne lo
        emit(b"\xd8\x25" + struct.pack("<I", two_pi))     # fsub [2pi]
        jump(b"\xeb", f"{tag}hi")
        labels[f"{tag}lo"] = len(out)
        emit(b"\xd9\x05" + struct.pack("<I", neg_pi))     # fld [-pi]
        emit(b"\xd8\xd9")                                 # fcomp st(1)
        emit(b"\xdf\xe0")                                 # fnstsw ax
        emit(b"\x80\xe4\x45")                             # and ah,45h  (zero: -pi > x)
        jump(b"\x75", f"{tag}ok")                         # jnz ok
        emit(b"\xd8\x05" + struct.pack("<I", two_pi))     # fadd [2pi]
        jump(b"\xeb", f"{tag}lo")
        labels[f"{tag}ok"] = len(out)

    emit(b"\xd9\x87" + yaw)          # fld [edi+298h]       st0 = yaw, st1 = heading
    wrap("a")
    emit(b"\xd9\x97" + yaw)          # fst [edi+298h]       keep the yaw wrapped
    emit(b"\xd8\xe9")                # fsubr st0, st1       st0 = heading - yaw
    wrap("b")
    emit(b"\xd8\x87" + yaw)          # fadd [edi+298h]      st0 = yaw + shortest turn
    emit(b"\xdd\xd9")                # fstp st(1)           replaces the heading
    emit(b"\x38\x5d\x0c")            # cmp byte [ebp+0ch], bl  (the original instruction)
    emit(b"\x0f\x85" + struct.pack("<i", SNAP - (CAVE + len(out) + 6)))
    emit(b"\xe9" + struct.pack("<i", STEP - (CAVE + len(out) + 5)))
    for position, label, _ in fixups:
        rel = labels[label] - (position + 1)
        assert -128 <= rel <= 127
        out[position] = rel & 0xFF
    assert len(out) <= CONSTANTS
    out.extend(bytes(CONSTANTS - len(out)))
    out.extend(struct.pack("<fff", math.pi, -math.pi, 2 * math.pi))
    out.extend(bytes(CAVE_SIZE - len(out)))
    assert len(out) == CAVE_SIZE
    return bytes(out)


def _hook() -> bytes:
    return b"\xe9" + struct.pack("<i", CAVE - (HOOK + 5))


class PatchError(ValueError):
    pass


def seamless_camera_state(data: bytes) -> bool | None:
    """True if patched, False if original, None if this isn't an exe the patch knows."""
    hook = _va_to_offset(data, HOOK)
    cave = _va_to_offset(data, CAVE)
    code = _cave_code()
    if data[hook:hook + 5] == _hook() and data[cave:cave + len(code)] == code:
        return True
    if data[hook:hook + 5] == HOOK_BYTES and len(data[cave:cave + CAVE_SIZE]) == CAVE_SIZE \
            and not any(data[cave:cave + CAVE_SIZE]):
        return False
    return None


def set_seamless_camera(data: bytes, on: bool) -> bytes:
    state = seamless_camera_state(data)
    if state is None:
        raise PatchError("This HyperBowl exe isn't the version the camera patch was made for")
    if state == on:
        return data
    out = bytearray(data)
    if _va_to_offset(data, CAVE) + CAVE_SIZE > len(data):
        raise PatchError("The exe is shorter than expected")
    hook = _va_to_offset(data, HOOK)
    cave = _va_to_offset(data, CAVE)
    out[hook:hook + 5] = _hook() if on else HOOK_BYTES
    out[cave:cave + CAVE_SIZE] = _cave_code() if on else bytes(CAVE_SIZE)
    return bytes(out)
