# AGENTS.md — Regras Universais

Estas regras valem para qualquer IA que abrir `chibi-sd-framework`.

## Arquitetura híbrida fixa
- **(a) Compilação offline (Blender):** exporta Shape Keys/morph targets e sockets nomeados (`SOCK_`) para `assets/chibi_sd_pack.json`.
- **(b) Runtime (JavaScript/Three.js):** aplica morphs, acopla acessórios nos sockets e gera apenas cabelos/mechas novas por espinhas (`buildHairLock`).

## Restrições de geometria e encaixe
- **Proibido** modelar corpo, cabeça ou mãos com primitivas livres (`SphereGeometry`, `BoxGeometry`, `CylinderGeometry`, `LatheGeometry`).
- **Proibido** chutar coordenadas Y de encaixe entre cabeça, pescoço, tronco ou acessórios; tudo usa socket com `clearance` entre `0.005` e `0.015`.
- **Rosto e barba rente** vão em mapa UV frontal (`faceUV`), nunca em placas 3D soltas.
- **Mãos:** dois modos no socket do pulso (`c_grip` padrão compacto em bloco e `articulated` de 5 dedos modulares). Proibido dedos em "pente".
- **Cabelos novos:** sempre casca craniana oca (`capOffset: 0.012–0.018`) + fitas/mechas facetadas em flat shading com ponta afinada (`w <= 0.015`).

## Economia e segurança
- Edite **apenas** o arquivo pedido na tarefa atual; nunca reescreva o projeto inteiro.
- Não instale dependências (`npm install`, `pip install`, etc.) sem pedir confirmação.
- Sempre atualize `STATE.md` e `TASK_QUEUE.md` ao concluir cada tarefa.
