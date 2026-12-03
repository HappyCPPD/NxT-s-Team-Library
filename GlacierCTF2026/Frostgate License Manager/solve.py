#!/usr/bin/env python3
"""
Frostgate License Manager (GlacierCTF 2026, rev) -- solve.

The licence check is a Free Pascal binary whose per-byte transform lives in a
self-modifying virtual machine inside the .frost0 section (PE flags
IMAGE_SCN_MEM_EXECUTE | IMAGE_SCN_MEM_WRITE, no read -- that is the section the
interpreter builds its own dispatch table in).

For every position i the check does:

    tmp   = VM1(key[i], state, i)
    ok   |= expected[i] ^ tmp
    state = VM2(state, key[i], i)

with state starting at len ^ 0xdeadbeef, len forced to 0x28. So the flag is
recovered by treating VM1 as an oracle: for each i, sweep b in 0..255 until
VM1(b, state, i) == expected[i], then advance state with VM2. Both VM entry
points are emulated with Unicorn; they only touch the image and the stack, so no
Windows API stubs are needed.

Run:  python3 solve.py virt.exe
"""
import struct
import sys

from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UcError
from unicorn.x86_const import (
    UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_RBP,
    UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_R8, UC_X86_REG_RAX,
)
from unicorn import (UC_HOOK_INTR, UC_HOOK_MEM_UNMAPPED, UC_HOOK_MEM_WRITE,
                     UC_PROT_ALL)

BASE = 0x100000000
IMG_SIZE = 0x2d000
STACK = 0x200000000
STACK_SIZE = 0x200000
RETMAGIC = 0x300000000

VM1 = 0x100012340          # wrapper called as VM1(key[i], state, i)
VM2 = 0x100012410          # wrapper called as VM2(state, key[i], i)
EXPECTED_VA = 0x100019860  # 40 expected bytes, in .data
CHECK_FN = 0x100012490     # the real 40-byte licence check
GRANTED = 0x100012549
DENIED = 0x100012579

INIT_STATE = 0x28 ^ 0xdeadbeef


def load_sections(exe):
    data = open(exe, "rb").read()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    sectab = pe + 24 + 240
    secs = []
    for i in range(nsec):
        e = data[sectab + i * 40: sectab + i * 40 + 40]
        name = e[:8].rstrip(b"\x00").decode()
        vsz, rva, rsz, roff = struct.unpack_from("<IIII", e, 8)
        secs.append((name, rva, vsz, roff, rsz))
    img = bytearray(IMG_SIZE)
    for name, rva, vsz, roff, rsz in secs:
        if roff == 0:
            continue
        chunk = data[roff:roff + min(rsz, vsz or rsz)]
        img[rva:rva + len(chunk)] = chunk
    return bytes(img)


class VM:
    """Minimal Unicorn harness: call an image address, return eax."""

    def __init__(self, image):
        self.uc = Uc(UC_ARCH_X86, UC_MODE_64)
        self.uc.mem_map(BASE, IMG_SIZE, UC_PROT_ALL)
        self.uc.mem_write(BASE, image)
        self.uc.mem_map(STACK, STACK_SIZE, UC_PROT_ALL)
        self.uc.mem_map(RETMAGIC, 0x1000, UC_PROT_ALL)
        self.uc.hook_add(UC_HOOK_INTR, self._intr)
        self.uc.hook_add(UC_HOOK_MEM_UNMAPPED, self._unmapped)
        # the .frost0 interpreter patches itself; flush translated blocks
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._write, begin=BASE, end=BASE + IMG_SIZE)

    def _intr(self, uc, intno, user):
        print("int %#x at %#x" % (intno, uc.reg_read(UC_X86_REG_RIP)))
        return False

    def _unmapped(self, uc, access, addr, size, value, user):
        print("unmapped %#x at %#x" % (addr, uc.reg_read(UC_X86_REG_RIP)))
        return False

    def _write(self, uc, access, addr, size, value, user):
        uc.ctl_remove_cache(addr & ~0xFFF, (addr + size + 0xFFF) & ~0xFFF)
        return True

    def call(self, func, ecx, edx, r8, max_steps=2_000_000, stops=()):
        uc = self.uc
        stops = set(stops)
        sp = STACK + STACK_SIZE - 0x1000
        uc.mem_write(sp, struct.pack("<Q", RETMAGIC))
        uc.reg_write(UC_X86_REG_RSP, sp)
        uc.reg_write(UC_X86_REG_RBP, sp)
        uc.reg_write(UC_X86_REG_RCX, ecx & 0xFFFFFFFF)
        uc.reg_write(UC_X86_REG_RDX, edx & 0xFFFFFFFF)
        uc.reg_write(UC_X86_REG_R8, r8 & 0xFFFFFFFF)
        uc.reg_write(UC_X86_REG_RIP, func)
        n = 0
        while True:
            pc = uc.reg_read(UC_X86_REG_RIP)
            if pc in stops or pc == RETMAGIC:
                return uc.reg_read(UC_X86_REG_RAX) & 0xFFFFFFFF
            if n > max_steps:
                raise RuntimeError("step limit at %#x" % pc)
            try:
                uc.emu_start(pc, RETMAGIC, count=1)
            except UcError as ex:
                raise RuntimeError("%s at %#x" % (ex, uc.reg_read(UC_X86_REG_RIP)))
            n += 1


def solve(exe):
    image = load_sections(exe)
    vm = VM(image)
    off = lambda va: va - BASE
    expected = image[off(EXPECTED_VA):off(EXPECTED_VA) + 40]

    key = bytearray()
    state = INIT_STATE
    for i in range(40):
        for b in range(256):
            if vm.call(VM1, b, state, i) == expected[i]:
                key.append(b)
                state = vm.call(VM2, state, b, i)
                break
        else:
            raise RuntimeError("no candidate for position %d" % i)
    return bytes(key), vm


def verify(key, vm):
    uc = vm.uc
    uc.mem_write(BASE + 0x260D0, key)                    # key buffer
    uc.mem_write(BASE + 0x26110, struct.pack("<I", 40))  # length
    uc.mem_write(BASE + 0x26120, b"\x00")                # result flag
    vm.call(CHECK_FN, 0, 0, 0, max_steps=5_000_000, stops=(GRANTED, DENIED))
    return uc.mem_read(BASE + 0x26120, 1)[0]


if __name__ == "__main__":
    exe = sys.argv[1] if len(sys.argv) > 1 else "virt.exe"
    key, vm = solve(exe)
    print("key:    %s" % key.decode())
    print("flag:   %s" % key.decode())
    print("verify: %s" % ("ACCESS GRANTED" if verify(key, vm) else "denied"))
