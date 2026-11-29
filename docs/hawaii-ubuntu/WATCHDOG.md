# Watchdog AP do hawaii — desarme no BootShim

O cboot deixa o watchdog AP com clock habilitado quando entrega o payload
(`androidboot.wdten=e551`). Sem desarme, o payload pode ser reiniciado pelo
watchdog antes de chegar ao kernel; em logs antigos isso aparece como
`reset_mode: (8)-(cm4_watchdog_timeout)`.

## Registradores

Base `0x644E0000` (`watchdog@644e0000`, `sprd,wdt-r2p0-fiq`), conforme o DTB
stock embutido em `Platform/Motorola/ums9230/hawaii/hawaii-stock-dtb.img`:

| Registrador | Offset | Uso |
|---|---|---|
| `WDT_LOAD_LOW` | `0x00` | carga inicial |
| `WDT_LOAD_HIGH` | `0x04` | carga inicial |
| `WDT_CTRL` | `0x08` | bit0 `INT_EN`, bit1 `CNT_EN`, bit2 `NEW_VER_EN`, bit3 `RST_EN` |
| `WDT_INT_CLR` | `0x0c` | limpa interrupção |
| `WDT_LOCK` | `0x20` | chave de unlock `0xe551`; `0` trava |

A sequência implementada em `tools/BootShim/BootShim.S` é a mesma do driver
mainline `sprd_wdt.c`:

```
LOCK = 0xe551
CTRL = 0
LOCK = 0
dsb sy
```

Ela roda no início de `_Start`, antes da cópia do FD e de qualquer paint ou
handoff. Não há leitura/escrita em gates AON (`0x64000000`/`0x327d0000`): os
bits do T606 não foram validados e um registrador com clock gated pode travar
o barramento. `x1` (ponteiro do payload) e `x2`/`x3` (scratch da cópia) não
são alterados.

## Por que é production-only

`Platform/Motorola/ums9230/hawaii.sh.inc` define
`platform_bootshim_flags()`. Ele emite `-DHAWAII_WDT_DISARM=1` somente quando
`QEMU_SEMIHOST=false`. `build.sh` captura esse valor e passa `BOOTSHIM_FLAGS`
ao `Makefile` do BootShim. O caminho é o que `build.sh` realmente carrega
(`Platform/${VENDOR_NAME}/${SOC_PLATFORM_L}/${DEVICE}.sh.inc`); um arquivo
dentro de `hawaii/` não é sourceado. Assim:

- a imagem de produção (`boot.img` assinado) contém o desarme;
- as variantes QEMU (`--qemu-semihost`) não contêm a sequência, porque em
  `virt` o endereço `0x644e0000` é DRAM comum e uma escrita ali não provaria
  nada.

## Validação local

`python3 tools/check_hawaii_qemu.py --gate wdt` verifica:

- o bloco `#ifdef HAWAII_WDT_DISARM` e os quatro passos da sequência;
- o base hawaii (não o `0x17980000` morto dos ports UMS512);
- o hook production-only e o encaminhamento de `BOOTSHIM_FLAGS`;
- as duas descompilações locais: produção contém `e551`/`644e`/`dsb sy`, QEMU
  não contém;
- o hash do DTB stock e a geometria do `boot.img` permanecem intactos.

Isso é prova estática + regressão QEMU, **não** prova de hardware. O gate de
hardware só fecha com um ciclo controlado em `boot_a` cujo log mostre
`reset_mode: (2)-(normal)` após parking prolongado, sem
`cm4_watchdog_timeout`, com `boot_b` restaurado e intacto.
