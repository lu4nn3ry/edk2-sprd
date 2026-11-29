# Validação estática do boot.img hawaii

Registro do primeiro artefato reproduzível do port `edk2-sprd` → hawaii/UMS9230.
Nenhum acesso de escrita ao aparelho foi feito; `boot_b` permanece intacto.

## Comando

```sh
./build.sh --device hawaii --release DEBUG --outputdir /tmp/opencode/hawaii-uefi-out
```

O build aplica automaticamente `patches/edk2/gcc15-pccts-dlg.patch` e usa GCC 12
para os BaseTools quando `gcc-12`/`g++-12` estão disponíveis. Isso é necessário
porque o PCCTS antigo não compila com GCC 15.

## Resultado do build

- FD: `0x80800000` + `0x800000` (8 MiB), `FVMAIN_COMPACT` 68% cheio.
- `uefi-hawaii-kernel` = BootShim (128 bytes) + FD.
- `boot-hawaii-unsigned.img`: 34.932.736 bytes.
- `boot-hawaii-avb.img`: 67.108.864 bytes (tamanho da partição `boot`).

Hashes da última build registrada:

| Artefato | SHA-256 |
|---|---|
| `uefi-hawaii-kernel` | `c98c8417c4eee2a06a24f3e657f40c3a69c083a45fe79494e53cf18859c9c045` |
| `boot-hawaii-unsigned.img` | `aaa978199d6c5d53b22984180191155338f0aeb6d56b46765ab646fa800e3f11` |
| `boot-hawaii-avb.img` | `98dee98b6d6fb573acf9998ebc732206337d64c371dc5d33bba89be6528e4fb2` |
| `hawaii-stock-dtb.img` | `3db8098fbe2b609c9f663d3fbfc7bcf2cadd146fd21f6c47da9364c7f1437fd8` |

Os hashes do kernel/FD mudam entre builds porque `FIRMWARE_VER` embute o estado
do Git; a geometria e as verificações abaixo são as invariantes.

## Geometria verificada

`tools/pack_hawaii_bootimg.py` valida todos os campos abaixo antes de concluir:

| Campo | Valor |
|---|---|
| `magic` | `ANDROID!` |
| `header_version` | 2 |
| `page_size` | 2048 |
| `kernel_offset` / `kernel_addr` | `0x8000` / `0x80008000` |
| `ramdisk_offset` / `ramdisk_addr` | `0x5400000` / `0x85400000` |
| `tags_offset` | `0x100` |
| `dtb_offset` / `dtb_addr` | `0x1f00000` / `0x81f00000` |
| `dtb_size` | 175.466 bytes (wrapper Unisoc de 64 bytes + FDT) |
| DTB no arquivo | `0x2125800`, idêntico ao `boot_b` stock |
| kernel payload | começa em `0x800`, prefixo idêntico ao `uefi-hawaii-kernel` |
| ARM64 magic | `ARMd` em `0x838` |
| AVB footer | `AVBf` em `0x3ffffc0`, versão `1.0` |

O DTB stock foi copiado de `boot_b.img` em `0x2125800`; o FDT puro começa em
`0x2125840`. Kernel e ramdisk são preenchidos com zeros até os tamanhos
page-aligned stock (`0x182f800` e `0x8f5800`) para não deslocar o DTB.

## AVB

Metadados lidos com `tools/avbtool.py info_image`:

- `Footer version: 1.0`
- `Algorithm: SHA256_RSA4096`
- `Rollback Index: 2`
- `Salt: f83b993601311bca149a573c1e737666ff011f6cf2aa2a5ae822f91b97af0991`
- Chave descartável: `tools/avb-test-key.pem` (SHA-256 `708eaea8…`)

A chave não é a de produção; o bootloader desbloqueado tolera a mudança com
`allow_verification_error is 1`. O ponto crítico aqui é o formato
`add_hash_footer`, não a assinatura confiável.

## O que este artefato ainda não prova

Esta validação é apenas estática. Ela **não** prova que SEC/PEI/DXE/BDS executam
no aparelho, nem que o framebuffer funciona. O desarme do watchdog agora está
no BootShim de produção, mas sua eficácia real só fecha com
`reset_mode: (2)-(normal)` em ciclo controlado (gate 7,
`docs/hawaii-ubuntu/WATCHDOG.md`). Nenhum flash foi feito; gates 1–6 provaram
SEC→BDS→kernel→Ubuntu em QEMU antes de qualquer ciclo em `boot_a`.
