---
name: apk-analyzer
description: Decompila um APK e compara com meu projeto para listar o que falta. Use quando eu mandar um .apk.
---

1. Rode apktool d <apk> -o /tmp/alvo -f e jadx -d /tmp/alvo_src <apk>.
2. Leia o AndroidManifest.xml: permissões, services (principalmente AccessibilityService).
3. Liste os ids e textos que ele usa para ler os cards.
4. Compare com o código do meu projeto e liste o que falta.
5. Não copie código literalmente, só descreva a lógica.
