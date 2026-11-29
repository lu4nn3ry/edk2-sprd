// per-device BSP DXEs
//
// The copied UMS512 ACPI tables describe the wrong SoC (GIC at 0x12000000,
// T610 CPU topology).  Until native UMS9230 tables are generated, Linux boots
// from the stock device tree and UEFI does not publish misleading ACPI.
//
// FILE FREEFORM = 7E374E25-8E01-4FEE-87F2-390C23C606CD {
//   SECTION RAW = Silicon/Spreadtrum/ums9230/AcpiTables/DSDT/DSDT.aml
//   SECTION RAW = Silicon/Spreadtrum/ums9230/AcpiTables/BuiltIn/CSRT.aml
//   SECTION RAW = Silicon/Spreadtrum/ums9230/AcpiTables/BuiltIn/DBG2.aml
//   SECTION RAW = Silicon/Spreadtrum/ums9230/AcpiTables/BuiltIn/FACS.aml
//   SECTION RAW = Silicon/Spreadtrum/ums9230/AcpiTables/BuiltIn/FADT.aml
//   SECTION RAW = Silicon/Spreadtrum/ums9230/AcpiTables/BuiltIn/GTDT.aml
//   SECTION RAW = Silicon/Spreadtrum/ums9230/AcpiTables/BuiltIn/MADT.aml
//   SECTION UI = "AcpiTables"
// }

// Mainline device tree blob is supplied by the Android boot image.
