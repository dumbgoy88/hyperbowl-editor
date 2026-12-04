"""Print the CSceneLoader command dispatch for the documented PE build."""
import argparse
from pathlib import Path

from capstone import CS_ARCH_X86, CS_MODE_32, Cs
from capstone.x86 import X86_OP_IMM, X86_REG_EDI
import pefile


def commands(executable):
    pe = pefile.PE(str(executable), fast_load=True)
    image_base = pe.OPTIONAL_HEADER.ImageBase
    decoder = Cs(CS_ARCH_X86, CS_MODE_32)
    decoder.detail = True
    start, stop = 0x423C44, 0x424717
    command = None
    for insn in decoder.disasm(pe.get_data(start - image_base, stop - start), start):
        if insn.mnemonic == "mov" and insn.operands[0].reg == X86_REG_EDI:
            operand = insn.operands[1]
            if operand.type == X86_OP_IMM and 0x4B314C <= operand.imm <= 0x4B33C4:
                name = pe.get_string_at_rva(operand.imm - image_base).decode("ascii")
                if command is None or command[0] != name:
                    command = (name, insn.address)
        if command and insn.mnemonic == "call" and insn.operands[0].type == X86_OP_IMM:
            target = insn.operands[0].imm
            if target != 0x412C70:
                yield (*command, target)
                command = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    args = parser.parse_args()
    for name, dispatch, handler in commands(args.exe):
        print(f"{name:26s} {dispatch:#010x} {handler:#010x}")


if __name__ == "__main__":
    main()
