# Causa raiz: `Image` sem `LoadOptions` — reprodução local (2026-11-30)

## Histórico confiável

Os ciclos de hardware `20261130-002751-RAMESP-KERNEL-UBUNTU`
(`d859089f…`), `20261130-003749-RAMESP-EFIDIAG` (`47699249…`) e
`20261130-0044xx-RAMESP-EFIDIAG2` (`0073c991…`) carregaram um kernel de
~13 MiB da ESP FAT16 em RAM, mas não trouxeram SSH/ECM. A leitura da tela
indicou que os banners do `startup.nsh` não apareciam e que o `Image` era
iniciado sem argumentos. O `boot_b` permaneceu `9af73f3d…` em todos eles.

## Reprodução determinística em QEMU

ESP FAT16 idêntica à de produção, mas com:

```
echo === NOARGS-PROBE-4769 ===
Image
echo === IMAGE-RETURNED-%lasterror% ===
pause
```

Comando: `tools/build_hawaii_hw_esp.py` +
`qemu-system-aarch64 -M virt,gic-version=2 -cpu cortex-a55 -m 4G -nographic
-no-reboot -kernel /tmp/opencode/hawaii-qemu-out/uefi-hawaii-kernel
-semihosting-config enable=on,target=native -drive ...virtio-blk...
-device loader,file=<esp>,addr=0x86000000`.

Resultado (`artifacts/cycles/20261130-ram-esp-noargs/qemu-noargs.log`):

- `FSOpen: Open '\startup.nsh' Success`
- `FSOpen: Open '\Image' Success`
- `[Security] 3rd party image[0] can be loaded after EndOfDxe: VenHw(...)/\Image.`
- `Loading driver at 0x000F7EC7000 EntryPoint=0x000F7EC8020`
- `ProtectUefiImageCommon ... 0xCB5400`
- **nenhum** `Booting Linux`, `Linux version`, `Using DTB` ou `Generating empty DTB`.

Ou seja: o kernel é carregado e a execução some. É exatamente o quadro do
aparelho. O mesmo ESP com `dtb=\qemu-virt.dtb ... root=PARTUUID=...` chega a
`hawaii login:` em ~1,5 s (`qemu-run-fat16.log`), então o problema não é
FAT16, BlockIo, DTB nem o firmware.

## Mecanismo

Sem `LoadOptions`, `efi_handle_cmdline()` devolve uma string vazia e
`allocate_new_fdt_and_exit_boot()` cria um FDT vazio. Sem `console=` não há
saída serial e sem `root=` não há montagem da rootfs — o kernel pode até
seguir rodando, mas nunca cria `systemd`, `sshd` ou `usb0`. Daí o silêncio e
a ausência de SSH/ECM mesmo com handoff correto.

A linha `[Security] 3rd party image[%p] can be loaded after EndOfDxe:` é
informativa (`Defer3rdPartyImageLoad.c:342`), não um erro do kernel.

## Correção

Tornar a linha de comando parte do kernel, para que um `StartImage` sem
argumentos receba `dtb=`, `root=` e `console=`:

- fragmento `artifacts/sd-ubuntu/hawaii-kernel-forced-cmdline.config`:
  `CONFIG_CMDLINE_FORCE=y` +
  `CONFIG_CMDLINE="dtb=\\hawaii.dtb init=/sbin/init root=PARTUUID=… rootwait console=ttyAMA0 console=ttyS1,115200 loglevel=8 systemd.show_status=1 clk_ignore_unused pd_ignore_unused"`;
- build via `artifacts/sd-ubuntu/build_forced_cmdline_kernel.sh`;
- com `CONFIG_CMDLINE_FORCE`, `efi_parse_options()` e
  `handle_cmdline_files()` usam o cmdline embutido, então `dtb=\hawaii.dtb`
  é resolvido no mesmo volume FAT que contém o `Image`.

## Validação local concluída

- Kernel `ca0bb4a15c8f8416daa11a01024a8211cf175ed4f3958e308b488cffbf240be4`:
  `validation/test_forced_cmdline_boot.py` → **13/13** (`results/step8h.json`).
  Log `artifacts/cycles/20261130-forced-cmdline/qemu-forced-noargs.log` mostra
  `Kernel command line: dtb=\hawaii.dtb ...`, `Machine model:
  linux,dummy-virt`, `VFS: Mounted root (ext4 filesystem)`, `systemd[1]` e
  `hawaii login:` — com `startup.nsh` contendo somente `Image`.
- Imagem de produção
  `bc3ac6b9b90a86bb633f28800a2aea05217a1eb9b8881d326b90afeb5074c742`:
  `validation/test_ram_esp_bootimg.py` → **18/18** (`results/step8i.json`),
  ESP `2ed520a606b962c439073440dd8959d5f82efc83578b4beb6214e23b3bc573a5`,
  DTB de produção `0208a667…`, geometria/AVB inalterados.

## Ciclo de hardware — avanço real, gate ainda FAIL

`20261130-010339-RAMESP-FORCEDCMDLINE`, imagem `bc3ac6b9…`:

- `boot_a` gravado e `set_active a`; `boot_b=9af73f3d…` intacto; restauração
  para `_b` concluída, `boot_completed=1`, `fallback_ok=true`.
- Geração 1838, slot A, `stage=kernel`, `reset_mode: (2)-(normal)`, **sem**
  `cm4_watchdog_timeout`.
- Foto da tela (mensagem 1873): `FSOpen: Open '\Image' Success` **e**
  `FSOpen: Open '\hawaii.dtb' Success`. Antes do cmdline embutido o DTB nunca
  era aberto — o stub seguia com FDT vazio. Portanto a correção chegou ao
  hardware e passou do ponto que causava o silêncio.
- SSH/ECM ainda não responderam em 300 s
  (`validation/results/step8j.json`: 6 PASS/6 FAIL). A parada agora está
  depois da carga do DTB: realocação/`ExitBootServices`, boot do kernel ou
  userspace/rootfs na SD.

## Próximo diagnóstico — pstore (validado localmente, pronto para o ciclo)

O DTB de produção já declara `ramoops@fff80000` (`console-size=0x8000`), e o
kernel agora tem `CONFIG_PSTORE=y`, `CONFIG_PSTORE_CONSOLE=y` e
`CONFIG_PSTORE_RAM=y`. Isso captura o console do kernel mesmo sem SSH/ECM.
Atenção: se o EFI stub abortar **antes** de `ExitBootServices`, o pstore fica
vazio — nesse caso a próxima instrumentação será no stub, não no kernel.

- Kernel `307430a87954bfdee3a58a1d712226072ba2c97caec13747b1152b0e3e29971f`:
  `test_forced_cmdline_boot.py` → **13/13** (`results/step8k.json`), com
  `startup.nsh` sem argumentos, até `hawaii login:`.
- Imagem de produção `6712c4a4f1e4b8a7cdb7560771693258f77b559b3c2fba326c00e470877fe5e7`:
  `test_ram_esp_bootimg.py` → **18/18** (`results/step8l.json`), ESP
  `b853c2af423cb099359352bcef167f21507a1fe7da1da78e4ecbdfd8bff744bb`.
- Runner: `tools/hawaii_pstore_cycle.py` (ciclo único, lê `/sys/fs/pstore`
  no Android antes da restauração final).

### Resultado do ciclo com pstore

`20261130-011451-RAMESP-PSTORE`, imagem `6712c4a4…`:

- SSH/ECM não responderam em 300 s; `/sys/fs/pstore` voltou **vazio**.
- `reset_mode: (2)-(normal)`, sem watchdog; `boot_b=9af73f3d…` intacto;
  restauração para `_b` concluída (gen 1840).
- A leitura direta do ramoops no Android também não é possível: o kernel stock
  não expõe `/dev/mem`, e nem o DTB stock nem o EDK2 reservam `0xfff80000`
  (`/proc/iomem` mostra a faixa como System RAM comum). Logo, pstore vazio é
  ambíguo: aborto pré-EBS **ou** kernel que escreveu num buffer que o Android
  não consegue ler.
- Evidência visual (msg 1881): o `Image` retornou ao BDS
  (`Boot0003`/`Boot0004` → `Boot0005`), o que aponta para erro devolvido pelo
  EFI stub antes do `ExitBootServices`.

### Instrumentação do EFI stub (em build)

A ESP em RAM é `EFI_WRITE_PROTECTED` (`HawaiiEspDxe.c:98`), então marcadores
em arquivo não funcionariam. O patch
`artifacts/sd-ubuntu/hawaii-fb-trace.patch` desenha quatro barras de 60x100 px
no framebuffer (`0x9e000000`, 720x1600, BGRA8888, `dc cvac` + `dsb sy`):

1. vermelho — entrada em `efi_zboot_entry()`;
2. verde — depois de `efi_handle_cmdline()`;
3. azul — depois da alocação, antes de descomprimir;
4. amarelo — imediatamente antes de `efi_exit_boot_services()`.

A foto da tela dirá qual foi a última barra desenhada, sem depender de
ConOut, filesystem ou do Android.

Validação local concluída antes de qualquer flash:

- Kernel `b36b388b82df1a72307182421ebcca50130f2f7de82f8f4c927028d22a9d88b8`:
  `test_forced_cmdline_boot.py` → **13/13** (`results/step8n.json`), com
  `startup.nsh` sem argumentos, até `hawaii login:`.
- Imagem de produção `a8288960557ed234474979bde317088228bddaf444536ae4d334d62b8aab9614`:
  `test_ram_esp_bootimg.py` → **18/18** (`results/step8o.json`), ESP
  `8620fde15b5aeda4aae9bd6398557b4b06133069279e26e3bad2bd60c7238420`, DTB de
  produção `0208a667…`, geometria/AVB inalterados.

### Resultado do ciclo com barras no framebuffer

`20261130-012759-RAMESP-FBTRACE`, imagem `a8288960…`:

- SSH/ECM não responderam em 300 s; `/sys/fs/pstore` continuou vazio.
- Foto `file_32.jpg` analisada por contagem de pixels: as quatro barras
  apareceram em ordem (vermelho y≈792–884, verde 936–1029, azul 1074–1133,
  amarelo 1231–1279). Logo o stub passou da entrada, do cmdline, da alocação
  e da descompressão, e chegou a `efi_stub_common()`.
- Mudança de comportamento: `reset_mode: (8)-(cm4_watchdog_timeout)`,
  `wdgreboot=1`, watchdog raw `0x9` — antes eram `(2)-(normal)`. A parada
  agora é depois das barras: montagem do FDT, `ExitBootServices` ou início do
  kernel.
- `boot_b=9af73f3d…` intacto, slot `_b` restaurado, `fallback_ok=true`.

Próximo refinamento: barras 4/5/6 dentro de `fdt.c` (após `efi_load_dtb()`,
antes e depois de `efi_exit_boot_services()`).

### v3 — barras dentro do `fdt.c`

O patch `hawaii-fb-trace-v3.patch` repete o helper como `static` em cada
arquivo (evita o duplicate symbol de `__efistub_alloc_primary_display` quando
um símbolo global é compartilhado entre `zboot.o` e `fdt.o`) e acrescenta:

- magenta (4) — depois de `efi_load_dtb()`, antes de usar o DTB;
- ciano (5) — imediatamente antes de `efi_exit_boot_services()`;
- branco (6) — imediatamente depois de `efi_exit_boot_services()` ter
  retornado `EFI_SUCCESS`.

Validação local: kernel `be73aadc…` 13/13 (`results/step8q.json`), imagem
`e4d9287c…` 18/18 (`results/step8r.json`), ESP `a86fbff0…`.

### v4 — barras dentro do kernel

Como a v3 provou que `ExitBootServices()` retornou sucesso, a v4 acrescenta
`hawaii_ktrace_*()` em `arch/arm64/kernel/setup.c` e `init/main.c`:

- 7 — depois de `paging_init()`;
- 8 — depois de `bootmem_init()`;
- 9 — fim de `setup_arch()`;
- 10 — depois de `setup_arch()` em `start_kernel()`;
- 11 — depois de `parse_early_param()`;
- 12 — depois de `init_IRQ()`;
- 13 — depois de `time_init()`;
- 14 — depois de `console_init()`;
- 15 — imediatamente antes de `rest_init()`.

As barras do kernel ficam na coluna x≈600, separadas das do EFI (x≈660), com
altura 30 px e espaçamento 50 px. O helper usa `phys_to_virt()` + `dc cvac` +
`dsb sy`.

O primeiro build da v4 falhou em QEMU (8/13) porque o helper foi inserido
entre os atributos `__noreturn`/`__no_stack_protector` e `start_kernel()`,
herdando `__noreturn`; corrigido o ponto de inserção, o kernel passou **13/13**
(`results/step8s.json`, sem argumentos, até `hawaii login:`). Imagem de produção
`f10ff84d1954b8b53e9e4f87a7d735f0f5d51319cbcd32125fd71a1badccd77a`: estático
**18/18** (`results/step8t.json`), ESP `804382ce…`.

### Resultado do ciclo v4

`20261130-021133-RAMESP-FBTRACE4`, imagem `f10ff84d…`:

- sem SSH em 300 s; `/sys/fs/pstore` vazio;
- nenhuma barra apareceu na coluna x≈600 (`file_34.jpg`);
- `reset_mode: (2)-(normal)`, `wdgreboot=0` — diferente da v3, que teve
  watchdog timeout;
- `boot_b=9af73f3d…` intacto, slot `_b` restaurado, `fallback_ok=true`.

A ausência de barras é ambígua: pode ser parada antes de `paging_init()` ou
fault da própria escrita via `phys_to_virt(0x9e000000)` no hardware.

### v5 — barras pré-paging com `early_ioremap()`

A v5 usa `early_ioremap()` (janela de ~84 KB por barra) em sete pontos de
`setup_arch()`: pós-`early_ioremap_init` (1), pós-`setup_machine_fdt` (2),
pós-`efi_init` (3), pós-`arm64_memblock_init` (4), pós-`paging_init` (5),
pós-`bootmem_init` (6) e fim de `setup_arch()` (7). As barras de
`start_kernel()` são 8–13. Isso separa `head.S`/DTB/`efi_init` de MMU e
descarta o risco de escrever no linear map antes de ele existir.

Validação: kernel `2240beef…` 13/13 QEMU (`results/step8v.json`), imagem
`76195c65…` 18/18 estático (`results/step8w.json`), ESP `c384963c…`.

### Resultado do ciclo v5

`20261130-021957-RAMESP-FBTRACE5`, imagem `76195c65…`: sem SSH em 300 s,
pstore vazio, `reset_mode: (2)-(normal)`, `boot_b` intacto e slot `_b`
restaurado. Foto `file_35.jpg`: barras 1 e 2 da coluna nova visíveis — kernel
entrou em `setup_arch()` e passou por `setup_machine_fdt()`. Barras 3+ ficaram
ambíguas por reflexo/wrap vertical.

### v6 — `efi=novamap`

Para testar diretamente o suspeito `SetVirtualAddressMap()`, a v6 repete a sonda
v5 e acrescenta `efi=novamap` à cmdline embutida. O parâmetro é lido pelo
próprio EFI stub (`efi-stub-helper.c`), que então retorna logo após
`ExitBootServices` sem chamar `SetVirtualAddressMap()`.

Validação: kernel `4411ab80…` 13/13 QEMU (`results/step8y.json`), imagem
`fb2ea717…` 18/18 estático (`results/step8z.json`), ESP `eb631d00…`.

### Resultado do ciclo v6

`20261130-022839-RAMESP-FBTRACE6-NOVAMAP`, imagem `fb2ea717…`: sem SSH em
300 s, pstore vazio, `reset_mode: (2)-(normal)`, `boot_b` intacto e slot `_b`
restaurado. Padrão de barras idêntico ao da v5 — `SetVirtualAddressMap()` não
é a causa isolada.

### v7 — só barras do kernel, na metade esquerda

Para eliminar o brilho do bloco branco do EFI e o wrap vertical, a v7 remove
todas as barras do EFI stub (já provadas) e mantém apenas as 13 barras do
kernel em x≈100, 80×16 px, espaçadas de 22 linhas (todas cabem na área visível).
Mantém `efi=novamap` para mudar uma variável por vez.

Validação: kernel `5861788b…` 13/13 QEMU (`results/step8aa.json`), imagem
`d1e2fa6d…` 18/18 estático (`results/step8ac.json`), ESP `2d3ad045…`.

Nenhuma gravação em `boot_b`.
