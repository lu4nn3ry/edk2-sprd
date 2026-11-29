# hawaii / UMS9230 — lacuna de armazenamento no gate 8

## Sintoma

No terceiro ciclo controlado (`20261129-193210-EARLY-SError-FIX`) o firmware
alcançou DXE→BDS→UEFI Shell em hardware, mas a Shell não enumerou `blk0:` nem
`fs0:`. O diagnóstico de tela do usuário registra `uefiboot: found no ufs
bootcard`. O gate 7 (watchdog) fechou; o gate 8 (armazenamento/boot
application) continua em aberto.

## Inventário local

- `Platform/Spreadtrum/ums9230/ums9230.fdf` já inclui `DiskIoDxe`,
  `PartitionDxe`, `EnhancedFatDxe`, `UnicodeCollation`, `FvSimpleFileSystemDxe`
  e USB mass storage. Falta um **produtor de BlockIo** para o armazenamento da
  board.
- `Silicon/Spreadtrum/ums9230/Drivers/` não tem host UFS. O
  `MdeModulePkg/Bus/Ufs/UfsPassThruDxe` genérico exige
  `gEdkiiUfsHostControllerProtocolGuid`, que nenhum DXE local publica.
- `SprdEmmcDxe` está desligado; a cópia de UMS512 usa `SDHCI_BASE 0x71400000`,
  que não é o MAP hawaii. O DTB stock declara SDHCI em `0x201A0000`.
- Kernel Linux de referência (`/home/luan/unixnu/reference/linux-ums9230`)
  prova que o UFS real usa `0x20200000` + `0x20400000` + `0x64560000`,
  compat `sprd,ufshc` no DTB stock e `sprd,ums9230-ufs` no mainline. Portar
  `ufs-sprd.c` (645 linhas) + `ufshcd.c` (11472) para DXE exigiria clocks,
  resets, syscons, regmaps, PHY e IRQ `0x93`; é caminho longo e sem prova
  local.

## Caminho escolhido para gate 8a — RAM disk/ESP via BootShim

Em vez de portar o host UFS às cegas, o gate 8a publica um volume FAT32
pequeno, somente leitura, colocado pelo BootShim em uma janela já reservada
pelo mapa stock:

| item | valor |
|---|---|
| origem | appended ao firmware dentro da região kernel do `boot.img` |
| destino | `0x82100000`, 8 MiB (`Initrd`/`BsData` no FDT stock) |
| driver | `Silicon/Spreadtrum/ums9230/Drivers/HawaiiEspDxe` |
| base | PCD `PcdHawaiiEspBase`: `0x82100000` produção, `0x86000000` QEMU |
| protocolo | `gEfiBlockIoProtocolGuid` + DevicePath |
| cadeia | DiskIo → PartitionDxe → EnhancedFatDxe → Shell `fs0:` |
| geometry | kernel `0x182F800`, ramdisk `0x8F5800`, DTB `0x2125800` — inalterados |

O ESP contém `HAWAII-ESP.TXT` com o marker `HAWAII-ESP-BLOCKIO-OK` e um
`startup.nsh` que imprime o marker. `tools/build_hawaii_hw_esp.py` gera a
imagem FAT de tamanho fixo com serial determinístico;
`tools/pack_hawaii_bootimg.py --esp` a anexa ao payload;
`tools/BootShim/BootShim.S` a copia para `0x82100000` **antes** de mover o FD,
porque a origem e o destino do FD se sobrepõem. O mesmo driver é compilado no
build QEMU, onde o PCD aponta para `0x86000000` e
`tools/run_hawaii_qemu.sh` carrega a imagem com `-device loader` quando
`RAM_ESP=1`; com `RAM_ESP_ONLY=1` o disco virtio é omitido e o volume RAM é o
único `fs0:` da Shell. Os gates 5 e 6 continuam usando o caminho virtio/blk.

`tools/check_hawaii_esp.py` prova, sem tocar no aparelho, que:

1. o driver está no DSC/FDF e os PCDs de produção/QEMU são distintos;
2. instala BlockIo/DevicePath e usa a base via PCD com tamanho de 8 MiB;
3. o BootShim recebe `-DHAWAII_ESP_COPY=1 -DHAWAII_ESP_SIZE=0x00800000`;
4. a cópia do ESP acontece antes da cópia do FD;
5. o mapa hawaii reserva a janela como `BsData`;
6. o ESP é FAT válido, contém o marker e está logo após o FD no `boot.img`;
7. o DTB stock permanece em `0x2125840` (FDT magic) dentro do `boot.img`
   de 64 MiB;
8. o FV de produção contém o módulo `HawaiiEspDxe` compilado.

## Limites e próximos passos

- Esta RAM disk **não** é persistente nem substitui o host UFS. Ela prova a
  cadeia BlockIo→Partition→Fat→Shell e permite carregar um boot application
  (`BOOTAA64.EFI`) sem gravar no aparelho.
- Persistência real (Ubuntu rootfs) continua dependente de UFS/eMMC ou de
  initramfs; `userdata` é F2FS no fstab stock e não há dump local com
  PARTUUID confiável.
- Nenhum flash foi feito neste gate. Um quarto ciclo em `boot_a` exige
  aprovação explícita, imagem recém-construída, hash antes/depois,
  `set_active a` + restauração para `_b` e classificação pela geração mais
  recente do `uboot_log`.
