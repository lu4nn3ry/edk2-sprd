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
- [x] **Disarm do watchdog AP** `0x644e0000` antes do handoff: sequência no BootShim de produção, compile-time guardado (gate 7) e presente na imagem gravada. A geração 1815 terminou em `reset_mode: (2)-(normal)`, mas foi uma boot curta de Shell — **não** prova sobrevivência com payload longo.
- [ ] **Watchdog CM4 no ciclo Ubuntu**: geração 1829 (artefato `c281850c…`) chegou a `avb slot verify OK!`, `set_root_of_trust succeeded.` e `uboot postload`, mas sofreu `enter mode wdgreboot, consume time: 5643ms` logo depois — mesmo padrão da geração 1827. Comparação 1815 vs 1829 isolou a causa: `hw watchdog int raw status` `0x8` (normal) vs `0x9` (`INT_RAW` bit 0 grudado); o desarme anterior zerava `CTRL` mas não confirmava `WDT_INT_CLR`. O BootShim agora limpa o bit 0 em `0x0c` (`validation/WATCHDOG-CM4-ANALYSIS-20261129.md`), com build local e regressões QEMU feitos; falta o ciclo em hardware. Ver `validation/HARDWARE-CYCLE-20261129-230426.md`.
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
- [x] **Identificar o driver DXE do abort**: é o `ArmCpuDxe`
  (`B8D9777E-D72A-451F-9BDB-BAFB52A68415`, módulo de `0xC000` em
  `0xFFD10000`). O PC `0x4894` é `ArmEnableAsynchronousAbort+4`: o build
  DEBUG desemmascara SError e o cboot deixa um pendente no hawaii, causando
  `Recursive exception occurred while dumping the CPU state` antes do BDS.
- [x] **Validar localmente o fix do SError** (patch `hawaii-no-early-serror`,
  QEMU linux 29/29, ubuntu 32/32, rebuild de produção, `wdt` 28/28 e checker
  estático 8/8). Ver `validation/REGRESSION-20261129-192500-early-serror.md`.
- [x] **Terceiro ciclo controlado em `boot_a`** com a imagem
  `37c7c69efbf60cf56c77510e34d94dd822a57ad0b5d3b8c8640c31c593d512d2`:
  DXE→BDS→**UEFI Shell em hardware**, sem exceção. Recuperado para `_b` com
  `boot_b` intacto. Ver `validation/HARDWARE-CYCLE-20261129-193210.md`.
- [x] **Gate 7 provado em hardware (escopo limitado)**: geração 1815 terminou
  em `reset_mode: (2)-(normal)` sem `cm4_watchdog_timeout`, mas foi uma boot
  curta de Shell/fastboot. Isso prova que o desarme compilou e chegou à imagem,
  não que um payload longo (Ubuntu) sobrevive. Ver
  `validation/WATCHDOG-CM4-ANALYSIS-20261129.md`.
- [x] **Gate 8a — RAM disk/ESP provado localmente**: ESP FAT32 de 8 MiB é
  anexado ao `boot.img`, copiado pelo BootShim para `0x82100000` e publicado
  como BlockIo por `HawaiiEspDxe`; no QEMU o mesmo ESP é carregado em
  `0x86000000`, sem virtio-ESP, e a Shell abre `startup.nsh` dele
  (`validation/results/step8a-ram-esp.json`, 12/12). Detalhes em
  `STORAGE-GAP.md`. Nenhum flash; o gate 8 real (host UFS + persistência)
  continua em aberto.
- [x] **Rejeitar as trocas de GIC sugeridas por planos externos**
  (`0x12000000`, `0x14000000`): o DTB stock diz
  `/soc/interrupt-controller@10000000`; os outros valores vêm do UMS512 e não
  se aplicam ao hawaii.
- [ ] **Commit/push** deste base port no fork `lu4nn3ry/edk2-sprd`.
- [ ] Fechar o plano com Ubuntu Base CLI e, só depois, desktop/touch.

## Regras que não mudam

- `boot_b` é sagrado: nunca gravar ou apagar.
- Sem `fastboot flash`/`erase`/`boot`; somente `set_active a` em ciclo controlado.
- Nada de flash até UEFI e kernel/rootfs estarem provados fora do aparelho.
- Every gate/feature fechada deve vir com commit próprio e evidência registrada.
