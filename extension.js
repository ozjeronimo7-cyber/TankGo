// Extensión oficial de VS Code para TankGo (.tgo) — Ejecuta mediante tankgo.py
const vscode = require('vscode');
const path = require('node:path');

const DOCS = {
  Put: 'Put("texto") o Put(variable) — Muestra salida en pantalla (solo minúsculas en literales).',
  Question: 'Question("pregunta") seguido de If writed (valor): ... -End- Or writed (valor): ... -End- Or else ... -End- (también dentro de { ... }).',
  End: '-End- — Cierra una rama condicional (If writed / Or writed / Or else).',
  Save: 'Save nombre_variable — Guarda el valor dentro de Create var;{ ... }.',
  Encrypt: 'Encrypt(archivo) as (".tka") Code("clave") — Cifra con AES-256-GCM + PBKDF2 guardando el nombre original.',
  Decrypt: 'Decrypt(archivo) Code("clave") — Descifra y restaura el nombre original; soporta If wrong code.',
  Copy: 'Copy(origen) to (destino) | to {clipboard} — Copia archivos o envía al portapapeles.',
  Print: 'Print(archivo) — Envía el archivo a la impresora del sistema.',
  Webvisor: 'Webvisor( Add a Web;{url) In the central of app; ) — Embebe una página web.',
  writed: 'writed — Variable especial que almacena la última respuesta de Question(...).',
};

function updateDiagnostics(doc, collection) {
  if (doc.languageId !== 'tankgo') return;
  const text = doc.getText();
  const diagnostics = [];

  const trimmed = text.trimStart();
  if (!trimmed.startsWith('Start tank;')) {
    diagnostics.push(new vscode.Diagnostic(
      new vscode.Range(0, 0, 0, Math.min(12, doc.lineAt(0).text.length)),
      "Todo programa TankGo debe comenzar con 'Start tank;'.",
      vscode.DiagnosticSeverity.Error
    ));
  }

  const tail = text.trimEnd();
  if (tail && !tail.endsWith('(')) {
    const lastLine = Math.max(0, doc.lineCount - 1);
    const len = doc.lineAt(lastLine).text.length;
    diagnostics.push(new vscode.Diagnostic(
      new vscode.Range(lastLine, Math.max(0, len - 1), lastLine, len),
      "El bloque principal de TankGo debe cerrar con otro '(' al final.",
      vscode.DiagnosticSeverity.Error
    ));
  }

  for (let li = 0; li < doc.lineCount; li += 1) {
    const lineText = doc.lineAt(li).text.replace(/(?<!:)\/\/.*$/, '');
    const re = /"([^"]*)"|'([^']*)'/g;
    let m;
    while ((m = re.exec(lineText)) !== null) {
      const inner = m[1] !== undefined ? m[1] : m[2];
      if (inner !== inner.toLowerCase()) {
        diagnostics.push(new vscode.Diagnostic(
          new vscode.Range(li, m.index, li, m.index + m[0].length),
          `SyntaxError TankGo: texto en mayúsculas no permitido ("${inner}"). Usa solo minúsculas.`,
          vscode.DiagnosticSeverity.Error
        ));
      }
    }
  }

  collection.set(doc.uri, diagnostics);
}

function maybeSwitchToTankGo(doc) {
  if (!doc || doc.languageId !== 'plaintext') return;
  if (doc.fileName && doc.fileName.toLowerCase().endsWith('.tgo')) {
    vscode.languages.setTextDocumentLanguage(doc, 'tankgo');
    return;
  }
  const endLine = Math.min(2, Math.max(0, doc.lineCount - 1));
  const head = doc.getText(new vscode.Range(0, 0, endLine, 200)).trimStart();
  if (head.startsWith('Start tank;')) {
    vscode.languages.setTextDocumentLanguage(doc, 'tankgo');
  }
}

function activate(context) {
  const collection = vscode.languages.createDiagnosticCollection('tankgo');
  context.subscriptions.push(collection);

  if (vscode.window.activeTextEditor) {
    maybeSwitchToTankGo(vscode.window.activeTextEditor.document);
    updateDiagnostics(vscode.window.activeTextEditor.document, collection);
  }
  vscode.workspace.textDocuments.forEach((doc) => {
    maybeSwitchToTankGo(doc);
    updateDiagnostics(doc, collection);
  });

  context.subscriptions.push(
    vscode.workspace.onDidChangeTextDocument((e) => {
      maybeSwitchToTankGo(e.document);
      updateDiagnostics(e.document, collection);
    }),
    vscode.workspace.onDidOpenTextDocument((doc) => {
      maybeSwitchToTankGo(doc);
      updateDiagnostics(doc, collection);
    })
  );

  context.subscriptions.push(
    vscode.languages.registerHoverProvider('tankgo', {
      provideHover(document, position) {
        const range = document.getWordRangeAtPosition(position);
        if (!range) return null;
        const word = document.getText(range);
        if (DOCS[word]) {
          return new vscode.Hover(new vscode.MarkdownString(`**TankGo** — \`${word}\`\n\n${DOCS[word]}`));
        }
        return null;
      },
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('tankgo.newFile', async () => {
      const doc = await vscode.workspace.openTextDocument({
        language: 'tankgo',
        content: 'Start tank; (\n  Put("hola mundo")\n(\n',
      });
      await vscode.window.showTextDocument(doc);
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('tankgo.runFile', async () => {
      const editor = vscode.window.activeTextEditor;
      if (!editor) {
        vscode.window.showWarningMessage('Abre un archivo .tgo primero.');
        return;
      }
      let filePath = editor.document.fileName;
      if (editor.document.isUntitled) {
        const savedUri = await vscode.window.showSaveDialog({
          filters: { TankGo: ['tgo'] },
          saveLabel: 'Guardar archivo .tgo',
        });
        if (!savedUri) return;
        const bytes = Buffer.from(editor.document.getText(), 'utf8');
        await vscode.workspace.fs.writeFile(savedUri, bytes);
        const savedDoc = await vscode.workspace.openTextDocument(savedUri);
        await vscode.window.showTextDocument(savedDoc);
        filePath = savedDoc.fileName;
      } else {
        await editor.document.save();
      }
      const interpreterPath = path.join(context.extensionPath, 'tankgo.py');
      const terminal = vscode.window.terminals.find((t) => t.name === 'TankGo')
        || vscode.window.createTerminal('TankGo');
      terminal.show(true);
      terminal.sendText(`python "${interpreterPath}" "${filePath}"`);
    })
  );
}

function deactivate() {}

module.exports = { activate, deactivate };
