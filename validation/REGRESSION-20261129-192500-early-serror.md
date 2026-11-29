# Regressão — early SError no ArmCpuDxe (step 7c)

Status: **concluído — 97/97 checks PASS** (8 estático + 29 linux + 32 ubuntu + 28 wdt).

## Evidência do segundo ciclo (já commitada em `d995ea4`)

- Imagem `e6b1a34f9157aec69185f676e67a275cb9f07939f1b5da8b28a83632cd0d3533`.
- `Out of Resources` desapareceu: `DxeCore.dll` em `0x000094C7F000`, dentro da
  nova janela `0x94400000`–`0x98400000`. O fix do heap está provado em hardware.
- Nova falha: `Synchronous Exception / Data Abort` com
  `Recursive exception occurred while dumping the CPU state`.
- Módulo: `ArmCpuDxe`, `FILE_GUID B8D9777E-D72A-451F-9BDB-BAFB52A68415`,
  `.efi` de `0xC000` bytes carregado em `0xFFD10000` com
  `EntryPoint=0xFFD10000`. O GUID borrado da foto (`8E89777E-87…-4…-9…-B…`)
  é esse: os blocos `…777E-…`, `-4…`, `-9…`, `-B…` batem, e nenhum outro módulo
  do `FVMAIN.Fv.txt` tem `0xC000` com esse padrão.
- PC `0x0000FFD106[…] +0x4894` cai em `ArmEnableAsynchronousAbort+4`
  (`msr daifclr,#0x4` em `Exception.c:66`, seguido de `isb`). Há exatamente uma
  chamada a essa função no `ArmCpuDxe.dll`, dentro de `InitializeExceptions()`.
- Causa: `DEBUG_CODE (ArmEnableAsynchronousAbort ();)` desemmascara SError.
  O cboot do hawaii deixa um SError pendente; no QEMU virt não há SError, por
  isso os builds DEBUG passaram 29/29 e 32/32.

## Correção aplicada

`patches/edk2/hawaii-no-early-serror.patch`, aplicado de forma idempotente por
`build.sh` junto com os patches existentes. Comenta só o `DEBUG_CODE` que
desemmascara SError, mantendo o build DEBUG e todos os prints de diagnóstico —
equivalente ao comportamento de RELEASE, sem perder o log de hardware.

## Plano externo rejeitado

`plano_edxk2_hawaii.md` propõe GIC `0x12000000`/`0x12040000`. Não aplicado:

- `/proc/device-tree/__symbols__/gic` no aparelho aponta para
  `/soc/interrupt-controller@10000000` (DTB stock, `sprd,ums9230-4h10`).
- `0x12000000` é justamente o GIC errado do UMS512, já comentado em
  `Platform/Motorola/ums9230/hawaii/hawaii.fdf.inc`.
- `ums9230.dsc` continua `0x10000000`/`0x10040000` e o QEMU continua com o
  override `0x08000000`.

## Resultados

Preencher após as regressões:

| Gate | Evidência | Resultado |
|---|---|---|
| `serror` (estático) | `validation/results/step7c.json` | 8/8 PASS (0 chamadas a `ArmEnableAsynchronousAbort` no `ArmCpuDxe.dll`) |
| `linux` (QEMU) | `qemu-run-serror-linux.log` sha `40cd0e4bd0bff9e4d139d5a57826b9e4c22fa05c424e68acc75a25ca850c5f7d`, `validation/results/step7c-linux.json` | 29/29 PASS |
| `ubuntu` (QEMU) | `qemu-run-serror-ubuntu.log` sha `6ad21dc12b32883d90828cf8e06cccc09e0b982319e0ba841e8d69dabf48bd75`, `validation/results/step7c-ubuntu.json` | 32/32 PASS |
| `wdt` (produção) | `validation/results/step7c-wdt.json` | 28/28 PASS |

## Artefatos de produção (build final, o único válido)

| Arquivo | SHA-256 |
|---|---|
| `uefi-hawaii-kernel` | `84b012b2d5b5aa53c5ea309134ea918b10fca1b18cf6704a14b403955c650172` |
| `boot-hawaii-unsigned.img` | `909c7f39f63a5142b964f8c4bffb729e2722233651752a7beb2449559f67aba8` |
| `boot-hawaii-avb.img` (**candidato ao terceiro ciclo**) | `37c7c69efbf60cf56c77510e34d94dd822a57ad0b5d3b8c8640c31c593d512d2` |
| `FVMAIN.Fv` | `b1506725e54c163b4bbf2367dd13365a7417d4ba22cf101aa49c76b9e35f1055` |
| `tools/BootShim/BootShim.elf` | `2cdad2a1790cae94e43eded0eec7619fb83ca571e71fdff8ff4a40c61fcd5f29` |
| build transcript | `/tmp/opencode/hawaii-prod-build-serror-final.log` |

O rebuild de produção foi feito **por último**, depois das duas regressões
QEMU, porque `tools/BootShim/BootShim.elf` é compartilhado entre as variantes.

## Estado do aparelho (somente leitura, durante esta regressão)

`device_status`/`verify_fallback`: `slot=_b`, `boot_completed=1`,
`fallback_ok=true`, `boot_b=9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce`,
`boot_a=e6b1a34f9157aec69185f676e67a275cb9f07939f1b5da8b28a83632cd0d3533`
(imagem do segundo ciclo, ainda não substituída).

Nenhuma gravação no aparelho é autorizada por este documento. Um terceiro
ciclo exige aprovação explícita, backup, hash antes/depois e restauração para
`_b`.
