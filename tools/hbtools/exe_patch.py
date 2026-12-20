"""Optional patches to the game exe (`Hyperbowl_unpacked.exe`, SHA-256 below). Each is reversible and checked, and
they can be combined: every patch only rewrites its own byte spans, and the rest of the file must be the original.

`seamless_camera`: the follow camera (CBallCamera, used when a stage sets `lock_forward 0`) keeps its yaw as a plain
angle and steps it toward the ball's heading, which lies in -180..180 degrees. When the ball's heading crosses
straight backwards it jumps from +179 to -179 and the camera swings the long way round. The patch wraps the
camera's yaw into -180..180 and turns it toward the heading the short way (in-game test 18). Code: the turning
step at 0x401EEE jumps to a cave in the `.ray` section (unused bytes after the rebuilt import table).

`xinput`: controller support. Once a frame the game sums the buffered DirectInput mouse motion into an x/y/z total
(0x43DD10, called from the main loop at 0x43BFC8; the trackball is a mouse). The patch adds controller 1's left
stick to that total before the function returns, so the stick rolls the ball like the trackball (it follows
`trackball_force`). XInput is loaded on first use with the game's own LoadLibraryA/GetProcAddress (xinput1_4,
then xinput1_3, then xinput9_1_0); without a controller nothing changes. Code: unused padding at the end of
`.text` (0x4960D0, after the last code at 0x4960C9); the cached function pointer lives in `.ray` (writable).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import struct
from typing import Callable

EXE_SHA256 = "7f431491233264250936897540e0b15ab15e9a209d03eb9e7a9758dfea8aa51a"
PATCHED_SHA256 = "143a8d0b9e219daa4dfe8664f8c9dc51a8b6e41c5761c6da536998e6a450e86f"  # seamless_camera on
BASE = 0x400000

# seamless_camera
HOOK = 0x401EEE          # cmp byte [ebp+0xc], bl ; jne 0x401f35  (5 bytes)
HOOK_BYTES = bytes.fromhex("385d0c7542")
SNAP = 0x401F35          # fstp [edi+0x298]: store the target angle as is
STEP = 0x401EF3          # the normal stepping code
CAVE = 0x570E80          # .ray section: zeros after the import table (ends at 0x570E72) and before the file ends
CAVE_SIZE = 0xB0
CONSTANTS = 0xA0         # pi, -pi, 2pi after the code

# xinput
XHOOK = 0x43DD97         # pop edi ; pop esi ; add esp, 10h  (then ret 4): the end of the mouse-total function
XHOOK_BYTES = bytes.fromhex("5f5e83c410")
XCODE = 0x4960D0         # .text padding up to 0x496200
XCODE_SIZE = 0x130
XSTATE = 0x570F40        # .ray: XInputGetState pointer once loaded (1 = not available)
LOAD_LIBRARY = 0x497174  # import address table entries
GET_PROC_ADDRESS = 0x4970E0
STICK_DEAD_ZONE = 7849   # XINPUT_GAMEPAD_LEFT_THUMB_DEADZONE
STICK_SHIFT = 10         # stick (+-32767) / 1024 = up to 31 mouse counts per frame


class PatchError(ValueError):
    pass


def _va_to_offset(data: bytes, va: int) -> int:
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    sections = struct.unpack_from("<H", data, pe + 6)[0]
    table = pe + 24 + struct.unpack_from("<H", data, pe + 20)[0]
    for i in range(sections):
        _, vsize, vaddr, rsize, raw = struct.unpack_from("<8sIIII", data, table + 40 * i)
        if vaddr <= va - BASE < vaddr + max(vsize, rsize):
            return raw + va - BASE - vaddr
    raise ValueError(f"address {va:#x} is not in the exe")


class Asm:
    """A tiny x86 emitter with 8-bit jumps to labels."""

    def __init__(self, origin: int) -> None:
        self.origin, self.out, self.labels, self.fixups = origin, bytearray(), {}, []

    def emit(self, code: bytes) -> None:
        self.out.extend(code)

    def label(self, name: str) -> None:
        self.labels[name] = len(self.out)

    def jump(self, opcode: bytes, label: str) -> None:
        self.emit(opcode + b"\x00")
        self.fixups.append((len(self.out) - 1, label, 1))

    def jump32(self, opcode: bytes, label: str) -> None:
        """jmp (e9) or jcc (0f 8x) with a 32-bit offset to a label."""
        self.emit(opcode + b"\x00\x00\x00\x00")
        self.fixups.append((len(self.out) - 4, label, 4))

    def far(self, opcode: bytes, target: int) -> None:
        """jmp/jcc rel32 to an absolute address."""
        self.emit(opcode + struct.pack("<i", target - (self.origin + len(self.out) + len(opcode) + 4)))

    def finish(self, size: int) -> bytes:
        for position, label, width in self.fixups:
            rel = self.labels[label] - (position + width)
            if width == 1:
                assert -128 <= rel <= 127, label
                self.out[position] = rel & 0xFF
            else:
                self.out[position:position + 4] = struct.pack("<i", rel)
        assert len(self.out) <= size, (len(self.out), size)
        return bytes(self.out) + bytes(size - len(self.out))


def _jump(source: int, target: int) -> bytes:
    return b"\xe9" + struct.pack("<i", target - (source + 5))


def _camera_code() -> bytes:
    """x87 code; on entry st0 = the ball's heading (radians), edi = the camera."""
    consts = CAVE + CONSTANTS
    pi, neg_pi, two_pi = consts, consts + 4, consts + 8
    yaw = b"\x98\x02\x00\x00"  # [edi+0x298]
    a = Asm(CAVE)

    def wrap(tag: str) -> None:
        """Bring st0 into [-pi, pi]; NaN falls through untouched."""
        a.label(f"{tag}hi")
        a.emit(b"\xd9\x05" + struct.pack("<I", pi))        # fld [pi]
        a.emit(b"\xd8\xd9")                                 # fcomp st(1)
        a.emit(b"\xdf\xe0")                                 # fnstsw ax
        a.emit(b"\x80\xe4\x45\x80\xfc\x01")                 # and ah,45h ; cmp ah,1  (pi < x)
        a.jump(b"\x75", f"{tag}lo")                         # jne lo
        a.emit(b"\xd8\x25" + struct.pack("<I", two_pi))     # fsub [2pi]
        a.jump(b"\xeb", f"{tag}hi")
        a.label(f"{tag}lo")
        a.emit(b"\xd9\x05" + struct.pack("<I", neg_pi))     # fld [-pi]
        a.emit(b"\xd8\xd9")                                 # fcomp st(1)
        a.emit(b"\xdf\xe0")                                 # fnstsw ax
        a.emit(b"\x80\xe4\x45")                             # and ah,45h  (zero: -pi > x)
        a.jump(b"\x75", f"{tag}ok")                         # jnz ok
        a.emit(b"\xd8\x05" + struct.pack("<I", two_pi))     # fadd [2pi]
        a.jump(b"\xeb", f"{tag}lo")
        a.label(f"{tag}ok")

    a.emit(b"\xd9\x87" + yaw)          # fld [edi+298h]       st0 = yaw, st1 = heading
    wrap("a")
    a.emit(b"\xd9\x97" + yaw)          # fst [edi+298h]       keep the yaw wrapped
    a.emit(b"\xd8\xe9")                # fsubr st0, st1       st0 = heading - yaw
    wrap("b")
    a.emit(b"\xd8\x87" + yaw)          # fadd [edi+298h]      st0 = yaw + shortest turn
    a.emit(b"\xdd\xd9")                # fstp st(1)           replaces the heading
    a.emit(b"\x38\x5d\x0c")            # cmp byte [ebp+0ch], bl  (the original instruction)
    a.far(b"\x0f\x85", SNAP)           # jne SNAP
    a.far(b"\xe9", STEP)               # jmp STEP
    code = a.finish(CONSTANTS) + struct.pack("<fff", math.pi, -math.pi, 2 * math.pi)
    return code + bytes(CAVE_SIZE - len(code))


def _xinput_code() -> bytes:
    """On entry (from XHOOK): edi = the int[3] mouse total (x, y, z), the stack as at the hook."""
    a = Asm(XCODE)
    names = [b"xinput1_4.dll\0", b"xinput1_3.dll\0", b"xinput9_1_0.dll\0", b"XInputGetState\0"]
    strings = XCODE + XCODE_SIZE - sum(map(len, names))
    addresses = []
    for name in names:
        addresses.append(strings)
        strings += len(name)
    state = struct.pack("<I", XSTATE)

    a.emit(b"\x60")                                         # pushad
    a.emit(b"\xa1" + state)                                 # mov eax, [XSTATE]
    a.emit(b"\x83\xf8\x01")                                 # cmp eax, 1   (XInput not available)
    a.jump32(b"\x0f\x84", "done")
    a.emit(b"\x85\xc0")                                     # test eax, eax
    a.jump(b"\x75", "have")
    for address in addresses[:3]:
        a.emit(b"\x68" + struct.pack("<I", address))        # push "xinput….dll"
        a.emit(b"\xff\x15" + struct.pack("<I", LOAD_LIBRARY))
        a.emit(b"\x85\xc0")
        a.jump(b"\x75", "library")
    a.jump(b"\xeb", "missing")
    a.label("library")
    a.emit(b"\x68" + struct.pack("<I", addresses[3]))       # push "XInputGetState"
    a.emit(b"\x50")                                         # push eax (module)
    a.emit(b"\xff\x15" + struct.pack("<I", GET_PROC_ADDRESS))
    a.emit(b"\x85\xc0")
    a.jump(b"\x75", "store")
    a.label("missing")
    a.emit(b"\xc7\x05" + state + struct.pack("<I", 1))      # mov dword [XSTATE], 1
    a.jump(b"\xeb", "done")
    a.label("store")
    a.emit(b"\xa3" + state)                                 # mov [XSTATE], eax
    a.label("have")
    a.emit(b"\x83\xec\x10")                                 # sub esp, 16      XINPUT_STATE on the stack
    a.emit(b"\x54")                                         # push esp
    a.emit(b"\x6a\x00")                                     # push 0           controller 1
    a.emit(b"\xff\xd0")                                     # call eax         (stdcall)
    a.emit(b"\x85\xc0")
    a.jump(b"\x75", "restore")                              # not connected

    def stick(offset: int, tag: str) -> None:
        a.emit(b"\x0f\xbf\x44\x24" + bytes([offset]))       # movsx eax, word [esp+offset]
        a.emit(b"\x3d" + struct.pack("<i", STICK_DEAD_ZONE))  # cmp eax, DZ
        a.jump(b"\x7d", f"{tag}ok")                         # jge ok
        a.emit(b"\x3d" + struct.pack("<i", -STICK_DEAD_ZONE))
        a.jump(b"\x7e", f"{tag}ok")                         # jle ok
        a.emit(b"\x31\xc0")                                 # xor eax, eax     inside the dead zone
        a.label(f"{tag}ok")
        a.emit(b"\xc1\xf8" + bytes([STICK_SHIFT]))          # sar eax, SHIFT

    stick(8, "x")                                           # sThumbLX
    a.emit(b"\x01\x07")                                     # add [edi], eax       right = mouse right
    stick(10, "y")                                          # sThumbLY (up is positive)
    a.emit(b"\x29\x47\x04")                                 # sub [edi+4], eax     up = mouse forward
    a.label("restore")
    a.emit(b"\x83\xc4\x10")                                 # add esp, 16
    a.label("done")
    a.emit(b"\x61")                                         # popad
    a.emit(XHOOK_BYTES)                                     # the original pop edi ; pop esi ; add esp, 10h
    a.emit(b"\xc2\x04\x00")                                 # ret 4
    return a.finish(XCODE_SIZE - sum(map(len, names))) + b"".join(names)


@dataclass(frozen=True)
class Patch:
    name: str
    label: str
    spans: Callable[[], list[tuple[int, bytes, bytes]]]   # (address, original bytes, patched bytes)


PATCHES = {
    "seamless_camera": Patch("seamless_camera", "Seamless camera turning", lambda: [
        (HOOK, HOOK_BYTES, _jump(HOOK, CAVE)),
        (CAVE, bytes(CAVE_SIZE), _camera_code()),
    ]),
    "xinput": Patch("xinput", "Controller support (left stick rolls the ball)", lambda: [
        (XHOOK, XHOOK_BYTES, _jump(XHOOK, XCODE)),
        (XCODE, bytes(XCODE_SIZE), _xinput_code()),
    ]),
}


def _span(data: bytes, address: int, size: int) -> bytes:
    offset = _va_to_offset(data, address)
    return data[offset:offset + size] if offset + size <= len(data) else b""


def patch_state(data: bytes, name: str) -> bool | None:
    """True if patched, False if not, None if this isn't an exe the patch knows (or its bytes are mixed)."""
    try:
        spans = PATCHES[name].spans()
        current = [_span(data, address, len(before)) for address, before, _ in spans]
    except (ValueError, struct.error):
        return None
    if all(c == after for c, (_, _, after) in zip(current, spans)):
        return True
    if all(c == before for c, (_, before, _) in zip(current, spans)):
        return False
    return None


def _write(data: bytearray, spans, on: bool) -> None:
    for address, before, after in spans:
        offset = _va_to_offset(bytes(data), address)
        data[offset:offset + len(before)] = after if on else before


def original_of(data: bytes) -> bytes | None:
    """The exe with every known patch removed, if that is exactly the original; else None."""
    out = bytearray(data)
    for name, patch in PATCHES.items():
        state = patch_state(data, name)
        if state is None:
            return None
        if state:
            _write(out, patch.spans(), False)
    out = bytes(out)
    return out if hashlib.sha256(out).hexdigest() == EXE_SHA256 else None


def set_patch(data: bytes, name: str, on: bool) -> bytes:
    if original_of(data) is None:
        raise PatchError("This HyperBowl exe isn't the version the patches were made for")
    if patch_state(data, name) == on:
        return data
    out = bytearray(data)
    _write(out, PATCHES[name].spans(), on)
    return bytes(out)


# the editor and tests from before the second patch
def seamless_camera_state(data: bytes) -> bool | None:
    return patch_state(data, "seamless_camera") if original_of(data) is not None else None


def set_seamless_camera(data: bytes, on: bool) -> bytes:
    return set_patch(data, "seamless_camera", on)
