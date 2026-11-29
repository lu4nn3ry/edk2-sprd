#include <Library/BaseLib.h>
#include <Library/PlatformMemoryMapLib.h>

/*
 * Moto E32 (hawaii) / UMS9230 (T606), 4 GiB DRAM.
 *
 * Values come from the stock hawaii FDT and the existing uefi-hawaii port.
 * The UMS512 memory map copied as a template is not valid here: the GIC moved
 * to 0x10000000, UART1 is at 0x200B0000, and the firmware lives at 0x80800000.
 */
static ARM_MEMORY_REGION_DESCRIPTOR_EX gDeviceMemoryDescriptorEx[] = {
    /* Name               Address     Length      HobOption  ResourceAttribute    ArmAttributes
                                                           ResourceType          MemoryType */

    /* Register regions */
    {"GICD",              0x10000000, 0x00020000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"GICR",              0x10040000, 0x00100000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"AP_APB",            0x20000000, 0x00003000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"I2C0-4",            0x20100000, 0x00020000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"SDHCI/SDIO",        0x201A0000, 0x00010000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"UFS",               0x20200000, 0x00010000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"UART1/DEBUG",       0x200B0000, 0x00001000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"DPU",               0x31000000, 0x00002000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"DSI",               0x31100000, 0x00001000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"EIC",               0x64100000, 0x00001000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"GPIO",              0x641B0000, 0x00010000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"PMIC SPI",          0x64200000, 0x00010000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"TIMER",             0x64470000, 0x00001000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"WATCHDOG",          0x644E0000, 0x00010000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"USB",               0x64900000, 0x00002000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},
    {"PINCTRL",           0x64710000, 0x00010000, AddDev, MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE},

    /* DDR carveouts and firmware regions */
    {"Low RAM",           0x80000000, 0x00080000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"BootShim",          0x80080000, 0x00040000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"Free RAM 0",        0x800C0000, 0x0033C000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"CPU Vectors",       0x803FC000, 0x00001000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
    {"Free RAM 1",        0x803FD000, 0x0002B000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"UEFI Stack",        0x80480000, 0x00040000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"SEC Heap",          0x80680000, 0x00100000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"MMU PageTables",    0x80780000, 0x00040000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"UEFI FD",           0x80800000, 0x00800000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
    /* Free RAM 2: the stock 15.8 MiB DXE pool lived here and covered the
     * cboot DTB at 0x81F00000.  Production now puts the DXE heap at
     * 0x94400000 (see hawaii.dsc), leaving this window for the DTB,
     * variable store, reboot escrow, saved FDT pointer and initrd. */
    {"Free RAM 2",        0x81000000, 0x00FD0000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"Variable Store",    0x81FD0000, 0x00020000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"Reboot Escrow",     0x81FF0000, 0x00010000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"FDT",               0x82000000, 0x00100000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"Initrd",            0x82100000, 0x02000000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"Main RAM",          0x84100000, 0x02EF0000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"WCN reserved (FW)", 0x87000000, 0x001A0000, NoHob,  MEM_RES, 0,          Conv,   UNCACHEABLE},
    {"AudioDSP reserved", 0x89000000, 0x00600000, NoHob,  MEM_RES, 0,          Conv,   UNCACHEABLE},
    {"Audio reserved",    0x94100000, 0x00300000, NoHob,  MEM_RES, 0,          Conv,   UNCACHEABLE},
    {"DXE Heap",          0x94400000, 0x04000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"Main RAM 2",        0x98400000, 0x01A00000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"FrameBuffer",       0x9E000000, 0x00AB0000, AddMem, MEM_RES, WRITE_COMBINEABLE, Reserv, WRITE_THROUGH_XN},
    {"Main RAM 3",        0x9EAB0000, 0x01550000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"DDR BIST",          0xA0000000, 0x00001000, NoHob,  MEM_RES, 0,          Conv,   UNCACHEABLE},
    {"Main RAM 4",        0xA0001000, 0x001FF000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"Main RAM 5",        0xA0200000, 0x5FD80000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"Ramoops",           0xFFF80000, 0x00040000, NoHob,  MEM_RES, 0,          Conv,   UNCACHEABLE},

    /* Terminator */
    {"Terminator", 0, 0, 0, 0, 0, 0, 0}
};

ARM_MEMORY_REGION_DESCRIPTOR_EX *GetPlatformMemoryMap()
{
  return gDeviceMemoryDescriptorEx;
}
