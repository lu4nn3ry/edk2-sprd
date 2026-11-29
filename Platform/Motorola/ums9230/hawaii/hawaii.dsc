[Defines]
  VENDOR_NAME                    = Motorola
  PLATFORM_NAME                  = hawaii
  PLATFORM_GUID                  = 5d7bb4c2-13d9-4c8f-9b60-2f37f4e0e32a
  PLATFORM_VERSION               = 0.1
  DSC_SPECIFICATION              = 0x00010019
  OUTPUT_DIRECTORY               = Build/$(PLATFORM_NAME)
  SUPPORTED_ARCHITECTURES        = AARCH64
  BUILD_TARGETS                  = DEBUG|RELEASE
  SKUID_IDENTIFIER               = DEFAULT
  FLASH_DEFINITION               = Platform/Spreadtrum/ums9230/ums9230.fdf
  DEVICE_DXE_FV_COMPONENTS       = Platform/Motorola/ums9230/hawaii/hawaii.fdf.inc

!include Platform/Spreadtrum/ums9230/ums9230.dsc

[BuildOptions.common]
  GCC:*_*_AARCH64_CC_FLAGS = -DENABLE_SIMPLE_INIT -DLOW_RAM -DHAWAII_UBUNTU=1

[PcdsFixedAtBuild.common]
  gSprdTokenSpaceGuid.PcdMipiFrameBufferWidth|720
  gSprdTokenSpaceGuid.PcdMipiFrameBufferHeight|1600

  # DEBUG_CLANG38 FVMAIN is 0x1b657c0 (28.7 MiB).  The stock 15.8 MiB DXE
  # pool at 0x81000000 cannot hold the decompressed FV: DecompressFirstFv()
  # returns EFI_OUT_OF_RESOURCES on hardware before BDS.  Move the pool to
  # the free 0x94400000-0x98400000 window in the stock hawaii FDT (after
  # audio-mem@0x94100000, before the framebuffer at 0x9E000000) and give it
  # 64 MiB, matching the QEMU validation build.  hawaii-qemu.dsc overrides
  # the base back to 0x81000000 for its own PlatformMemoryMapLibQemu map.
  gSprdTokenSpaceGuid.PcdUefiMemPoolBase|0x94400000
  gSprdTokenSpaceGuid.PcdUefiMemPoolSize|0x04000000

  gRenegadePkgTokenSpaceGuid.PcdDeviceVendor|"Motorola"
  gRenegadePkgTokenSpaceGuid.PcdDeviceProduct|"hawaii"
  gRenegadePkgTokenSpaceGuid.PcdDeviceCodeName|"XT2227-1"

  gSprdTokenSpaceGuid.PcdMipiDisplayInitialized|TRUE
