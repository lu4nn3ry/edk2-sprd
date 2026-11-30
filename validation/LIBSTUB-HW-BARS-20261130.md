# Ciclo 20261130-051854-OPENMAPPLE-PSTORE — correção de interpretação

Status: **evidência de bootloader coletada; nenhum gate fechado; aparelho restaurado para `_b`**.

Este documento **corrige** a versão publicada no commit `4d94f9d`, que afirmava que
quatro barras coloridas provavam que o kernel tinha passado por
`setup_machine_fdt()`, `efi_init()` e `arm64_memblock_init()` e parado em
`paging_init()`. Essa afirmação estava errada e foi retirada.

## Ciclo

| Campo | Valor |
|---|---|
| Boot id | `20261130-051854-OPENMAPPLE-PSTORE` |
| Imagem | `8447513694a6fb813110bc41bd0bd040ff8c16b222de6709ee5836f26f20ec78` |
| Kernel | `195b9c9c37bd559883ecc47764be3e760a1499f2ea3e404086ad2e285b9e3e6f` (v7 + libstub v6 com barra preta) |
| DTB | `0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c` |
| Seletor | `fastboot set_active a` → `OKAY` (`successful_boot=1`) |
| Boot | manual, operador pressionou Power; **sem** `fastboot reboot` |

Antes da escrita: `boot_b=9af73f3d…` intacto. O `dd` gravou `boot_a` e a leitura
de volta confirmou `844751…`.

## Problema de processo

O comando em background foi morto pelo timeout do harness (120 s) enquanto o
script esperava o ADB (`--timeout 180`). Como o `SIGTERM` veio antes do bloco
`finally`, a restauração automática para o slot B não rodou. O operador entrou
em fastboot manualmente (Power + Volume Down) e eu rodei `fastboot set_active b`
→ `OKAY`, seguido de Power. Recuperação confirmada:

- slot `_b`, `sys.boot_completed=1`, root via `mali_kroot`;
- `boot_a=844751…` (imagem do ciclo), `boot_b=9af73f3d…` (intacto);
- `uboot_log` copiado para `evidence-recovered/uboot_log.bin`;
- `/sys/fs/pstore` estava **vazio** — nenhum dmesg/console do kernel foi salvo;
- nenhum marcador `UNIXNU:` ou `DARWINBOOT:` no pstore.

Correção de processo: ciclos com boot manual precisam de timeout do shell maior
que o `--timeout` interno do script, para o `finally` sempre executar.

## Evidência do `uboot_log` (classificador por geração)

Log circular de 16 slots de 256 KiB. A sessão mais nova é geração **1860**, slot
A. Linha do tempo (RTC = UTC+8):

| Geração | RTC | Slot | Conteúdo |
|---|---|---|---|
| 1859 | 13:19:51 | A | nosso boot: `avb slot verify OK!`, `set_root_of_trust succeeded.`, `uboot postload` |
| 1860 | 13:24:51 | A | `reset_mode: (8)-(cm4_watchdog_timeout)`; `enter mode wdgreboot, consume time: 5603ms` |
| 1860 | 13:29:39 | B | boot após `set_active b`, Android restaurado |

Classificação: `stage=watchdog`, sem `ELR`, sem abort. O bootloader **completou**
o handoff (AVB OK, root-of-trust, postload) e o boot terminou por watchdog
~5,6 s depois. Isso responde ao item 24–27 da `msg_1962`: **foi `reset_mode 8`,
não `reset_mode 2`** — mas isso vale para o boot que se seguiu ao handoff, não
para um alegado “retorno limpo ao BDS pré-EBS”.

## O que a foto **não** prova

O operador relatou (seq 89941): **“é uma só a esquerda superior; a tela está
trincada e com espelhamento, então você pode ver artefatos, mas tá aí.”**

A análise programática da `file_40.jpg` encontrou 4 blobs saturados em
x≈541–597, y≈684–1066. Com o vidro rachado e espelhado, **esses blobs não podem
ser mapeados para estágios do kernel**: não há como separar barra real de reflexo.
A `msg_1962`, enviada junto com a `file_41.jpg`, descreve a tela ainda em
UEFI/BDS (EntryPoint `0x000F7F62000`, tabelas `[Bds]`), sem barras em x≈100–180
e sem transição para o framebuffer do kernel.

Portanto **retiro** as conclusões baseadas nesses blobs:

- ~~`setup_machine_fdt()` passou em hardware~~ — **não provado**;
- ~~`efi_init()` e `arm64_memblock_init()` passaram~~ — **não provado**;
- ~~a parada está dentro de `paging_init()`~~ — **não provado**.

O registro canônico (`AGENTS.md`, seção “FDT/diagnóstico 2026-11-30”, baseado em
`file_38.jpg`) continua válido como hipótese líder: **uma única barra vermelha
em x≈100–180 é compatível com parada dentro de `setup_machine_fdt()`, no
`cpu_relax()` de `early_init_dt_scan()`**. A nova foto não refuta nem confirma
isso de forma confiável.

## O que muda na prática

1. O bootloader não é mais o suspeito: AVB, root-of-trust e handoff passaram.
2. O watchdog dispara depois do handoff. O gate 7 desarmou `0x644e0000` no
   BootShim, mas `cm4_watchdog_timeout` é domínio diferente; referência histórica
   (seq 12641) indica que em ports Linux/UMS9230 o watchdog precisa ser
   **alimentado**, não apenas desarmado.
3. A única sonda confiável até aqui é o `uboot_log` + o classificador por
   geração. Fotos de painel rachado são no máximo indicativas.
4. Próximo experimento (ainda **sem flash**): instrumentar o início do kernel
   com saída **não visual** (pstore/earlycon) em `setup_machine_fdt()` e no
   feed do watchdog; validar com DTB hawaii de produção em QEMU, relatório,
   `results/stepN.json` e commit antes de qualquer ciclo novo.

Nenhum flash adicional foi feito neste registro.
