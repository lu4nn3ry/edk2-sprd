# Ciclo único controlado em `boot_a` — hawaii / Ubuntu

Runbook para gravações controladas de hardware desta missão. A primeira
execução (2026-11-29 18:27:47) falhou e foi recuperada; o relatório está em
`validation/HARDWARE-CYCLE-20261129-182747.md`. `boot_b` é somente leitura;
a recuperação usa o slot `_b` e o backup em
`/home/luan/unixnu/backups/hawaii-b-20261129/`.

## Pré-condições (todas já fechadas localmente)

- Gates 1–6: SEC→PEI→DXE→BDS, GUI, kernel UMS9230, Shell determinístico,
  Linux/initramfs e Ubuntu Base/systemd provados em QEMU `virt`.
- Gate 7 (`eaa5ca7`): desarme do watchdog AP no BootShim de produção, provado
  por descompactação das duas variantes, por regressão QEMU 29/29 + 32/32 e,
  desde o terceiro ciclo, em hardware (`reset_mode: (2)-(normal)` após a Shell
  ficar vários minutos parada, sem `cm4_watchdog_timeout`).
- Imagem assinada da **primeira tentativa**: `boot-hawaii-avb.img`, SHA-256
  `726a55a7f831a62f7d9032fcfd991ab634cb0971ff4a575586eb6106a70ce090` —
  reprovada: heap DXE de 15.8 MiB não comporta o FVMAIN de 28.7 MiB.
- Imagem do segundo ciclo (após o fix do heap, já usada em hardware):
  SHA-256 `e6b1a34f9157aec69185f676e67a275cb9f07939f1b5da8b28a83632cd0d3533`.
  O heap novo funcionou, mas o `ArmCpuDxe` abortou ao desemmascar SError; ver
  `validation/HARDWARE-CYCLE-20261129-185732.md` e
  `validation/REGRESSION-20261129-192500-early-serror.md`.
- Imagem do terceiro ciclo (após o fix do early SError, já usada em hardware):
  SHA-256 `37c7c69efbf60cf56c77510e34d94dd822a57ad0b5d3b8c8640c31c593d512d2`.
  Chegou à UEFI Shell em hardware; ver
  `validation/HARDWARE-CYCLE-20261129-193210.md`. Próxima imagem (gate 8) ainda
  não existe: confirmar o hash no host imediatamente antes de qualquer ciclo.
- Artefatos QEMU (`qemu-virt.dtb`, ESP virtio) são validation-only e **não**
  entram na imagem de produção. O DTB stock permanece em `0x2125800`.

## 1. Leituras obrigatórias antes de qualquer escrita

```jsonc
device.device_status   {"background": false}
device.verify_fallback {"background": false}
device.list_cycles     {"limit": 5, "background": false}
```

Critérios: `online=true`, `rooted=true`, `slot="_b"`, `boot_completed="1"`,
`fallback_ok=true`, `boot_b=9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce`
e `boot_a=77bc18573171fc4aaeb678d668c230f9325f03f29b3b5be6f0a74736afc8aaf8`
(ou o valor do ciclo registrado mais recente). `misc` em repouso:
`2fad984e69210f05a7be4b723d0a7425d5634a24d5012561af9672bba1fe6f0e`; o valor
muda após cada boot, então não usá-lo como gate de igualdade.

Salvar `misc` read-only:

```jsonc
device.read_partition {"partition":"misc","blocks":1,
  "save_path":"/home/luan/unixnu/artifacts/pre-cycle/misc.before.bin","background":false}
```

## 2. Um ciclo, uma mudança

O seletor é `fastboot set_active a` (`successful_boot=1`), não o `misc` one-try
do `run_cycle` do MCP. Gate 18 registrou 9 ciclos one-try A com 6 imagens
diferentes, todos parando em `cert_key` sem `sprd_get_all_imgversion()`; o
boot A com `set_active` (geração 1786) chegou a `ab_slot_flag is 0`, `img_ver[]`,
AVB e `enter mode normal`. Como o objetivo aqui é provar UEFI/watchdog, usar o
caminho que realmente passa do vboot.

```sh
python3 tools/hawaii_hw_cycle.py \
  --image /tmp/opencode/hawaii-prod-out/boot-hawaii-avb.img \
  --expect-sha 726a55a7f831a62f7d9032fcfd991ab634cb0971ff4a575586eb6106a70ce090 \
  --change UEFI-WDT-DISARM
```

O script valida `boot_b`, faz backup de `boot_a` e do `misc` no host, grava via
`dd` com root a partir do Android (nunca `fastboot flash`), verifica o hash
gravado, usa `set_active a`, espera o Android e restaura `set_active b` num
`finally`. Só então puxa `uboot_log` e pstore e classifica a geração mais nova
que tentou `_a`. Não usar `fastboot boot`: neste Unisoc reporta `OKAY` e não
executa. Não usar `bootonce-bootloader`: leva ao fastboot.

**Antes** do ciclo, armar o observador BROM em background para o caso de o
payload não voltar com ADB/fastboot (foi o que aconteceu no primeiro ciclo):

```sh
cd /home/luan/unixnu/hawaii-unixnu/.local/work
python3 -u tools/brom_set_slot_b_proven.py \
  > /tmp/opencode/hawaii-brom-recover-next.log 2>&1 &
```

Ele espera uma janela BROM fresca (`1782:4d00`), lê/escreve apenas `misc`,
seleciona `_b`, valida CRC e reseta. Nunca grava `boot_a` ou `boot_b`. Se o
aparelho não reaparecer sozinho, forçar: Power 12–15 s para desligar, depois
Volume Down + Power até entrar em fastboot/BROM. Somente após `slot=_b`,
`boot_completed=1` e `boot_b` íntegro considerar a recuperação concluída.

## 3. Classificação do log

O classificador do MCP é o antigo (ordena por `advanced`). Reordenar pela
geração mais nova com o script corrigido do worktree `restart-hawaii`:

```sh
HAWAII_CYCLE_LOG=/home/luan/unixnu/artifacts/cycles/<BOOT-ID>-UEFI-WDT-DISARM/uboot_log.bin \
python3 /home/luan/unixnu/hawaii-unixnu/.local/work/restart-hawaii/validation/test_cycle_classifier.py
```

`uboot_log.bin` tem 16 slots independentes de 256 KiB; a sessão correta é a de
maior geração. `cert_key`, `sprd_get_vboot_key()` e AVB key-mismatch vêm do OTP
e aparecem em boots bons e ruins — não provam execução nem rejeição. Evidência
de salto é `reset_mode`, cor da tela ou banner real.

Marcações que este ciclo pode produzir e como lê-las:

| Onde | Marcador | Interpretação |
|---|---|---|
| `uboot_log` (ramoops) | `reset_mode: (2)-(normal)` | boot normal; watchdog não mordeu |
| `uboot_log` | `reset_mode: (8)-(cm4_watchdog_timeout)` | payload não desarmou o WDT — **FAIL** |
| serial/ramoops | `Unisoc Woa Project edk2-sprd`, `PlatformPeim In`, `[Bds] Entry...` | UEFI executou até BDS |
| serial/ramoops | `Synchronous Exception` / `ELR:` | payload abortou |

Se o log não contiver saída do UEFI (a UART1 do SEC vai para ramoops/framebuffer
nesta board), a prova deste ciclo se limita a `reset_mode` e à ausência de
watchdog timeout. Não declarar UEFI executado sem marcador real.

## 4. Restauração obrigatória

`tools/hawaii_hw_cycle.py` executa `set_active b` + reboot num bloco `finally`,
mesmo se o boot A falhar, e só captura o log depois de confirmar `boot_b`
intacto. Se por outro motivo for preciso restaurar o `misc` `_b` (caminho do
`run_cycle` one-try), usar:

```jsonc
device.restore_b {"confirm": "RESTORE-B"}
device.job_status {"job_id":"<retornado>"}
```

Se o ADB não voltar: recuperação BROM/FDL com token `BROM-RECOVER`, sem gravar
`boot_b`.

## 5. Pós-ciclo

```jsonc
device.device_status   {"background": false}
device.verify_fallback {"background": false}
```

Confirmar `boot_b` intacto, slot `_b`, `boot_completed="1"`. Salvar no diretório
do ciclo: `cycle.json`, `uboot_log.bin`, `transcript.txt`, o hash de `boot_a`
antes/depois e o relatório `validation/REGRESSION-<timestamp>.md` com
`validation/results/stepN.json`. Fechar o gate com commit próprio.

## Armadilhas

- Root é process-local: cada `adb shell` precisa reexecutar `mali_kroot`.
- MCPs rodam tools em background por default; usar `background:false` nas
  leituras síncronas e nunca paralelizar operações de dispositivo (`DEVICE_LOCK`).
- O classificador por contagem de marcadores elege boots antigos; usar geração.
- AVB OK **não** é prova de boot (bootloader desbloqueado segue com erro de chave).
- Nenhum `UNIXNU:`/`DARWINBOOT:` desta missão; o gate 8 UniXNU está suspenso/FAIL.
