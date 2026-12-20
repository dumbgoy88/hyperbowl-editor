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
`trackball_force`). The stick is a speed, like moving a mouse steadily: STICK_SPEED counts per second at full tilt
(STEER_SPEED sideways),
by elapsed time (timeGetTime), so the frame rate doesn't change how hard it pushes. XInput is loaded on first use with the game's own LoadLibraryA/GetProcAddress (xinput1_4,
then xinput1_3, then xinput9_1_0); without a controller nothing changes. Code: unused padding at the end of
`.text` (0x4960D0, after the last code at 0x4960C9); its data (function pointer, clock, remainders, names) lives
in `.ray` (writable, 0x570F40).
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
XSTATE = 0x570F40        # .ray data: XInputGetState pointer once loaded (1 = not available), then
XLAST = XSTATE + 4       #   the last poll time (timeGetTime, ms),
XACC = XSTATE + 8        #   x and y remainders (stick units x ms),
XSTRINGS = XSTATE + 0x10 #   and the DLL/function names
XDATA_SIZE = 0x50
TIME_GET_TIME = 0x4972A4
LOAD_LIBRARY = 0x497174  # import address table entries
GET_PROC_ADDRESS = 0x4970E0
STICK_DEAD_ZONE = 7849   # XINPUT_GAMEPAD_LEFT_THUMB_DEADZONE
STICK_SPEED = 1500       # mouse counts per second at full stick forward/back (v2 600, v3 1200)
STEER_SPEED = 2250       # sideways: 1.5x forward, so steering responds more (v3 used STICK_SPEED for both)
STICK_RANGE = 32767 - STICK_DEAD_ZONE
STICK_DIVISOR = STICK_RANGE * 1000 // STICK_SPEED   # (stick beyond the dead zone) x ms / this = counts
STEER_DIVISOR = STICK_RANGE * 1000 // STEER_SPEED
MAX_STEP_MS = 50         # a long frame (loading, a pause) counts as 50 ms, so a held stick can't fling the ball
XINPUT_NAMES = [b"xinput1_4.dll\0", b"xinput1_3.dll\0", b"xinput9_1_0.dll\0", b"XInputGetState\0"]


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


def _xinput_addresses() -> list[int]:
    addresses, at = [], XSTRINGS
    for name in XINPUT_NAMES:
        addresses.append(at)
        at += len(name)
    assert at <= XSTATE + XDATA_SIZE
    return addresses


def _xinput_data() -> bytes:
    data = bytes(XSTRINGS - XSTATE) + b"".join(XINPUT_NAMES)
    return data + bytes(XDATA_SIZE - len(data))


def _xinput_code() -> bytes:
    """On entry (from XHOOK): edi = the int[3] mouse total (x, y, z), the stack as at the hook.

    Adds the left stick at STICK_SPEED counts/s at full tilt forward/back and STEER_SPEED sideways, by elapsed time (frame-rate independent, like a
    mouse), keeping the fractions between frames."""
    a = Asm(XCODE)
    addresses = _xinput_addresses()
    state, last = struct.pack("<I", XSTATE), struct.pack("<I", XLAST)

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
    a.jump32(b"\xe9", "done")
    a.label("store")
    a.emit(b"\xa3" + state)                                 # mov [XSTATE], eax
    a.label("have")
    a.emit(b"\x83\xec\x10")                                 # sub esp, 16      XINPUT_STATE on the stack
    a.emit(b"\x54")                                         # push esp
    a.emit(b"\x6a\x00")                                     # push 0           controller 1
    a.emit(b"\xff\xd0")                                     # call eax         (stdcall)
    a.emit(b"\x85\xc0")
    a.jump32(b"\x0f\x85", "restore")                         # not connected
    a.emit(b"\xff\x15" + struct.pack("<I", TIME_GET_TIME))  # call [timeGetTime]
    a.emit(b"\x8b\x0d" + last)                              # mov ecx, [XLAST]
    a.emit(b"\xa3" + last)                                  # mov [XLAST], eax
    a.emit(b"\x29\xc8")                                     # sub eax, ecx     ms since the last poll
    a.emit(b"\x85\xc9")                                     # test ecx, ecx    first poll: no time yet
    a.jump(b"\x75", "timed")
    a.emit(b"\x31\xc0")                                     # xor eax, eax
    a.label("timed")
    a.emit(b"\x83\xf8" + bytes([MAX_STEP_MS]))              # cmp eax, MAX (unsigned: a backwards clock too)
    a.jump(b"\x76", "step")
    a.emit(b"\xb8" + struct.pack("<I", MAX_STEP_MS))        # mov eax, MAX
    a.label("step")
    a.emit(b"\x89\xc3")                                     # mov ebx, eax     ms

    def stick(offset: int, accumulator: int, divisor: int, tag: str) -> None:
        a.emit(b"\x0f\xbf\x44\x24" + bytes([offset]))       # movsx eax, word [esp+offset]
        a.emit(b"\x3d" + struct.pack("<i", STICK_DEAD_ZONE))  # cmp eax, DZ
        a.jump(b"\x7e", f"{tag}low")
        a.emit(b"\x2d" + struct.pack("<i", STICK_DEAD_ZONE))  # sub eax, DZ
        a.jump(b"\xeb", f"{tag}scale")
        a.label(f"{tag}low")
        a.emit(b"\x3d" + struct.pack("<i", -STICK_DEAD_ZONE))
        a.jump(b"\x7c", f"{tag}neg")
        a.emit(b"\x31\xc0")                                 # xor eax, eax     inside the dead zone
        a.jump(b"\xeb", f"{tag}scale")
        a.label(f"{tag}neg")
        a.emit(b"\x05" + struct.pack("<i", STICK_DEAD_ZONE))  # add eax, DZ
        a.label(f"{tag}scale")
        a.emit(b"\x0f\xaf\xc3")                             # imul eax, ebx    x ms
        a.emit(b"\x03\x05" + struct.pack("<I", accumulator)) # add eax, [remainder]
        a.emit(b"\x99")                                     # cdq
        a.emit(b"\xb9" + struct.pack("<I", divisor))        # mov ecx, divisor
        a.emit(b"\xf7\xf9")                                 # idiv ecx         eax counts, edx remainder
        a.emit(b"\x89\x15" + struct.pack("<I", accumulator)) # mov [remainder], edx

    stick(8, XACC, STEER_DIVISOR, "x")                      # sThumbLX
    a.emit(b"\x01\x07")                                     # add [edi], eax       right = mouse right
    stick(10, XACC + 4, STICK_DIVISOR, "y")                 # sThumbLY (up is positive)
    a.emit(b"\x29\x47\x04")                                 # sub [edi+4], eax     up = mouse forward
    a.label("restore")
    a.emit(b"\x83\xc4\x10")                                 # add esp, 16
    a.label("done")
    a.emit(b"\x61")                                         # popad
    a.emit(XHOOK_BYTES)                                     # the original pop edi ; pop esi ; add esp, 10h
    a.emit(b"\xc2\x04\x00")                                 # ret 4
    return a.finish(XCODE_SIZE)


# Earlier released versions, so an exe patched by them is still recognised, can be updated and reverted.
# xinput 1 (2026-12-19, commit 4275b16): the stick as a per-frame push (/1024, up to 31 counts per frame), so its
# strength depended on the frame rate.
XINPUT_1_CODE = bytes.fromhex(
    "60a1400f570083f8010f849800000085c0755068c5614900ff157471490085c0752068d3614900ff157471490085c075"
    "1168e1614900ff157471490085c07502eb1068f161490050ff15e070490085c0750cc705400f570001000000eb49a340"
    "0f570083ec10546a00ffd085c075350fbf4424083da91e00007d093d57e1ffff7e0231c0c1f80a01070fbf44240a3da9"
    "1e00007d093d57e1ffff7e0231c0c1f80a29470483c410615f5e83c410c2040000000000000000000000000000000000"
    "000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"
    "000000000078696e707574315f342e646c6c0078696e707574315f332e646c6c0078696e707574395f315f302e646c6c"
    "0058496e707574476574537461746500"
)


# xinput 3 (commit a22da24): 1,200 counts per second on both axes.
XINPUT_3_CODE = bytes.fromhex(
    "60a1400f570083f8010f840801000085c0755368500f5700ff157471490085c07520685e0f5700ff157471490085c075"
    "11686c0f5700ff157471490085c07502eb10687c0f570050ff15e070490085c0750fc705400f570001000000e9b60000"
    "00a3400f570083ec10546a00ffd085c00f859e000000ff15a47249008b0d440f5700a3440f570029c885c9750231c083"
    "f8327605b83200000089c30fbf4424083da91e00007e072da91e0000eb103d57e1ffff7c0431c0eb0505a91e00000faf"
    "c30305480f570099b91d510000f7f98915480f570001070fbf44240a3da91e00007e072da91e0000eb103d57e1ffff7c"
    "0431c0eb0505a91e00000fafc303054c0f570099b91d510000f7f989154c0f570029470483c410615f5e83c410c20400"
    "00000000000000000000000000000000"
)
# xinput 2 (commit 4284075): by elapsed time like now, at 600 counts per second.
XINPUT_2_CODE = bytes.fromhex(
    "60a1400f570083f8010f840801000085c0755368500f5700ff157471490085c07520685e0f5700ff157471490085c075"
    "11686c0f5700ff157471490085c07502eb10687c0f570050ff15e070490085c0750fc705400f570001000000e9b60000"
    "00a3400f570083ec10546a00ffd085c00f859e000000ff15a47249008b0d440f5700a3440f570029c885c9750231c083"
    "f8327605b83200000089c30fbf4424083da91e00007e072da91e0000eb103d57e1ffff7c0431c0eb0505a91e00000faf"
    "c30305480f570099b93aa20000f7f98915480f570001070fbf44240a3da91e00007e072da91e0000eb103d57e1ffff7c"
    "0431c0eb0505a91e00000fafc303054c0f570099b93aa20000f7f989154c0f570029470483c410615f5e83c410c20400"
    "00000000000000000000000000000000"
)


@dataclass(frozen=True)
class Patch:
    name: str
    label: str
    spans: Callable[[], list[tuple[int, bytes, bytes]]]   # (address, original bytes, patched bytes)
    # earlier versions, newest first; each covers the same addresses as `spans` (unchanged bytes: after = before)
    old: tuple[Callable[[], list[tuple[int, bytes, bytes]]], ...] = ()

    def versions(self) -> list[list[tuple[int, bytes, bytes]]]:
        """Current version first."""
        return [self.spans()] + [old() for old in self.old]


PATCHES = {
    "seamless_camera": Patch("seamless_camera", "Seamless camera turning", lambda: [
        (HOOK, HOOK_BYTES, _jump(HOOK, CAVE)),
        (CAVE, bytes(CAVE_SIZE), _camera_code()),
    ]),
    "xinput": Patch("xinput", "Controller support (left stick rolls the ball)", lambda: [
        (XHOOK, XHOOK_BYTES, _jump(XHOOK, XCODE)),
        (XCODE, bytes(XCODE_SIZE), _xinput_code()),
        (XSTATE, bytes(XDATA_SIZE), _xinput_data()),
    ], old=(lambda: [
        (XHOOK, XHOOK_BYTES, _jump(XHOOK, XCODE)),
        (XCODE, bytes(XCODE_SIZE), XINPUT_3_CODE),
        (XSTATE, bytes(XDATA_SIZE), _xinput_data()),
    ], lambda: [
        (XHOOK, XHOOK_BYTES, _jump(XHOOK, XCODE)),
        (XCODE, bytes(XCODE_SIZE), XINPUT_2_CODE),
        (XSTATE, bytes(XDATA_SIZE), _xinput_data()),
    ], lambda: [
        (XHOOK, XHOOK_BYTES, _jump(XHOOK, XCODE)),
        (XCODE, bytes(XCODE_SIZE), XINPUT_1_CODE),
        (XSTATE, bytes(XDATA_SIZE), bytes(XDATA_SIZE)),
    ],)),
}


def _span(data: bytes, address: int, size: int) -> bytes:
    offset = _va_to_offset(data, address)
    return data[offset:offset + size] if offset + size <= len(data) else b""


def patch_version(data: bytes, name: str) -> int | None:
    """0 if not patched, 1 for the current version, 2, 3… for older ones, None if unknown (or mixed bytes)."""
    try:
        versions = PATCHES[name].versions()
        current = [_span(data, address, len(before)) for address, before, _ in versions[0]]
    except (ValueError, struct.error):
        return None
    if all(c == before for c, (_, before, _) in zip(current, versions[0])):
        return 0
    for number, spans in enumerate(versions, 1):
        if all(c == after for c, (_, _, after) in zip(current, spans)):
            return number
    return None


def patch_state(data: bytes, name: str) -> bool | None:
    """True if patched (any version), False if not, None if this isn't an exe the patch knows."""
    version = patch_version(data, name)
    return None if version is None else version > 0


def _write(data: bytearray, spans, on: bool) -> None:
    for address, before, after in spans:
        offset = _va_to_offset(bytes(data), address)
        data[offset:offset + len(before)] = after if on else before


def original_of(data: bytes) -> bytes | None:
    """The exe with every known patch (any version) removed, if that is exactly the original; else None."""
    out = bytearray(data)
    for name, patch in PATCHES.items():
        version = patch_version(data, name)
        if version is None:
            return None
        if version:
            _write(out, patch.versions()[version - 1], False)
    out = bytes(out)
    return out if hashlib.sha256(out).hexdigest() == EXE_SHA256 else None


def set_patch(data: bytes, name: str, on: bool) -> bytes:
    """Add (the current version of) a patch, updating an older one, or remove it."""
    if original_of(data) is None:
        raise PatchError("This HyperBowl exe isn't the version the patches were made for")
    version = patch_version(data, name)
    if version == (1 if on else 0):
        return data
    out = bytearray(data)
    if version:
        _write(out, PATCHES[name].versions()[version - 1], False)
    if on:
        _write(out, PATCHES[name].spans(), True)
    return bytes(out)


# the editor and tests from before the second patch
def seamless_camera_state(data: bytes) -> bool | None:
    return patch_state(data, "seamless_camera") if original_of(data) is not None else None


def set_seamless_camera(data: bytes, on: bool) -> bytes:
    return set_patch(data, "seamless_camera", on)
