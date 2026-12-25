# chibi-sd-framework

Framework híbrido para geração de personagens Chibi SD (~2,5 cabeças, low-poly flat shading) combinando compilação offline no Blender (`assets/chibi_sd_pack.json`) e runtime em Three.js.

## Estrutura
- `AGENTS.md`, `STATE.md`, `TASK_QUEUE.md`, `PROJECT_SPEC.md`, `PROMPT_RETOMADA.md`: regras, estado e fila de tarefas.
- `references/`: imagens oficiais de referência e anti-padrões (`bad_outputs/`).
- `schema/character.spec.json`: schema JSON Draft-07 de especificação de personagem.
- `compiler_blender/`: script headless de exportação de morph targets e sockets (`SOCK_`).
- `assets/`: pack compilado (`chibi_sd_pack.json`) e texturas UV (`textures_uv/`).
- `runtime_threejs/`: builders e viewer ortográfico.
- `presets/examples/`: JSONs de exemplo de personagens.
- `validator/`: checagem de silhueta/sockets e extração de espinhas de cabelo.
- `tools/`: utilitários de grade ortográfica.

## Aviso de compatibilidade Windows
O sistema de arquivos do Windows não diferencia maiúsculas de minúsculas (ex.: `MASCULINO.jpeg` vs `Masculino.jpeg`). **Não misture** referências de cabeças e corpos na mesma pasta; mantenha cabeças em `references/heads/` e corpos em `references/bodies/{male,female}/`.

## Onde ficam os comandos futuros
- **Blender:** veja `compiler_blender/README.md`.
- **Node (`viewer` / `validate`):** scripts placeholders definidos em `package.json`.
