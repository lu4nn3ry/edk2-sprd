# Análise `cm4_watchdog_timeout` — gerações 1815 vs 1829 (2026-11-29)

Comparação feita a partir de dois `uboot_log.bin` salvos:

- `artifacts/cycles/20261129-203403-gate8a-esp-ram/uboot_log.bin` (contém as gerações 1815/1816);
- `artifacts/cycles/20261129-230426-RAM-ESP-UBUNTU/uboot_log.bin` (gerações 1823–1829).

O log é circular (16 slots de 256 KiB); a seleção foi feita por **geração**,
não por posição nem contagem de marcadores, com as funções corrigidas de
`scripts/hawaii-cycle.py` no worktree `restart-hawaii`.

## O que muda entre os boots

| Geração | Hora do log | Slot | `hw watchdog int raw status` | `reset_mode` | `enter boot mode` | desfecho |
|---|---|---|---|---|---|---|
| 1815 | 2026.11.29 05:xx | A | `0x8` | `(2)-(normal)` | 2 | `uboot postload`, `enter mode normal`, Shell ficou parada |
| 1816 | 2026.11.29 05:xx | A | `0x0` | `(2)-(normal)` | 4 | voltou ao fastboot, sem payload longo |
| 1818 | — | A | `0x8` | `(2)-(normal)` | 2 | `enter mode normal`, sem `wdgreboot` |
| 1826 | 05:58:55 | A | `0x8` | `(2)-(normal)` | 2 | `enter mode normal`, sem `wdgreboot` |
| 1827 | 06:03:55 | A | **`0x9`** | `(8)-(cm4_watchdog_timeout)` | 8 | `enter mode wdgreboot, consume time: 5751ms` |
| 1827 | 06:04:28 | A | `0x0` | `(2)-(normal)` | 2 | `boot_reason: 7s reset`, normal |
| 1828 | 07:04:45 | A | `0x8` | `(2)-(normal)` | 2 | `enter mode normal, consume time: 5533ms` |
| 1829 | 07:09:45 | A | **`0x9`** | `(8)-(cm4_watchdog_timeout)` | 8 | `enter mode wdgreboot, consume time: 5649ms` |
| 1829 | 07:14:46 | A | **`0x9`** | `(8)-(cm4_watchdog_timeout)` | 8 | `enter mode wdgreboot, consume time: 5643ms` |

Até `uboot postload` as duas gerações são praticamente idênticas: mesmo
`ANDROID: Booting slot_a`, mesmo `sprd_get_vboot_key()` com `sechdr_offset
0x11e860`, mesmos `vboot_ver_info->img_ver[...] = 0x2`, mesmo
`avb slot verify OK!`, mesmo `set_root_of_trust succeeded.`, mesmo
`merge_dtbo`, mesmos sensores. A divergência está no estado do watchdog
**antes** do U-Boot decidir o modo e no desfecho depois do `postload`.

O `fdt_fixup_bootcause(): bootcause_cmdline is not assigned` aparece só nos
boots com `wdgreboot`; é sintoma, não causa.

## O que é o bit 0x1 de `raw status`

O driver `sprd_wdt.c` define os registradores do watchdog SPRD
(`watchdog@644e0000`, o mesmo do gate 7):

```c
#define SPRD_WDT_INT_CLR       0xc
#define SPRD_WDT_INT_RAW       0x10
#define SPRD_WDT_INT_CLEAR_BIT BIT(0)
#define SPRD_WDT_RST_RAW_BIT   BIT(3)
```

Portanto o valor impresso pela cboot é o `WDT_INT_RAW` do watchdog AP:

- `0x8` = `RST_RAW` (bit 3), presente em **todo** boot A normal;
- `0x9` = `RST_RAW` + `INT_RAW` (bit 0), o pretimeout/interrupção pendente.

O rótulo `cm4_watchdog_timeout` é o nome da cboot para o modo de reset 8
(rota FIQ/CM4), **não** um watchdog físico distinto. O DTB stock tem de fato
outro watchdog (`watchdog@40`, `sprd,sc2730-wdt`, na PMIC SC2730) e o
`sprd,bm-name` lista `AP` e `CM4` como domínios separados, mas a correlação
direta com `WDT_INT_RAW` mostra que o sinal que aparece no log é o AP.

## Causa raiz

O BootShim de produção contém, desde o gate 7, a sequência correta:

```asm
movz x9,  #0x644e, lsl #16     // 0x644e0000
movz x10, #0xe551
str  w10, [x9, #0x20]          // WDT_LOCK = e551 (unlock)
str  wzr, [x9, #0x08]          // WDT_CTRL = 0
str  wzr, [x9, #0x20]          // WDT_LOCK = 0
dsb  sy
```

Confirmada dentro da imagem efetivamente gravada (`c281850c…`, offset
`0x844` do `boot.img`). Ela **não** escreve em `WDT_INT_CLR` (`0x0c`). Assim:

1. um boot que roda o payload por tempo suficiente deixa `INT_RAW` bit 0
   pendente;
2. o bit sobrevive ao reset porque o desarme zera `CTRL`, não `INT_CLR`;
3. no boot seguinte a cboot lê `0x9` e, cerca de 5,6 s depois do
   `uboot postload`, entra em `enter mode wdgreboot` em vez de entregar ao
   Ubuntu;
4. o ciclo repete: as gerações 1827 e 1829 mostram o mesmo padrão com
   artefatos diferentes.

Isso também explica por que a geração 1815 parecia uma prova de hardware do
gate 7: ela terminou em Shell/fastboot rapidamente, sem tempo para o bit 0
aparecer. O desarme estava compilado e correto, mas a prova com payload longo
(Ubuntu) nunca tinha sido feita.

## Correção implementada (ainda sem flash)

`tools/BootShim/BootShim.S` agora confirma (`ack`) o bit 0 dentro do mesmo bloco
production-only, antes de relocar:

```asm
movz x10, #0x1
str  w10, [x9, #0x0c]          // WDT_INT_CLR = INT_CLEAR_BIT
```

O bit 3 (`RST_RAW`) e os gates AON continuam intocados. `x1`/`x2`/`x3` não
são alterados. `tools/check_hawaii_qemu.py --gate wdt` foi estendido com
`wdt_clear_sticky_int_raw` e com a exigência da escrita em `0x0c` na
descompactação da variante de produção; a variante QEMU continua sem nenhuma
sequência de watchdog.

## O que ainda falta

- rebuild local e regressões QEMU (`linux`, `ubuntu`, `wdt`) com o novo BootShim;
- novo `boot.img` assinado e hashes registrados;
- **somente depois**: novo plano de ciclo em `boot_a`, com `set_active a`, sem
  `fastboot flash`, `boot_b` intacto e classificação por geração. O gate 8
  fecha apenas com Ubuntu responsivo por SSH/ECM, não com `AVB OK`.
