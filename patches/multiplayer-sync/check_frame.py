"""Offline regression for the two x64 blocks in frame.S.

Run with uv run --with unicorn python patches/multiplayer-sync/check_frame.py.
No game, Steam connection, or guest account is required.
"""

from pathlib import Path
from struct import pack, unpack
import subprocess
from tempfile import TemporaryDirectory

from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_HOOK_CODE
from unicorn import x86_const as reg

HERE = Path(__file__).resolve().parent / "runtime"
TICKS, INPUTS, SEND, GLOBAL = 0x42e3be, 0x42e573, 0x405600, 0x126763c
STATE, PLAYER, STACK = 0x200000, 0x201000, 0x202000
MASK = 0xffffffff


def assemble():
    with TemporaryDirectory() as folder:
        obj = Path(folder) / "frame.o"
        data = Path(folder) / "frame.bin"
        subprocess.run(["x86_64-w64-mingw32-gcc", "-c", HERE / "frame.S", "-o", obj], check=True)
        subprocess.run(["x86_64-w64-mingw32-objcopy", "-O", "binary", "-j", ".rdata", obj, data], check=True)
        code = data.read_bytes()[:92]
        assert code in (HERE / "MultiplayerSync.dll").read_bytes()
        return code[:65], code[65:]


def main():
    ticks, inputs = assemble()
    cpu = Uc(UC_ARCH_X86, UC_MODE_64)
    for addr in (TICKS, SEND, GLOBAL, PLAYER, STATE, STACK):
        cpu.mem_map(addr & ~0xfff, 4096)
    cpu.mem_write(TICKS, ticks)
    cpu.mem_write(INPUTS, inputs)
    cpu.mem_write(SEND, b"\xc3")  # return immediately from the simulated send
    cpu.mem_write(STATE + 0x130, pack("<Q", PLAYER))
    cpu.reg_write(reg.UC_X86_REG_RDI, STATE)
    cpu.reg_write(reg.UC_X86_REG_RSP, STACK + 0x800)
    sent = []

    def collect(machine, address, size, data):
        assert machine.reg_read(reg.UC_X86_REG_RCX) == PLAYER
        sent.append(machine.reg_read(reg.UC_X86_REG_EDX))

    cpu.hook_add(UC_HOOK_CODE, collect, begin=SEND, end=SEND)
    cases = 0
    for host in (False, True):
        cpu.mem_write(STATE + 0x120, pack("<Q", int(host)))
        for old in (0, 420, MASK - 1, MASK):
            for due in range(1, 13):
                elapsed = (due + .125) * .025
                for register, value in [(reg.UC_X86_REG_XMM0, elapsed), (reg.UC_X86_REG_XMM2, .025)]:
                    cpu.reg_write(register, int.from_bytes(pack("<f", value), "little"))
                cpu.reg_write(reg.UC_X86_REG_RCX, PLAYER)
                cpu.mem_write(PLAYER + 0x30c, pack("<I", old))
                cpu.emu_start(TICKS, TICKS + len(ticks), count=100)
                now, left, count = unpack("<If4xI", cpu.mem_read(PLAYER + 0x30c, 16))
                assert count == min(due, 2 if host else 3)
                assert now == (old + count) & MASK and abs(left - (elapsed - count*.025)) < 1e-6
                assert cpu.mem_read(GLOBAL, 4) == pack("<I", now)
                if not host:
                    for requested in (count, 0):
                        sent.clear()
                        cpu.reg_write(reg.UC_X86_REG_EBX, requested)
                        cpu.reg_write(reg.UC_X86_REG_ESI, now)
                        cpu.emu_start(INPUTS, INPUTS + len(inputs), count=100)
                        assert sent == [(now-i) & MASK for i in reversed(range(requested or 1))]
                cases += 1
    print(f"{cases} simulated host/guest frames passed, including tick wrap and input ordering")


if __name__ == "__main__":
    main()
