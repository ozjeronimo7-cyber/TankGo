#!/usr/bin/env node
// TankGo CLI — Intérprete independiente de archivos .tgo (sin dependencias externas)
// Uso: node bin/tankgo.mjs archivo.tgo

import fs from 'node:fs';
import path from 'node:path';

const KEYWORDS = {
  var: 'VAR', const: 'CONST', fn: 'FN', if: 'IF', else: 'ELSE',
  for: 'FOR', in: 'IN', while: 'WHILE', repeat: 'REPEAT',
  return: 'RETURN', break: 'BREAK', continue: 'CONTINUE',
  true: 'TRUE', false: 'FALSE', nil: 'NIL',
};

function tokenize(source) {
  const tokens = [];
  let start = 0, current = 0, line = 1, col = 1, startCol = 1;
  const end = () => current >= source.length;
  const peek = () => (end() ? '\0' : source[current]);
  const peekNext = () => (current + 1 >= source.length ? '\0' : source[current + 1]);
  const adv = () => {
    const ch = source[current++];
    if (ch === '\n') { line += 1; col = 1; } else { col += 1; }
    return ch;
  };
  const match = (e) => { if (end() || source[current] !== e) return false; adv(); return true; };
  const add = (type, literal) => tokens.push({ type, lexeme: source.slice(start, current), literal, line, col: startCol });
  const isDig = (c) => c >= '0' && c <= '9';
  const isAlpha = (c) => /[a-zA-Z_áéíóúÁÉÍÓÚñÑüÜ]/.test(c);

  while (!end()) {
    start = current; startCol = col;
    const ch = adv();
    if (ch === ' ' || ch === '\r' || ch === '\t' || ch === '\n') continue;
    if (ch === '(') add('LPAREN');
    else if (ch === ')') add('RPAREN');
    else if (ch === '{') add('LBRACE');
    else if (ch === '}') add('RBRACE');
    else if (ch === '[') add('LBRACKET');
    else if (ch === ']') add('RBRACKET');
    else if (ch === ',') add('COMMA');
    else if (ch === '.') add('DOT');
    else if (ch === ';') add('SEMICOLON');
    else if (ch === '%') add('PERCENT');
    else if (ch === ':') add(match('=') ? 'COLON_EQUAL' : 'COLON');
    else if (ch === '+') add(match('=') ? 'PLUS_EQUAL' : 'PLUS');
    else if (ch === '-') add(match('=') ? 'MINUS_EQUAL' : 'MINUS');
    else if (ch === '*') add(match('=') ? 'STAR_EQUAL' : 'STAR');
    else if (ch === '=') add(match('=') ? 'EQ_EQ' : 'EQUAL');
    else if (ch === '!') add(match('=') ? 'BANG_EQ' : 'BANG');
    else if (ch === '<') add(match('=') ? 'LT_EQ' : 'LT');
    else if (ch === '>') add(match('=') ? 'GT_EQ' : 'GT');
    else if (ch === '&') { if (match('&')) add('AND_AND'); else throw new Error(`Línea ${line}: se esperaba '&&'`); }
    else if (ch === '|') { if (match('|')) add('OR_OR'); else throw new Error(`Línea ${line}: se esperaba '||'`); }
    else if (ch === '/') {
      if (match('/')) { while (peek() !== '\n' && !end()) adv(); }
      else if (match('*')) {
        while (!end() && !(peek() === '*' && peekNext() === '/')) adv();
        if (end()) throw new Error(`Línea ${line}: comentario sin cerrar`);
        adv(); adv();
      } else add(match('=') ? 'SLASH_EQUAL' : 'SLASH');
    } else if (ch === '"' || ch === "'") {
      let val = '';
      while (!end() && peek() !== ch) {
        const c = adv();
        if (c === '\\' && !end()) {
          const n = adv();
          val += n === 'n' ? '\n' : n === 't' ? '\t' : n;
        } else val += c;
      }
      if (end()) throw new Error(`Línea ${line}: cadena sin cerrar`);
      adv();
      add('STRING', val);
    } else if (isDig(ch)) {
      while (isDig(peek())) adv();
      if (peek() === '.' && isDig(peekNext())) { adv(); while (isDig(peek())) adv(); }
      add('NUMBER', Number(source.slice(start, current)));
    } else if (isAlpha(ch)) {
      while (isAlpha(peek()) || isDig(peek())) adv();
      const text = source.slice(start, current);
      const kw = KEYWORDS[text];
      if (kw === 'TRUE') add('TRUE', true);
      else if (kw === 'FALSE') add('FALSE', false);
      else if (kw === 'NIL') add('NIL', null);
      else add(kw || 'IDENT');
    } else {
      throw new Error(`Línea ${line}: carácter no reconocido '${ch}'`);
    }
  }
  tokens.push({ type: 'EOF', lexeme: '', line, col });
  return tokens;
}

function parse(source) {
  const tokens = tokenize(source);
  let current = 0;
  const peek = () => tokens[current];
  const prev = () => tokens[current - 1];
  const end = () => peek().type === 'EOF';
  const check = (t) => !end() && peek().type === t;
  const checkNext = (t) => current + 1 < tokens.length && tokens[current + 1].type === t;
  const adv = () => { if (!end()) current += 1; return prev(); };
  const match = (...ts) => { for (const t of ts) if (check(t)) { adv(); return true; } return false; };
  const consume = (t, msg) => { if (check(t)) return adv(); throw new Error(`Línea ${peek().line}: ${msg}`); };
  const optSemi = () => { while (match('SEMICOLON')) {} };

  function program() {
    const body = [];
    while (!end()) { if (match('SEMICOLON')) continue; body.push(decl()); }
    return { kind: 'Program', body };
  }
  function decl() {
    if (match('VAR')) return varDecl(false);
    if (match('CONST')) return varDecl(true);
    if (check('FN') && checkNext('IDENT')) { adv(); return fnDecl(); }
    if (check('IDENT') && checkNext('COLON_EQUAL')) {
      const n = adv(); adv();
      const init = expr(); optSemi();
      return { kind: 'Var', name: n.lexeme, isConst: false, init, line: n.line };
    }
    return stmt();
  }
  function varDecl(isConst) {
    const n = consume('IDENT', 'Se esperaba nombre de variable.');
    let init = null;
    if (match('EQUAL', 'COLON_EQUAL')) init = expr();
    else if (isConst) throw new Error(`Línea ${n.line}: la constante requiere valor inicial.`);
    optSemi();
    return { kind: 'Var', name: n.lexeme, isConst, init, line: n.line };
  }
  function fnDecl() {
    const n = consume('IDENT', 'Se esperaba nombre de función.');
    consume('LPAREN', "Se esperaba '('.");
    const params = [];
    if (!check('RPAREN')) {
      do { params.push(consume('IDENT', 'Se esperaba parámetro.').lexeme); } while (match('COMMA'));
    }
    consume('RPAREN', "Se esperaba ')'.");
    const body = block(); optSemi();
    return { kind: 'Fn', name: n.lexeme, params, body, line: n.line };
  }
  function block() {
    const l = consume('LBRACE', "Se esperaba '{'.");
    const body = [];
    while (!check('RBRACE') && !end()) { if (match('SEMICOLON')) continue; body.push(decl()); }
    consume('RBRACE', "Se esperaba '}'.");
    return { kind: 'Block', body, line: l.line };
  }
  function stmt() {
    if (match('IF')) {
      const line = prev().line;
      const cond = expr();
      const thenB = block();
      let elseB = null;
      if (match('ELSE')) elseB = check('IF') ? (adv(), stmtIf(prev().line)) : block();
      return { kind: 'If', cond, thenB, elseB, line };
    }
    if (match('WHILE')) {
      const line = prev().line;
      return { kind: 'While', cond: expr(), body: block(), line };
    }
    if (match('REPEAT')) {
      const line = prev().line;
      return { kind: 'Repeat', count: expr(), body: block(), line };
    }
    if (match('FOR')) {
      const line = prev().line;
      if (check('IDENT') && checkNext('IN')) {
        const item = adv().lexeme; adv();
        return { kind: 'ForIn', item, iter: expr(), body: block(), line };
      }
      if (check('LBRACE')) return { kind: 'For', init: null, cond: null, inc: null, body: block(), line };
      const isVar = check('VAR') || (check('IDENT') && checkNext('COLON_EQUAL'));
      if (isVar || check('SEMICOLON')) {
        let init = null;
        if (match('SEMICOLON')) init = null;
        else if (match('VAR')) init = varDecl(false);
        else { const n = adv(); adv(); init = { kind: 'Var', name: n.lexeme, isConst: false, init: expr(), line: n.line }; optSemi(); }
        const cond = check('SEMICOLON') ? null : expr();
        consume('SEMICOLON', "Se esperaba ';'.");
        const inc = check('LBRACE') ? null : expr();
        return { kind: 'For', init, cond, inc, body: block(), line };
      }
      const first = expr();
      if (match('SEMICOLON')) {
        const cond = check('SEMICOLON') ? null : expr();
        consume('SEMICOLON', "Se esperaba ';'.");
        const inc = check('LBRACE') ? null : expr();
        return { kind: 'For', init: { kind: 'ExprStmt', expr: first, line: first.line }, cond, inc, body: block(), line };
      }
      return { kind: 'While', cond: first, body: block(), line };
    }
    if (match('RETURN')) {
      const kw = prev();
      const val = (!check('SEMICOLON') && !check('RBRACE') && !end() && peek().line === kw.line) ? expr() : null;
      optSemi();
      return { kind: 'Return', val, line: kw.line };
    }
    if (match('BREAK')) { optSemi(); return { kind: 'Break', line: prev().line }; }
    if (match('CONTINUE')) { optSemi(); return { kind: 'Continue', line: prev().line }; }
    if (check('LBRACE')) return block();
    const e = expr(); optSemi();
    return { kind: 'ExprStmt', expr: e, line: e.line };
  }
  function stmtIf(line) {
    const cond = expr();
    const thenB = block();
    let elseB = null;
    if (match('ELSE')) elseB = check('IF') ? (adv(), stmtIf(prev().line)) : block();
    return { kind: 'If', cond, thenB, elseB, line };
  }
  const expr = () => assign();
  function assign() {
    const e = or();
    if (match('EQUAL', 'PLUS_EQUAL', 'MINUS_EQUAL', 'STAR_EQUAL', 'SLASH_EQUAL')) {
      const op = prev().lexeme;
      return { kind: 'Assign', target: e, op, val: assign(), line: prev().line };
    }
    return e;
  }
  function or() {
    let e = and();
    while (match('OR_OR')) e = { kind: 'Logical', left: e, op: '||', right: and(), line: prev().line };
    return e;
  }
  function and() {
    let e = eq();
    while (match('AND_AND')) e = { kind: 'Logical', left: e, op: '&&', right: eq(), line: prev().line };
    return e;
  }
  function eq() {
    let e = cmp();
    while (match('EQ_EQ', 'BANG_EQ')) e = { kind: 'Bin', left: e, op: prev().lexeme, right: cmp(), line: prev().line };
    return e;
  }
  function cmp() {
    let e = term();
    while (match('LT', 'LT_EQ', 'GT', 'GT_EQ')) e = { kind: 'Bin', left: e, op: prev().lexeme, right: term(), line: prev().line };
    return e;
  }
  function term() {
    let e = factor();
    while (match('PLUS', 'MINUS')) e = { kind: 'Bin', left: e, op: prev().lexeme, right: factor(), line: prev().line };
    return e;
  }
  function factor() {
    let e = unary();
    while (match('STAR', 'SLASH', 'PERCENT')) e = { kind: 'Bin', left: e, op: prev().lexeme, right: unary(), line: prev().line };
    return e;
  }
  function unary() {
    if (match('MINUS', 'BANG')) return { kind: 'Unary', op: prev().lexeme, right: unary(), line: prev().line };
    return postfix();
  }
  function postfix() {
    let e = primary();
    while (true) {
      if (match('LPAREN')) {
        const args = [];
        if (!check('RPAREN')) { do { args.push(expr()); } while (match('COMMA')); }
        consume('RPAREN', "Se esperaba ')'.");
        e = { kind: 'Call', callee: e, args, line: e.line };
      } else if (match('LBRACKET')) {
        const idx = expr();
        consume('RBRACKET', "Se esperaba ']'.");
        e = { kind: 'Index', obj: e, idx, line: e.line };
      } else if (match('DOT')) {
        const prop = consume('IDENT', 'Se esperaba propiedad.').lexeme;
        e = { kind: 'Member', obj: e, prop, line: e.line };
      } else break;
    }
    return e;
  }
  function primary() {
    if (match('NUMBER', 'STRING', 'TRUE', 'FALSE', 'NIL')) return { kind: 'Lit', val: prev().literal ?? null, line: prev().line };
    if (match('IDENT')) return { kind: 'Ident', name: prev().lexeme, line: prev().line };
    if (match('FN')) {
      const line = prev().line;
      consume('LPAREN', "Se esperaba '('.");
      const params = [];
      if (!check('RPAREN')) { do { params.push(consume('IDENT', 'Se esperaba parámetro.').lexeme); } while (match('COMMA')); }
      consume('RPAREN', "Se esperaba ')'.");
      return { kind: 'FnExpr', params, body: block(), line };
    }
    if (match('LPAREN')) { const e = expr(); consume('RPAREN', "Se esperaba ')'."); return e; }
    if (match('LBRACKET')) {
      const els = [];
      if (!check('RBRACKET')) { do { if (check('RBRACKET')) break; els.push(expr()); } while (match('COMMA')); }
      consume('RBRACKET', "Se esperaba ']'.");
      return { kind: 'Arr', els, line: prev().line };
    }
    if (match('LBRACE')) {
      const entries = [];
      if (!check('RBRACE')) {
        do {
          if (check('RBRACE')) break;
          const k = check('STRING') ? adv().literal : consume('IDENT', 'Se esperaba clave.').lexeme;
          consume('COLON', "Se esperaba ':'.");
          entries.push([k, expr()]);
        } while (match('COMMA'));
      }
      consume('RBRACE', "Se esperaba '}'.");
      return { kind: 'Map', entries, line: prev().line };
    }
    throw new Error(`Línea ${peek().line}: expresión inesperada '${peek().lexeme || 'EOF'}'`);
  }
  return program();
}

const fmt = (v) => {
  if (v === null || v === undefined) return 'nil';
  if (Array.isArray(v)) return '[' + v.map((x) => (typeof x === 'string' ? `"${x}"` : fmt(x))).join(', ') + ']';
  if (typeof v === 'object') {
    if (v.__fn) return `fn ${v.name}()`;
    return '{ ' + Object.entries(v).map(([k, val]) => `${k}: ${fmt(val)}`).join(', ') + ' }';
  }
  return String(v);
};

class Env {
  constructor(parent = null) { this.map = new Map(); this.parent = parent; }
  def(k, v, isConst = false) { this.map.set(k, { v, isConst }); }
  get(k, line) {
    if (this.map.has(k)) return this.map.get(k).v;
    if (this.parent) return this.parent.get(k, line);
    throw new Error(`Línea ${line}: '${k}' no está definido.`);
  }
  set(k, v, line) {
    if (this.map.has(k)) {
      const b = this.map.get(k);
      if (b.isConst) throw new Error(`Línea ${line}: no se puede modificar la constante '${k}'.`);
      b.v = v; return;
    }
    if (this.parent) return this.parent.set(k, v, line);
    throw new Error(`Línea ${line}: variable '${k}' no definida.`);
  }
}

class ReturnSig { constructor(val) { this.val = val; } }
class BreakSig {}
class ContSig {}

function run(ast) {
  const tank = { x: 180, y: 260, heading: 0, turret: 0, hp: 100, energy: 100, shield: false, color: '#f59e0b' };
  const enemy = { x: 470, y: 180, hp: 60 };
  const g = new Env();
  const def = (name, fn) => g.def(name, { __fn: true, name, native: fn });
  const say = (args) => { console.log(args.map(fmt).join(' ')); return null; };

  def('print', say); def('say', say); def('log', say);
  def('len', ([x]) => (Array.isArray(x) || typeof x === 'string' ? x.length : Object.keys(x || {}).length));
  def('type', ([x]) => (x === null ? 'nil' : Array.isArray(x) ? 'arreglo' : typeof x));
  def('str', ([x]) => fmt(x));
  def('num', ([x]) => Number(x));
  def('abs', ([x]) => Math.abs(x));
  def('sqrt', ([x]) => Math.sqrt(x));
  def('floor', ([x]) => Math.floor(x));
  def('ceil', ([x]) => Math.ceil(x));
  def('round', ([x]) => Math.round(x));
  def('sin', ([x]) => Math.sin((x * Math.PI) / 180));
  def('cos', ([x]) => Math.cos((x * Math.PI) / 180));
  def('atan2', ([y, x]) => (Math.atan2(y, x) * 180) / Math.PI);
  def('min', (a) => Math.min(...a));
  def('max', (a) => Math.max(...a));
  def('rand', ([a, b]) => (b !== undefined ? a + Math.random() * (b - a) : a !== undefined ? Math.floor(Math.random() * a) : Math.random()));
  def('push', ([arr, v]) => { arr.push(v); return arr.length; });
  def('pop', ([arr]) => arr.pop() ?? null);
  def('range', (a) => {
    const start = a.length === 1 ? 0 : a[0], end = a.length === 1 ? a[0] : a[1], step = a[2] ?? 1;
    const out = []; for (let i = start; step > 0 ? i < end : i > end; i += step) out.push(i); return out;
  });

  // Simulación de comandos del tanque en terminal
  def('move', ([d]) => {
    const rad = (tank.heading * Math.PI) / 180;
    tank.x = Math.round(tank.x + Math.cos(rad) * d);
    tank.y = Math.round(tank.y + Math.sin(rad) * d);
    console.log(`[tanque] move(${d}) -> (${tank.x}, ${tank.y})`);
    return null;
  });
  def('turn', ([deg]) => { tank.heading = (tank.heading + deg) % 360; console.log(`[tanque] turn(${deg}) -> ${tank.heading}°`); return null; });
  def('turret', ([deg]) => { tank.turret = deg; console.log(`[tanque] turret(${deg})`); return null; });
  def('aim', ([x, y]) => { tank.turret = Math.round((Math.atan2(y - tank.y, x - tank.x) * 180) / Math.PI); console.log(`[tanque] aim(${x}, ${y}) -> ${tank.turret}°`); return null; });
  def('fire', ([p = 1]) => { tank.energy = Math.max(0, tank.energy - Math.round(p * 8)); console.log(`[tanque] fire(${p}) · energía ${tank.energy}%`); return true; });
  def('radar', () => { const d = Math.round(Math.hypot(enemy.x - tank.x, enemy.y - tank.y)); console.log(`[radar] contacto a ${d}m`); return d; });
  def('shield', ([on]) => { tank.shield = Boolean(on); console.log(`[tanque] shield(${tank.shield})`); return null; });
  def('color', ([hex]) => { tank.color = hex; console.log(`[tanque] color(${hex})`); return null; });
  def('wait', () => null);
  def('tankX', () => tank.x); def('tankY', () => tank.y);
  def('heading', () => tank.heading); def('turretAngle', () => tank.turret);
  def('hp', () => tank.hp); def('energy', () => tank.energy);
  def('enemyX', () => enemy.x); def('enemyY', () => enemy.y); def('enemyHp', () => enemy.hp);
  def('arenaWidth', () => 640); def('arenaHeight', () => 480); def('targetCount', () => 3);
  def('dist', ([x1, y1, x2, y2]) => Math.round(Math.hypot(x2 - x1, y2 - y1)));

  const truthy = (v) => v !== null && v !== false && v !== 0 && v !== '';

  function execBlock(b, env) { for (const s of b.body) exec(s, env); }
  function exec(s, env) {
    switch (s.kind) {
      case 'Var': env.def(s.name, s.init ? ev(s.init, env) : null, s.isConst); return;
      case 'Fn': env.def(s.name, { __fn: true, name: s.name, params: s.params, body: s.body, closure: env }); return;
      case 'Block': execBlock(s, new Env(env)); return;
      case 'ExprStmt': ev(s.expr, env); return;
      case 'If': if (truthy(ev(s.cond, env))) execBlock(s.thenB, new Env(env)); else if (s.elseB) exec(s.elseB, env); return;
      case 'While':
        while (truthy(ev(s.cond, env))) {
          try { execBlock(s.body, new Env(env)); }
          catch (e) { if (e instanceof BreakSig) break; if (e instanceof ContSig) continue; throw e; }
        }
        return;
      case 'Repeat': {
        const n = Math.floor(ev(s.count, env));
        for (let i = 0; i < n; i += 1) {
          try { execBlock(s.body, new Env(env)); }
          catch (e) { if (e instanceof BreakSig) break; if (e instanceof ContSig) continue; throw e; }
        }
        return;
      }
      case 'For': {
        const le = new Env(env);
        if (s.init) exec(s.init, le);
        while (!s.cond || truthy(ev(s.cond, le))) {
          try { execBlock(s.body, new Env(le)); }
          catch (e) {
            if (e instanceof BreakSig) break;
            if (e instanceof ContSig) { if (s.inc) ev(s.inc, le); continue; }
            throw e;
          }
          if (s.inc) ev(s.inc, le);
        }
        return;
      }
      case 'ForIn': {
        const it = ev(s.iter, env);
        for (const item of it) {
          const ie = new Env(env); ie.def(s.item, item);
          try { execBlock(s.body, ie); }
          catch (e) { if (e instanceof BreakSig) break; if (e instanceof ContSig) continue; throw e; }
        }
        return;
      }
      case 'Return': throw new ReturnSig(s.val ? ev(s.val, env) : null);
      case 'Break': throw new BreakSig();
      case 'Continue': throw new ContSig();
    }
  }

  function ev(e, env) {
    switch (e.kind) {
      case 'Lit': return e.val;
      case 'Ident': return env.get(e.name, e.line);
      case 'Arr': return e.els.map((x) => ev(x, env));
      case 'Map': { const o = {}; for (const [k, v] of e.entries) o[k] = ev(v, env); return o; }
      case 'FnExpr': return { __fn: true, name: 'anónima', params: e.params, body: e.body, closure: env };
      case 'Unary': { const r = ev(e.right, env); return e.op === '-' ? -r : !truthy(r); }
      case 'Logical': { const l = ev(e.left, env); return e.op === '||' ? (truthy(l) ? l : ev(e.right, env)) : (!truthy(l) ? l : ev(e.right, env)); }
      case 'Bin': {
        const l = ev(e.left, env), r = ev(e.right, env);
        if (e.op === '+') return (typeof l === 'string' || typeof r === 'string') ? fmt(l) + fmt(r) : l + r;
        if (e.op === '-') return l - r;
        if (e.op === '*') return l * r;
        if (e.op === '/') return l / r;
        if (e.op === '%') return l % r;
        if (e.op === '==') return l === r;
        if (e.op === '!=') return l !== r;
        if (e.op === '<') return l < r;
        if (e.op === '<=') return l <= r;
        if (e.op === '>') return l > r;
        if (e.op === '>=') return l >= r;
        return null;
      }
      case 'Assign': {
        const rhs = ev(e.val, env);
        const calc = (cur) => (e.op === '=' ? rhs : e.op === '+=' ? cur + rhs : e.op === '-=' ? cur - rhs : e.op === '*=' ? cur * rhs : cur / rhs);
        if (e.target.kind === 'Ident') {
          const next = e.op === '=' ? rhs : calc(env.get(e.target.name, e.line));
          env.set(e.target.name, next, e.line); return next;
        }
        if (e.target.kind === 'Index') {
          const obj = ev(e.target.obj, env), idx = ev(e.target.idx, env);
          obj[idx] = e.op === '=' ? rhs : calc(obj[idx]); return obj[idx];
        }
        if (e.target.kind === 'Member') {
          const obj = ev(e.target.obj, env);
          obj[e.target.prop] = e.op === '=' ? rhs : calc(obj[e.target.prop]); return obj[e.target.prop];
        }
        return rhs;
      }
      case 'Index': return ev(e.obj, env)[ev(e.idx, env)] ?? null;
      case 'Member': return ev(e.obj, env)[e.prop] ?? null;
      case 'Call': {
        const fn = ev(e.callee, env);
        const args = e.args.map((a) => ev(a, env));
        if (!fn || !fn.__fn) throw new Error(`Línea ${e.line}: el valor no es invocable.`);
        if (fn.native) return fn.native(args);
        const fe = new Env(fn.closure);
        fn.params.forEach((p, i) => fe.def(p, args[i] ?? null));
        try { execBlock(fn.body, fe); return null; }
        catch (err) { if (err instanceof ReturnSig) return err.val; throw err; }
      }
    }
  }

  for (const s of ast.body) exec(s, g);
}

const targetArg = process.argv[2];
if (!targetArg) {
  console.error('Uso: node bin/tankgo.mjs <archivo.tgo>');
  process.exit(1);
}
const fullPath = path.resolve(process.cwd(), targetArg);
if (!fs.existsSync(fullPath)) {
  console.error(`No se encontró el archivo: ${fullPath}`);
  process.exit(1);
}
try {
  const source = fs.readFileSync(fullPath, 'utf8');
  run(parse(source));
} catch (err) {
  console.error('Error TankGo:', err.message);
  process.exit(1);
}
