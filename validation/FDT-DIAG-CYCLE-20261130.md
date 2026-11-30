# Ciclo de diagnóstico do FDT — 2026-11-30

Objetivo: determinar no hardware qual condição inside `setup_machine_fdt()`
está caindo no `cpu_relax()` de `early_init_dt_scan()`. O aparelho continua
somente leitura até este documento fechar todos os gates locais.

## Artefatos candidatos

| Artefato | sha256 |
|---|---|
| kernel QEMU de diagnóstico (`kernel-fdtdiag-out/Image.zboot`) | `f3daece2853ec5116da2d376130ba21728a54ff7106c09527e63e9937973517d` |
| kernel **hardware** de diagnóstico (`kernel-fdtdiag-hw-out/Image.zboot`) | `042da7aca8a496757317827006562f0473aeac9de1819feebdca7727363846a8` |
| DTB de produção (ambos os builds) | `0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c` |
| firmware de produção (`prod-out/uefi-hawaii-kernel`, sem semihosting) | `4e0d63e18c1dd8c78a015c0f9481872f626f6175b16180cf091d8184db50992e` |
| RAM ESP do ciclo (`cycle-fdtdiag-hw/production/hawaii-esp.img`) | `a74cc1b14a3ed928581aca0bec8d64f273bd1f333f7451c409c83d6b366b48e2` |
| imagem assinada (`cycle-fdtdiag-hw/production/boot-hawaii-avb.img`) | `4bb69b4d876c0ef27443c44d5ef106b697fb41df6e3d9ad10890ff39c057913e` |

O kernel hardware usa a cmdline de produção
(`hawaii-kernel-forced-pstore-novamap.config`): `console=ttyAMA0
console=ttyS1,115200`, `efi=novamap`, pstore/ramoops — **sem**
`earlycon=pl011,0x9000000` e sem `initcall_debug`, que só existem na variante
QEMU. O mesmo patch de barras está aplicado aos dois kernels.

## Gates locais

| Gate | Resultado | Evidência |
|---|---|---|
| QEMU, kernel de diagnóstico + `qemu-virt.dtb` | **14/14 PASS** | `fdtdiag/results-virt-final.json` (commit `7fdc383`) |
| BootShim/firmware de produção, watchdog e geometria | **29/29 PASS** | `fdtdiag/results-prod-wdt-with-log.json` |
| Estrutura da imagem assinada (FAT16, DTB stock, AVB, WDT, arquivos) | **18/18 PASS** | `fdtdiag/results-fdtdiag-static.json` |
| QEMU, kernel hardware + `qemu-virt.dtb` | **14/14 PASS** | `fdtdiag/results-hwkernel-virt.json`, log `qemu-hwkernel-virt.log` (`HAWAII-FDT`, `hawaii login:`, sem panic) |

Todos os gates locais fecharam; o aparelho pode receber o ciclo único de
diagnóstico. A imagem assinada não é candidata a gate de Ubuntu — só coleta as
barras 20–25 para identificar a condição rejeitada dentro de
`early_init_dt_scan()`.

O teste com DTB hawaii adaptado para `hvc` não é usado como gate: o próprio
`hawaii_ktrace_main()` faz `str` na barra 8 e o QEMU não tem o framebuffer
físico do hawaii, resultando em `Oops 0x96000046`. É artefato do diagnóstico,
não regressão do kernel.

## Leitura das barras no hardware

As barras novas ficam em **x=300..379**, slots 20–25 (as barras v7 continuam
em x=100..179). Fotografar 1–2 s depois de a tela BDS rolar e o kernel assumir
o framebuffer.

| Cor | slot | significado | próxima ação |
|---|---|---|---|
| azul | 20 | `dt_phys == 0` | corrigir handoff do EFI stub / FDT não passado |
| magenta | 20 | `dt_phys` desalinhado | alinhar FDT a 8 bytes |
| ciano | 20 | ponteiro utilizável | seguir para as próximas barras |
| amarelo | 21 | FDT acima de 4 GiB | restringir alocação do FDT |
| laranja | 22 | `fixmap_remap_fdt()` devolveu `NULL` | verificar magic/tamanho na memória |
| vermelho | 23 | `early_init_dt_scan()` rejeitou | corrompimento/modificação do FDT |
| verde | 24 | scan aceitou | problema está depois do scan |
| branco | 25 | aceito sem machine name | DTB sem `model` |

## Execução (somente depois dos gates locais)

1. `device_status` + `verify_fallback` (somente leitura).
2. `run_cycle` com `image` =
   `/home/luan/unixnu/artifacts/sd-ubuntu/fdtdiag/cycle-fdtdiag-hw/production/boot-hawaii-avb.img`,
   `change = "FDTDIAG-BARS"`, `confirm = "RUN-CYCLE"`.
3. Hash de `boot_a` antes/depois; log pela geração mais nova do `uboot_log`;
   classificador corrigido do worktree UniXNU.
4. Pedir foto ao usuário no instante certo; ler as barras 20–25.
5. Restaurar para `_b` e reconfirmar `boot_b`, `boot_completed=1`,
   `fallback_ok=true`.
6. Só depois implementar a correção definitiva, validar e fechar o gate com
   Ubuntu responsivo em hardware.
