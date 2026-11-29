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
  GCC:*_*_AARCH64_CC_FLAGS = -DENABLE_SIMPLE_INIT -DLOW_RAM

[PcdsFixedAtBuild.common]
  gSprdTokenSpaceGuid.PcdMipiFrameBufferWidth|720
  gSprdTokenSpaceGuid.PcdMipiFrameBufferHeight|1600

  gRenegadePkgTokenSpaceGuid.PcdDeviceVendor|"Motorola"
  gRenegadePkgTokenSpaceGuid.PcdDeviceProduct|"hawaii"
  gRenegadePkgTokenSpaceGuid.PcdDeviceCodeName|"XT2227-1"

  gSprdTokenSpaceGuid.PcdMipiDisplayInitialized|TRUE
