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
def test_standalone_patcher_exe(tmp_path, original):
    """tools/patcher builds a Windows patcher that matches the editor's patch, reverts, and refuses other exes."""
    import subprocess
    root = Path(__file__).resolve().parents[1]
    patcher = tmp_path / "patcher.exe"
    subprocess.run(["bash", str(root / "tools/patcher/build.sh"), str(patcher)], check=True, capture_output=True)
    exe = tmp_path / "Hyperbowl_unpacked.exe"
    exe.write_bytes(original)
    # a prefix of its own (kept between runs), so the test never touches the user's Wine prefixes
    env = dict(os.environ, WINEDEBUG="-all", WINEPREFIX=str(root / ".pytest_cache" / "wineprefix"))

    def run(*args):
        return subprocess.run(["wine", str(patcher), *args], cwd=tmp_path, env=env, capture_output=True,
                              timeout=120).returncode

    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    assert run("/yes", "/quiet") == 0 and digest(exe) == P.PATCHED_SHA256
    assert digest(tmp_path / "Hyperbowl_unpacked.original.exe") == P.EXE_SHA256
    assert run("/quiet") == 1 and digest(exe) == P.PATCHED_SHA256      # not confirmed: unchanged
    assert run("/yes", "/quiet") == 0 and digest(exe) == P.EXE_SHA256  # removes it
    exe.write_bytes(original[:-1] + b"x")
    assert run("/yes", "/quiet") == 2 and exe.read_bytes() == original[:-1] + b"x"


def test_patcher_header_matches_exe_patch(original):
    """patch_data.h (committed, generated) must hold exactly what hbtools.exe_patch writes."""
    import re
    root = Path(__file__).resolve().parents[1]
    header = (root / "tools/patcher/patch_data.h").read_text()
    arrays = {name: bytes(int(b, 16) for b in re.findall(r"0x([0-9a-f]{2})\b", body))
              for name, body in re.findall(r"(\w+)\[\d*\] = \{(.*?)\};", header, re.S)}
    patched = P.set_seamless_camera(original, True)
    for i, (va, size) in enumerate(((P.HOOK, 5), (P.CAVE, P.CAVE_SIZE))):
        offset = P._va_to_offset(original, va)
        assert f"{{0x{offset:x}u, {size}u, SPAN{i}_BEFORE, SPAN{i}_AFTER}}" in header
        assert arrays[f"SPAN{i}_BEFORE"] == original[offset:offset + size]
        assert arrays[f"SPAN{i}_AFTER"] == patched[offset:offset + size]
    assert arrays["PATCHED_SHA"].hex() == P.PATCHED_SHA256 and arrays["ORIGINAL_SHA"].hex() == P.EXE_SHA256
