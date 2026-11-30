# Kernel FDTDIAG + libstub v6 — validação local (2026-11-30)

Status: **gates locais PASS; nenhum flash; aparelho intacto em `_b`**.

## Por que esta mudança

O histórico mostrou que a imagem FDTDIAG anterior (`4bb69b4d…`) foi construída
com `hawaii-fdtdiag-full.patch` **sem** `hawaii-libstub-v6-black.patch`. Ela
mantinha o libstub v7, voltava ao BDS e nunca desenhava as barras 20–25 — por
isso a tentativa one-try (gen 1855) e a foto `file_39.jpg` não trouxeram
informação do kernel.

O ciclo `20261130-051854-OPENMAPPLE-PSTORE` já provou que o seletor persistente
(`fastboot set_active a`) entrega a imagem ao kernel: AVB OK, `root_of_trust`,
`uboot postload`, seguido de `reset_mode: (8)-(cm4_watchdog_timeout)` cerca de
5,6 s depois. O único sinal visual confiável do usuário foi **uma** barra no
canto superior esquerdo; as demais cores na foto eram artefatos do vidro
rachado/espelhado (ver `LIBSTUB-HW-BARS-20261130.md`, corrigido em `12004c1`).

Este gate prepara a próxima sonda: as mesmas barras 20–25 de diagnóstico do FDT,
agora com o libstub v6 (EBS corrigido) para que o kernel realmente assuma o
framebuffer. É uma mudança controlada em relação à imagem flashada no último
ciclo.

## Artefatos

| Artefato | SHA-256 |
|---|---|
| Kernel `Image.zboot` (FDT bars + libstub v6) | `3535f64a435b2664921f658a70b797bd20a3d79b4d8df1628163bc3aac15b8bb` |
| DTB hawaii de produção | `0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c` |
| Firmware de produção (sem semihosting) | `4e0d63e18c1dd8c78a015c0f9481872f626f6175b16180cf091d8184db50992e` |
| ESP FAT16 | `bda144a741edeeb7307b4b0af0dc4f3127746b9463155c651249b1b3432a9835` |
| `boot-hawaii-avb.img` | `ee67bccaf7d6a3beba23f9091e25cae0efdfe5cfa4bb34b2e9dc4e90878997cb` |

O build aplica `fdtdiag/hawaii-fdtdiag-full.patch` (setup.c + init/main.c,
barras 20–25 em x=300) e `hawaii-libstub-v6-black.patch` (libstub fdt.c/zboot.c,
barras pretas pós-EBS). Os arquivos são disjuntos; a árvore fixada do kernel
(`4a5b97b8…`) é restaurada ao final. Script: `tools/build_fdtdiag_v6_kernel.sh`.
O PE manteve a entrada da v6 (`0x10d0`); o tamanho/`.text` são da variante
FDTDIAG, não da imagem de release.

## Gates locais

| Gate | Resultado | Evidência |
|---|---|---|
| QEMU, `startup.nsh` sem argumentos + `qemu-virt.dtb` | **14/14 PASS** | `results/step8al.json`, log `artifacts/cycles/20261130-fdtdiag-v6/qemu-fdtdiag-v6.log` |
| Imagem assinada de produção (FAT16, DTB stock, AVB, WDT) | **18/18 PASS** | `results/step8aj.json` |
| Geometria/artefatos FDTDIAG+v6 | **12/12 PASS** | `results/step8am.json` |

Nenhum caminho `/tmp` foi usado; todo scratch ficou em
`/home/luan/unixnu/artifacts/qemu-work`.

## Estado do aparelho

Nenhuma operação ADB/fastboot/dd neste gate. Após a recuperação do ciclo
anterior: slot `_b`, `boot_completed=1`, `boot_b=9af73f3d…` (intacto),
`boot_a=844751…`.

## Próximo passo (depende do operador)

Ciclo único com `hawaii-setactive-cycle.py --manual-boot --image
/home/luan/unixnu/artifacts/cycles/20261130-fdtdiag-v6/production/boot-hawaii-avb.img
--expected-image ee67bcca…`. O operador pressiona Power quando o script pedir;
**nunca** `fastboot reboot`. Ao final: `fastboot set_active b`, capturar
`uboot_log`/pstore, reclassificar pela geração mais nova com o script corrigido
do worktree UniXNU, e ler **apenas a coluna x≈300–379** para as barras 20–25.
Mesmo com a tela rachada, essa coluna é distinta da coluna v7 (x≈100–180).
Este ainda é um artefato de diagnóstico, não candidato a release.
