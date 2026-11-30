# libstub v6 restaurado com barra preta — validação local (2026-11-30)

Status: **gates locais PASS; hardware ainda NÃO testado; nenhum flash neste gate**.

## Por que esta mudança

A mensagem 1948 (`/home/luan/bot_recebidos/msg_20261130_045249_1948.md`)
observou que a v7 voltava ao BDS sem desenhar barras, enquanto a v6 atravessava
`ExitBootServices()` e desenhava as barras do kernel. O histórico e os artefatos
confirmam a diferença material entre as duas versões:

- v5/v6 (`hawaii-fb-trace-v5.patch`) instrumentava
  `drivers/firmware/efi/libstub/{fdt.c,zboot.c}`, inclusive a barra logo após
  `efi_exit_boot_services()`.
- v7 (`hawaii-ktrace-v7.patch`) removeu exatamente esses hooks e passou a
  desenhar as barras do kernel em `x≈100–180`.
- O boot A com seletor persistente (geração 1857) chegou ao
  `enter mode normal`, mas não desenhou nenhuma barra e deixou o pstore vazio.
  Isso é compatível com aborto no EFI_STUB antes do kernel, não com travamento
  em `setup_machine_fdt()`. A interpretação antiga da `file_38.jpg` como
  "parada no FDT" foi corrigida: aquela foto é da fase UEFI/BDS.

Esta rodada é um experimento controlado: **uma mudança**, restaurar o libstub
da v6 com a barra pós-EBS em preto (`0xFF000000`), mantendo a coluna de barras
do kernel da v7 em `x≈100–180`.

## Artefatos

| Artefato | SHA-256 |
|---|---|
| Kernel híbrido `Image.zboot` | `195b9c9c37bd559883ecc47764be3e760a1499f2ea3e404086ad2e285b9e3e6f` |
| DTB hawaii (`hawaii-sd.dtb`) | `0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c` |
| Firmware de produção (sem semihosting) | `4e0d63e18c1dd8c78a015c0f9481872f626f6175b16180cf091d8184db50992e` |
| ESP FAT16 | `b04b31a49e4d297ac4e0bff822c8a26d7a7a98be89bdecebe6b64ac64576f89c` |
| `boot-hawaii-avb.img` | `8447513694a6fb813110bc41bd0bd040ff8c16b222de6709ee5836f26f20ec78` |

O patch reproduzível está em
`validation/patches/hawaii-libstub-v6-black.patch` e o script de build em
`tools/build_v7_libstub_black_kernel.sh`. O script aplica v7 + libstub v6
(preto) sobre o commit fixado `4a5b97b821b846f9a25a99a4fdcb3040fd910965` da
árvore do kernel e restaura os arquivos ao final.

A geometria PE do kernel híbrido voltou à da v6, e não à da v7:

| Kernel | Tamanho | Entrada PE (RVA) | `.text` |
|---|---|---|---|
| v6 `4411ab80…` | `0xcb9200` | `0x10d0` | `0xcb8000` |
| v7 `5861788b…` | `0xcb8200` | `0x1020` | `0xcb7000` |
| híbrido `195b9c9c…` | `0xcb9200` | `0x10d0` | `0xcb8000` |

Isso sustenta a hipótese do usuário sobre o layout do `Image`, sem ainda provar
o comportamento em hardware.

## Gates locais

1. `test_forced_cmdline_boot.py` com `startup.nsh` sem argumentos, DTB
   `qemu-virt`, firmware QEMU `6177a6f7…` e rootfs GPT com getty em
   `ttyAMA0`: **14/14** (`validation/results/step8ag.json`, log
   `artifacts/cycles/20261130-libstub-v6-black/qemu-libstub-v6-black.log`).
   Marcadores: `Machine model:`, Linux version, root ext4 montado,
   `systemd[1]`, `hawaii login:`, sem panic/ASSERT.
2. `test_ram_esp_bootimg.py` na imagem assinada de produção: **18/18**
   (`validation/results/step8ah.json`). DTB stock em `0x2125800`, magic
   `d7b7ab1e`, geometria de 64 MiB e footer AVB inalterados; `Image` no FAT
   confere com o hash do kernel híbrido.
3. `test_libstub_v6_geometry.py`: **16/16**
   (`validation/results/step8ai.json`) — patch só nos dois arquivos do
   libstub, duas barras pretas e nenhuma branca, build aplica v7 + libstub v6,
   geometria PE igual à v6, e hashes dos gates 1 e 2 coerentes.

Todos os arquivos temporários ficaram em
`/home/luan/unixnu/artifacts/qemu-work`; nenhum caminho `/tmp` foi usado.

## Estado do aparelho

Nenhuma operação ADB/fastboot/dd foi executada neste gate. O estado anterior,
verificado em leitura, permanece a referência: slot `_b`,
`boot_completed=1`, `boot_b=9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce`.

## Próximo passo (depende do operador)

Somente após este commit, um ciclo único com
`hawaii-setactive-cycle.py --manual-boot --image
/home/luan/unixnu/artifacts/cycles/20261130-libstub-v6-black-production/production/boot-hawaii-avb.img
--expected-image 844751…`. O operador deve pressionar Power quando o
script pedir; **nunca** `fastboot reboot`. Ao final, `fastboot set_active b`,
capturar `uboot_log`/pstore/foto e reclassificar pela geração mais nova com o
script corrigido do worktree UniXNU. O gate só fecha com barras coloridas ou
Ubuntu responsivo em hardware; AVB OK sozinho não conta.
