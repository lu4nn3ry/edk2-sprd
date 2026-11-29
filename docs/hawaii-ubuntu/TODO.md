# hawaii / UMS9230 → Ubuntu ARM64 — TODO

Este arquivo é o backlog persistente do plano. Não há ferramenta `todowrite` neste harness;
a lista vive aqui e é atualizada a cada marco.

## Concluído

- [x] Fork `hxzbaka/edk2-sprd` → `lu4nn3ry/edk2-sprd` e branch `hawaii-ubuntu`.
- [x] Backup somente leitura de todas as partições `_b`.
- [x] Configs `configs/ums9230.conf` e `configs/devices/hawaii.conf`.
- [x] Árvore `Platform/Spreadtrum/ums9230` e `Silicon/Spreadtrum/ums9230`.
- [x] Board `Platform/Motorola/ums9230/hawaii`.
- [x] PCDs de memória/GIC/timer/UART/DXE heap para hawaii.
- [x] `PlatformMemoryMapLib` com mapa hawaii e carveouts não sobrepostos.
- [x] DXEs UMS512 desativados até port dedicado.
- [x] BootShim com `image_size` = payload + header e cópia de `UEFI_SIZE`.
- [x] Fix BaseTools PCCTS para GCC 15 aplicado por patch em `build.sh`.
- [x] FD ampliado para 8 MiB (`0x80800000` + `0x800000`).
- [x] Build DEBUG reproduzível gerando `uefi-hawaii-kernel`.
- [x] DTB stock com wrapper Unisoc preservado em `0x2125800`.
- [x] `tools/pack_hawaii_bootimg.py`: boot.img v2 + AVB `add_hash_footer`.
- [x] Validação estática da geometria, DTB, magic ARM64 e metadados AVB.

## Próximo

- [x] **Provar UEFI em execução até BDS**: SEC → PEI → DXE → BDS provado em QEMU via semihosting; gate 1 em `35bfd95` e `validation/REGRESSION-20261129-164011.md`. Falta handoff estável do boot application para o kernel.
- [ ] **Disarm do watchdog** `0x644e0000` antes do handoff.
- [ ] **Boot application estável**: SimpleInit GUI falha em `free(NULL)`; patch build-time `patches/simpleinit-free-null.patch` aplicado e sendo validado. Alternativa: boot option `UEFI Shell`.
- [ ] **Kernel Linux UMS9230**: build do `ums9230-mainline` com config hawaii. Fragmento criado em `configs/hawaii-kernel.config`; build de validação em andamento.
- [ ] **DTS da board** `ums9230-moto-hawaii.dts` derivado do DTB stock. Arquivo criado em `configs/hawaii-board.dts`; build de validação em andamento.
- [ ] **Painel** `lcd_nt36525c_boe_mipi_fhd` 720x1600, 4 lanes, bitclock `0xce0e0`.
- [ ] **Initramfs + Ubuntu Base** com systemd/apt (SimpleInit é só temporário).
- [ ] **Drivers**: UFS/SDHCI, framebuffer/DPU/DSI, touch, PMIC/bateria, Wi-Fi.
- [ ] **Definir persistência**: rootfs em initramfs, partição UFS existente ou outro esquema.
- [ ] **Validar kernel/rootfs sem flash** (QEMU, estático, serial/pstore quando aplicável).
- [ ] **Ciclo único em `boot_a`** com `fastboot set_active a`, hash antes/depois e restauração para `_b`.
- [ ] **Commit/push** deste base port no fork `lu4nn3ry/edk2-sprd`.
- [ ] Fechar o plano com Ubuntu Base CLI e, só depois, desktop/touch.

## Regras que não mudam

- `boot_b` é sagrado: nunca gravar ou apagar.
- Sem `fastboot flash`/`erase`/`boot`; somente `set_active a` em ciclo controlado.
- Nada de flash até UEFI e kernel/rootfs estarem provados fora do aparelho.
- Every gate/feature fechada deve vir com commit próprio e evidência registrada.
