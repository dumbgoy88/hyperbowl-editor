"""The seamless camera patch: applies and reverts exactly, and (with `unicorn`) turns the short way round."""
import hashlib
import math
import os
from pathlib import Path
import struct

import pytest

from hbtools import exe_patch as P

CANDIDATES = [Path(os.environ.get("HB_EXE", "")),
              Path(__file__).resolve().parents[1] / "research/original/Hyperbowl_unpacked.exe",
              Path.home() / "Games/Hyperbowl/compat/HyperBowl-unpacked/Hyperbowl_unpacked.exe"]
EXE = next((p for p in CANDIDATES if p.name and p.is_file()), None)
pytestmark = pytest.mark.skipif(EXE is None, reason="needs Hyperbowl_unpacked.exe (HB_EXE)")


@pytest.fixture(scope="module")
def original():
    data = EXE.read_bytes()
    assert hashlib.sha256(data).hexdigest() == P.EXE_SHA256
    return data


def test_patch_applies_and_reverts_exactly(original):
    assert P.seamless_camera_state(original) is False
    patched = P.set_seamless_camera(original, True)
    assert P.seamless_camera_state(patched) is True and len(patched) == len(original)
    assert P.set_seamless_camera(patched, True) == patched
    assert hashlib.sha256(patched).hexdigest() == P.PATCHED_SHA256
    assert hashlib.sha256(P.set_seamless_camera(patched, False)).hexdigest() == P.EXE_SHA256


def test_unknown_exe_is_refused(original):
    broken = bytearray(original)
    offset = P._va_to_offset(original, P.HOOK)
    broken[offset] ^= 0xFF
    assert P.seamless_camera_state(bytes(broken)) is None
    with pytest.raises(P.PatchError):
        P.set_seamless_camera(bytes(broken), True)


def _turn(data, yaw, heading, dt=.05, rate=3.):
    """Run the game's turning step (0x401EEE up to the yaw store) once in an emulator; returns the new yaw."""
    unicorn = pytest.importorskip("unicorn")
    from unicorn import x86_const as R
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    table = pe + 24 + struct.unpack_from("<H", data, pe + 20)[0]
    uc = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
    uc.mem_map(0x400000, 0x180000)
    for i in range(struct.unpack_from("<H", data, pe + 6)[0]):
        _, _, va, size, raw = struct.unpack_from("<8sIIII", data, table + 40 * i)
        uc.mem_write(0x400000 + va, data[raw:raw + size])
    cam, frame, stub = 0x10000000, 0x10001000, 0x10002000
    uc.mem_map(cam, 0x10000)
    uc.mem_write(cam + 0x298, struct.pack("<f", yaw))
    uc.mem_write(cam + 0x2E8, struct.pack("<f", rate))
    uc.mem_write(frame + 8, struct.pack("<ff", dt, 0))
    uc.mem_write(stub + 0x100, struct.pack("<f", heading))
    code = b"\xdb\xe3\xd9\x05" + struct.pack("<I", stub + 0x100)       # fninit ; fld [heading]
    code += b"\xe9" + struct.pack("<i", P.HOOK - (stub + len(code) + 5))
    uc.mem_write(stub, code)
    for register, value in ((R.UC_X86_REG_EDI, cam), (R.UC_X86_REG_EBP, frame), (R.UC_X86_REG_EBX, 0),
                            (R.UC_X86_REG_ESP, 0x1000F000)):
        uc.reg_write(register, value)
    uc.emu_start(stub, 0x401F3B, count=2000)
    return struct.unpack("<f", uc.mem_read(cam + 0x298, 4))[0]


def test_camera_turns_the_short_way_round(original):
    patched = P.set_seamless_camera(original, True)
    step = math.degrees(3 * .05)
    deg = math.radians
    # just past straight backwards: the original swings back, the patch keeps going
    assert math.degrees(_turn(original, deg(170), deg(-170))) == pytest.approx(170 - step, abs=.01)
    assert math.degrees(_turn(patched, deg(170), deg(-170))) == pytest.approx(170 + step, abs=.01)
    # small turns are unchanged
    for yaw, heading in ((10, 40), (40, 10), (-5, 5), (179, 179)):
        assert _turn(patched, deg(yaw), deg(heading)) == pytest.approx(_turn(original, deg(yaw), deg(heading)))
    # following a ball that keeps circling right: the yaw stays wrapped and never swings back
    yaw, heading = 0., 0.
    for _ in range(400):
        heading = (heading + math.pi + .02) % (2 * math.pi) - math.pi
        new = _turn(patched, yaw, heading)
        change = (new - yaw + math.pi) % (2 * math.pi) - math.pi
        assert 0 <= change <= .15 + 1e-4 and -math.pi - 1e-4 <= new <= math.pi + .16
        yaw = new


def test_game_menu_switch_patches_and_restores(qtbot, tmp_path, monkeypatch, original):
    from PySide6.QtWidgets import QMessageBox
    from hbeditor.views.window import MainWindow
    data = tmp_path / "game" / "Data"
    data.mkdir(parents=True)
    exe = data.parent / "Hyperbowl_unpacked.exe"
    exe.write_bytes(original)
    window = MainWindow()
    qtbot.addWidget(window)
    workflow = window.workflow
    monkeypatch.setattr(type(workflow), "target", property(lambda self: data))
    monkeypatch.setattr(type(workflow), "backups", property(lambda self: tmp_path / "backups"))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    assert workflow.seamless_camera() is False
    window.seamless_camera.trigger()  # checkable: turns it on
    assert workflow.seamless_camera() is True
    assert (tmp_path / "backups" / "Hyperbowl_unpacked.original.exe").read_bytes() == original
    workflow.set_seamless_camera(False)
    assert hashlib.sha256(exe.read_bytes()).hexdigest() == P.EXE_SHA256


@pytest.mark.skipif(not all(__import__("shutil").which(t) for t in ("clang", "lld-link", "llvm-dlltool", "wine")),
                    reason="needs clang, lld-link, llvm-dlltool and wine")
def test_standalone_patchers(tmp_path, original, request):
    """tools/patcher builds one Windows patcher per patch; they match the editor's patches, combine, revert, and
    refuse other exes."""
    import subprocess
    root = Path(__file__).resolve().parents[1]
    subprocess.run(["bash", str(root / "tools/patcher/build.sh"), str(tmp_path / "bin")], check=True,
                   capture_output=True)
    camera, controller = (tmp_path / "bin" / f"HyperBowl-{n}-Patcher.exe" for n in ("Seamless-Camera", "Controller"))
    exe = tmp_path / "Hyperbowl_unpacked.exe"
    exe.write_bytes(original)
    # a prefix of its own (kept between runs), so the test never touches the user's Wine prefixes
    env = dict(os.environ, WINEDEBUG="-all", WINEPREFIX=str(root / ".pytest_cache" / "wineprefix"))

    # Keep one Wine server up for all the runs below, and give it no pipes: Wine's background processes hold them
    # open, and every run then waits several seconds for them.
    quiet = dict(env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    request.addfinalizer(lambda: subprocess.run(["wineserver", "-k"], timeout=60, **quiet))
    Path(env["WINEPREFIX"]).mkdir(parents=True, exist_ok=True)
    subprocess.run(["wineserver", "-p"], timeout=60, **quiet)
    subprocess.run(["wineboot", "-u"], timeout=120, **quiet)  # finish a new prefix before the first patcher runs

    def run(patcher, *args):
        return subprocess.run(["wine", str(patcher), str(exe), *args], cwd=tmp_path, timeout=120, **quiet).returncode

    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    assert run(camera, "/yes", "/quiet") == 0 and digest(exe) == P.PATCHED_SHA256
    assert digest(tmp_path / "Hyperbowl_unpacked.original.exe") == P.EXE_SHA256
    assert run(camera, "/quiet") == 1 and digest(exe) == P.PATCHED_SHA256      # not confirmed: unchanged
    assert run(controller, "/yes", "/quiet") == 0                             # adds to the camera patch
    both = P.set_patch(P.set_patch(original, "seamless_camera", True), "xinput", True)
    assert exe.read_bytes() == both
    assert run(camera, "/yes", "/quiet") == 0 and exe.read_bytes() == P.set_patch(original, "xinput", True)
    assert run(controller, "/yes", "/quiet") == 0 and digest(exe) == P.EXE_SHA256
    for older in P.PATCHES["xinput"].old:                                     # older controller patches update
        old = bytearray(original)
        P._write(old, older(), True)
        exe.write_bytes(bytes(old))
        assert run(controller, "/yes", "/quiet") == 0 and exe.read_bytes() == P.set_patch(original, "xinput", True)
    # all patches at once: adds both, updates older ones, and removes both when run again
    every = tmp_path / "bin" / "HyperBowl-All-Patches-Patcher.exe"
    latest = P.set_patch(P.set_patch(original, "seamless_camera", True), "xinput", True)
    exe.write_bytes(original)
    assert run(every, "/yes", "/quiet") == 0 and exe.read_bytes() == latest
    assert run(every, "/yes", "/quiet") == 0 and digest(exe) == P.EXE_SHA256
    mixed = bytearray(P.set_patch(original, "seamless_camera", True))      # camera + the first controller patch
    P._write(mixed, P.PATCHES["xinput"].old[-1](), True)
    exe.write_bytes(bytes(mixed))
    assert run(every, "/yes", "/quiet") == 0 and exe.read_bytes() == latest
    exe.write_bytes(original[:-1] + b"x")
    assert run(controller, "/yes", "/quiet") == 2 and exe.read_bytes() == original[:-1] + b"x"
    assert run(every, "/yes", "/quiet") == 2 and exe.read_bytes() == original[:-1] + b"x"


def test_patcher_header_matches_exe_patch(original):
    """patch_data.h (committed, generated) must hold exactly what hbtools.exe_patch writes."""
    import re
    root = Path(__file__).resolve().parents[1]
    header = (root / "tools/patcher/patch_data.h").read_text()
    arrays = {name: bytes(int(b, 16) for b in re.findall(r"0x([0-9a-f]{2})\b", body))
              for name, body in re.findall(r"(\w+)\[\d*\] = \{(.*?)\};", header, re.S)}
    assert arrays["ORIGINAL_SHA"].hex() == P.EXE_SHA256
    for p, (name, patch) in enumerate(P.PATCHES.items()):
        assert f"#define PATCH_{name.upper()} {p}" in header
        for v, spans in enumerate(patch.versions(), 1):
            for s, (address, before, after) in enumerate(spans):
                offset = P._va_to_offset(original, address)
                assert (f"{{{p}, {v}, 0x{offset:x}u, {len(before)}u, P{p}S{s}_BEFORE, P{p}V{v}S{s}_AFTER}}"
                        in header)
                assert arrays[f"P{p}S{s}_BEFORE"] == original[offset:offset + len(before)] == before
                assert arrays[f"P{p}V{v}S{s}_AFTER"] == after


def _mouse_totals(data, x, y, frames=2, step_ms=16, connected=True, xinput=True, pause_ms=None):
    """Run the patched end of the mouse-total function (0x43DD97) for several frames with a fake XInputGetState and
    a fake clock; returns the summed (x, y) the stick added and the stored XInput state."""
    unicorn = pytest.importorskip("unicorn")
    from unicorn import x86_const as R
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    table = pe + 24 + struct.unpack_from("<H", data, pe + 20)[0]
    uc = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
    uc.mem_map(0x400000, 0x180000)
    for i in range(struct.unpack_from("<H", data, pe + 6)[0]):
        _, _, va, size, raw = struct.unpack_from("<8sIIII", data, table + 40 * i)
        uc.mem_write(0x400000 + va, data[raw:raw + size])
    work, stack, done = 0x10000000, 0x1000F000, 0x10004000
    uc.mem_map(work, 0x10000)
    total, clock = work + 0x100, work + 0x180
    # fake XInputGetState(index, state): stdcall, fills sThumbLX/LY
    get_state = work + 0x200
    code = (b"\x8b\x44\x24\x08" + b"\x66\xc7\x40\x08" + struct.pack("<h", x) + b"\x66\xc7\x40\x0a"
            + struct.pack("<h", y) + b"\x31\xc0\xc2\x08\x00") if connected else b"\xb8\x8f\x04\x00\x00\xc2\x08\x00"
    uc.mem_write(get_state, code)
    # LoadLibraryA / GetProcAddress / timeGetTime through the import table
    stubs = {P.LOAD_LIBRARY: b"\xb8" + struct.pack("<I", 0x12340000 if xinput else 0) + b"\xc2\x04\x00",
             P.GET_PROC_ADDRESS: b"\xb8" + struct.pack("<I", get_state) + b"\xc2\x08\x00",
             P.TIME_GET_TIME: b"\xa1" + struct.pack("<I", clock) + b"\xc3"}
    for i, (entry, stub) in enumerate(stubs.items()):
        uc.mem_write(work + 0x300 + 0x40 * i, stub)
        uc.mem_write(entry, struct.pack("<I", work + 0x300 + 0x40 * i))
    esp = stack - 0x40
    added, now = [0, 0], 100000
    for frame in range(frames):
        now += pause_ms if pause_ms and frame == frames - 1 else step_ms
        uc.mem_write(clock, struct.pack("<I", now))
        uc.mem_write(total, struct.pack("<iii", 5, 7, 0))
        # the stack at the hook: saved edi, saved esi, 16 bytes of locals, return address, the argument
        uc.mem_write(esp, struct.pack("<II", 0xEEEE, 0x5555) + bytes(16) + struct.pack("<II", done, total))
        uc.reg_write(R.UC_X86_REG_ESP, esp)
        uc.reg_write(R.UC_X86_REG_EDI, total)
        uc.emu_start(P.XHOOK, done, count=500)
        assert uc.reg_read(R.UC_X86_REG_ESP) == esp + 0x1C + 4  # ret 4 popped like the original
        assert (uc.reg_read(R.UC_X86_REG_EDI), uc.reg_read(R.UC_X86_REG_ESI)) == (0xEEEE, 0x5555)
        gx, gy, _ = struct.unpack("<iii", uc.mem_read(total, 12))
        added[0] += gx - 5
        added[1] += gy - 7
    return added[0], added[1], struct.unpack("<I", uc.mem_read(P.XSTATE, 4))[0]


def test_left_stick_rolls_like_a_steady_mouse(original):
    patched = P.set_patch(original, "xinput", True)
    second = 61  # the first poll only starts the clock
    gx, gy, state = _mouse_totals(patched, 32767, 32767, frames=second, step_ms=1000 // 60)
    assert state not in (0, 1)
    assert gx == pytest.approx(P.STEER_SPEED, rel=.05) and gy == pytest.approx(-P.STICK_SPEED, rel=.05)
    assert P.STEER_SPEED > P.STICK_SPEED  # steering is more sensitive than rolling forward
    # the same second at 240 fps pushes the same amount: it's by time, not by frame
    fast = _mouse_totals(patched, 32767, 32767, frames=241, step_ms=1000 // 240)[0]
    assert fast == pytest.approx(gx, rel=.05)
    # half tilt beyond the dead zone: half speed; left/down: the other way
    half = P.STICK_DEAD_ZONE + P.STICK_RANGE // 2
    assert _mouse_totals(patched, -half, -half, frames=second, step_ms=16)[:2] == \
        pytest.approx((-P.STEER_SPEED / 2 * .96, P.STICK_SPEED / 2 * .96), rel=.06)
    assert _mouse_totals(patched, 7000, -7000, frames=30)[:2] == (0, 0)          # inside the dead zone
    assert _mouse_totals(patched, 32767, 0, frames=30, connected=False)[:2] == (0, 0)
    assert _mouse_totals(patched, 32767, 0, frames=3, xinput=False) == (0, 0, 1)   # no XInput: tried once
    # a long frame (loading, a pause) counts as MAX_STEP_MS
    paused = _mouse_totals(patched, 32767, 0, frames=2, pause_ms=5000)[0]
    assert paused == P.STICK_RANGE * P.MAX_STEP_MS // P.STEER_DIVISOR


def test_patches_combine_and_revert(original):
    both = P.set_patch(P.set_patch(original, "xinput", True), "seamless_camera", True)
    assert P.patch_state(both, "xinput") and P.patch_state(both, "seamless_camera")
    assert P.original_of(both) == original
    assert P.set_patch(P.set_patch(both, "xinput", False), "seamless_camera", False) == original
    assert hashlib.sha256(P.set_patch(original, "seamless_camera", True)).hexdigest() == P.PATCHED_SHA256


def test_game_menu_controller_switch_keeps_the_true_original(qtbot, tmp_path, monkeypatch, original):
    from PySide6.QtWidgets import QMessageBox
    from hbeditor.views.window import MainWindow
    data = tmp_path / "game" / "Data"
    data.mkdir(parents=True)
    exe = data.parent / "Hyperbowl_unpacked.exe"
    exe.write_bytes(P.set_patch(original, "seamless_camera", True))   # already has the camera patch
    window = MainWindow()
    qtbot.addWidget(window)
    workflow = window.workflow
    monkeypatch.setattr(type(workflow), "target", property(lambda self: data))
    monkeypatch.setattr(type(workflow), "backups", property(lambda self: tmp_path / "backups"))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    assert workflow.exe_patch("xinput") is False and workflow.exe_patch("seamless_camera") is True
    window.controller_support.trigger()
    assert workflow.exe_patch("xinput") is True and workflow.exe_patch("seamless_camera") is True
    assert (tmp_path / "backups" / "Hyperbowl_unpacked.original.exe").read_bytes() == original


@pytest.mark.parametrize("age", [0, 1, 2])  # versions 3 (1,200/s), 2 (600/s), 1 (per frame)
def test_older_controller_patch_is_recognised_updated_and_removed(original, age):
    old = P.PATCHES["xinput"].old[age]()
    v1 = bytearray(P.set_patch(original, "seamless_camera", True))
    P._write(v1, old, True)
    v1 = bytes(v1)
    assert P.patch_version(v1, "xinput") == 2 + age and P.patch_state(v1, "xinput") is True
    assert P.original_of(v1) == original
    updated = P.set_patch(v1, "xinput", True)
    assert P.patch_version(updated, "xinput") == 1 and P.patch_version(updated, "seamless_camera") == 1
    assert updated == P.set_patch(P.set_patch(original, "seamless_camera", True), "xinput", True)
    assert P.set_patch(v1, "xinput", False) == P.set_patch(original, "seamless_camera", True)
