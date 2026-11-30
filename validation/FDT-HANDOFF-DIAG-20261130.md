# Diagnóstico do handoff do FDT — 2026-11-30

Escopo: somente leitura de histórico/artefatos + build local de kernel de
diagnóstico. Nenhum `dd`, `fastboot`, `set_active` ou reboot neste documento.
O aparelho foi verificado ao final: `slot=_b`, `boot_completed=1`,
`fallback_ok=true`, `boot_b=9af73f3d…`, `boot_a=d1e2fa6d…`.

## 1. A foto prova que há exatamente UMA barra

Analisando `/home/luan/bot_recebidos/file_38.jpg` (720×1280) por pixel:

- 22 linhas coloridas contínuas, `y=358..379`, `x≈220..300`;
- cor média `(217,128,136)` — vermelho após JPEG/alfa sobre fundo escuro;
- nenhuma outra linha com saturação >55 em todo o hemisfério esquerdo.

Ou seja: **barra 1 sim, barra 2 não**. Isso é conclusivo depois de minutos
de tela parada, e corrige de vez a afirmação antiga de que a barra 2 aparecia.

## 2. O que as barras 1 e 2 significam

Do patch `hawaii-ktrace-v7.patch` (`arch/arm64/kernel/setup.c`):

```
early_fixmap_init();
early_ioremap_init();
hawaii_ktrace_setup(1);      <- vermelho, visto no hardware
setup_machine_fdt(__fdt_pointer);
hawaii_ktrace_setup(2);      <- verde, NUNCA visto no hardware
```

Logo a parada está **dentro de `setup_machine_fdt()`**.

## 3. O loop infinito que explica a parada

`arch/arm64/kernel/setup.c:170-208`:

```c
dt_virt = fixmap_remap_fdt(dt_phys, &size, PAGE_KERNEL);
if (!early_init_dt_scan(dt_virt, dt_phys)) {
    ...
    while (true)
        cpu_relax();          /* setup.c:195-196 */
}
```

`early_init_dt_scan()` (`drivers/of/fdt.c:1248`) falha se
`early_init_dt_verify()` falhar, que falha se:

- `dt_virt == NULL`, ou
- `fdt_check_header(dt_virt) != 0`.

E `fixmap_remap_fdt()` (`arch/arm64/mm/fixmap.c:137-170`) devolve `NULL` se:

- `dt_phys == 0` ou `dt_phys % MIN_FDT_ALIGN != 0`;
- `fdt_magic(dt_virt) != FDT_MAGIC`;
- `fdt_totalsize(dt_virt) > MAX_FDT_SIZE` (`SZ_2M`).

É um `cpu_relax()` sem impressão de console — compatível com tela vermelha
parada e nenhuma linha nova de log.

## 4. Os DTBs em si estão íntegros

| Artefato | sha256 | tamanho |
|---|---|---|
| DTB no ESP da imagem v7 (`0208a667…`) | `0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c` | 43179 |
| DTB em `esp-staging` (`0de068bc…`) | `0de068bcdb52f3ef3c0b0aa69a83f6ab75b2aca1547293da4ffbba4c883717ec` | 42989 |
| `Image` no ESP da v7 | `5861788bab1b81fd2715f868f39ad73a0c39806908b58d03e98696d0d5f38d20` | 13337088 |

- `dtc` parseia os dois DTBs (só warnings de `unit_address`).
- Extraí o DTB do `hawaii-esp.img` com `mcopy`: sha idêntico ao payload.
- O `Image` do ESP é **byte-a-byte igual** ao `kernel-ktrace7-out/Image.zboot`
  usado nos testes QEMU. Portanto o hardware rodou exatamente o kernel testado.

Conclusão: o dado do DTB não está corrompido no ESP. O que pode estar errado é
o **ponteiro entregue ao kernel** (`__fdt_pointer`, vindo de x0/x21 via stub
EFI) ou a cópia feita por `update_fdt()` em `drivers/firmware/efi/libstub/fdt.c`.

## 5. QEMU NÃO reproduz a parada do hardware

- Com `qemu-virt.dtb` (`method = "hvc"`, `arm,psci-1.0`): 13/13 no gate 6.
- Com DTB hawaii (`method = "smc"`, `arm,psci-0.2`): o kernel imprime
  `HAWAII-FDT: PA=0x00000000f9630000 VA=ffffffffff5fe000 size=43414` e
  `Machine model: Motorola Moto E32 (hawaii)`, provando que **o handoff do FDT
  funciona em QEMU**. Depois disso o QEMU `virt` não serve SMC e o kernel
  para em `psci_0_2_init()` → `__arm_smccc_smc` (`Oops - Undefined
  instruction`, `Kernel panic`). Isso é artefato de emulação, não a falha do
  hardware.
- Com DTB hawaii adaptado para `hvc` (`90a44d91…`, somente QEMU) o PSCI passa
  (`PSCIv1.1 detected`, `Using standard PSCI v0.2 function IDs`), mas o kernel
  de diagnóstico estoura em `hawaii_ktrace_main()` ao desenhar a barra 8 num
  framebuffer que o `virt` não tem (`Oops 0x96000046`, level 2 translation
  fault). Isso é artefato da sonda visual, não regressão do kernel; a variante
  `hvc` não é gate.

Ou seja: **o harness local chega muito mais longe que o hardware**. Ele não
consegue validar a correção da parada do hardware; só serve para checar
regressão. Não tratar um boot QEMU completo como prova de que o hardware vai
subir.

### Armadilha do rootfs de validação

O kernel leva `root=PARTUUID=b7a9c1de-…` embutido. O arquivo canônico
`rootfs-hw.img` (`99a76f27…`) é um ext4 cru para o cartão SD: tem o UUID
correto, mas **não tem GPT**, então QEMU perde `rootfs_mounted`,
`systemd_started` e `login_prompt` por causa errada. O wrapper
`tools/wrap_hawaii_rootfs_gpt.py` reconstrói a geometria do gate 6 sem
rebaixar o rootfs e com PARTUUID/disk GUID fixos.

Além disso o rootfs de produção usa
`TTYPath=/dev/ttyS1` no `hawaii-serial-getty.service`. No QEMU `virt` o
console é `ttyAMA0`, então o getty fica preso em
`Job dev-ttyAMA0.device/start running` mesmo depois de `systemd[1]`. Para o
teste local, o rootfs GPT recebe uma cópia da unit com `TTYPath=/dev/ttyAMA0`;
o rootfs do SD **não é alterado**.

Com essas duas correções de harness, o kernel de diagnóstico QEMU fecha
**14/14** (`results-virt-final.json`): `HAWAII-FDT`,
`Linux version`, `VFS: Mounted root`, `systemd[1]` e `hawaii login:` presentes,
sem panic/ASSERT. Isso valida o kernel e o encadeamento local; **não** prova o
hardware.

## 6. Kernel de diagnóstico em construção

Patch: `/home/luan/unixnu/artifacts/sd-ubuntu/fdtdiag/hawaii-fdtdiag-full.patch` (ktrace v7 +
barras adicionais em `x=300`, slots 20–25 — os slots 1–13 da v7 ficam no lado
direito e não colidem). Gerador reproduzível:
`/home/luan/unixnu/artifacts/sd-ubuntu/fdtdiag/regen_fdtdiag_patch.py`.

| Cor | slot | significado |
|---|---|---|
| azul (`0xff0000ff`) | 20 | `dt_phys == 0` |
| magenta (`0xffff00ff`) | 20 | `dt_phys` desalinhado (`% 8`) |
| ciano (`0xff00ffff`) | 20 | ponteiro utilizável |
| amarelo (`0xffffff00`) | 21 | `dt_phys > 4 GiB` |
| laranja (`0xff00a5ff`) | 22 | `fixmap_remap_fdt()` devolveu `NULL` com `dt_phys` válido |
| vermelho (`0xffff0000`) | 23 | `early_init_dt_scan()` rejeitou o FDT |
| verde (`0xff00ff00`) | 24 | `early_init_dt_scan()` aceitou o FDT |
| branco (`0xffffffff`) | 25 | aceito, mas sem `machine name` |

As cores são BGRA8888; a primeira revisão acidentalmente usou `0xff0000ff`
(azul) para “vermelho”, corrigido antes de qualquer rebuild de produção.

Config de diagnóstico acrescenta `earlycon=pl011,0x9000000 initcall_debug`
apenas para o QEMU — **não entra na imagem de produção**.

Build: `/home/luan/unixnu/artifacts/sd-ubuntu/fdtdiag/build_fdt_diag_kernel.sh`, saída em
`/home/luan/unixnu/artifacts/sd-ubuntu/kernel-fdtdiag-out`. Kernel final com
mapa de cores corrigido e espelho `HAWAII-FDT:` no earlycon: `Image.zboot`
`f3daece2853ec5116da2d376130ba21728a54ff7106c09527e63e9937973517d`, DTB
`0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c`.
O firmware QEMU válido (`--qemu-semihost`) foi reconstruído em
`$ART/fdtdiag/qemu-out/uefi-hawaii-kernel`
`6177a6f72c7f31c5243e7c657b2dd3d97734bf2cdba65d3636d75f11265d4c7e`, porque a
cópia antiga em `/tmp/opencode` desapareceu e o BootShim de outro ciclo
produzia log vazio.

**Este kernel é diagnóstico, não é imagem pronta para flash.** Só após ler as
barras na próxima cycle (com consentimento e gate de commit) é que se pode
escrever a correção definitiva.

## 7. Estado do aparelho (somente leitura, 04:0x UTC)

`restore_b` disparado no servidor antigo foi cancelado pelo restart, sem
resultado. Reconfirmado depois que o usuário reconectou:

```
online=true, rooted=true, slot=_b, boot_completed=1, fallback_ok=true
boot_a=d1e2fa6de2df02855bf6b4e0bd7679ab648ecb005a9346bbe28b2b0e5054d7c0
boot_b=9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce
misc  =102fcdaf980cf3fde0ff3654532dd9bde8846f005052324a26aaad20bbf299c0
```

## 8. Correção de persistência (04:12 UTC)

O usuário determinou explicitamente: **nunca usar `/tmp`**, porque desliga o
PC e todo artefato ali desaparece. Isso já tinha custado o firmware/rootfs de
QEMU e interrompido um job de teste. Todo o material desta investigação foi
movido para `/home/luan/unixnu/artifacts/sd-ubuntu/fdtdiag/`; o firmware e o
rootfs agora são symlinks persistentes para os artefatos canônicos e os
resultados QEMU ficam no mesmo diretório.

Os harnesses `test_forced_cmdline_boot.py` e `test_ram_esp_bootimg.py` ganharam
`--work-dir` com default `/home/luan/unixnu/artifacts/qemu-work`, de modo que
`tempfile.TemporaryDirectory()` nunca mais use `/tmp`. `AGENTS.md` foi corrigido
para remover a exceção antiga que dizia que `/tmp/opencode` era scratch
aprovado.
