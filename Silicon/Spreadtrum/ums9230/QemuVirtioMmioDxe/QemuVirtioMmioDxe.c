/** @file

  QEMU-only validation driver: enumerate the fixed virtio-mmio transport slots
  of the `virt` machine and install the VirtIo Device Protocol on each one.

  This driver is built only into hawaii-qemu.dsc. It is never part of a
  flashable boot.img and never runs on the Moto E32.

  Copyright (c) 2026, hawaii-ubuntu contributors

  SPDX-License-Identifier: BSD-2-Clause-Patent
**/

#include <Uefi.h>
#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/DebugLib.h>
#include <Library/DevicePathLib.h>
#include <Library/IoLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/VirtioMmioDeviceLib.h>
#include <Guid/VirtioMmioTransport.h>
#include <IndustryStandard/Virtio095.h>

//
// qemu-system-aarch64 -M virt maps up to 32 virtio-mmio devices starting at
// 0x0a000000, with a 0x200 byte register window each. No DT node is available
// because the firmware carries the hawaii DTB, so probe the magic directly.
//
#define QEMU_VIRTIO_MMIO_BASE   0x0A000000ULL
#define QEMU_VIRTIO_MMIO_STRIDE 0x200ULL
#define QEMU_VIRTIO_MMIO_SLOTS  32

#pragma pack (1)
typedef struct {
  VENDOR_DEVICE_PATH          Vendor;
  UINT64                      PhysBase;
  EFI_DEVICE_PATH_PROTOCOL    End;
} QEMU_VIRTIO_TRANSPORT_DEVICE_PATH;
#pragma pack ()

EFI_STATUS
EFIAPI
QemuVirtioMmioDxeEntry (
  IN EFI_HANDLE        ImageHandle,
  IN EFI_SYSTEM_TABLE  *SystemTable
  )
{
  UINTN                           Index;
  PHYSICAL_ADDRESS                Base;
  EFI_HANDLE                      Handle;
  QEMU_VIRTIO_TRANSPORT_DEVICE_PATH  *DevicePath;
  EFI_STATUS                      Status;

  for (Index = 0; Index < QEMU_VIRTIO_MMIO_SLOTS; Index++) {
    Base = QEMU_VIRTIO_MMIO_BASE + Index * QEMU_VIRTIO_MMIO_STRIDE;
    if (MmioRead32 ((UINTN)Base + VIRTIO_MMIO_OFFSET_MAGIC) != VIRTIO_MMIO_MAGIC) {
      continue;
    }

    DevicePath = AllocatePool (sizeof (*DevicePath));
    if (DevicePath == NULL) {
      return EFI_OUT_OF_RESOURCES;
    }

    CopyGuid (&DevicePath->Vendor.Guid, &gVirtioMmioTransportGuid);
    DevicePath->PhysBase = Base;
    SetDevicePathNodeLength (
      &DevicePath->Vendor,
      sizeof (*DevicePath) - sizeof (DevicePath->End)
      );
    SetDevicePathEndNode (&DevicePath->End);

    Handle = NULL;
    Status = gBS->InstallProtocolInterface (
                    &Handle,
                    &gEfiDevicePathProtocolGuid,
                    EFI_NATIVE_INTERFACE,
                    DevicePath
                    );
    if (EFI_ERROR (Status)) {
      FreePool (DevicePath);
      continue;
    }

    Status = VirtioMmioInstallDevice (Base, Handle);
    if (EFI_ERROR (Status)) {
      DEBUG ((DEBUG_WARN, "QemuVirtioMmioDxe: slot %u @ 0x%Lx failed: %r\n",
              Index, Base, Status));
      gBS->UninstallProtocolInterface (
             Handle,
             &gEfiDevicePathProtocolGuid,
             DevicePath
             );
      FreePool (DevicePath);
      continue;
    }

    DEBUG ((DEBUG_INFO, "QemuVirtioMmioDxe: slot %u @ 0x%Lx installed\n",
            Index, Base));
  }

  return EFI_SUCCESS;
}
