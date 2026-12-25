# compiler_blender

## Comando padrão headless
```bash
blender --background base.blend --python compiler_blender/export_chibi_pack.py
```

## Nomes exatos esperados para as malhas
- `BODY_MALE_MASTER`
- `BODY_FEMALE_MASTER`
- `HEAD_MALE`
- `HEAD_FEMALE`
- `HAND_CGRIP_MALE`
- `HAND_CGRIP_FEMALE`
- `HAND_ARTICULATED`
- `HAIR_ADRIANA`
- `HAIR_GABISHIN`
- `HAIR_MARIANA`

## Prefixo de sockets
- `SOCK_` (ex.: `SOCK_neck_top`, `SOCK_neck_mid`, `SOCK_wrist_L`, `SOCK_wrist_R`, `SOCK_hairline_front`, `SOCK_temple_L`, `SOCK_temple_R`, `SOCK_crown_back`, `SOCK_boot_cuff_L`, `SOCK_boot_cuff_R`).
