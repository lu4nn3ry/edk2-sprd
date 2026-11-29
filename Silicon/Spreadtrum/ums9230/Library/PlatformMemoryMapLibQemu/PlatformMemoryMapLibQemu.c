#include <Library/BaseLib.h>
#include <Library/PlatformMemoryMapLib.h>

/*
 * QEMU `virt` validation map for hawaii.  Every region is 4 KiB aligned because
 * ArmConfigureMmu() rejects unaligned descriptors with EFI_INVALID_PARAMETER.
 * The firmware itself still lives at 0x80800000 (BootShim copies it there),
 * so the SEC/DXE address assumptions remain identical to the board build.
 */
static ARM_MEMORY_REGION_DESCRIPTOR_EX gQemuMemoryDescriptorEx[] = {
    /* Name               Address     Length      HobOption  ResourceAttribute    ArmAttributes
                                                            ResourceType          MemoryType */

    /* QEMU virt peripherals */
    {"GICD",              0x08000000, 0x00020000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"GICC",              0x08010000, 0x00010000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"GICR",              0x080A0000, 0x00100000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"PL011",             0x09000000, 0x00001000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    /* QEMU virt virtio-mmio transport slots (0x0a000000 + 32 * 0x200). */
    {"VirtioMMIO",        0x0A000000, 0x00010000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},

    /* DRAM visible to QEMU: 0x40000000 - 0x140000000 */
    {"Low RAM",           0x40000000, 0x40000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"Pre-DDR",           0x80000000, 0x00080000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"BootShim",          0x80080000, 0x00040000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"Free RAM 0",        0x800C0000, 0x0033C000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"CPU Vectors",       0x803FC000, 0x00001000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
    {"Free RAM 1",        0x803FD000, 0x0002B000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"UEFI Stack",        0x80480000, 0x00040000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"SEC Heap",          0x80680000, 0x00100000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"MMU PageTables",    0x80780000, 0x00040000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    /* PrePi stores the QEMU-provided DTB pointer here. On the board this
     * lives at 0x82000000, but that address is inside the QEMU DXE heap and
     * gets overwritten before KernelFdtDxe reads it. */
    {"DTB Store",         0x807C0000, 0x00001000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
    {"UEFI FD",           0x80800000, 0x00800000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
    {"DXE Heap",          0x81000000, 0x04000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"Main RAM 1",        0x85000000, 0x3B000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"Main RAM 2",        0xC0000000, 0x40000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},

    /* Terminator */
    {"Terminator", 0, 0, 0, 0, 0, 0, 0}
};

ARM_MEMORY_REGION_DESCRIPTOR_EX *GetPlatformMemoryMap()
{
  return gQemuMemoryDescriptorEx;
}
