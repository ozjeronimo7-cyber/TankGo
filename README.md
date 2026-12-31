# TankGo (.tgo) para Visual Studio Code

Extensión oficial de **TankGo** conectada directamente al intérprete Python `tankgo.py`.

## Reglas estrictas del lenguaje
1. Todo programa inicia con `Start tank;`.
2. El bloque principal abre con `(` y cierra con otro `(` al final.
3. Todos los comandos comienzan con **Mayúscula** (`Put`, `Question`, `Create var`, `Save`, `Encrypt`, `Decrypt`, `Make a tanker`, `Copy`, `Print`, `Fabric a image or text`, `Webvisor`).
4. Todos los textos literales (comillas, `Question`, botones, rutas, `{...}`) deben ir **solo en minúsculas**.

## Requisitos opcionales de Python
```bash
pip install cryptography pillow pywebview
```

## 1. Probar la extensión en VS Code
```bash
code tankgo-vscode
```
Presiona **F5** (ya incluye `.vscode/launch.json`). En la ventana nueva de VS Code:
- Presiona **Ctrl+Alt+N** (o `Ctrl+Shift+P` → **TankGo: Nuevo archivo (.tgo)**) para crear un archivo ya en modo **TankGo** (no Plain Text / txt).
- Si usas **Ctrl+N**, al escribir `Start tank;` en la primera línea o guardar como `.tgo`, VS Code cambia automáticamente de **Plain Text** a **TankGo**.
- Ejecuta el archivo con **Ctrl+Alt+R** (o el botón de reproducir arriba a la derecha).

## 2. Ejecutar directo desde terminal
```bash
python tankgo.py ejemplos/saludo.tgo
```

## 3. Instalarla para siempre (.vsix) y publicar
Si solo abres la carpeta sin F5 o sin instalar el `.vsix`, VS Code tratará los archivos como texto plano (`.txt`). Para dejarla instalada permanentemente:
```bash
npm install -g @vscode/vsce
vsce package
code --install-extension tankgo-0.1.0.vsix
vsce publish
```
