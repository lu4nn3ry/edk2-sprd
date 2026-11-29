/** @file
  Publish the hawaii RAM-disk ESP as a BlockIo device.

  The production BootShim copies an 8 MiB FAT32 image from the Android boot
  image's kernel region to 0x82100000 (a BsData carveout in the stock hawaii
  memory map).  DiskIo -> PartitionDxe -> FatDxe then expose it as fs0: without
  any SoC storage driver, which lets the UEFI Shell read the staged payload.
  This module never writes to the device and does not depend on UFS.
**/

#include <Uefi.h>
#include <Protocol/BlockIo.h>
#include <Protocol/DevicePath.h>
#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/DebugLib.h>
#include <Library/DevicePathLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/PcdLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiDriverEntryPoint.h>

#define HAWAII_ESP_SIZE       0x00800000ULL
#define HAWAII_ESP_BLOCK_SIZE 512U

#define HAWAII_ESP_SIGNATURE SIGNATURE_32 ('H', 'E', 'S', 'P')

STATIC CONST EFI_GUID mHawaiiEspDeviceGuid = {
  0x2f6d7b91, 0x9c34, 0x4a1e,
  { 0xb7, 0x2d, 0x5c, 0x88, 0x0a, 0xd1, 0x4e, 0x63 }
};

typedef struct {
  UINTN                    Signature;
  EFI_BLOCK_IO_PROTOCOL    BlockIo;
  EFI_BLOCK_IO_MEDIA       Media;
  VENDOR_DEVICE_PATH       Vendor;
  EFI_DEVICE_PATH_PROTOCOL End;
} HAWAII_ESP_DEVICE;

STATIC
EFI_STATUS
EFIAPI
HawaiiEspReset (
  IN  EFI_BLOCK_IO_PROTOCOL  *This,
  IN  BOOLEAN                ExtendedVerification
  )
{
  return EFI_SUCCESS;
}

STATIC
EFI_STATUS
EFIAPI
HawaiiEspReadBlocks (
  IN  EFI_BLOCK_IO_PROTOCOL  *This,
  IN  UINT32                 MediaId,
  IN  EFI_LBA                Lba,
  IN  UINTN                  BufferSize,
  OUT VOID                   *Buffer
  )
{
  UINT64  Offset;
  UINT64  Base = FixedPcdGet64 (PcdHawaiiEspBase);

  if ((This == NULL) || (Buffer == NULL)) {
    return EFI_INVALID_PARAMETER;
  }
  if (MediaId != This->Media->MediaId) {
    return EFI_MEDIA_CHANGED;
  }
  if ((BufferSize == 0) ||
      ((BufferSize % HAWAII_ESP_BLOCK_SIZE) != 0) ||
      (Lba > (This->Media->LastBlock))) {
    return EFI_INVALID_PARAMETER;
  }

  Offset = MultU64x32 ((UINT64)Lba, HAWAII_ESP_BLOCK_SIZE);
  if ((Offset + BufferSize) > HAWAII_ESP_SIZE) {
    return EFI_INVALID_PARAMETER;
  }

  CopyMem (Buffer, (VOID *)(UINTN)(Base + Offset), BufferSize);
  return EFI_SUCCESS;
}

STATIC
EFI_STATUS
EFIAPI
HawaiiEspWriteBlocks (
  IN  EFI_BLOCK_IO_PROTOCOL  *This,
  IN  UINT32                 MediaId,
  IN  EFI_LBA                Lba,
  IN  UINTN                  BufferSize,
  IN  VOID                   *Buffer
  )
{
  return EFI_WRITE_PROTECTED;
}

STATIC
EFI_STATUS
EFIAPI
HawaiiEspFlushBlocks (
  IN  EFI_BLOCK_IO_PROTOCOL  *This
  )
{
  return EFI_SUCCESS;
}

EFI_STATUS
EFIAPI
HawaiiEspDxeEntryPoint (
  IN  EFI_HANDLE        ImageHandle,
  IN  EFI_SYSTEM_TABLE  *SystemTable
  )
{
  EFI_STATUS          Status;
  HAWAII_ESP_DEVICE   *Dev;
  EFI_HANDLE          Handle;
  CONST UINT8         *BootSector;
  UINT64              Base = FixedPcdGet64 (PcdHawaiiEspBase);

  BootSector = (CONST UINT8 *)(UINTN)Base;
  if ((BootSector[0] != 0xEB) && (BootSector[0] != 0xE9)) {
    DEBUG ((DEBUG_WARN, "HawaiiEspDxe: no FAT boot sector at 0x%llx\n", Base));
    return EFI_NOT_FOUND;
  }

  Dev = AllocateZeroPool (sizeof (*Dev));
  if (Dev == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }

  Dev->Signature = HAWAII_ESP_SIGNATURE;
  Dev->Media.MediaId = 1;
  Dev->Media.RemovableMedia = FALSE;
  Dev->Media.MediaPresent = TRUE;
  Dev->Media.LogicalPartition = FALSE;
  Dev->Media.ReadOnly = TRUE;
  Dev->Media.WriteCaching = FALSE;
  Dev->Media.BlockSize = HAWAII_ESP_BLOCK_SIZE;
  Dev->Media.IoAlign = 0;
  Dev->Media.LastBlock = (HAWAII_ESP_SIZE / HAWAII_ESP_BLOCK_SIZE) - 1;

  Dev->BlockIo.Revision = EFI_BLOCK_IO_PROTOCOL_REVISION;
  Dev->BlockIo.Media = &Dev->Media;
  Dev->BlockIo.Reset = HawaiiEspReset;
  Dev->BlockIo.ReadBlocks = HawaiiEspReadBlocks;
  Dev->BlockIo.WriteBlocks = HawaiiEspWriteBlocks;
  Dev->BlockIo.FlushBlocks = HawaiiEspFlushBlocks;

  Dev->Vendor.Header.Type = HARDWARE_DEVICE_PATH;
  Dev->Vendor.Header.SubType = HW_VENDOR_DP;
  SetDevicePathNodeLength (&Dev->Vendor.Header, sizeof (Dev->Vendor));
  CopyGuid (&Dev->Vendor.Guid, &mHawaiiEspDeviceGuid);
  SetDevicePathEndNode (&Dev->End);

  Handle = NULL;
  Status = gBS->InstallMultipleProtocolInterfaces (
                  &Handle,
                  &gEfiBlockIoProtocolGuid, &Dev->BlockIo,
                  &gEfiDevicePathProtocolGuid, &Dev->Vendor,
                  NULL
                  );
  if (EFI_ERROR (Status)) {
    FreePool (Dev);
    return Status;
  }

  DEBUG ((DEBUG_INFO, "HawaiiEspDxe: RAM ESP 0x%llx + 0x%llx as BlockIo\n",
          Base, (UINT64)HAWAII_ESP_SIZE));
  return EFI_SUCCESS;
}
