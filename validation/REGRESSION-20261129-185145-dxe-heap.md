# hawaii/Ubuntu — fix do heap DXE de produção (29/11/2026)

Causa-raiz do `ASSERT_EFI_ERROR (Status = Out of Resources)` visto no hardware:
o `FVMAIN.Fv` do build `DEBUG_CLANG38` tem `0x1b657c0` (28.7 MiB) e é
descomprimido para o heap DXE antes de BDS, mas a imagem de produção usava
`PcdUefiMemPoolSize=0x00FD0000` (15.8 MiB). O build QEMU já usava 64 MiB e por
isso escondia o problema.

## Mudança

- `Platform/Motorola/ums9230/hawaii/hawaii.dsc`: pool de produção em
  `0x94400000`, tamanho `0x04000000` (64 MiB).
- `Silicon/Spreadtrum/ums9230/Library/PlatformMemoryMapLib/PlatformMemoryMapLib.c`:
  antiga janela `0x81000000+0xFD0000` passa a `Free RAM 2`; `DXE Heap` vai para
  `0x94400000+0x04000000` e `Main RAM 2` vira `0x98400000+0x01A00000`.
- `Platform/Motorola/ums9230/hawaii/hawaii-qemu.dsc`: override explícito mantém
  `0x81000000` para `PlatformMemoryMapLibQemu`, preservando as regressões QEMU.
- `tools/check_hawaii_dxe_heap.py`: novo teste offline, sem acesso ao aparelho.
- `configs/devices/hawaii.conf`, DTB stock, sechdr e geometria do `boot.img`
  permanecem intocados.

Janela escolhida: no DTB stock, `audio-mem@94100000` termina em `0x94400000` e
`sysdump-uboot@9f000000` começa em `0x9f000000`; o framebuffer fica em
`0x9E000000`. O heap de 64 MiB em `0x94400000`–`0x98400000` não intercepta
nenhum carveout nem região do mapa.

## Evidência local

| Artefato | SHA-256 |
|---|---|
| `uefi-hawaii-kernel` (produção final, com WDT disarm) | `ed577fa17ad31081ff2aa78f6c55ef7f1032bfdf997c7691306b1a90ce1356bc` |
| `boot-hawaii-unsigned.img` | `182d8e27f6db50968f9ed61e814cb7506a80052ef166157d8994a04b7268115d` |
| `boot-hawaii-avb.img` (**imagem a gravar**) | `e6b1a34f9157aec69185f676e67a275cb9f07939f1b5da8b28a83632cd0d3533` |
| `FVMAIN.Fv` | `b7ff3d331a51bcf340debee5cf8ad80031d01f1ae2586f7775cbe6f9417ecfbe` |
| `tools/BootShim/BootShim.elf` | `2cdad2a1790cae94e43eded0eec7619fb83ca571e71fdff8ff4a40c61fcd5f29` |
| build transcripts | `/tmp/opencode/hawaii-prod-build-heap.log`, `/tmp/opencode/hawaii-prod-build-heap-final.log` |

Houve dois builds de produção: o primeiro antes das regressões QEMU e o final
depois delas. Como `tools/BootShim/BootShim.elf` é compartilhado entre as duas
variantes e os PE/COFF carregam timestamps de compilação, os hashes mudaram
(`f884d99e…` → `e6b1a34f…`); **o build final é o válido**, é o que passou no
`wdt` 28/28 e o único que deve ser gravado. O tamanho do FVMAIN permaneceu
`0x1b657c0` nos dois.

Comandos:

```sh
cd /home/luan/unixnu/edk2-sprd
./build.sh --device hawaii --release DEBUG --outputdir /tmp/opencode/hawaii-prod-out
python3 tools/check_hawaii_dxe_heap.py --results validation/results/step7b.json
```

`validation/results/step7b.json`: 15/15 PASS (PCDs de produção e QEMU, mapa sem
sobreposição, fora dos carveouts do DTB stock, dentro da RAM do sistema,
`FVMAIN=0x1b657c0 < pool=0x4000000`, `AutoGen.h` gerado com os valores novos,
sem semihosting na produção, DTB stock e geometria preservados).

## Regressões QEMU (artefatos validation-only)

| Regressão | Log / resultado | Checks |
|---|---|---|
| `linux` | `qemu-run-heap-linux.log` sha `2a8b5d630f089d8e85665f6d731ac27b920da4b57a52ba3082a95c2ab9d7ae2b`, `validation/results/step7b-linux.json` | 29/29 PASS |
| `ubuntu` | `qemu-run-heap-ubuntu.log` sha `ed709eb386f88ec89890ab5b606697679cf127f62906276287b8f08134e1ae46`, `validation/results/step7b-ubuntu.json` | 32/32 PASS |
| `wdt` | `validation/results/step7b-wdt.json` | 28/28 PASS (rebuild de produção após os builds QEMU, porque `tools/BootShim/BootShim.elf` é compartilhado) |

Comandos:

```sh
OUT=/tmp/opencode/hawaii-qemu-out TIMEOUT=120 \
  LOG=/tmp/opencode/hawaii-qemu-out/qemu-run-heap-linux.log tools/run_hawaii_qemu.sh
python3 tools/check_hawaii_qemu.py \
  --log /tmp/opencode/hawaii-qemu-out/qemu-run-heap-linux.log \
  --gate linux --results validation/results/step7b-linux.json
```

## Estado do hardware

O aparelho está no slot `_b`, `boot_completed=1`, com
`boot_b=9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce`
intacto. `boot_a` ainda contém a imagem antiga `726a55a7…` do ciclo que falhou;
nenhuma imagem nova foi gravada. O gate de prova em hardware continua em aberto
e exige aprovação explícita para um segundo ciclo único. Ver
`validation/HARDWARE-CYCLE-20261129-182747.md`.

Gate 8 do plano (host de armazenamento UFS) e o gate 8 do UniXNU permanecem
em aberto; este fix não os fecha.
