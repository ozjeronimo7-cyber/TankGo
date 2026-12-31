<img width="800" height="428" alt="winforms-VisualStudioCode2026-12-3112-11-11-ezgif com-optimize" src="https://github.com/user-attachments/assets/34e3f4b9-6c4f-46b1-93e2-6e534023397e" />


# 🚀 TankGo (.tgo) para Visual Studio Code

Extensión oficial de **TankGo** impulsada por **JavaScript**, un lenguaje de código simple, directo y estrictamente atento a las mayúsculas y minúsculas (*case-sensitive*).

## Reglas estrictas del lenguaje
1. Todo programa inicia con `Start tank;`.
2. El bloque principal abre con `(` y cierra con otro `(` al final.
3. Todos los comandos comienzan con **Mayúscula** (`Put`, `Question`, `Create var`, `Save`, `Encrypt`, `Decrypt`, `Make a tanker`, `Copy`, `Print`, `Fabric a image or text`, `Webvisor`).
4. Todos los textos literales (comillas, `Question`, botones, rutas, `{...}`) deben ir **solo en minúsculas**.

## Requisitos
- **Visual Studio Code** (para la extensión `.tgo` y la ejecución integrada).
- **Node.js** *(opcional, si deseas ejecutar archivos `.tgo` directamente desde la terminal fuera de VS Code)*.

## 1. Probar la extensión en VS Code
```bash
code tankgo-vscode
```
Presiona **F5** (ya incluye `.vscode/launch.json`). En la ventana nueva de VS Code:
- Presiona **Ctrl+Alt+N** (o `Ctrl+Shift+P` → **TankGo: Nuevo archivo (.tgo)**) para crear un archivo ya en modo **TankGo** (no Plain Text / txt).
- Si usas **Ctrl+N**, al escribir `Start tank;` en la primera línea o guardar como `.tgo`, VS Code cambia automáticamente de **Plain Text** a **TankGo**.
- Ejecuta el archivo con **Ctrl+Alt+R** (o el botón de reproducir arriba a la derecha).

## 2. Ejecutar directo desde terminal (con Node.js)
```bash
node tankgo.js ejemplos/saludo.tgo
```

## 3. Instalarla para siempre (.vsix) y publicar
Si solo abres la carpeta sin F5 o sin instalar el `.vsix`, VS Code tratará los archivos como texto plano (`.txt`). Para dejarla instalada permanentemente:
```bash
npm install -g @vscode/vsce
vsce package
code --install-extension tankgo-0.0.1.vsix
```

---
Creado por [@ozjeronimo7-cyber](https://github.com)
