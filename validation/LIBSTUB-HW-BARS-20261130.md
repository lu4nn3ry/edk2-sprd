# Primeira evidência visual de execução do kernel em hardware (2026-11-30)

Status: **evidência visual coletada; aparelho ainda no slot A; recuperação pendente; nenhum gate fechado**.

## Ciclo

| Campo | Valor |
|---|---|
| Boot id | `20261130-051854-OPENMAPPLE-PSTORE` |
| Imagem | `8447513694a6fb813110bc41bd0bd040ff8c16b222de6709ee5836f26f20ec78` |
| Kernel | `195b9c9c37bd559883ecc47764be3e760a1499f2ea3e404086ad2e285b9e3e6f` (v7 + libstub v6 com barra preta) |
| DTB | `0208a66734294f7d3457b11e978db3e229425f0eaac8574e9a84c1ee54d2139c` |
| Seletor | `fastboot set_active a` → `OKAY` (`successful_boot=1`) |
| Boot | manual, operador pressionou Power; **sem** `fastboot reboot` |

O `dd` gravou `boot_a` e a verificação leu de volta o hash esperado. `boot_b` foi
verificado antes da escrita (`9af73f3d…`, intacto).

## Problema de processo

O comando em background foi morto pelo timeout do harness (120 s) enquanto o
script esperava o ADB (parâmetro `--timeout 180`). Como o `SIGTERM` ocorreu
antes do bloco `finally`, **a restauração automática para o slot B não rodou** e
o `uboot_log`/pstore deste ciclo ainda não foram capturados. O aparelho estava
sem ADB e sem fastboot no momento da observação.

Correção de processo: ciclos com boot manual devem ser iniciados com timeout do
shell bem maior que o `--timeout` interno do script, para que o `finally` sempre
execute.

## Evidência visual

Antes deste ciclo, `file_39.jpg` (boot A persistente com a imagem de diagnóstico
anterior) não mostrava **nenhuma** barra e o pstore estava vazio. Neste ciclo o
operador relatou, em sequência:

1. uma barra ciano e uma vermelha;
2. depois de um tempo, vermelha, verde, azul escura e amarela;
3. uma barra vermelha pequena no lado esquerdo da tela.

A foto `file_40.jpg` (720×1280) foi analisada programaticamente (PIL, sem numpy):
há 4 blobs de cor saturada e bem delimitados, em x≈541–597:

| Blob | Cor média | Caixa (x,y) |
|---|---|---|
| 1 | ciano `(58,231,225)` | x 541–590, y 684–739 |
| 2 | verde `(103,199,101)` | x 553–586, y 855–906 |
| 3 | azul-claro `(150,182,223)` | x 576–597, y 942–965 |
| 4 | amarelo `(222,192,80)` | x 560–597, y 1030–1066 |

Há também 16 faixas horizontais de branco, mas OCR (Tesseract, com e sem
limiarização) só produziu ruído: o painel está rachado e com espelhamento, então
essas faixas são reflexo/artefato, **não** texto de console. Não há indício de
userspace.

## Interpretação

As cores vêm dos dois patches instrumentais do kernel híbrido, ambos com
framebuffer BGRA8888 em `0x9e000000`:

- `hawaii-libstub-v6-black.patch`: barras **grandes** (60×100 px) em x=660.
  Vermelha = entrada do `efi_zboot_entry`; ciano (stage 5) = retorno de
  `efi_exit_boot_services()` com `EFI_SUCCESS`. Isso prova que o EFI_STUB
  atravessou `ExitBootServices()` — exatamente o ponto em que a v7 voltava ao
  BDS.
- `hawaii-ktrace-v7.patch`: barras **pequenas** (80×16 px) em x=100–180, uma por
  etapa de `setup_arch()`. A sequência vermelha → verde → azul → amarela é:

| Barra | Stage | Ponto |
|---|---|---|
| vermelha | 1 | após `early_ioremap_init()` |
| verde | 2 | **após `setup_machine_fdt()`** |
| azul | 3 | após `efi_init()` |
| amarela | 4 | após `arm64_memblock_init()` |
| magenta | 5 | após `paging_init()` |
| ciano | 6 | após `bootmem_init()` |

Portanto:

- `setup_machine_fdt()` **passou em hardware**. A hipótese antiga de travamento
  no parse do FDT está refutada pelo próprio aparelho.
- `efi_init()` e `arm64_memblock_init()` também passaram.
- A parada está entre o stage 4 e o stage 5, ou seja, **dentro de
  `paging_init()`** (ou imediatamente após, antes do stage 5).

A posição x≈540–600 observada na foto é compatível com o espelhamento do painel
(720 − 180 = 540 / 720 − 100 = 620); a geometria exata não é confiável porque o
vidro está trincado.

## O que isso muda

O gargalo deixou de ser o bootloader, o AVB, o `cert_key`, o FDT ou o
`ExitBootServices()`. Todos esses estágio foram atravessados. O próximo
experimento deve instrumentar **dentro de `paging_init()`**, com uma única
mudança por vez, e só pode ser flashado após:

1. recuperação do slot B (`fastboot set_active b`, sem reboot) e captura do
   `uboot_log`/pstore deste ciclo;
2. build + validação local (QEMU e estática) do kernel com a sonda fina;
3. relatório, `results/stepN.json` e commit próprios.

Nenhum flash adicional foi feito neste registro.
