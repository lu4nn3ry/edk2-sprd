[Components.common]

  # RAM-disk ESP BlockIo producer. The base is a PCD so production and QEMU
  # validation can stage the same FAT image at different addresses.
  Silicon/Spreadtrum/ums9230/Drivers/HawaiiEspDxe/HawaiiEspDxe.inf

# UMS512/T610 drivers copied as placeholders do not match UMS9230/T606 MMIO.
# Keep them disabled until each one is ported and validated on hawaii.
#   Silicon/Spreadtrum/ums9230/Drivers/SprdDisplayDxe/SprdDisplayDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdClockDxe/SprdClockDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdChipInfoDxe/SprdChipInfoDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdGpioDxe/SprdGpioDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdI2CDxe/SprdI2CDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdPmicDxe/SprdPmicDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdSynaS3908TouchDxe/SprdSynaS3908TouchDxe.inf
#   Platform/$(VENDOR_NAME)/ums9230/$(PLATFORM_NAME)/Drivers/SprdButtonDxe/SprdButtonDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdChargerDxe/SprdChargerDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdEmmcDxe/SprdEmmcDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdUsbInitDxe/SprdUsbInitDxe.inf
#   Silicon/Spreadtrum/ums9230/Drivers/SprdMusbDxe/SprdMusbDxe.inf
