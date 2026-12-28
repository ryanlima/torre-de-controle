// Painel da torre: radar ao vivo, feed "O que mudou" e conversa com a torre.
// Dentro do Orca, dados e ações vêm do worker (orca.plugin.request). Fora dele, usa window.DADOS_PREVIA.
"use strict";

let DADOS = null, AGORA = Date.now(), ITENS = [], atual = "decide", visao = "radar";
const NO_ORCA = typeof window.orca !== "undefined" && window.orca.plugin;
const TORRE_PY = (navigator.platform.startsWith("Win") ? "python" : "python3") + " ~/.claude/skills/torre-de-controle/scripts/torre.py";
const ROTULO = {"precisa-de-mim": "Precisa de você", "travado": "Travado", "rodando": "Rodando",
  "aguardando": "Esperando alguém", "pronto-pra-review": "Pronto para review", "sem-card": "Aba sem card"};
const SETORES = {
  decide: {ang: -90, nome: "Precisa de você", curto: "Decidir"},
  agora: {ang: 0, nome: "Em andamento", curto: "Agora"},
  espera: {ang: 90, nome: "Esperando alguém", curto: "Esperando"},
  pronto: {ang: 180, nome: "Pronto", curto: "Pronto"},
};
const COR = {"precisa-de-mim": "var(--ambar)", "travado": "var(--alerta)", "aguardando": "none", "pronto-pra-review": "var(--areia)"};

// ---------- utilitários ----------
const $ = id => document.getElementById(id);
function el(tag, cls, txt) { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
function dur(h) { if (h < 1) return Math.max(1, Math.round(h * 60)) + " min"; if (h < 24) return Math.round(h) + " h"; const d = Math.round(h / 24); return d + (d === 1 ? " dia" : " dias"); }
function hora(ts) { const d = new Date(ts); return isNaN(d) ? "" : d.toLocaleTimeString("pt-BR", {hour: "2-digit", minute: "2-digit"}); }
const mesmoDia = ms => new Date(ms).toDateString() === new Date(AGORA).toDateString();
function horas(i) {
  if (i.vivo && i.desdeMs) return (AGORA - i.desdeMs) / 36e5;
  const t = Date.parse(i.desde); return isNaN(t) ? 0 : (AGORA - t) / 36e5;
}
function idadeCurta(i) {
  if (i.vivo) return dur(horas(i));
  const h = horas(i); if (h < 24) return dur(h);
  return i.dias_uteis + (i.dias_uteis === 1 ? " dia útil" : " dias úteis");
}
const limpa = t => (t || "").replace(/[*`#]+/g, "").replace(/\s+/g, " ").trim();
function oQueFalta(i) { return i.bloqueio || i.proximo || "Sem próximo passo anotado"; }
function quandoEstacionou(i) {
  const t = Date.parse(i.estacionado_em); if (isNaN(t)) return "";
  return mesmoDia(t) ? `às ${hora(t)}` : `em ${new Date(t).toLocaleDateString("pt-BR", {day: "2-digit", month: "2-digit"})}`;
}
function fazendo(i) {
  if (i.estacionado) return `Estacionado ${quandoEstacionou(i)}. A aba foi fechada para liberar memória; Retomar traz a conversa inteira de volta.`;
  if (!i.aba_viva && !i.semCard) return "A aba deste card foi fechada.";
  if (i.vivo) return i.modo === "monitoring" ? `Esperando um subagente há ${dur(horas(i))}.` : `Trabalhando há ${dur(horas(i))}${i.ferramenta ? `, agora em ${i.ferramenta}` : ""}.`;
  return "O agente está parado na aba.";
}
function velho(i) { return i.estado === "precisa-de-mim" && !i.vivo && i.dias_uteis > 3; }

// Cards + abas trabalhando sem card. Agente trabalhando vai para "Em andamento", seja qual for o estado do card.
function montarItens() {
  const cards = DADOS.cards.map(c => ({...c, fala: limpa(c.fala), chave: c.task, rotulo: c.task, vivo: !c.estacionado && c.estado_orca === "working", desdeMs: c.orca_desde_ms}));
  const soltas = DADOS.abas.filter(a => !a.cards.length && a.estado_orca === "working")
    .map(a => ({chave: "aba:" + (a.handle || a.nome), rotulo: a.nome || "sem nome", titulo: a.nome, semCard: true, estado: "sem-card",
      vivo: true, aba_viva: true, handle: a.handle, fala: limpa(a.fala), modo: a.modo, ferramenta: a.ferramenta, desdeMs: a.desde_ms}));
  return [...cards, ...soltas];
}
function setorDe(i) {
  if (i.vivo || i.estado === "rodando") return "agora";
  if (i.estado === "precisa-de-mim" || i.estado === "travado") return "decide";
  if (i.estado === "aguardando") return "espera";
  if (i.estado === "pronto-pra-review") return "pronto";
  return null;
}
const podeEstacionar = i => !i.semCard && !i.estacionado && i.aba_viva && i.handle && !i.vivo;
const doSetor = k => ITENS.filter(i => setorDe(i) === k).sort((a, b) => horas(b) - horas(a));

function aviso(txt) {
  let t = $("aviso");
  if (!t) { t = el("div"); t.id = "aviso"; t.setAttribute("role", "status"); document.body.appendChild(t); }
  t.textContent = txt; t.classList.add("on"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("on"), 4200);
}

// ---------- ações ----------
async function pedir(nome, dados) {
  if (!NO_ORCA) { aviso("Esta é a prévia no navegador: as ações funcionam no painel do Orca."); return null; }
  try { return await orca.plugin.request(nome, dados); }
  catch (e) { aviso("O plugin não respondeu: " + (e.code || e.message)); return null; }
}
async function agir(acao, valor) {
  const r = acao === "aba" ? await pedir("torre.aba", {handle: valor}) : await pedir("torre.abrir", {url: valor});
  if (!r) return;
  if (!r.ok) aviso(r.erro || "Não deu certo.");
  else if (acao === "url") aviso("Aberto no Chrome da empresa.");
  if (r.ok && $("ficha")?.open) $("ficha").close();
}
// Estacionar e retomar rodam o torre.py pelo worker; recusa vem com o texto do script.
async function estacionarOuRetomar(acao, i, botao, ficha) {
  botao.disabled = true;
  const r = await pedir(acao === "retomar" ? "torre.retomar" : "torre.estacionar", {task: i.task});
  botao.disabled = false;
  if (!r) return;
  if (r.ok) { aviso(acao === "retomar" ? `${i.task} retomado numa aba nova.` : `🅿 ${i.task} estacionado. A aba foi fechada.`); ficha.close(); carregar(); return; }
  aviso(acao === "retomar" ? "Não deu para retomar: veja o motivo na ficha." : "Não deu para estacionar: veja o motivo na ficha.");
  let s = ficha.querySelector(".saida-torre");
  if (!s) { s = el("section", "saida-torre"); ficha.insertBefore(s, ficha.querySelector("footer")); }
  s.replaceChildren(el("h3", null, "O torre.py respondeu"), el("pre", null, r.erro || ""));
}

async function enviar(destino, i, texto, botao) {
  if (!texto.trim()) { aviso("Escreva a mensagem antes de enviar."); return false; }
  if (botao) botao.disabled = true;
  const dados = {destino, texto};
  if (i && i.handle) dados.handle = i.handle;
  if (i && !i.semCard && i.task) dados.task = i.task;
  const r = await pedir("torre.enviar", dados);
  if (botao) botao.disabled = false;
  if (r && r.ok) { aviso(destino === "torre" ? "Enviado para a torre." : `Enviado para ${i.rotulo}.`); agendar(800); return true; }
  if (r) aviso(r.erro);
  return false;
}

function blocoMensagem(i) {
  const s = el("section", "mensagem");
  const id = "msg-" + i.chave.replace(/\W/g, "");
  const rot = el("label", null, "Mandar mensagem"); rot.htmlFor = id;
  const txt = el("textarea"); txt.id = id; txt.rows = 2; txt.maxLength = 1500;
  txt.placeholder = i.handle && i.aba_viva ? "Ex.: PR mergeado, pode concluir" : `Vai para a torre, citando ${i.rotulo}`;
  const linha = el("div", "enviar");
  const botao = (rotulo, destino) => { const b = el("button", null, rotulo); b.type = "button"; b.onclick = async () => { if (await enviar(destino, i, txt.value, b)) txt.value = ""; }; linha.append(b); };
  if (i.handle && i.aba_viva) botao("Enviar ao agente", "agente");
  botao("Enviar à torre", "torre");
  s.append(rot, txt, linha);
  return s;
}

function abrirFicha(i) {
  let d = $("ficha");
  if (!d) { d = el("dialog"); d.id = "ficha"; document.body.appendChild(d); d.addEventListener("click", e => { if (e.target === d) d.close(); }); }
  d.replaceChildren();
  const cab = el("header"); cab.append(el("span", "f-id", i.semCard ? "Aba sem card" : i.task), el("span", "f-estado", i.semCard ? "" : "Card: " + (ROTULO[i.estado] || i.estado) + (i.estacionado ? " · 🅿 estacionado" : "")));
  d.append(cab, el("h2", "f-titulo", i.titulo || i.task));
  const bloco = (rot, txt) => { if (!txt) return; const s = el("section"); s.append(el("h3", null, rot), el("p", null, txt)); d.append(s); };
  bloco("Agora", fazendo(i));
  if (i.fala) bloco("Última fala do agente", i.fala + (i.fala.length >= 160 ? "…" : ""));
  if (i.semCard) bloco("Sem card", "Esta aba não aparece na varredura nem na daily. Peça para o agente registrar a task.");
  else {
    bloco(i.estado === "precisa-de-mim" ? "O que você decide" : "O que falta", oQueFalta(i));
    if (i.bloqueio && i.proximo) bloco("Depois disso", i.proximo);
    bloco("Último passo", i.ultimo);
    bloco("Esperando", i.espera_de);
    bloco("Quem espera por isto", i.bloqueia);
    d.append(el("p", "f-meta", `Card neste estado ${i.idade || "há pouco tempo"}.`));
  }
  if (NO_ORCA) d.append(blocoMensagem(i));
  const acoes = el("footer");
  const add = (rot, cls, fn) => { const b = el("button", cls, rot); b.type = "button"; b.onclick = fn; acoes.append(b); return b; };
  if (i.estacionado) { const b = add("Retomar", "primario", () => estacionarOuRetomar("retomar", i, b, d)); }
  else if (i.handle) add("Ir para a aba", "primario", () => agir("aba", i.handle));
  if (i.semCard) add("Pedir para registrar", null, async () => {
    if (await enviar("agente", i, `Registre esta task na torre: ${TORRE_PY} registrar --task <ID> --titulo "<título>" e mantenha o card atualizado com ${TORRE_PY} atualizar.`)) d.close();
  });
  if (i.pr_url) add("Abrir PR", i.handle || i.estacionado ? null : "primario", () => agir("url", i.pr_url));
  if (i.link && i.link.startsWith("https://")) add("Abrir task", null, () => agir("url", i.link));
  if (podeEstacionar(i)) {
    const est = add("Estacionar", "estacionar", async () => {
      if (!est.dataset.confirmar) { est.dataset.confirmar = "1"; est.textContent = `Confirmar: fechar a aba de ${i.task}`; return; }
      estacionarOuRetomar("estacionar", i, est, d);
    });
    est.title = "Fecha a aba e guarda a conversa no card; Retomar traz de volta.";
  }
  if (!i.semCard) {
    const conc = add("Concluir", "concluir", async () => {
      if (!conc.dataset.confirmar) { conc.dataset.confirmar = "1"; conc.textContent = `Confirmar: concluir ${i.task}`; return; }
      conc.disabled = true;
      const r = await pedir("torre.concluir", {task: i.task});
      if (r && r.ok) { aviso(`${i.task} concluído.`); d.close(); carregar(); } else { conc.disabled = false; if (r) aviso(r.erro); }
    });
  }
  add("Fechar", "fechar", () => d.close());
  d.append(acoes);
  d.showModal();
  acoes.querySelector("button").focus();
}
const abrirPorTask = task => { const i = ITENS.find(x => x.task === task); if (i) abrirFicha(i); else aviso(`${task} não está mais ativo.`); };

// ---------- radar ----------
const NS = "http://www.w3.org/2000/svg", R = 290, MAXH = 24 * 21;
const s = (tag, at) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); return e; };
const raio = h => 22 + (R - 22) * Math.min(1, Math.log1p(h) / Math.log1p(MAXH));
const rad = g => g * Math.PI / 180;
let pontos = {}, rotulos = {};

function desenharFundo(svg) {
  const defs = s("defs", {}); defs.innerHTML = `<linearGradient id="cauda" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#7DD3C0" stop-opacity="0"/><stop offset="1" stop-color="#7DD3C0" stop-opacity=".1"/></linearGradient>`;
  svg.append(defs);
  const arco = (a1, a2) => `M0 0 L${R * Math.cos(rad(a1))} ${R * Math.sin(rad(a1))} A${R} ${R} 0 0 1 ${R * Math.cos(rad(a2))} ${R * Math.sin(rad(a2))} Z`;
  svg.append(s("path", {class: "cunha", d: arco(-135, -45)}));
  [[1, "1 h"], [24, "1 dia"], [72, "3 dias"], [24 * 7, "1 semana"], [MAXH, "3 semanas"]].forEach(([h, t]) => {
    svg.append(s("circle", {class: "anel", r: raio(h)}));
    const k = Math.SQRT1_2, tx = s("text", {class: "rot-anel", x: -raio(h) * k - 4, y: raio(h) * k + 12, "text-anchor": "end"}); tx.textContent = t; svg.append(tx);
  });
  svg.append(s("line", {class: "eixo", x1: -R, y1: -R, x2: R, y2: R}), s("line", {class: "eixo", x1: -R, y1: R, x2: R, y2: -R}));
  svg.append(s("path", {class: "varredura", d: `M0 0 L${R} 0 A${R} ${R} 0 0 0 ${R * Math.cos(-0.5)} ${R * Math.sin(-0.5)} Z`}));
  const agora = s("text", {class: "agora", y: 4, "text-anchor": "middle"}); agora.textContent = "agora"; svg.append(agora);
  rotulos = {};
  Object.entries(SETORES).forEach(([k, st]) => {
    const tx = s("text", {class: "setor", "data-s": k, x: (R + 24) * Math.cos(rad(st.ang)), y: (R + 24) * Math.sin(rad(st.ang)) + 5,
      "text-anchor": st.ang === 0 ? "start" : st.ang === 180 ? "end" : "middle"});
    tx.textContent = st.nome; tx.addEventListener("click", () => escolher(k)); svg.append(tx); rotulos[k] = tx;
  });
}

function desenharPontos(svg) {
  pontos = {};
  Object.keys(SETORES).forEach(k => {
    const is = doSetor(k).reverse(), ang = SETORES[k].ang;
    is.forEach((i, n) => {
      const desvio = is.length > 1 ? (n / (is.length - 1) - .5) * 72 : 0;
      const a = rad(ang + desvio), r = raio(horas(i)), x = r * Math.cos(a), y = r * Math.sin(a);
      const fixo = (k === "agora" || k === "pronto") && is.length <= 5;
      const g = s("g", {class: `blip ${i.estado}${fixo ? " fixo" : ""}${i.estacionado ? " estacionado" : ""}`, tabindex: 0, role: "button", transform: `translate(${x.toFixed(1)} ${y.toFixed(1)})`});
      g.setAttribute("aria-label", `${i.rotulo}, ${i.vivo ? "trabalhando" : ROTULO[i.estado]}${i.estacionado ? ", estacionado" : ""}, há ${idadeCurta(i)}`);
      if (i.vivo) g.append(s("circle", {class: "halo", r: 7}));
      let fill, stroke, sw = 2, rr = 7;
      if (k === "agora") { fill = i.vivo ? (i.semCard ? "var(--ardosia)" : "var(--menta)") : "var(--tela)"; stroke = i.vivo ? "var(--tela)" : "var(--menta)"; sw = i.vivo ? 2 : 2.5; }
      else if (COR[i.estado] === "none") { fill = "var(--tela)"; stroke = "var(--ardosia)"; sw = 2.5; rr = 8; }
      else { fill = COR[i.estado]; stroke = velho(i) ? "var(--alerta)" : "var(--tela)"; if (velho(i)) { sw = 2.5; rr = 9; } }
      g.append(s("circle", {class: "ponto", r: rr, fill, stroke, "stroke-width": sw}));
      if (i.estacionado) { const p = s("text", {class: "inicial", y: 3.5}); p.textContent = "P"; g.append(p); }
      else if (k === "espera") { const ini = s("text", {class: "inicial", y: 3.5}); ini.textContent = (i.espera_de || "?").trim().charAt(0).toUpperCase(); g.append(ini); }
      const esq = Math.cos(a) < -0.2, t = s("text", {class: "nome", x: esq ? -13 : 13, y: 4, "text-anchor": esq ? "end" : "start"});
      t.textContent = i.rotulo.length > 28 ? i.rotulo.slice(0, 27) + "…" : i.rotulo; g.append(t);
      const tt = s("title", {}); tt.textContent = `${i.rotulo}${!i.semCard && i.titulo ? " · " + i.titulo : ""}: ${k === "agora" ? fazendo(i) : oQueFalta(i)}`; g.append(tt);
      g.addEventListener("click", () => abrirFicha(i));
      g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); abrirFicha(i); } });
      g.addEventListener("mouseenter", () => realcar(i.chave, true)); g.addEventListener("mouseleave", () => realcar(i.chave, false));
      svg.append(g); pontos[i.chave] = {g, setor: k};
    });
  });
}

function realcar(chave, on) {
  const p = pontos[chave]; if (p) { p.g.classList.toggle("realce", on); const svg = $("radar"); if (on && svg.lastChild !== p.g) svg.append(p.g); }
  document.querySelectorAll(".item").forEach(e => e.dataset.chave === chave && e.classList.toggle("realce", on));
}

// ---------- barra lateral: radar ----------
function item(i, k) {
  const b = el("button", "item" + (velho(i) ? " velho" : "")); b.dataset.chave = i.chave;
  b.append(el("span", "idade", idadeCurta(i)), el("b", null, i.rotulo));
  if (!i.semCard && i.titulo && i.titulo !== i.rotulo) b.append(el("span", "nome-task", i.titulo));
  if (i.estacionado) b.append(el("span", "estacionado", "🅿 estacionado"));
  if (i.vivo) b.append(el("span", "vivo", i.modo === "monitoring" ? "esperando subagente" : "trabalhando"));
  else if (k === "agora") b.append(el("span", "parado", "parado"));
  if (k === "agora" && !i.semCard && i.estado !== "rodando") b.append(el("span", "estado-card", "card: " + (ROTULO[i.estado] || i.estado).toLowerCase()));
  b.append(el("p", null, k === "agora" ? (i.fala || oQueFalta(i)) : oQueFalta(i)));
  b.onclick = () => abrirFicha(i);
  ["mouseenter", "focus"].forEach(ev => b.addEventListener(ev, () => realcar(i.chave, true)));
  ["mouseleave", "blur"].forEach(ev => b.addEventListener(ev, () => realcar(i.chave, false)));
  return b;
}

function escolher(k) {
  atual = k;
  $("setores").querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.s === k)));
  Object.entries(rotulos).forEach(([kk, t]) => t.classList.toggle("ativo", kk === k));
  Object.values(pontos).forEach(p => p.g.classList.toggle("apagado", p.setor !== k));
  if (visao !== "radar") return;
  const lista = $("lista"); lista.replaceChildren();
  const is = doSetor(k);
  if (!is.length) { lista.append(el("p", "vazio", k === "decide" ? "Nenhuma decisão sua pendente." : "Nada neste setor agora.")); return; }
  if (k === "espera") {
    const g = {}; is.forEach(i => (i.espera_de || "Sem dono").split(",").map(x => x.trim()).filter(Boolean).forEach(n => (g[n] = g[n] || []).push(i)));
    Object.entries(g).sort((a, b) => (a[0] === "Sem dono") - (b[0] === "Sem dono") || b[1].length - a[1].length)
      .forEach(([n, l]) => { lista.append(el("h3", null, `${n} (${l.length})`)); l.forEach(i => lista.append(item(i, k))); });
  } else if (k === "agora") {
    const vivos = is.filter(i => i.vivo), parados = is.filter(i => !i.vivo);
    if (vivos.length) { lista.append(el("h3", null, `Trabalhando agora (${vivos.length})`)); vivos.forEach(i => lista.append(item(i, k))); }
    if (parados.length) { lista.append(el("h3", null, `Card diz rodando, agente parado (${parados.length})`)); parados.forEach(i => lista.append(item(i, k))); }
  } else is.forEach(i => lista.append(item(i, k)));
}

// ---------- barra lateral: o que mudou ----------
function eventosDoDia() {
  const ev = [];
  (DADOS.historico_hoje || []).forEach(h => {
    const nota = h.nota || "", est = nota.startsWith("🅿 estacionado"), ret = nota.startsWith("retomado de 🅿");  // notas do torre.py
    ev.push({ts: Date.parse(h.ts), tipo: est ? "estacionou" : "card", task: h.task,
      titulo: est ? `🅿 ${h.task} estacionado` : ret ? `${h.task} retomado` : h.de && h.para && h.de !== h.para ? `${h.task}: ${(ROTULO[h.de] || h.de).toLowerCase()} → ${(ROTULO[h.para] || h.para).toLowerCase()}` : `${h.task} atualizado`,
      texto: est || ret ? "" : nota});
  });
  (DADOS.conversa || []).forEach(m => ev.push({ts: Date.parse(m.ts), tipo: m.de === "torre" ? "torre" : "voce", task: m.task,
    titulo: m.de === "torre" ? "A torre respondeu" : m.para === "agente" ? `Você → agente de ${m.task || "uma aba"}` : "Você → torre", texto: m.texto}));
  DADOS.abas.filter(a => a.desde_ms).forEach(a => {
    const i = ITENS.find(x => x.handle && x.handle === a.handle);
    const vivo = a.estado_orca === "working";
    ev.push({ts: a.desde_ms, tipo: vivo ? "comecou" : "parou", chave: i && i.chave, task: a.cards[0],
      titulo: `${a.cards.length ? a.cards.join(", ") : a.nome} ${vivo ? (a.modo === "monitoring" ? "passou a esperar um subagente" : "começou a trabalhar") : "parou"}`,
      texto: vivo ? "" : limpa(a.fala)});
  });
  return ev.filter(e => !isNaN(e.ts) && mesmoDia(e.ts)).sort((a, b) => b.ts - a.ts).slice(0, 80);
}

function mostrarFeed() {
  const lista = $("lista"); lista.replaceChildren();
  const ev = eventosDoDia();
  if (!ev.length) { lista.append(el("p", "vazio", "Nada mudou hoje ainda.")); return; }
  ev.forEach(e => {
    const b = el("button", "item evento " + e.tipo); b.type = "button";
    b.append(el("span", "idade", hora(e.ts)), el("b", null, e.titulo));
    if (e.texto) b.append(el("p", null, e.texto));
    b.onclick = () => {
      if (e.chave) { const i = ITENS.find(x => x.chave === e.chave); if (i) return abrirFicha(i); }
      if (e.tipo === "torre" || e.tipo === "voce") return trocarVisao("conversa");
      if (e.task) abrirPorTask(e.task);
    };
    lista.append(b);
  });
}

// ---------- barra lateral: conversa ----------
function mostrarConversa() {
  const lista = $("lista"); lista.replaceChildren();
  const msgs = DADOS.conversa || [];
  if (!msgs.length) lista.append(el("p", "vazio", "Escreva para a torre abaixo. Ela responde aqui e na aba dela."));
  let dia = "";
  msgs.forEach(m => {
    const d = (m.ts || "").slice(0, 10);
    if (d !== dia) { dia = d; lista.append(el("h3", "dia", `${d.slice(8, 10)}/${d.slice(5, 7)}`)); }
    const b = el("div", "fala " + (m.de === "torre" ? "dela" : "minha"));
    const meta = el("span", "meta", (m.de === "torre" ? "Torre" : m.para === "agente" ? "Você para o agente" : "Você") + " às " + hora(m.ts));
    if (m.task) { const t = el("button", "chip", m.task); t.type = "button"; t.onclick = () => abrirPorTask(m.task); meta.append(" ", t); }
    b.append(meta, el("p", null, m.texto));
    lista.append(b);
  });
  lista.scrollTop = lista.scrollHeight;
}

function trocarVisao(v) {
  visao = v; document.body.dataset.visao = v;
  document.querySelectorAll("#visoes button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.v === v)));
  $("setores").hidden = v !== "radar";
  $("compor").hidden = v !== "conversa";
  if (v === "radar") return escolher(atual);
  Object.values(pontos).forEach(p => p.g.classList.remove("apagado"));
  Object.values(rotulos).forEach(t => t.classList.remove("ativo"));
  if (v === "feed") mostrarFeed(); else mostrarConversa();
}

// ---------- montagem ----------
function desenhar(dados) {
  DADOS = dados; AGORA = Date.now(); ITENS = montarItens();
  const svg = $("radar"); svg.replaceChildren();
  desenharFundo(svg); desenharPontos(svg);
  const botoes = $("setores"); botoes.replaceChildren();
  Object.entries(SETORES).forEach(([k, st]) => {
    const b = el("button"); b.type = "button"; b.dataset.s = k; b.append(el("b", null, String(doSetor(k).length)), document.createTextNode(st.curto));
    b.onclick = () => escolher(k); botoes.append(b);
  });
  const paradas = DADOS.abas.filter(a => !a.cards.length && a.estado_orca !== "working"), sec = $("soltas"); sec.replaceChildren();
  sec.hidden = !paradas.length;
  if (paradas.length) {
    sec.append(document.createTextNode(`${paradas.length === 1 ? "1 aba parada" : paradas.length + " abas paradas"} sem card:`));
    paradas.forEach(a => { const b = el("button", null, a.nome || "sem nome"); b.type = "button";
      b.onclick = () => abrirFicha({chave: "aba:" + a.handle, rotulo: a.nome, titulo: a.nome, semCard: true, estado: "sem-card", vivo: false, aba_viva: true, handle: a.handle, fala: limpa(a.fala)});
      sec.append(b); });
  }
  const n = ITENS.filter(i => i.vivo).length, vivos = DADOS.agentes_vivos, teto = DADOS.teto_vivos;
  const acima = typeof vivos === "number" && typeof teto === "number" && vivos > teto;
  const sub = $("sub");
  sub.textContent = `${typeof vivos === "number" ? `${vivos} agentes vivos (teto ${teto}) · ` : ""}${n} trabalhando agora. Lido às ${(DADOS.gerado || "").slice(11, 16)}.`;
  sub.classList.toggle("acima", acima);
  const tt = $("teto"); tt.replaceChildren(); tt.hidden = !acima;
  if (acima) {
    const nomes = (DADOS.sugestao_estacionar || []).slice(0, Math.max(1, vivos - teto));
    tt.append(document.createTextNode(nomes.length ? "Estacionar: " : "Acima do teto: feche abas paradas sem card."));
    nomes.forEach(t => { const b = el("button", "chip", t); b.type = "button"; b.onclick = () => abrirPorTask(t); tt.append(b, " "); });
  }
  trocarVisao(visao);
}

// ---------- dados ----------
let pedindo = false, deNovo = false, espera = null;
async function carregar() {
  if (!NO_ORCA) { if (window.DADOS_PREVIA) desenhar(window.DADOS_PREVIA); return; }
  if (pedindo) { deNovo = true; return; }
  pedindo = true; $("atualizar").setAttribute("aria-busy", "true");
  try { desenhar(await orca.plugin.request("torre.dados", undefined, {timeoutMs: 60000})); }
  catch (e) { $("sub").textContent = "Não consegui ler os cards: " + (e.code || e.message) + ". Tente Atualizar."; }
  finally { pedindo = false; $("atualizar").removeAttribute("aria-busy"); if (deNovo) { deNovo = false; carregar(); } }
}
function agendar(ms) { clearTimeout(espera); espera = setTimeout(carregar, ms); }

$("atualizar").addEventListener("click", carregar);
document.querySelectorAll("#visoes button").forEach(b => b.addEventListener("click", () => trocarVisao(b.dataset.v)));
$("compor").addEventListener("submit", async e => {
  e.preventDefault();
  const t = $("compor-texto"), b = $("compor").querySelector("button");
  if (await enviar("torre", null, t.value, b)) t.value = "";
});
$("compor-texto").addEventListener("keydown", e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); $("compor").requestSubmit(); } });
// Agente mudou de estado: espera a rajada acalmar e relê (sem polling).
if (NO_ORCA) orca.on("agent.status.changed", () => agendar(3000));
document.addEventListener("visibilitychange", () => { if (!document.hidden) agendar(300); });
carregar();
