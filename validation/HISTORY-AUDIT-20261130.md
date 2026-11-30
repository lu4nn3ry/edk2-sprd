# Auditoria do histórico — 2026-11-30: o que era importante e foi esquecido

Timestamp: 2026-11-30 ~03:10 UTC. Repo: `lu4nn3ry/edk2-sprd`, branch
`hawaii-ubuntu`. Escopo: **somente leitura** de histórico, artefatos e Git.
Nenhum `dd`, `fastboot`, `set_active` ou gravação foi executado nesta auditoria.
A recuperação BROM lançada antes desta auditoria já estava em background
(`sh_22a58e49b001ixUk7pFbrE4ypK`) e seu estado está registrado no final.

Complementa `validation/HISTORY-AUDIT-20261129-223400.md`. Aquele relatório
matou as hipóteses de NVRAM persistente/boot option e warm reset; esta audita
o que foi aprendido **depois** dele (ciclos v1–v7), além de lições das outras
31 sessões do OpenCode.

## Método (para não repetir o erro da consulta vazia)

- A tabela `session` do SQLite está **vazia**; as 32 sessões reais estão em
  `session_v2` (13.494 `session_message`, 24.964 `session_part`). Consultar
  `session` e concluir "não há histórico" é erro conocido.
- Texto do assistente está em `session_part` (`type='text'`/`'reasoning'`),
  não em `session_message.data`. Mensagens do usuário estão em
  `session_message.data.text`.
- O MCP `history_search`/`history_messages` funciona para busca textual, mas
  `history_sessions` retornou `[]` nesta sessão. Para listar sessões, use o
  SQLite em modo read-only.
- A thread principal é `ses_ddd05d91bffesy24hayjRMo3Bm` ("Modelo do Moto G8
  Play", título enganoso — é a thread do E32/hawaii).

---

## A. Fatos já documentados que foram esquecidos **na prática**

### A1. Recuperação: BROM/FDL2, nunca `fastboot reboot`

O usuário corrigiu explicitamente (seq 83886): **"precisa fzr fastboot set b e
nao reboot"**. Eu já tinha rodado `fastboot reboot` antes da correção (seq
83871) e o aparelho caiu em `1782:4d00 Spreadtrum Communications Inc.`
(BROM). Em BROM não há adb nem fastboot; o caminho provado é
`/home/luan/unixnu/hawaii-unixnu/.local/work/tools/brom_set_slot_b_proven.py`,
que só reescreve os 32 bytes do `misc` — nunca `boot_a`/`boot_b`. Falhar
`fastboot set_active b` com `Device does not support slots` **não** autoriza
`fastboot reboot`.

Estado observado no fastboot degenerado (seq 83827): `fastboot getvar all`
não trazia **nenhuma** variável de slot (`current-slot`, `slot-count`). Por
isso `set_active b` falhou; não era um erro de digitação do comando.

### A2. Seletor de slot precisa ser explícito

`set_active a`/`b` com `successful_boot=1`; `misc` one-try não chega ao
payload e produz o mesmo dump de `cert_key` (gate 18). Já está no AGENTS.md,
mas continua sendo redescoberto a cada ciclo. Não usar `bootonce-bootloader`.

### A3. Hipóteses mortas que não devem ser reabertas

Do audit 22:34 e confirmadas de novo: `PcdEmuVariableNvModeEnable=1` → NVRAM
emulada em `AllocateRuntimePool()`, sem `Boot####` persistente;
`PcdResetOnMemoryTypeInformationChange=0` → a tabela "Memory Type Information
settings change" é saída normal, não reboot. Gate 7 (watchdog em hardware) e
gate 8a (ESP em RAM) já foram fechados/publicados. UniXNU gate 8 segue FAIL e
não se repetem ciclos com `boot_kernel_payload_avb.img`.

### A4. MCPs em background e artefatos

Todos os MCPs locais rodam em background por default; harness
`validation/test_device_state.py` exige `background:false`. `device` serializa
ADB/root com `DEVICE_LOCK`. Namespace `nim` **não existe mais** no catalog do
Code Mode (notice do sistema, seq 77295) — OCR/VLM anterior dependia dele;
não chamar `nim_*`.

Sobre `/tmp`: o usuário pediu (seq 18214) "mova tudo isso pra home nos
projeto, não salve nada e nem crie em tmp". Interpretação correta: artefatos
de projeto/hashes/ciclos vão para `/home/luan/unixnu/...`; apenas scratch
descartável/harness-aprovado vai para `/tmp/opencode`. Não criar em `/tmp`
genérico.

### A5. Pressão do usuário para pular validação não é autorização de gate

Seq 22610 ("eu não quero qemu"), 50597 ("esquece essa leitura... faça
agressivo"), 50667 ("one try não funciona mais... delete documentação
defasada"), 51263 ("não precisa revalidar... vai direto no device"). Isso
levou a vários ciclos repetidos e ao estado atual. A regra dura da nota
dontpad continua valendo: **nenhum flash sem prova local completa e commit**.
O próprio usuário depois voltou a pedir QEMU/regressão (seq 74339, 83885).

---

## B. Novos aprendizados dos ciclos v1–v7 (30/11) que se perderam

### B1. Causa do silêncio original: `StartImage` sem `LoadOptions`

`startup.nsh` com apenas `Image` faz `efi_handle_cmdline()` devolver string
vazia; o stub cria um FDT vazio e não há `console=`/`root=`. Correção:
`CONFIG_CMDLINE_FORCE=y` com `dtb=\hawaii.dtb ... root=PARTUUID=...` embutido
no kernel. Isso avançou o hardware até `FSOpen: Open '\hawaii.dtb' Success`
(ciclo `20261130-010339`, imagem `bc3ac6b9…`). Ver
`validation/RAM-ESP-NOARGS-ROOT-CAUSE-20261130.md`.

### B2. Pstore vazio é ambíguo

O DTB declara `ramoops@fff80000`, mas nem o Android stock (sem `/dev/mem`)
nem o EDK2 reservam essa faixa — `/proc/iomem` a mostra como System RAM.
Pstore vazio pode ser aborto pré-`ExitBootServices` **ou** buffer não lido.
Não concluir "kernel nunca iniciou" só por pstore vazio.

### B3. Sequência de sondas por framebuffer — o que cada ciclo provou

- v1/v2: 4 barras no EFI stub (entrada, cmdline, alocação, antes do EBS).
- v3 (`e4d9287c…`): magenta/ciano/branco provaram `efi_load_dtb()` e,
  sobretudo, **`ExitBootServices()` retornou `EFI_SUCCESS`**.
- v4 (`f10ff84d…`): primeira tentativa falhou porque o helper ficou entre
  `__noreturn`/`__no_stack_protector` e `start_kernel()`, herdando
  `__noreturn`; corrigido → 13/13.
- v5 (`76195c65…`): barras pré-paging via `early_ioremap()` (evita escrever
  no linear map antes da MMU). `efi=novamap` na v6 (`fb2ea717…`) deu padrão
  idêntico → `SetVirtualAddressMap()` **não** é a causa isolada.
- v7 (`d1e2fa6d…`): só 13 barras do kernel, x≈100, 80×16 px, 22 linhas de
  espaçamento; removeu brilho/wrap das barras do EFI.

**Correção de interpretação importante:** o relatório acima diz que no ciclo
v5 "barras 1 e 2 ... visíveis". A leitura definitiva da foto posterior
(`file_38.jpg`, seq 83717) é **apenas a barra 1** (pós-`early_ioremap_init`);
a barra 2 (pós-`setup_machine_fdt`) nunca apareceu. Parar no vermelho é
conclusivo após minutos — não precisa esperar mais. Não repetir a afirmação
antiga de que a barra 2 apareceu.

### B4. O harness local mascarava o bug: DTB errado

Gate 6/7 em QEMU usou **sempre** `qemu-virt.dtb` (`26deb42d…`). O DTB de
produção (`0de068bc…`) e a variante SD (`0208a667…`) nunca haviam sido
bootados com o kernel novo até 30/11. Com o mesmo kernel `5861788b…`:

| DTB no ESP | Resultado |
|---|---|
| `qemu-virt.dtb` | 13/13 (`results/step8aa.json`) |
| hawaii `0208a667…` | 8/13 (`results/step8ad.json`) — falha `dtb_from_builtin_cmdline`, `linux_started`, `rootfs_mounted`, `systemd_started`, `login_prompt` |
| hawaii `0de068bc…` | 8/13 (`results/step8ae.json`), mesma parada |

Ou seja: **usar o DTB de produção no teste é obrigatório**. A checagem
`dtb_from_builtin_cmdline` esperando "linux,dummy-virt" é falso negativo com
hawaii DTB, mas `linux_started` também falha — a parada é real, não só assert.

### B5. GDB: onde a parada realmente está (e o que ainda não está provado)

Com kernel debug `nokaslr` (`kernel-debug-nokaslr-out/Image.zboot`),
`vmlinux` em `/home/luan/unixnu/reference/linux-ums9230/vmlinux` e o DTB
`0de068bc…` no ESP:

- `__fdt_pointer = 0xf9630000` — endereço **físico** válido, não ponteiro
  virtual corrompido (o `dt_phys=18446603338407886352` mostrado pelo GDB é o
  argumento do wrapper de debug; o dado bruto é o físico acima).
- `setup_machine_fdt()` **chega à linha 203 com `name != NULL`**;
  `dt_phys=4184014848` (0xf9630000). Portanto a hipótese "magic inválido /
  `fdt_check_header()` falha e entra no `while(true) cpu_relax()`" está
  **refutada para QEMU**.
- Com as 13 barras mapeadas por linha, o GDB bate em **bar1…bar6**, mas não
  em bar7. A parada local está entre `bootmem_init()` (`setup.c:386`) e
  `hawaii_ktrace_setup(7)` (`setup.c:420`): candidatos `kasan_init()`,
  `request_standard_resources()`, `early_ioremap_reset()`, `psci_dt_init()`,
  `init_bootcpu_ops()`, `smp_init_cpus()`, `smp_build_mpidr_hash()` ou o
  aviso de `x1-x3` não nulos (`setup.c:414-419`).
- **Diferença hardware × QEMU:** no aparelho só a barra 1 aparece; em QEMU
  com DTB hawaii o kernel chega à barra 6. Não tratar a reprodução QEMU como
  idêntica ao hardware (GIC `0x10000000`/watchdog `0x644e0000` no DTB vs GIC
  `0x8000000` no `virt`).

### B6. Receita GDB que funcionou (para não perder mais uma hora)

- QEMU precisa de `-semihosting-config enable=on,target=native` **mesmo com
  `-s -S`**; sem isso o log serial ficou completamente vazio e parecia "QEMU
  não iniciou".
- Conectar com `gdb-multiarch -q -batch`, `set architecture aarch64`,
  `file .../vmlinux`, `target remote :1234`, `info threads`, `thread 1`.
- `gdb-multiarch` desta máquina **aborta (core dumped)** em `finish` e na
  segunda `continue` com prints entre elas. Colocar **todos** os breakpoints
  antes do primeiro `continue`; evitar `finish`; usar uma única sequência
  `continue`/`continue` e imprimir depois.
- Aviso "Source file is more recent than executable" é benigno; para usar
  números de linha das barras, aplicar `hawaii-ktrace-v7.patch` na árvore de
  referência temporariamente e reverter (`git checkout -- ...`).

---

## C. Lições das outras sessões (fora da thread E32)

- **Code Mode / parser C** (`caine`): há duas camadas de decode (JSON → reader
  Common Lisp `with-standard-io-syntax`); o reader engole `\n` e aspas
  parcialmente. Foi corrigido com testes de regressão. Não confiar que
  escapes de string sobrevivam ao gerar código C via DSL antiga.
- **SSD/ext4** (sessão 28/11): havia corrupção ext4 real **e** degradação
  física do Kingston SUV400S37480G; inodes corrompidos eram quase todos Steam
  (descartáveis). Remoção de desktop/GUI foi pedida, mas kernel/LVM/rede
  devem ser preservados. Foi por isso que o usuário pediu o MCP de NIM para
  paralelismo — hoje indisponível.
- **Moto G52 / Ethernet** (sessão separada): PC e G52 compartilham
  `cdc_ncm` USB tethering (`10.124.235.127`); `enp4s0` (r8169) tinha
  `NETDEV WATCHDOG: transmit queue timed out`. Desligar TSO/GSO **não**
  afeta detecção de link/PHY. Não confundir com o E32.
- **Pesquisa/boot**: `1782:4d00` = BROM Unisoc (sem adb/fastboot);
  `18d1:4ee0` = fastboot; `22b8:*` = Motorola Android. Usar `lynx -dump
  -nolist` para saída limpa; usuário pediu pesquisa em paralelo e foco em
  Motorola/Unisoc, não MediaTek (`lima_32`).
- **BootShim/watchdog**: subagente confirmou que não existia desarme ativo do
  watchdog AP; o hook tem que estar em `Platform/Motorola/ums9230/hawaii.sh.inc`
  (é o que `build.sh` sourceia), não em arquivo dentro de `hawaii/`.

---

## D. Checklist anti-regressão (copiar para o próximo ciclo)

1. Antes de **qualquer** ação no aparelho: `lsusb`, `device_status`,
   `verify_fallback`; decidir caminho BROM vs fastboot. Se BROM, usar
   `brom_set_slot_b_proven.py`, nunca `fastboot reboot`.
2. Antes de flash: mesmo DTB de produção no QEMU (nunca `qemu-virt.dtb`),
   13/13 + 18/18, commit/push do relatório e do `results/stepN.json`.
3. No ciclo: `boot_b` hash antes/depois, `set_active a` explícito, log
   circular lido pela **geração mais nova**, restauração para `_b` e
   `boot_completed=1`/`fallback_ok=true`.
4. Se `set_active b` falhar com "Device does not support slots": parar,
   checar `lsusb`, ir para BROM. Não insistir em fastboot nem rebootar.
5. Ao classificar parada: verificar qual barra apareceu **por último na foto
   mais recente**, não o que um relatório antigo disse.

---

## Estado no fechamento desta auditoria

- Último commit publicado: `a753708` (`validation: v7 kernel-only left-side
  probe validated (13/13 + 18/18)`).
- Untracked: `validation/results/step8ad.json`, `step8ae.json` (evidências da
  falha com DTB hawaii). Submodules `Common/edk2` e
  `GPLDrivers/Library/SimpleInit` aparecem `-dirty` por patches de build —
  não commitar.
- `boot_a = d1e2fa6de2df02855bf6b4e0bd7679ab648ecb005a9346bbe28b2b0e5054d7c0`
  (v7); `boot_b = 9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce`
  até o último snapshot confiável. Fallback **ainda não reconfirmado** após o
  episódio BROM.
- Recuperação BROM: tentativa 1 do script provado deu `LIBUSB_ERROR_TIMEOUT`
  ("gravacao nao confirmada"); tentativa 2 estava aguardando janela ADD
  `1782:4d00`. Não encerrar como sucesso sem `verify_fallback`.
- Nenhum novo flash foi feito nesta auditoria.
