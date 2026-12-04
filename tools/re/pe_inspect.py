"""Inspect the original game's PE by string, absolute reference, or address."""
import argparse
import struct
from pathlib import Path

import capstone
import pefile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, default=Path("research/original/Hyperbowl_unpacked.exe"))
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--string", help="Find string bytes and references to their addresses")
    action.add_argument("--xref", type=lambda value: int(value, 0), help="Find refs to a virtual address")
    action.add_argument("--disasm", type=lambda value: int(value, 0), help="Disassemble from a virtual address")
    parser.add_argument("--size", type=lambda value: int(value, 0), default=0x100)
    args = parser.parse_args()
    pe = pefile.PE(str(args.exe))
    base = pe.OPTIONAL_HEADER.ImageBase
    code = next(section for section in pe.sections if section.Name.rstrip(b"\0") == b".text")
    code_va = base + code.VirtualAddress

    if args.disasm is not None:
        decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
        decoder.skipdata = True
        for insn in decoder.disasm(pe.get_data(args.disasm - base, args.size), args.disasm):
            print(f"{insn.address:08x}  {insn.mnemonic:8} {insn.op_str}")
        return

    addresses = [args.xref]
    if args.string is not None:
        addresses = [
            base + pe.get_rva_from_offset(match)
            for match in occurrences(pe.__data__[:].lower(), args.string.lower().encode())
        ]
    data = code.get_data()
    for address in addresses:
        print(f"Address {address:#010x}")
        for match in occurrences(data, struct.pack("<I", address)):
            print(f"  absolute operand at {code_va + match:#010x}")
        if args.xref is not None:
            for match, opcode in enumerate(data[:-4]):
                if opcode in (0xE8, 0xE9):
                    relative, = struct.unpack_from("<i", data, match + 1)
                    if code_va + match + 5 + relative == address:
                        print(f"  relative call/jump at {code_va + match:#010x}")


def occurrences(data, needle):
    offset = data.find(needle)
    while offset != -1:
        yield offset
        offset = data.find(needle, offset + 1)


if __name__ == "__main__":
    main()
