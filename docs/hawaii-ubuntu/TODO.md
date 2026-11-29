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
- [x] Fix do heap DXE de produção: FVMAIN DEBUG tem 28.7 MiB e o pool stock era
  15.8 MiB; movido para `0x94400000` com 64 MiB. Evidência em
  `validation/REGRESSION-<timestamp>-dxe-heap.md` (14/14 checks).
- [x] Primeiro ciclo único em `boot_a`: gravado e selecionado com `set_active a`,
  mas o firmware parou em DXE com `ASSERT_EFI_ERROR (Out of Resources)`.
  Recuperado via BROM/FDL escrevendo **apenas** `misc` → `_b`;
  `boot_b` intacto e `boot_completed=1`. Ver
  `validation/HARDWARE-CYCLE-20261129-182747.md`.

## Próximo

- [x] **Provar UEFI em execução até BDS**: SEC → PEI → DXE → BDS provado em QEMU via semihosting; gate 1 em `35bfd95` e `validation/REGRESSION-20261129-164011.md`. Falta handoff estável do boot application para o kernel.
- [x] **Disarm do watchdog** `0x644e0000` antes do handoff: sequência no BootShim de produção, compile-time guardado e provada estaticamente no gate 7; a prova real em hardware (`reset_mode: (2)-(normal)`) segue pendente.
- [x] **Boot application estável**: GUI do SimpleInit sobrevive ao `free(NULL)` (gate 2, `a5bc353`) e o build QEMU agora boota `UEFI Shell` de forma determinística (gate 4, `776aad9`).
- [x] **Kernel Linux UMS9230**: build local do `ums9230-mainline` com config hawaii; gate 3 em `ae6c234` e `validation/REGRESSION-20261129-164902.md`.
- [x] **DTS da board** `ums9230-moto-hawaii.dts` derivado do DTB stock; compilado junto com o kernel no gate 3.
- [ ] **Painel** `lcd_nt36525c_boe_mipi_fhd` 720x1600, 4 lanes, bitclock `0xce0e0`.
- [x] **Ubuntu Base + systemd CLI**: rootfs ext4 em GPT com `PARTUUID`, getty serial e marker userspace provados em QEMU no gate 6; SimpleInit é só temporário.
- [ ] **Gate 8 — host de armazenamento**: não existe DXE UFS/eMMC habilitado no
  firmware de produção (`ums9230.fdf` só tem USB mass-storage + DiskIo/Partition/FAT;
  `SprdEmmcDxe` está desligado e usa MMIO de UMS512). O UFS real é
  `0x20200000` + `0x20400000` + `0x64560000`, compat `sprd,ufshc` no DTB stock
  (mainline usa `sprd,ums9230-ufs`). Contrato local:DXE deve publicar
  `gEfiBlockIoProtocolGuid` por LUN (ou `gEdkiiUfsHostControllerProtocolGuid`),
  com as três janelas/IRQ `0x93`/syscons, e a cadeia
  DiskIo→Partition→Fat→Shell→Image deve ser provada em QEMU. Ver
  `STORAGE-GAP.md`. Nada de flash neste gate.
- [ ] **Drivers**: framebuffer/DPU/DSI, touch, PMIC/bateria, Wi-Fi.
- [ ] **Definir persistência**: rootfs em initramfs, partição UFS existente ou
  outro esquema; `userdata` é F2FS no fstab stock e não há dump local de
  `userdata`/`super` para fixar PARTUUID.
- [x] **Validar kernel/rootfs sem flash**: ESP QEMU-only com `Image` + DTB + initramfs; UEFI Shell → EFI stub → kernel → `/init` provado em QEMU no gate 5. Nenhum boot_a tocado.
- [x] **Segundo ciclo único em `boot_a`** com a imagem pós-fix do heap,
  `fastboot set_active a`, hash antes/depois e restauração para `_b`. O
  `Out of Resources` desapareceu (`DxeCore` em `0x94C80000`, dentro do heap
  novo), mas um driver DXE agora gera Synchronous Exception; recuperado em
  `_b` com `boot_b` intacto. Ver
  `validation/HARDWARE-CYCLE-20261129-185732.md`.
- [ ] **Identificar o driver DXE do abort** a partir do log cru (`ESR`/`FAR`/
  `ELR`, GUID real), corrigir localmente e só então pedir um terceiro ciclo.
  O gate de hardware (`reset_mode: (2)-(normal)`) continua em aberto.
- [ ] **Commit/push** deste base port no fork `lu4nn3ry/edk2-sprd`.
- [ ] Fechar o plano com Ubuntu Base CLI e, só depois, desktop/touch.

## Regras que não mudam

- `boot_b` é sagrado: nunca gravar ou apagar.
- Sem `fastboot flash`/`erase`/`boot`; somente `set_active a` em ciclo controlado.
- Nada de flash até UEFI e kernel/rootfs estarem provados fora do aparelho.
- Every gate/feature fechada deve vir com commit próprio e evidência registrada.
