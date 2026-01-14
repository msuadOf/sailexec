"""
RISC-V ISA state representation for symbolic execution.
Models privilege mode, general purpose registers, floating point registers,
vector registers, and CSRs.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Union
from enum import IntEnum


class PrivilegeMode(IntEnum):
    """RISC-V privilege modes."""
    PRV_U = 0  # User mode
    PRV_S = 1  # Supervisor mode
    PRV_H = 2  # Hypervisor mode
    PRV_M = 3  # Machine mode


@dataclass
class GPRState:
    """General Purpose Register state (x0-x31)."""
    regs: List[int]  # Symbolic values or concrete integers

    def __init__(self, xlen: int = 64, symbolic: bool = False):
        """Initialize GPR state.

        Args:
            xlen: XLEN (32 or 64 bits)
            symbolic: Whether registers should be symbolic values
        """
        self.xlen = xlen
        self.regs = [0] * 32

    def __getitem__(self, idx: int) -> int:
        """Get register value (x0 always returns 0)."""
        if idx == 0:
            return 0
        return self.regs[idx & 0x1F]

    def __setitem__(self, idx: int, value: int):
        """Set register value (x0 is read-only)."""
        if idx != 0:
            self.regs[idx & 0x1F] = value & ((1 << self.xlen) - 1)


@dataclass
class FPRState:
    """Floating Point Register state (f0-f31)."""
    regs: List[int]

    def __init__(self, flen: int = 64, symbolic: bool = False):
        """Initialize FPR state.

        Args:
            flen: FLEN (32 or 64 bits)
            symbolic: Whether registers should be symbolic values
        """
        self.flen = flen
        self.regs = [0] * 32

    def __getitem__(self, idx: int) -> int:
        """Get floating point register value."""
        return self.regs[idx & 0x1F]

    def __setitem__(self, idx: int, value: int):
        """Set floating point register value."""
        self.regs[idx & 0x1F] = value & ((1 << self.flen) - 1)


@dataclass
class VPRState:
    """Vector Register state (v0-v31)."""
    regs: List[int]
    vtype: int = 0  # Vector type configuration CSR
    vl: int = 0     # Vector length CSR

    def __init__(self, vlen: int = 128, symbolic: bool = False):
        """Initialize VPR state.

        Args:
            vlen: VLEN (vector register width, e.g., 128 bits)
            symbolic: Whether registers should be symbolic values
        """
        self.vlen = vlen
        self.regs = [0] * 32

    def __getitem__(self, idx: int) -> int:
        """Get vector register value."""
        return self.regs[idx & 0x1F]

    def __setitem__(self, idx: int, value: int):
        """Set vector register value."""
        self.regs[idx & 0x1F] = value & ((1 << self.vlen) - 1)


# Common CSR addresses
class CSRAddr(IntEnum):
    """Common CSR addresses."""
    MSTATUS = 0x300
    MIE = 0x304
    MTVEC = 0x305
    MEPC = 0x341
    MCAUSE = 0x342
    MTVAL = 0x343
    MIP = 0x344
    SATP = 0x180
    SSTATUS = 0x100
    SIE = 0x104
    SEPC = 0x141
    SCAUSE = 0x142
    STVAL = 0x143
    VSTART = 0x008
    VXSAT = 0x009
    VTYPE = 0x20A
    VL = 0x20B
    VLENB = 0x20C


@dataclass
class CSRState:
    """Control and Status Register state."""
    csrs: Dict[int, int]

    def __init__(self, symbolic: bool = False):
        """Initialize CSR state."""
        self.symbolic = symbolic
        self.csrs = {}

    def __getitem__(self, addr: int) -> int:
        """Get CSR value."""
        return self.csrs.get(addr, 0)

    def __setitem__(self, addr: int, value: int):
        """Set CSR value."""
        self.csrs[addr] = value & 0xFFFFFFFF_FFFFFFFF

    def read(self, addr: int) -> int:
        """Read CSR (returns 0 if not set)."""
        return self.csrs.get(addr, 0)

    def write(self, addr: int, value: int):
        """Write CSR."""
        self.csrs[addr] = value & 0xFFFFFFFF_FFFFFFFF


@dataclass
class ISAState:
    """Complete RISC-V ISA state."""
    xlen: int = 64          # XLEN (32 or 64)
    flen: int = 64          # FLEN (32 or 64)
    vlen: int = 128         # VLEN (vector register width)

    # State components
    privilege: int = PrivilegeMode.PRV_M
    gpr: GPRState = field(default_factory=lambda: GPRState())
    fpr: FPRState = field(default_factory=lambda: FPRState())
    vpr: VPRState = field(default_factory=lambda: VPRState())
    csr: CSRState = field(default_factory=lambda: CSRState())

    # Memory (optional, for symbolic memory operations)
    memory: Dict[int, int] = field(default_factory=dict)

    def __post_init__(self):
        """Initialize state components with correct sizes."""
        self.gpr = GPRState(self.xlen)
        self.fpr = FPRState(self.flen)
        self.vpr = VPRState(self.vlen)

    def get_reg(self, idx: int) -> int:
        """Get general purpose register value."""
        return self.gpr[idx]

    def set_reg(self, idx: int, value: int):
        """Set general purpose register value."""
        self.gpr[idx] = value

    def get_freg(self, idx: int) -> int:
        """Get floating point register value."""
        return self.fpr[idx]

    def set_freg(self, idx: int, value: int):
        """Set floating point register value."""
        self.fpr[idx] = value

    def get_vreg(self, idx: int) -> int:
        """Get vector register value."""
        return self.vpr[idx]

    def set_vreg(self, idx: int, value: int):
        """Set vector register value."""
        self.vpr[idx] = value

    def read_csr(self, addr: int) -> int:
        """Read CSR."""
        return self.csr.read(addr)

    def write_csr(self, addr: int, value: int):
        """Write CSR."""
        self.csr.write(addr, value)

    def read_mem(self, addr: int, size: int = 8) -> int:
        """Read from memory."""
        val = 0
        for i in range(size):
            val |= (self.memory.get(addr + i, 0) << (i * 8))
        return val

    def write_mem(self, addr: int, value: int, size: int = 8):
        """Write to memory."""
        for i in range(size):
            self.memory[addr + i] = (value >> (i * 8)) & 0xFF

    def clone(self) -> ISAState:
        """Create a deep copy of the ISA state."""
        new_state = ISAState(
            xlen=self.xlen,
            flen=self.flen,
            vlen=self.vlen,
            privilege=self.privilege
        )
        new_state.gpr.regs = self.gpr.regs.copy()
        new_state.fpr.regs = self.fpr.regs.copy()
        new_state.vpr.regs = self.vpr.regs.copy()
        new_state.csr.csrs = self.csr.csrs.copy()
        new_state.memory = self.memory.copy()
        return new_state
