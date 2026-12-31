#!/usr/bin/env python3
"""
TankGo (.tgo) — Intérprete Oficial en Python
-------------------------------------------
Reglas estrictas de sintaxis:
  1. Cabecera obligatoria: Start tank;
  2. Delimitadores de bloque principal: abre con '(' y cierra con otro '(' -> Start tank; ( ... (
  3. Capitalización estricta (Case-Sensitive):
     - Todos los comandos comienzan con letra Mayúscula.
     - Todos los textos literales (comillas, Question, botones, rutas, valores en {})
       DEBEN estar exclusivamente en minúsculas. Cualquier mayúscula lanza SyntaxError.
  4. Variables dentro de Create var;{ ... } usando Save y la variable especial writed.

Dependencias opcionales (según el comando que uses):
  pip install cryptography pillow pywebview
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

MAGIC_HEADER = b"TKG1"
SALT_SIZE = 16
NONCE_SIZE = 12
PBKDF2_ITERS = 100_000


class TankGoSyntaxError(SyntaxError):
    """Error de sintaxis estricto del lenguaje TankGo."""


class TankGoRuntimeError(RuntimeError):
    """Error de ejecución del intérprete TankGo."""


def _line_of(source: str, index: int) -> int:
    return source.count("\n", 0, max(0, index)) + 1


def assert_lowercase_literal(text: str, line: int, context: str) -> str:
    """Verifica que todo texto literal esté estrictamente en minúsculas."""
    if any(ch.isupper() for ch in text):
        raise TankGoSyntaxError(
            f"Línea {line}: texto literal con mayúsculas no permitido en {context}: "
            f"'{text}'. En TankGo todos los textos deben ir en minúsculas."
        )
    return text


def strip_comments_preserve_lines(source: str) -> str:
    """Elimina comentarios // ... manteniendo los saltos de línea para diagnósticos."""
    out: List[str] = []
    i = 0
    n = len(source)
    in_str: Optional[str] = None
    while i < n:
        ch = source[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(source[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and source[i + 1] == "/" and (i == 0 or source[i - 1] != ":"):
            while i < n and source[i] != "\n":
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def validate_all_string_literals(source: str) -> None:
    """Valida que cada literal entre comillas en todo el programa esté en minúsculas."""
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        if ch in ('"', "'"):
            quote = ch
            start = i
            j = i + 1
            chars: List[str] = []
            while j < n:
                c = source[j]
                if c == "\\" and j + 1 < n:
                    chars.append(source[j + 1])
                    j += 2
                    continue
                if c == quote:
                    break
                chars.append(c)
                j += 1
            if j >= n:
                raise TankGoSyntaxError(
                    f"Línea {_line_of(source, start)}: cadena literal sin cerrar."
                )
            literal = "".join(chars)
            assert_lowercase_literal(literal, _line_of(source, start), 'cadena "..."')
            i = j + 1
            continue
        i += 1


def extract_main_block(source: str) -> Tuple[str, int]:
    """
    Valida la cabecera obligatoria `Start tank;` y extrae el bloque principal
    delimitado por `(` al inicio y `(` al final: Start tank; ( ... (
    """
    cleaned = strip_comments_preserve_lines(source)
    stripped = cleaned.lstrip()
    lead_offset = len(cleaned) - len(stripped)

    if not stripped.startswith("Start tank;"):
        first_line = _line_of(cleaned, lead_offset)
        raise TankGoSyntaxError(
            f"Línea {first_line}: todo programa TankGo debe comenzar con 'Start tank;'."
        )

    after_header = cleaned[lead_offset + len("Start tank;") :]
    ws_match = re.match(r"\s*", after_header)
    open_idx = lead_offset + len("Start tank;") + (ws_match.end() if ws_match else 0)

    if open_idx >= len(cleaned) or cleaned[open_idx] != "(":
        raise TankGoSyntaxError(
            f"Línea {_line_of(cleaned, open_idx)}: se esperaba '(' para abrir el bloque principal."
        )

    tail = cleaned.rstrip()
    if not tail or tail[-1] != "(" or len(tail) - 1 <= open_idx:
        raise TankGoSyntaxError(
            f"Línea {_line_of(cleaned, len(tail))}: el bloque principal de TankGo debe cerrar con otro '(' al final."
        )

    close_idx = len(tail) - 1
    body = cleaned[open_idx + 1 : close_idx]
    return body, open_idx + 1


def find_matching(text: str, start_idx: int, open_ch: str, close_ch: str) -> int:
    """Encuentra el delimitador de cierre respetando comillas y anidación."""
    depth = 0
    in_str: Optional[str] = None
    i = start_idx
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\" and i + 1 < len(text):
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def unquote(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
        return raw[1:-1]
    return raw


def _derive_aes_key(password: str, salt: bytes) -> bytes:
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    except ImportError as exc:
        raise TankGoRuntimeError(
            "El módulo 'cryptography' no está instalado. Ejecuta: pip install cryptography"
        ) from exc

    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERS,
    )
    return kdf.derive(password.encode("utf-8"))


def encrypt_file_tkg(filepath: str, password: str, extension: str = ".tka") -> str:
    """Cifra un archivo usando AES-256-GCM + PBKDF2 guardando su nombre original."""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:
        raise TankGoRuntimeError(
            "El módulo 'cryptography' no está instalado. Ejecuta: pip install cryptography"
        ) from exc

    src = Path(filepath)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(filepath)

    ext = extension if extension.startswith(".") else f".{extension}"
    raw_bytes = src.read_bytes()
    payload = json.dumps(
        {
            "filename": src.name,
            "data": base64.b64encode(raw_bytes).decode("ascii"),
        },
        ensure_ascii=False,
    ).encode("utf-8")

    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)
    key = _derive_aes_key(password, salt)
    aes = AESGCM(key)
    ciphertext = aes.encrypt(nonce, payload, None)

    out_path = src.with_suffix(ext)
    out_path.write_bytes(MAGIC_HEADER + salt + nonce + ciphertext)
    return str(out_path)


def decrypt_file_tkg(filepath: str, password: str) -> str:
    """Descifra un archivo .tka (o renombrado) y restaura su nombre original."""
    try:
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:
        raise TankGoRuntimeError(
            "El módulo 'cryptography' no está instalado. Ejecuta: pip install cryptography"
        ) from exc

    src = Path(filepath)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(filepath)

    blob = src.read_bytes()
    if len(blob) < len(MAGIC_HEADER) + SALT_SIZE + NONCE_SIZE + 16 or not blob.startswith(MAGIC_HEADER):
        raise ValueError("El archivo no tiene formato cifrado válido de TankGo.")

    offset = len(MAGIC_HEADER)
    salt = blob[offset : offset + SALT_SIZE]
    nonce = blob[offset + SALT_SIZE : offset + SALT_SIZE + NONCE_SIZE]
    ciphertext = blob[offset + SALT_SIZE + NONCE_SIZE :]

    key = _derive_aes_key(password, salt)
    aes = AESGCM(key)
    try:
        plaintext = aes.decrypt(nonce, ciphertext, None)
    except InvalidTag as exc:
        raise PermissionError("wrong_code") from exc

    payload = json.loads(plaintext.decode("utf-8"))
    original_name = Path(payload["filename"]).name
    original_data = base64.b64decode(payload["data"])

    out_path = src.parent / original_name
    out_path.write_bytes(original_data)
    return str(out_path)


def copy_to_clipboard(text: str) -> bool:
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        root.destroy()
        return True
    except Exception:
        return False


def print_to_system_printer(filepath: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(filepath, "print")  # type: ignore[attr-defined]
    else:
        subprocess.run(["lp", filepath], check=False)


def parse_spawn_position(pos: str, width: int = 720, height: int = 520) -> Tuple[int, int]:
    pos_clean = pos.strip().lower().rstrip(".")
    m = re.match(r"^(-?\d+)\s*,\s*(-?\d+)$", pos_clean)
    if m:
        return int(m.group(1)), int(m.group(2))
    presets = {
        "center": (width // 2, height // 2),
        "centro": (width // 2, height // 2),
        "top": (width // 2, 90),
        "bottom": (width // 2, height - 90),
        "left": (110, height // 2),
        "right": (width - 110, height // 2),
        "top left": (110, 90),
        "top right": (width - 110, 90),
        "bottom left": (110, height - 90),
        "bottom right": (width - 110, height - 90),
    }
    return presets.get(pos_clean, (width // 2, height // 2))


@dataclass
class TankGoInterpreter:
    input_fn: Callable[[str], str] = input
    output_fn: Callable[[str], None] = print
    variables: Dict[str, Any] = field(default_factory=dict)
    writed: str = ""
    headless: bool = False

    def run_source(self, source: str) -> None:
        validate_all_string_literals(source)
        body, offset = extract_main_block(source)
        self.execute_block(body, source, offset)

    def _resolve_value(self, raw: str, line: int) -> str:
        raw = raw.strip()
        if not raw:
            return ""
        if (raw.startswith('"') and raw.endswith('"')) or (raw.startswith("'") and raw.endswith("'")):
            val = raw[1:-1]
            assert_lowercase_literal(val, line, "valor literal")
            return val
        if raw == "writed":
            return self.writed
        if raw in self.variables:
            return str(self.variables[raw])
        # Texto directo sin comillas: debe ser minúsculas si no es variable
        return raw

    def _run_inline_action(self, action: str, source: str, base_offset: int) -> None:
        action = action.strip()
        if not action:
            return
        self.execute_block(action, source, base_offset)

    def execute_block(self, code: str, full_source: str, base_offset: int = 0) -> None:
        i = 0
        n = len(code)

        while i < n:
            while i < n and code[i] in " \t\r\n;":
                i += 1
            if i >= n:
                break

            rest = code[i:]
            line = _line_of(full_source, base_offset + i)

            # 1) Put("texto") o Put(variable)
            m = re.match(r"Put\s*\(", rest)
            if m:
                open_p = i + m.end() - 1
                close_p = find_matching(code, open_p, "(", ")")
                if close_p == -1:
                    raise TankGoSyntaxError(f"Línea {line}: falta ')' en Put(...).")
                arg = code[open_p + 1 : close_p].strip()
                self.output_fn(self._resolve_value(arg, line))
                i = close_p + 1
                continue

            # 2) Question(pregunta en minuscula){ If writed; (valor): ... Or writed (valor) ... Or else writed something; ... }
            m = re.match(r"Question\s*\(", rest)
            if m:
                open_p = i + m.end() - 1
                close_p = find_matching(code, open_p, "(", ")")
                if close_p == -1:
                    raise TankGoSyntaxError(f"Línea {line}: falta ')' en Question(...).")
                prompt_raw = code[open_p + 1 : close_p].strip()
                prompt_text = unquote(prompt_raw)
                assert_lowercase_literal(prompt_text, line, "Question(...)")

                after_q = code[close_p + 1 :].lstrip()
                ws = len(code[close_p + 1 :]) - len(after_q)
                block_body = ""
                next_idx = close_p + 1
                if after_q.startswith("{"):
                    open_b = close_p + 1 + ws
                    close_b = find_matching(code, open_b, "{", "}")
                    if close_b == -1:
                        raise TankGoSyntaxError(f"Línea {line}: falta '}}' en bloque Question.")
                    block_body = code[open_b + 1 : close_b]
                    next_idx = close_b + 1

                answer = self.input_fn(f"{prompt_text} ").strip()
                self.writed = answer
                if block_body:
                    self.writed = answer
                    self._eval_question_branches(block_body, answer, full_source, open_b + 1 + base_offset)
                i = next_idx
                continue

            # 3) Create var;{ ... }
            m = re.match(r"Create var\s*;?\s*\{", rest)
            if m:
                open_b = i + m.end() - 1
                close_b = find_matching(code, open_b, "{", "}")
                if close_b == -1:
                    raise TankGoSyntaxError(f"Línea {line}: falta '}}' en Create var.")
                body = code[open_b + 1 : close_b]
                self._eval_create_var(body, line, full_source, base_offset + open_b + 1)
                i = close_b + 1
                continue

            # 4) Encrypt(archivo) [as (".ext")] Code("clave") ...
            m = re.match(r"Encrypt\s*\(", rest)
            if m:
                next_idx = self._eval_encrypt(code, i, line, full_source, base_offset)
                i = next_idx
                continue

            # 5) Decrypt(archivo) Code("clave") ...
            m = re.match(r"Decrypt\s*\(", rest)
            if m:
                next_idx = self._eval_decrypt(code, i, line, full_source, base_offset)
                i = next_idx
                continue

            # 6) Make a tanker( ... (
            m = re.match(r"Make a tanker\s*\(", rest)
            if m:
                open_p = i + m.end() - 1
                close_p = self._find_tanker_close(code, open_p)
                if close_p == -1:
                    raise TankGoSyntaxError(
                        f"Línea {line}: el bloque Make a tanker(...) debe cerrar con '(' o ')'."
                    )
                gui_body = code[open_p + 1 : close_p]
                self._eval_make_tanker(gui_body, line, full_source, base_offset + open_p + 1)
                i = close_p + 1
                continue

            # 7) Copy(origen) to (destino) | to {clipboard} ...
            m = re.match(r"Copy\s*\(", rest)
            if m:
                i = self._eval_copy(code, i, line, full_source, base_offset)
                continue

            # 8) Print(archivo) ...
            m = re.match(r"Print\s*\(", rest)
            if m:
                i = self._eval_print(code, i, line, full_source, base_offset)
                continue

            # 9) Fabric a image or text( ... )
            m = re.match(r"Fabric a image or text\s*\(", rest)
            if m:
                open_p = i + m.end() - 1
                close_p = find_matching(code, open_p, "(", ")")
                if close_p == -1:
                    raise TankGoSyntaxError(f"Línea {line}: falta ')' en Fabric a image or text(...).")
                fabric_body = code[open_p + 1 : close_p]
                self._eval_fabric(fabric_body, line)
                i = close_p + 1
                continue

            # 10) Webvisor( Add a Web;{url) In the central of app; )
            m = re.match(r"Webvisor\s*\(", rest)
            if m:
                open_p = i + m.end() - 1
                close_p = find_matching(code, open_p, "(", ")")
                if close_p == -1:
                    raise TankGoSyntaxError(f"Línea {line}: falta ')' en Webvisor(...).")
                web_body = code[open_p + 1 : close_p]
                self._eval_webvisor(web_body, line)
                i = close_p + 1
                continue

            # 11) Cadena condicional directa con cierre -End-:
            #     If writed (999): ... -End- Or writed (13): ... -End- [Or else ... -End-]
            if self._IF_WRITED_RE.match(rest):
                i = self._eval_writed_chain(code, i, full_source, base_offset)
                continue

            # 12) Cierre explícito de bloque/comando: -End-
            m_end = self._END_RE.match(rest)
            if m_end:
                i += m_end.end()
                continue

            # Texto normal (por regla estricta, comandos en minúscula NO se ejecutan)
            next_nl = code.find("\n", i)
            if next_nl == -1:
                break
            i = next_nl + 1

    def _find_tanker_close(self, code: str, open_p: int) -> int:
        """Localiza el '(' de cierre de Make a tanker( ... ( respetando subllamadas y comillas."""
        i = open_p + 1
        n = len(code)
        in_str: Optional[str] = None
        sub_depth = 0
        brace_depth = 0
        call_prefix = re.compile(
            r"(Put|Question|Found a image|Copy|Print|Encrypt|Decrypt|Code|Webvisor|Fabric a image or text|Pronto a image;|Pronto a text;)\s*$"
        )

        while i < n:
            ch = code[i]
            if in_str:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == in_str:
                    in_str = None
                i += 1
                continue
            if ch in ('"', "'"):
                in_str = ch
            elif ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth = max(0, brace_depth - 1)
            elif ch == "(":
                if brace_depth == 0 and sub_depth == 0 and not call_prefix.search(code[open_p + 1 : i]):
                    return i
                sub_depth += 1
            elif ch == ")":
                if sub_depth == 0:
                    return i
                sub_depth -= 1
            i += 1
        return -1

    _IF_WRITED_RE = re.compile(
        r"If\s+writed\s*;?\s*(?:==?\s*)?(?:\(([^)]*)\)|\"([^\"]*)\"|'([^']*)'|([^\s:;{}()-]+))\s*[:;]?"
    )
    _OR_WRITED_RE = re.compile(
        r"(?:Or\s+writed\s*;?\s*(?:==?\s*)?(?:\(([^)]*)\)|\"([^\"]*)\"|'([^']*)'|([^\s:;{}()-]+))|Or\s*(?:\(([^)]*)\)|\"([^\"]*)\"|'([^']*)'))\s*[:;]?"
    )
    _OR_ELSE_RE = re.compile(r"Or\s+else(?:\s+writed(?:\s+something)?)?\s*[;:]?")
    _END_RE = re.compile(r"-\s*End\s*-(?![A-Za-z0-9_])")

    @staticmethod
    def _extract_expected(match: re.Match[str]) -> str:
        for grp in match.groups():
            if grp is not None:
                return unquote(grp)
        return ""

    def _find_branch_end(self, code: str, start: int) -> Tuple[int, int, bool]:
        """
        Busca el cierre '-End-' correspondiente a una rama (respetando If writed anidados,
        comillas y llaves). Si no existe '-End-', corta antes de la siguiente rama de nivel 0.
        Devuelve (body_end, next_cursor, found_end_marker).
        """
        i = start
        n = len(code)
        brace_depth = 0
        paren_depth = 0
        nested_if = 0
        in_str: Optional[str] = None

        while i < n:
            ch = code[i]
            if in_str:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == in_str:
                    in_str = None
                i += 1
                continue
            if ch in ('"', "'"):
                in_str = ch
                i += 1
                continue
            if ch == "{":
                brace_depth += 1
                i += 1
                continue
            if ch == "}":
                brace_depth = max(0, brace_depth - 1)
                i += 1
                continue
            if ch == "(":
                paren_depth += 1
                i += 1
                continue
            if ch == ")":
                paren_depth = max(0, paren_depth - 1)
                i += 1
                continue

            if brace_depth == 0 and paren_depth == 0 and (i == 0 or not code[i - 1].isalnum()):
                m_nested = self._IF_WRITED_RE.match(code, i)
                if m_nested:
                    nested_if += 1
                    i = m_nested.end()
                    continue

                m_end = self._END_RE.match(code, i)
                if m_end:
                    if nested_if == 0:
                        return i, m_end.end(), True
                    nested_if -= 1
                    i = m_end.end()
                    continue

                if nested_if == 0:
                    m_next = self._OR_WRITED_RE.match(code, i) or self._OR_ELSE_RE.match(code, i)
                    if m_next:
                        return i, i, False
            i += 1

        return n, n, False

    def _eval_writed_chain(
        self, code: str, start: int, full_source: str, base_offset: int
    ) -> int:
        """Evalúa una cadena exclusiva If writed (...) : ... -End- Or writed (...) : ... -End-."""
        branches: List[Tuple[str, Optional[str], int, int, str]] = []
        cursor = start

        # Primera rama: If writed
        m = self._IF_WRITED_RE.match(code, cursor)
        if not m:
            return start
        body_end, next_cursor, _ = self._find_branch_end(code, m.end())
        branches.append(
            ("if", self._extract_expected(m), m.start(), m.end(), code[m.end() : body_end].strip())
        )
        cursor = next_cursor

        # Ramas encadenadas: Or writed / Or (...) / Or else
        while cursor < len(code):
            ws = cursor
            while ws < len(code) and code[ws] in " \t\r\n;":
                ws += 1
            m_or = self._OR_WRITED_RE.match(code, ws)
            if m_or:
                body_end, next_cursor, _ = self._find_branch_end(code, m_or.end())
                branches.append(
                    (
                        "or",
                        self._extract_expected(m_or),
                        m_or.start(),
                        m_or.end(),
                        code[m_or.end() : body_end].strip(),
                    )
                )
                cursor = next_cursor
                continue

            m_else = self._OR_ELSE_RE.match(code, ws)
            if m_else:
                body_end, next_cursor, _ = self._find_branch_end(code, m_else.end())
                branches.append(
                    ("else", None, m_else.start(), m_else.end(), code[m_else.end() : body_end].strip())
                )
                cursor = next_cursor
                break
            break

        # Ejecutar ÚNICAMENTE la primera opción coincidente
        answer = self.writed.strip().lower()
        for kind, expected, pos, body_start, action in branches:
            line = _line_of(full_source, base_offset + pos)
            if kind in ("if", "or") and expected is not None:
                assert_lowercase_literal(expected, line, "If writed" if kind == "if" else "Or writed")
                if answer == expected.strip().lower():
                    self._run_inline_action(action, full_source, base_offset + body_start)
                    return cursor
            elif kind == "else":
                self._run_inline_action(action, full_source, base_offset + body_start)
                return cursor

        return cursor

    def _eval_question_branches(
        self, block: str, answer: str, full_source: str, base_offset: int
    ) -> None:
        self.writed = answer
        self.execute_block(block, full_source, base_offset)

    def _eval_create_var(
        self, body: str, line: int, full_source: str, base_offset: int
    ) -> None:
        assign = re.match(r"\s*([a-z_][a-z0-9_]*)\s*=\s*([^\s]+)", body)
        if not assign:
            raise TankGoSyntaxError(
                f"Línea {line}: sintaxis esperada en Create var: 'nombre = writed ...'."
            )
        var_name = assign.group(1)
        rhs = assign.group(2).strip()
        assert_lowercase_literal(var_name, line, "nombre de variable")

        has_text = bool(self.writed.strip()) if rhs == "writed" else bool(rhs.strip())
        value_to_save = self.writed if rhs == "writed" else self._resolve_value(rhs, line)

        if_match = re.search(r"If in writed have a text\s+Save\s+([a-z_][a-z0-9_]*)", body)
        or_match = re.search(r"Or in writed dont have a text\s+((?:Put\([^)]*\)|[^\n]+))", body)
        else_match = re.search(r"Or else\s*\(([^)]*)\)", body)

        if if_match or or_match or else_match:
            if if_match and has_text:
                self.variables[if_match.group(1)] = value_to_save
                return
            if or_match and not has_text:
                self._run_inline_action(or_match.group(1), full_source, base_offset)
                return
            if else_match and not if_match and not or_match:
                msg = unquote(else_match.group(1))
                assert_lowercase_literal(msg, line, "Or else (...)")
                self.output_fn(msg)
                return
            if else_match and not has_text:
                msg = unquote(else_match.group(1))
                assert_lowercase_literal(msg, line, "Or else (...)")
                self.output_fn(msg)
            return

        # Guardado directo solo si no hubo ramas condicionales
        save_direct = re.search(r"Save\s+([a-z_][a-z0-9_]*)", body)
        if save_direct:
            self.variables[save_direct.group(1)] = value_to_save
        else:
            self.variables[var_name] = value_to_save

    def _eval_encrypt(
        self, code: str, start: int, line: int, full_source: str, base_offset: int
    ) -> int:
        open_p = code.find("(", start)
        close_p = find_matching(code, open_p, "(", ")")
        if close_p == -1:
            raise TankGoSyntaxError(f"Línea {line}: falta ')' en Encrypt(...).")
        archive = self._resolve_value(code[open_p + 1 : close_p], line)
        assert_lowercase_literal(archive, line, "Encrypt(...)")

        cursor = close_p + 1
        ext = ".tka"
        rest = code[cursor:]

        m_as = re.match(r"\s*as\s*\(([^)]*)\)", rest)
        if m_as:
            ext = unquote(m_as.group(1))
            assert_lowercase_literal(ext, line, "as (...)")
            cursor += m_as.end()
            rest = code[cursor:]

        m_code = re.match(r"\s*Code\s*\(([^)]*)\)", rest)
        if not m_code:
            raise TankGoSyntaxError(f"Línea {line}: Encrypt requiere Code(\"clave\").")
        password = unquote(m_code.group(1))
        assert_lowercase_literal(password, line, "Code(...)")
        cursor += m_code.end()

        tail_chunk, consumed = self._read_clause_tail(code[cursor:])
        cursor += consumed
        clauses = self._parse_clauses(tail_chunk)

        try:
            encrypt_file_tkg(archive, password, ext)
            if "found" in clauses:
                extra = re.sub(r"^\s*Encrypt\s*;?\s*", "", clauses["found"]).strip()
                if extra:
                    self._run_inline_action(extra, full_source, base_offset + cursor)
        except FileNotFoundError:
            if "not_found" in clauses and clauses["not_found"]:
                self._run_inline_action(clauses["not_found"], full_source, base_offset + cursor)
        return cursor

    def _eval_decrypt(
        self, code: str, start: int, line: int, full_source: str, base_offset: int
    ) -> int:
        open_p = code.find("(", start)
        close_p = find_matching(code, open_p, "(", ")")
        if close_p == -1:
            raise TankGoSyntaxError(f"Línea {line}: falta ')' en Decrypt(...).")
        archive = self._resolve_value(code[open_p + 1 : close_p], line)
        assert_lowercase_literal(archive, line, "Decrypt(...)")

        cursor = close_p + 1
        m_code = re.match(r"\s*Code\s*\(([^)]*)\)", code[cursor:])
        if not m_code:
            raise TankGoSyntaxError(f"Línea {line}: Decrypt requiere Code(\"clave\").")
        password = unquote(m_code.group(1))
        assert_lowercase_literal(password, line, "Code(...)")
        cursor += m_code.end()

        tail_chunk, consumed = self._read_clause_tail(code[cursor:])
        cursor += consumed
        clauses = self._parse_clauses(tail_chunk)

        try:
            decrypt_file_tkg(archive, password)
            if "found" in clauses:
                extra = re.sub(r"^\s*Decrypt\s*;?\s*", "", clauses["found"]).strip()
                if extra:
                    self._run_inline_action(extra, full_source, base_offset + cursor)
        except FileNotFoundError:
            if "not_found" in clauses and clauses["not_found"]:
                self._run_inline_action(clauses["not_found"], full_source, base_offset + cursor)
        except PermissionError:
            if "wrong_code" in clauses and clauses["wrong_code"]:
                self._run_inline_action(clauses["wrong_code"], full_source, base_offset + cursor)
        return cursor

    def _eval_copy(
        self, code: str, start: int, line: int, full_source: str, base_offset: int
    ) -> int:
        open_p = code.find("(", start)
        close_p = find_matching(code, open_p, "(", ")")
        if close_p == -1:
            raise TankGoSyntaxError(f"Línea {line}: falta ')' en Copy(...).")
        src_path = self._resolve_value(code[open_p + 1 : close_p], line)
        assert_lowercase_literal(src_path, line, "Copy(...)")
        cursor = close_p + 1

        m_to = re.match(r"\s*to\s*(?:\(([^)]*)\)|\{([^}]*)\})", code[cursor:])
        if not m_to:
            raise TankGoSyntaxError(f"Línea {line}: Copy requiere 'to (destino)' o 'to {{clipboard}}'.")
        dest = unquote(m_to.group(1) or m_to.group(2) or "")
        assert_lowercase_literal(dest, line, "destino Copy")
        cursor += m_to.end()

        tail_chunk, consumed = self._read_clause_tail(code[cursor:])
        cursor += consumed
        clauses = self._parse_clauses(tail_chunk)

        p = Path(src_path)
        if not p.exists():
            if "not_found" in clauses and clauses["not_found"]:
                self._run_inline_action(clauses["not_found"], full_source, base_offset + cursor)
            return cursor

        if dest == "clipboard":
            content = p.read_text(encoding="utf-8", errors="ignore")
            copy_to_clipboard(content)
        else:
            if p.is_dir():
                shutil.copytree(p, Path(dest), dirs_exist_ok=True)
            else:
                shutil.copy2(p, Path(dest))

        if "found" in clauses:
            extra = re.sub(r"^\s*Copy\s*;?\s*", "", clauses["found"]).strip()
            if extra:
                self._run_inline_action(extra, full_source, base_offset + cursor)
        return cursor

    def _eval_print(
        self, code: str, start: int, line: int, full_source: str, base_offset: int
    ) -> int:
        open_p = code.find("(", start)
        close_p = find_matching(code, open_p, "(", ")")
        if close_p == -1:
            raise TankGoSyntaxError(f"Línea {line}: falta ')' en Print(...).")
        target = self._resolve_value(code[open_p + 1 : close_p], line)
        assert_lowercase_literal(target, line, "Print(...)")
        cursor = close_p + 1

        tail_chunk, consumed = self._read_clause_tail(code[cursor:])
        cursor += consumed
        clauses = self._parse_clauses(tail_chunk)

        if not Path(target).exists():
            if "not_found" in clauses and clauses["not_found"]:
                self._run_inline_action(clauses["not_found"], full_source, base_offset + cursor)
            return cursor

        print_to_system_printer(target)
        if "found" in clauses:
            extra = re.sub(r"^\s*Print\s*;?\s*", "", clauses["found"]).strip()
            if extra:
                self._run_inline_action(extra, full_source, base_offset + cursor)
        return cursor

    def _eval_fabric(self, body: str, line: int) -> None:
        m_img = re.search(r"Pronto a image;\s*\(([^)]*)\)", body)
        m_txt = re.search(r"Pronto a text;\s*\(([^)]*)\)", body)
        m_col = re.search(r"A\s+([#a-z0-9]+)", body)
        color = m_col.group(1).strip() if m_col else "black"
        assert_lowercase_literal(color, line, "color de Fabric")

        try:
            from PIL import Image, ImageDraw, ImageOps
        except ImportError as exc:
            raise TankGoRuntimeError(
                "El módulo 'Pillow' no está instalado. Ejecuta: pip install pillow"
            ) from exc

        out_path = "fabric_output.png"
        if m_img:
            path = unquote(m_img.group(1))
            assert_lowercase_literal(path, line, "Pronto a image")
            img = Image.open(path).convert("L")
            colored = ImageOps.colorize(img, black=color, white="white")
            colored.save(out_path)
            self.output_fn(f"imagen generada: {out_path}")
        elif m_txt:
            text = unquote(m_txt.group(1))
            assert_lowercase_literal(text, line, "Pronto a text")
            canvas = Image.new("RGB", (640, 240), "white")
            draw = ImageDraw.Draw(canvas)
            draw.text((32, 96), text, fill=color)
            canvas.save(out_path)
            self.output_fn(f"texto renderizado: {out_path}")
        else:
            raise TankGoSyntaxError(
                f"Línea {line}: Fabric a image or text requiere Pronto a image;(...) o Pronto a text;(...)."
            )

    def _eval_webvisor(self, body: str, line: int) -> None:
        m_url = re.search(r"Add a Web;\s*\{([^})]*)(?:[})]|$)", body)
        if not m_url:
            raise TankGoSyntaxError(f"Línea {line}: Webvisor requiere Add a Web;{{url).")
        url = unquote(m_url.group(1))
        assert_lowercase_literal(url, line, "Add a Web")

        if self.headless:
            self.output_fn(f"webvisor listo para abrir: {url}")
            return

        try:
            import webview

            webview.create_window("tankgo webvisor", url)
            webview.start()
        except Exception:
            webbrowser.open(url)
            self.output_fn(f"abierto en navegador: {url}")

    def _eval_make_tanker(
        self, body: str, line: int, full_source: str, base_offset: int
    ) -> None:
        bg_match = re.search(r"background\s*\{([^}]*)\}", body)
        bg_color = bg_match.group(1).strip().rstrip(".") if bg_match else "#1e293b"
        assert_lowercase_literal(bg_color, line, "background {...}")

        buttons = list(
            re.finditer(
                r"button\s*\{([^}]*)\}\s*;?\s*If touched\s+((?:Put\([^)]*\)|Copy\([^)]*\)|Print\([^)]*\)|[^\n]+))",
                body,
            )
        )
        for bm in buttons:
            assert_lowercase_literal(bm.group(1).strip(), line, "button{...}")

        images = list(
            re.finditer(
                r"Found a image\s*\(([^)]*)\)\s*Spawn in;\s*\{([^}]*)\}",
                body,
            )
        )
        for im in images:
            assert_lowercase_literal(unquote(im.group(1)), line, "Found a image")
            assert_lowercase_literal(im.group(2).strip(), line, "Spawn in")

        if self.headless:
            self.output_fn(
                f"ventana tanker lista (fondo={bg_color}, botones={len(buttons)}, imagenes={len(images)})"
            )
            return

        import tkinter as tk

        root = tk.Tk()
        root.title("tankgo")
        root.geometry("720x520")
        root.configure(bg=bg_color)

        for im in images:
            img_path = unquote(im.group(1))
            pos = im.group(2).strip()
            x, y = parse_spawn_position(pos)
            if Path(img_path).exists():
                try:
                    from PIL import Image, ImageTk

                    pil_img = Image.open(img_path)
                    photo = ImageTk.PhotoImage(pil_img)
                    lbl = tk.Label(root, image=photo, bg=bg_color)
                    lbl.image = photo  # type: ignore[attr-defined]
                    lbl.place(x=x, y=y, anchor="center")
                except Exception as exc:
                    self.output_fn(f"no se pudo cargar imagen: {exc}")

        for idx, bm in enumerate(buttons):
            label = bm.group(1).strip()
            action = bm.group(2).strip()
            btn = tk.Button(
                root,
                text=label,
                command=lambda act=action: self._run_inline_action(act, full_source, base_offset),
                padx=18,
                pady=8,
            )
            btn.place(relx=0.5, rely=0.35 + idx * 0.14, anchor="center")

        root.mainloop()

    def _parse_clauses(self, tail: str) -> Dict[str, str]:
        """Separa cláusulas exclusivas If found archive / If dont found archive / If wrong code."""
        header = re.compile(
            r"If (found archive|dont found archive|wrong code)\s*[;:]?"
        )
        matches = list(header.finditer(tail))
        result: Dict[str, str] = {}
        key_map = {
            "found archive": "found",
            "dont found archive": "not_found",
            "wrong code": "wrong_code",
        }
        for idx, m in enumerate(matches):
            act_start = m.end()
            act_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(tail)
            result[key_map[m.group(1)]] = tail[act_start:act_end].strip()
        return result

    def _read_clause_tail(self, rest: str) -> Tuple[str, int]:
        """Lee cláusulas consecutivas If found archive / If dont found archive / If wrong code."""
        consumed = 0
        pattern = re.compile(
            r"\s*If (?:found archive|dont found archive|wrong code)\s*[;:]?\s*(?:(?:Encrypt|Decrypt|Copy|Print)\s*;?\s*)?(?:Put\([^)]*\))?"
        )
        while True:
            m = pattern.match(rest[consumed:])
            if not m:
                break
            consumed += m.end()
        return rest[:consumed], consumed


def main(argv: List[str]) -> int:
    if len(argv) < 2:
        print("Uso: python tankgo.py <archivo.tgo>")
        return 1

    path = Path(argv[1])
    if not path.exists():
        print(f"No se encontró el archivo: {path}")
        return 1

    source = path.read_text(encoding="utf-8")
    interpreter = TankGoInterpreter(headless="--headless" in argv[2:])
    try:
        interpreter.run_source(source)
    except TankGoSyntaxError as err:
        print(f"SyntaxError: {err}", file=sys.stderr)
        return 2
    except TankGoRuntimeError as err:
        print(f"RuntimeError: {err}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
