# Ciclo de hardware — tudo em RAM (2026-11-30)

## O que muda em relacao ao ciclo anterior

Um unico cambio por ciclo: a raiz do Linux passa a ser um initramfs dentro do
RAM ESP. Nao ha PARTUUID/UFS/SD para montar. Firmware de producao, DTB stock,
geometria do `boot.img`, seletor e fallback permanecem os mesmos do ciclo
`20261130-fullreg`.

- Kernel zboot: `49ef3c82a6b85afa904a18015a20405d1538dfef27ffc0ef1ca928b7364af692`
  (`CONFIG_CMDLINE_FORCE` com `initrd=\initrd.cpio.gz root=/dev/ram0
  rdinit=/init`, barras de diagnostico identicas ao kernel fdtdiag-v6).
- initramfs: `888287b4bb8048d107bbe18974ccd61bf80e94ff8307389669f9d2403a94704b`
  (Alpine 3.24.4 minimo: busybox + musl + `/init` + getty).
- RAM ESP (FAT16, 16 MiB): `8e620fc4b1623e501100735e593c733b41d8c5728746654a7df4872d6732fa1e`.
- `boot_a` candidato (assinado, 64 MiB):
  `8312a7ebb1948c6cc6e83352e9668750c4c8ee91b7e00951b75f4b8b13afda8e`.
- `boot_b` sagrado: `9af73f3d536c148a32ac56c4c8ccd764e3ff43efcb5ed3be50da98fd8b24bbce`.
- Firmware de producao: `4e0d63e18c1dd8c78a015c0f9481872f626f6175b16180cf091d8184db50992e`.
- DTB stock no offset fixo: `3db8098fbe2b609c9f663d3fbfc7bcf2cadd146fd21f6c47da9364c7f1437fd8`.

Prova local: `validation/RAMROOT-LOCAL-20261130.md` (26/26 PASS, incluindo
QEMU com `Unpacking initramfs`, `HAWAII-RAM-ROOT-OK`, `-FB` e `hawaii login:`).

## Procedimento do ciclo

1. `device_status` + `verify_fallback`: slot `_b`, `boot_completed=1`, hashes
   conferidos. Nunca `fastboot flash`/`erase`/`boot`/`reboot`.
2. `dd` via root em `boot_a` apenas, com backup e verificacao do hash.
3. `fastboot set_active a` (seletor persistente, successful_boot=1). O one-try
   `misc` eh falso negativo conhecido (gate 18). Boot manual por Power.
4. Capturar `uboot_log.bin`, pstore, foto da tela e classificar pela geracao
   mais nova com o classificador corrigido do worktree UniXNU.
5. `fastboot set_active b`, boot manual por Power, confirmar Android e
   `boot_b` intacto.

## Criterio

- **PASS de userspace em RAM**: `HAWAII-RAM-ROOT-OK` no pstore/console, barra
  magenta em y=512..527 na foto, ou `hawaii login:` em serial.
- **Gate final (SSH/ECM responsivo)**: continua FECHADO ate SSH/ECM responder
  no aparelho. Este ciclo e diagnostico; nao e imagem de release.
