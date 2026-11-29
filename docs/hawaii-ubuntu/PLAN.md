# hawaii / UMS9230 → Ubuntu ARM64 (edk2-sprd)

Branch: `hawaii-ubuntu`. Fork: `lu4nn3ry/edk2-sprd` (upstream `hxzbaka/edk2-sprd`).

Backlog persistente: [`TODO.md`](TODO.md).

## Objetivo

Bootar Ubuntu ARM64 no Moto E32 (`hawaii`, UMS9230/T606) usando UEFI `edk2-sprd`, sem gravar `boot_b` e sem `fastboot flash`/`erase`/`boot`.

## Regras de segurança

- `boot_b` é sagrado: somente leitura. Backup das partições `_b` em `/home/luan/unixnu/backups/hawaii-b-20261129/`.
- `boot_a` pode ser testado; sempre com hash antes/depois e restauração para slot `_b`.
- Nada de flash até o payload UEFI ter provado execução em emulação ou ciclo controlado com marcadores reais.
- `fastboot boot` não conta: neste aparelho reporta OKAY mas não executa a imagem.
- `UNIXNU:`/`DARWINBOOT:` literais em relatório não são evidência de boot.

## Dados concretos do hawaii

Fonte: DTB stock extraído de `boot_a` em `0x2125840` (175402 bytes) e firmware UniXNU existente.

| Item | Valor |
|---|---|
| SoC | Unisoc UMS9230 / Tiger T606 |
| DRAM | 4 GiB a `0x80000000` (MemTotal ≈ 3.4 GiB) |
| GICD | `0x10000000` (0x20000) |
| GICR | `0x10040000` (0x100000), stride `0x20000` |
| Timer PPIs | 13/14/11/10 (UEFI); timer MMIO `0x64470000` |
| Watchdog | `0x644e0000`, `sprd,wdt-r2p0-fiq`, chave `0xe551` |
| UART1 | `0x200B0000` (desligado no SEC; DEBUG vai para ramoops/framebuffer) |
| SDHCI | `0x201A0000` |
| UFS | `0x20200000` |
| DPU | `0x31000000` |
| DSI | `0x31100000` |
| GPIO | `0x641B0000` |
| EIC | `0x641000A0` |
| PMIC SPI | `0x64200000` |
| Pinctrl | `0x64710000` |
| Framebuffer | `0x9E000000`, 720x1600x32 |
| Ramoops | `0xFFF80000`, 256 KiB, `PRZ_SIG=0x43474244` |
| BootShim load | `0x80080000` |
| UEFI FD | base `0x80800000`, size `0x800000` (8 MiB) |
| boot.img | header v2, kernel offset `0x8000`, ramdisk `0x5400000`, tags `0x100`, pagesize 2048 |

Painel real (confirmado por `dmesg`): `lcd_nt36525c_boe_mipi_fhd`, 720x1600, 4 lanes, bitclock `0xce0e0`, arq startup do DTBO stock em `/tmp/opencode/dontpad/hawaii-dt/dtbo-0.dts`.

## Arquitetura escolhida

1. **UEFI**: portar UMS512/T610 → UMS9230/T606 no `edk2-sprd`, reaproveitando os fatos de memória/GIC/timer/display do firmware `uefi-hawaii`.
2. **Kernel**: usar `codeberg.org/ums9230-mainline/linux` branch `ums9230` (suporte SoC já existe) + DTS de board `ums9230-moto-hawaii.dts` derivado do DTB stock, dos exemplos `kg5n-mainline` e `s681ln-mainline`, e driver de painel NT36525C.
3. **Ubuntu**:rootfs ARM64 em imagem (inicialmente initramfs/rootfs mínima; depois Ubuntu base com systemd), boot via SimpleInit/GRUB ou carga direta do kernel EFI.

## Ordem de trabalho

- [x] Fork `hxzbaka/edk2-sprd` → `lu4nn3ry/edk2-sprd`, clone e submodules.
- [x] Branch `hawaii-ubuntu`.
- [x] Backup somente leitura das partições `_b`.
- [x] Configs `configs/ums9230.conf` e `configs/devices/hawaii.conf`.
- [x] Árvore `Platform/Spreadtrum/ums9230` e `Silicon/Spreadtrum/ums9230` adaptada.
- [x] Board `Platform/Motorola/ums9230/hawaii` com DSC/FDF/button driver.
- [x] BootShim hawaii-safe integrado ao `build.sh`.
- [x] Build do firmware sem flash; emitir `uefi-hawaii-kernel`.
- [x] `boot.img` v2 com DTB stock e AVB `add_hash_footer`, gerado pelo build.
- [x] DTS mainline e config do kernel hawaii (`configs/hawaii-kernel.config`, `configs/hawaii-board.dts`) com build local validado no gate 3 (`ae6c234`). Falta o driver do painel NT36525C e a config Ubuntu.
- [x] Prova em QEMU/serial de SEC → PEI → DXE → BDS (gate 1, commit `35bfd95`). Boot application estável via `UEFI Shell` (gate 4, `776aad9`), handoff Linux/initramfs (gate 5, `e3c5408`) e Ubuntu Base/systemd com login serial (gate 6, `validation/REGRESSION-20261129-180240.md`). Falta apenas a prova em hardware.
- [ ] Ciclo único controlado em `boot_a`, restaurando slot `_b`.

## Referências locais

- DTB stock: `/tmp/opencode/dontpad/hawaii-dt/hawaii-stock.dtb`
- DTBO decompilado: `/tmp/opencode/dontpad/hawaii-dt/dtbo-0.dts`
- Kernel UMS9230: `/home/luan/unixnu/reference/linux-ums9230` (clone em background)
- Portos de referência: `/home/luan/unixnu/reference/kg5n-mainline`, `/home/luan/unixnu/reference/s681ln-mainline`
- Firmware antigo: `/home/luan/unixnu/hawaii-unixnu/.local/work/restart-hawaii/uefi-hawaii`
