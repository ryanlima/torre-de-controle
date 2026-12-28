#!/usr/bin/env python3
"""Torre de controle: lê o estado dos agentes (Orca + ~/.torre/agentes) sem nada em background.

Subcomandos:
  coletar   [--fixture ps.json] [--git-desde ISO] [--prs]   JSON compacto para os comandos da skill
  varredura [--fixture ps.json]                              fila "precisa de mim" (texto, no máx. 15 linhas)
  registrar --task T --titulo X [--tipo codigo|pesquisa] [--link URL] [--branch B] [--trocar|--junto]
            cria/atualiza ~/.torre/agentes/<T>.md ligado ao pane do Orca desta sessão
  atualizar --task T [--estado E] [--ultimo X] [--proximo X] [--bloqueio X] [--espera-de NOME] ...
            muda o card validando estado e tipo; grava o histórico do dia
  wip                                                        contagem de WIP contra regras.md
  migrar    [--aplicar]                                      normaliza estado/tipo dos cards antigos (prévia sem --aplicar)
  arquivar  [--aplicar] [--dias N]                           move concluídos há N dias úteis para agentes/arquivo/
  painel    [--fixture ps.json] [--abrir]                    gera ~/.torre/painel.json e painel.html
  estacionar --task T [--sessao ID] [--aplicar]             fecha a aba de um agente parado; a pendência fica no card
  retomar    --task T [--aplicar]                            reabre a conversa (claude --resume) numa aba nova
Só stdlib. Nenhuma credencial: gh e orca usam a autenticação que já existe na máquina.
"""
import argparse, datetime as dt, glob, html, json, os, pathlib, re, shlex, shutil, subprocess, sys

WINDOWS = os.name == "nt"

TORRE = os.path.expanduser(os.environ.get("TORRE_DIR", "~/.torre"))
AGENTES = os.path.join(TORRE, "agentes")
ARQUIVO = os.path.join(AGENTES, "arquivo")
HISTORICO = os.path.join(TORRE, "historico")
ESTADOS = ["rodando", "travado", "precisa-de-mim", "aguardando", "pronto-pra-review", "pausado", "concluido"]
ALIAS_ESTADO = {"precisa de mim": "precisa-de-mim", "precisa_de_mim": "precisa-de-mim", "esperando": "aguardando",
                "validando": "rodando", "bloqueado": "travado", "concluído": "concluido", "pronto pra review": "pronto-pra-review"}
TIPOS = ["codigo", "pesquisa"]
ALIAS_TIPO = {"código": "codigo", "feature": "codigo", "bug": "codigo", "fix": "codigo",
              "pendencia": "pesquisa", "pendência": "pesquisa", "review": "pesquisa", "analise": "pesquisa"}
WIP_ESTADOS = {"rodando", "travado"}  # agente trabalhando (ou preso) ocupa vaga
INATIVOS = {"pausado", "concluido"}
ORDEM = ["task", "link", "titulo", "tipo", "estado", "estado_desde", "branch", "pane", "ultimo_passo",
         "proximo_passo", "bloqueio", "espera_de", "bloqueia", "atualizado_em",
         "sessao", "cwd", "estacionado_em", "estado_anterior", "worktree", "repo"]
LIMITE = {"codigo": 2, "pesquisa": 3}
LIMITE_VIVOS = 6  # agentes do Claude vivos no Orca (sem os bots)
BOTS = os.path.expanduser("~/.orca/bots")
PRS_SEM_WORKTREE = os.path.join(TORRE, "prs-sem-worktree.md")
_REGRAS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "regras.md")
if os.path.exists(_REGRAS):  # regras.md manda: "limite_codigo: N" / "limite_pesquisa: N"
    for _l in open(_REGRAS, encoding="utf-8"):
        _m = re.match(r"^\s*-?\s*`?limite_(codigo|pesquisa):\s*(\d+)", _l)
        if _m:
            LIMITE[_m.group(1)] = int(_m.group(2))
        _m = re.match(r"^\s*-?\s*`?limite_agentes_vivos:\s*(\d+)", _l)
        if _m:
            LIMITE_VIVOS = int(_m.group(1))
STALE_MIN = int(os.environ.get("TORRE_STALE_MIN", "20"))


def _config():
    """Preferências locais em $TORRE_DIR/config.json (fora do repo): github_owner, repo_padrao, setup_repo."""
    try:
        with open(os.path.join(TORRE, "config.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


CONFIG = _config()
GH_OWNER = os.environ.get("TORRE_GH_OWNER") or CONFIG.get("github_owner", "")
REPO_PADRAO = CONFIG.get("repo_padrao", "")
SETUP_REPO = CONFIG.get("setup_repo", "o setup do repo (instalar dependências)")
DECISAO_VELHA = 3  # dias úteis em precisa-de-mim até virar "decidir ou pausar"


def agora():
    return dt.datetime.now().astimezone()


def _exec(cmd, timeout):
    """No Windows, resolve pelo PATHEXT (.exe/.cmd). A saída é sempre UTF-8, não a codepage do sistema."""
    cmd = [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def sh(cmd, timeout=15):
    try:
        r = _exec(cmd, timeout)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


def run(cmd, timeout=30):
    """(código de saída, stdout+stderr) — para comandos que mudam algo e precisam do erro."""
    try:
        r = _exec(cmd, timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def norm_estado(s):
    s = (s or "").strip().lower()
    s = ALIAS_ESTADO.get(s, s)
    return s if s in ESTADOS else None


def norm_tipo(s):
    s = (s or "").strip().lower()
    s = ALIAS_TIPO.get(s, s)
    return s if s in TIPOS else None


def parse_iso(s):
    try:
        d = dt.datetime.fromisoformat((s or "").strip())
        return d if d.tzinfo else d.astimezone()
    except ValueError:
        return None


def dias_uteis(desde, ate=None):
    """Dias de semana depois de `desde` até `ate`, inclusive (sexta → segunda = 1)."""
    ate = ate or agora()
    d, n = desde.date(), 0
    while d < ate.date():
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def idade_txt(desde):
    h = (agora() - desde).total_seconds() / 3600
    if h < 1:
        return f"há {int(h * 60)}min"
    if h < 24:
        return f"há {int(h)}h"
    n = dias_uteis(desde)
    return f"há {n}d útil" if n == 1 else f"há {n}d úteis"


def ler_card(f):
    d = {}
    for linha in open(f, encoding="utf-8", errors="ignore"):
        m = re.match(r"^([a-z_]+):\s*(.*)$", linha.rstrip("\n").strip())
        if m:
            d[m.group(1)] = m.group(2).strip()
    return d


def escrever_card(f, d):
    extras = [k for k in d if k not in ORDEM and not k.startswith("_")]
    with open(f, "w", encoding="utf-8", newline="\n") as fh:  # LF sempre: o stop-hook.sh lê com grep
        fh.write("\n".join(f"{k}: {d.get(k, '') or ''}" for k in ORDEM + extras) + "\n")


def ler_status():
    out = []
    for f in sorted(glob.glob(os.path.join(AGENTES, "*.md"))):
        d = ler_card(f)
        d["arquivo"] = f
        mtime = dt.datetime.fromtimestamp(os.path.getmtime(f)).astimezone()
        d["idade_min"] = int((agora() - mtime).total_seconds() / 60)
        d["_estado"] = norm_estado(d.get("estado"))
        d["_tipo"] = norm_tipo(d.get("tipo")) or "codigo"
        d["_desde"] = parse_iso(d.get("estado_desde")) or parse_iso(d.get("atualizado_em")) or mtime
        out.append(d)
    return out


def historico(evento):
    os.makedirs(HISTORICO, exist_ok=True)
    evento = {"ts": agora().isoformat(timespec="minutes"), **evento}
    with open(os.path.join(HISTORICO, f"{agora():%Y-%m-%d}.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(evento, ensure_ascii=False) + "\n")


CONVERSA = os.path.join(os.path.dirname(HISTORICO), "conversa.jsonl")


def falar(de, texto, task=None, para=None):
    msg = {"ts": agora().isoformat(timespec="seconds"), "de": de, "texto": texto.strip()}
    if task:
        msg["task"] = task
    if para:
        msg["para"] = para
    with open(CONVERSA, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(msg, ensure_ascii=False) + "\n")
    return msg


def ler_conversa(n=80):
    if not os.path.exists(CONVERSA):
        return []
    linhas = [l for l in open(CONVERSA, encoding="utf-8") if l.strip()]
    return [json.loads(l) for l in linhas[-n:]]


def cmd_conversa(a):
    if not a.texto.strip():
        sys.exit("texto vazio")
    falar(a.de, a.texto, a.task, a.para)
    print(f"conversa: {a.de} → painel")


def ler_historico(dia=None):
    f = os.path.join(HISTORICO, f"{(dia or agora()):%Y-%m-%d}.jsonl")
    if not os.path.exists(f):
        return []
    return [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]


def de_bot(caminho):
    """Dentro de ~/.orca/bots? normcase iguala barra e maiúscula no Windows."""
    c, b = (os.path.normcase(os.path.normpath(x)) for x in (caminho or ".", BOTS))
    return c == b or c.startswith(b + os.sep)


def ler_orca(fixture=None):
    raw = open(fixture, encoding="utf-8").read() if fixture else sh(["orca", "worktree", "ps", "--json"])
    if not raw:
        return [], "orca indisponível"
    try:
        wts = json.loads(raw)["result"]["worktrees"]
    except Exception:
        return [], "orca: resposta inesperada"
    principal = {w.get("repoId"): w.get("path") for w in wts if w.get("isMainWorktree")}
    agentes = []
    for w in wts:
        pr = w.get("linkedPR") or {}
        caminho = w.get("path") or ""
        repo = w.get("repo") or ""
        for a in w.get("agents") or []:
            agentes.append({
                "pane": a.get("paneKey"),
                "estado_orca": a.get("state"),
                "branch": (w.get("branch") or "").replace("refs/heads/", ""),
                "pr": pr.get("number"),
                "pr_url": f"https://github.com/{GH_OWNER}/{repo}/pull/{pr['number']}" if pr.get("number") and repo and GH_OWNER else "",
                "checks": pr.get("checksStatus"),
                "nome": a.get("conversationName") or a.get("displayName") or "",
                "prompt": (a.get("prompt") or "").replace("\n", " ")[:80],
                "ultima_msg": (a.get("lastAssistantMessage") or "").replace("\n", " ")[:160],
                "atualizado_ms": a.get("updatedAt") or a.get("stateStartedAt") or 0,
                "desde_ms": a.get("stateStartedAt") or 0,
                "modo": a.get("workingMode") or "",
                "ferramenta": a.get("toolName") or "",
                "unread": bool(w.get("unread")),
                "worktree": caminho,
                "repo_path": principal.get(w.get("repoId")) or caminho,
                "bot": de_bot(caminho),
            })
    return agentes, None


def lista_terminais(fixture=None):
    fixture = fixture or os.environ.get("TORRE_FIXTURE_TERMINAIS")
    raw = open(fixture, encoding="utf-8").read() if fixture else sh(["orca", "terminal", "list", "--json"])
    try:
        return json.loads(raw)["result"]["terminals"]
    except Exception:
        return []


def ler_terminais(fixture=None):
    """pane (tabId:leafId) → handle do terminal, para `orca terminal switch`."""
    return {f"{t.get('tabId')}:{t.get('leafId')}": t.get("handle") for t in lista_terminais(fixture) if t.get("handle")}


def cruzar(status, agentes):
    por_pane = {a["pane"]: a for a in agentes if a.get("pane")}
    itens, usados = [], set()
    for s in status:
        a = por_pane.get(s.get("pane"))
        if a:
            usados.add(a["pane"])
        itens.append({**s, "orca": a})
    # O `worktree ps` pode omitir um agente cujo terminal segue aberto: confere antes de dizer "aba fechada".
    abertos = panes_vivos() if any(i.get("pane") and not i["orca"] for i in itens) else set()
    for i in itens:
        i["_aba"] = bool(i["orca"]) or i.get("pane") in abertos
    eu = os.environ.get("ORCA_PANE_KEY")
    soltos = [a for a in agentes if a["pane"] not in usados and a["pane"] != eu]
    soltos.sort(key=lambda a: (a["estado_orca"] == "done", -a["atualizado_ms"]))
    return itens, soltos


def wip(status):
    """WIP = agentes trabalhando (rodando/travado). Decisões = precisa-de-mim, sem limite, com idade."""
    cont = {"codigo": [], "pesquisa": []}
    decisoes = []
    for s in status:
        if s["_estado"] in WIP_ESTADOS:
            cont[s["_tipo"]].append(s.get("task"))
        elif s["_estado"] == "precisa-de-mim":
            decisoes.append(s.get("task"))
    estouro = {k: v for k, v in cont.items() if len(v) > LIMITE.get(k, 99)}
    return cont, estouro, decisoes


def cards_por_pane(status):
    m = {}
    for s in status:
        if s.get("pane") and s["_estado"] not in INATIVOS:
            m.setdefault(s["pane"], []).append(s.get("task"))
    return m


def por_pessoa(itens):
    grupos = {}
    for i in itens:
        for nome in [n.strip() for n in (i.get("espera_de") or "sem dono").split(",") if n.strip()]:
            grupos.setdefault(nome, []).append(i.get("task"))
    return dict(sorted(grupos.items(), key=lambda kv: (kv[0] == "sem dono", -len(kv[1]), kv[0])))


def marca_aba(i):
    if i.get("estacionado_em"):
        return " · 🅿 estacionado"
    return " · aba fechada" if not i.get("_aba") else ""


SESSOES_CLAUDE = os.path.expanduser("~/.claude/sessions")


def _processo_windows(pid, com_env=False):
    """(executável, ambiente) de um processo vivo no Windows, ou (None, {}). O ambiente vem do PEB (só 64 bits)."""
    import ctypes
    from ctypes import wintypes as w
    k, nt = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    k.OpenProcess.restype = w.HANDLE
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.CloseHandle.argtypes = [w.HANDLE]
    k.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    k.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    nt.NtQueryInformationProcess.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.ULONG, ctypes.c_void_p]
    h = k.OpenProcess(0x1000 | (0x10 if com_env else 0), False, int(pid))  # QUERY_LIMITED_INFORMATION | VM_READ
    if not h:
        return None, {}
    try:
        cod, n, nome = w.DWORD(), w.DWORD(32768), ctypes.create_unicode_buffer(32768)
        if not k.GetExitCodeProcess(h, ctypes.byref(cod)) or cod.value != 259:  # 259 = STILL_ACTIVE
            return None, {}
        if not k.QueryFullProcessImageNameW(h, 0, nome, ctypes.byref(n)):
            return None, {}
        if not com_env or ctypes.sizeof(ctypes.c_void_p) != 8:
            return nome.value, {}

        def le(end, tam):
            buf = ctypes.create_string_buffer(tam)
            return buf.raw if k.ReadProcessMemory(h, end, buf, tam, None) else b""

        info = (ctypes.c_void_p * 6)()  # PROCESS_BASIC_INFORMATION; [1] = PEB
        if nt.NtQueryInformationProcess(h, 0, info, ctypes.sizeof(info), None) != 0 or not info[1]:
            return nome.value, {}
        params = int.from_bytes(le(info[1] + 0x20, 8), "little")
        end = int.from_bytes(le(params + 0x80, 8), "little") if params else 0
        tam = int.from_bytes(le(params + 0x3F0, 8), "little") if params else 0
        bruto = le(end, tam) if end and 0 < tam < 1 << 22 else b""
        pares = (l.partition("=") for l in bruto.decode("utf-16-le", "replace").split("\0") if "=" in l[1:])
        return nome.value, {a: v for a, _, v in pares}
    finally:
        k.CloseHandle(h)


def eh_claude(exe):
    """Ao se atualizar, o Claude renomeia o binário em uso para claude.exe.old.<n>; a sessão continua viva."""
    return bool(re.fullmatch(r"claude\.exe(\.old\.\d+)?", re.split(r"[\\/]", exe or "")[-1].lower()))


def _sessoes_windows():
    """Sem ps/lsof: ~/.claude/sessions/<pid>.json cujo pid ainda é um claude.exe vivo."""
    out = []
    for f in glob.glob(os.path.join(SESSOES_CLAUDE, "*.json")):
        pid = os.path.splitext(os.path.basename(f))[0]
        if not pid.isdigit():
            continue
        exe, _ = _processo_windows(pid)
        if not eh_claude(exe):
            continue  # processo morto, ou pid reaproveitado por outro programa
        try:
            with open(f, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        out.append({"pid": pid, "cwd": d.get("cwd", ""), "sessao": d.get("sessionId", ""), "tipo": d.get("kind", ""),
                    "job": d.get("parkedJobId", "")})
    return out


def processos_claude():
    """Processos `claude` vivos na máquina (pid, cwd). O `orca worktree ps` lista também agentes dormindo, sem processo."""
    fx = os.environ.get("TORRE_FIXTURE_PROCS")
    if fx:
        return json.load(open(fx, encoding="utf-8"))
    if WINDOWS:
        return _sessoes_windows()
    pids = []
    for l in sh(["ps", "-axo", "pid=,command="]).splitlines():
        partes = l.split(None, 2)
        if len(partes) >= 2 and os.path.basename(partes[1]) == "claude":
            pids.append(partes[0])
    if not pids:
        return []
    cwd, pid = {}, None
    for l in sh(["lsof", "-a", "-d", "cwd", "-Fpn", "-p", ",".join(pids)]).splitlines():
        if l.startswith("p"):
            pid = l[1:]
        elif l.startswith("n") and pid:
            cwd[pid] = l[1:]
    return [{"pid": p, "cwd": cwd.get(p, "")} for p in pids]


def sessao_do_pane(pane):
    """Sessão do Claude que roda na aba: processo com ORCA_PANE_KEY=pane e ~/.claude/sessions/<pid>.json.
    Devolve {"sessao", "cwd"} ou {}. Cobre abas abertas antes do Stop hook gravar a sessão no card."""
    fx = os.environ.get("TORRE_FIXTURE_SESSOES")
    if fx:
        return (json.load(open(fx)) if os.path.exists(fx) else {}).get(pane, {})
    if not pane:
        return {}
    if WINDOWS:
        for p in _sessoes_windows():
            if p["sessao"] and p["tipo"] != "bg" and _processo_windows(p["pid"], True)[1].get("ORCA_PANE_KEY") == pane:
                # conversa continuada num job de fundo: não dá para saber qual retomar; exige --sessao
                return {} if p["job"] else {"sessao": p["sessao"], "cwd": p["cwd"]}
        return {}
    pids = [p["pid"] for p in processos_claude()]
    if not pids:
        return {}
    alvo = f"ORCA_PANE_KEY={pane}"
    for l in sh(["ps", "eww", "-o", "pid=,command=", "-p", ",".join(pids)]).splitlines():
        pid, _, resto = l.strip().partition(" ")
        if alvo + " " in resto + " ":
            try:
                d = json.load(open(os.path.join(SESSOES_CLAUDE, f"{pid}.json")))
            except (OSError, ValueError):
                continue
            if d.get("sessionId"):
                return {"sessao": d["sessionId"], "cwd": d.get("cwd", "")}
    return {}


def vivos(agentes=None):
    """Processos claude vivos, sem os bots de ~/.orca/bots (cwd lá dentro)."""
    return [p for p in processos_claude() if not de_bot(p["cwd"])]


def panes_vivos():
    return {f"{t.get('tabId')}:{t.get('leafId')}" for t in lista_terminais() if t.get("verdict") != "exited"}


def sugerir_estacionar(status, agentes):
    """Cards com terminal vivo e agente parado, na ordem: aguardando > precisa-de-mim > resto (mais antigo primeiro)."""
    itens, soltos = cruzar(status, agentes)
    vivo = panes_vivos()
    soltos = [s for s in soltos if s["pane"] in vivo]
    cand = [i for i in itens if i.get("orca") and i.get("pane") in vivo and not i["orca"].get("bot")
            and i["orca"]["estado_orca"] != "working" and i.get("pane") != os.environ.get("ORCA_PANE_KEY")]
    peso = {"aguardando": 0, "precisa-de-mim": 1}
    cand.sort(key=lambda i: (peso.get(i["_estado"], 2), i["_desde"]))
    vistos, out = set(), []
    for i in cand:  # um pane com 2 cards conta uma vez; concluído não se estaciona, fecha
        if i["pane"] not in vistos:
            vistos.add(i["pane"]); out.append(i)
    ativos = {i["pane"] for i in out if i["_estado"] != "concluido"}
    sem_card = [s for s in soltos if not s.get("bot")]
    sem_card += [i["orca"] for i in out if i["_estado"] == "concluido" and i["pane"] not in ativos]
    return [i for i in out if i["_estado"] != "concluido"], sem_card


def linha_teto(status, agentes):
    n = len(vivos())
    if n <= LIMITE_VIVOS:
        return None
    cand, sem_card = sugerir_estacionar(status, agentes)
    sobra = n - LIMITE_VIVOS
    nomes = [i.get("task") for i in cand[:sobra]]
    mais = f" (+{len(nomes) - 4}, ver wip)" if len(nomes) > 4 else ""  # uma linha só
    extra = f" · +{len(sem_card)} abas sem card ou concluídas" if sem_card else ""
    alvo = f": estacionar {', '.join(nomes[:4])}{mais}" if nomes else ""
    return f"🅿 {n} agentes vivos (teto {LIMITE_VIVOS}){alvo}{extra} (torre.py estacionar --task X)"


def filtrar_soltos(soltos):
    """Tira da fila o que não pede ação: bots de ~/.orca/bots, trabalhadores que um agente abriu
    (prompt "──── From:") e registros parados do Orca sem aba aberta (ficam na lista lateral, sem CLI para apagar)."""
    abertos = panes_vivos()
    def fica(a):
        if a.get("bot") or (a.get("prompt") or "").lstrip().startswith("──── From:"):
            return False
        if a["estado_orca"] == "done" and abertos and a["pane"] not in abertos and not a["pane"].startswith("structured-agent-session"):
            return False
        return True
    return [a for a in soltos if fica(a)]


def montar_fila(status, agentes):
    """Linhas da varredura por prioridade (0 = mais urgente). Fonte única para varredura e painel."""
    itens, soltos = cruzar(status, agentes)
    soltos = filtrar_soltos(soltos)
    linhas = []
    decide = [i for i in itens if i["_estado"] in ("precisa-de-mim", "travado")]
    decide.sort(key=lambda i: i["_desde"])  # mais antiga primeiro
    for i in decide:
        du = dias_uteis(i["_desde"])
        alerta = " ⏰ decidir ou pausar" if i["_estado"] == "precisa-de-mim" and du > DECISAO_VELHA else ""
        sumiu = marca_aba(i)
        alvo = i.get("bloqueio") or i.get("proximo_passo") or "-"
        linhas.append((0, f"🔴 {i.get('task')} [{i['_estado']}] {idade_txt(i['_desde'])}{alerta} · {alvo}{sumiu}"))
    for i in itens:
        if i["_estado"] is None:
            linhas.append((1, f"⚠ {i.get('task')} estado inválido: \"{(i.get('estado') or '')[:40]}\" (rode atualizar ou migrar)"))
    for i in itens:
        if i.get("bloqueia") and i["_estado"] in ("rodando", "pronto-pra-review"):
            linhas.append((2, f"🟠 {i.get('task')} [{i['_estado']}] {i.get('proximo_passo') or '-'} · espera: {i['bloqueia']}"))
    for i in itens:
        if i["_estado"] == "pronto-pra-review" and not i.get("bloqueia"):
            linhas.append((3, f"🟡 {i.get('task')} [pronto-pra-review] {i.get('proximo_passo') or '-'}"))
    for i in itens:
        if i["_estado"] == "rodando" and i["idade_min"] > STALE_MIN * 3:
            sumiu = marca_aba(i)
            linhas.append((4, f"⚪ {i.get('task')} [rodando] status {i['idade_min']}min sem atualização{sumiu}"))
    for pane, tasks in cards_por_pane(status).items():
        if len(tasks) > 1:
            linhas.append((4, f"🗂 aba com {len(tasks)} cards ativos: {', '.join(tasks)} (registrar --trocar ou pausar)"))
    aguard = [i for i in itens if i["_estado"] == "aguardando"]
    if aguard:
        g = por_pessoa(aguard)
        est = [i.get("task") for i in aguard if i.get("estacionado_em")]
        linhas.append((5, f"⏳ {len(aguard)} aguardando terceiros: " + ", ".join(f"{k} {len(v)}" for k, v in g.items())
                       + (f" · 🅿 {', '.join(est)}" if est else "")))
    vivos = [s for s in soltos if s["estado_orca"] != "done"]
    parados = [s for s in soltos if s["estado_orca"] == "done"]
    for s in vivos[:3]:
        linhas.append((6, f"❔ sem status ({s['branch']}, {s['estado_orca']}): {s['nome'] or s['prompt'] or s['ultima_msg'][:60]}"))
    if parados:
        nomes = ", ".join((s["nome"] or s["prompt"][:30]) for s in parados[:4])
        linhas.append((6, f"🧹 {len(parados)} abas paradas sem status (registrar, pausar ou fechar): {nomes}{'…' if len(parados) > 4 else ''}"))
    return itens, soltos, sorted(linhas, key=lambda x: x[0])


def linha_wip(status):
    cont, estouro, decisoes = wip(status)
    velhas = sum(1 for s in status if s["_estado"] == "precisa-de-mim" and dias_uteis(s["_desde"]) > DECISAO_VELHA)
    w = " · ".join(f"{k} {len(v)}/{LIMITE.get(k)}" for k, v in cont.items())
    txt = f"WIP (rodando): {w} · decisões {len(decisoes)}" + (f" ({velhas} há >{DECISAO_VELHA}d úteis)" if velhas else "")
    if estouro:
        txt += " ⚠️ estourado: " + ", ".join(f"{k}={'/'.join(map(str, v))}" for k, v in estouro.items())
    return txt


def cmd_varredura(a):
    status = ler_status()
    agentes, erro = ler_orca(a.fixture)
    _, _, fila = montar_fila(status, agentes)
    teto = linha_teto(status, agentes)
    rodape = ([teto] if teto else []) + [linha_wip(status)] + ([f"(aviso: {erro})"] if erro else [])
    cabeca = [f"Precisa de mim ({agora():%d/%m %H:%M})"]
    vaga = 15 - len(cabeca) - len(rodape)
    corpo = [t for _, t in fila]
    if len(corpo) > vaga:
        corpo = corpo[:vaga - 1] + [f"… +{len(corpo) - vaga + 1} itens (torre.py painel ou coletar)"]
    print("\n".join(cabeca + corpo + rodape))


def limpo(i):
    return {k: v for k, v in i.items() if not k.startswith("_") and k != "arquivo"}


def cmd_coletar(a):
    status = ler_status()
    agentes, erro = ler_orca(a.fixture)
    itens, soltos = cruzar(status, agentes)
    cont, estouro, decisoes = wip(status)
    cand, _ = sugerir_estacionar(status, agentes)
    out = {"agora": agora().isoformat(timespec="minutes"), "itens": [limpo(i) for i in itens], "sem_status": soltos,
           "wip": cont, "estouro": estouro, "decisoes": decisoes, "historico_hoje": ler_historico(), "aviso": erro,
           "agentes_vivos": len(vivos()), "teto_vivos": LIMITE_VIVOS,
           "estacionados": [s.get("task") for s in status if s.get("estacionado_em") and s["_estado"] not in INATIVOS],
           "sugestao_estacionar": [i.get("task") for i in cand]}
    if a.git_desde:
        repo = os.environ.get("TORRE_REPO", os.getcwd())
        autor = sh(["git", "config", "user.name"]).strip()
        log = sh(["git", "-C", repo, "log", "--all", f"--author={autor}",
                  f"--since={a.git_desde}", "--date=format:%m-%d %H:%M", "--pretty=%ad %h %s"])
        out["repo"] = repo
        out["commits"] = log.strip().splitlines()[:60]
    if a.prs:
        dono = ["--owner", GH_OWNER] if GH_OWNER else []
        raw = sh(["gh", "search", "prs", *dono, "--author=@me",
                  "--state", "open", "--json", "number,title,repository,updatedAt"], timeout=30)
        out["prs"] = json.loads(raw) if raw else []
    print(json.dumps(out, ensure_ascii=False, indent=1))


def cmd_registrar(a):
    os.makedirs(AGENTES, exist_ok=True)
    f = os.path.join(AGENTES, f"{a.task}.md")
    novo = not os.path.exists(f)
    atual = {} if novo else ler_card(f)
    pane = os.environ.get("ORCA_PANE_KEY", atual.get("pane", ""))
    outros = [s for s in ler_status() if pane and s.get("pane") == pane and s.get("task") != a.task
              and s["_estado"] not in INATIVOS]
    if outros and not (a.trocar or a.junto):
        print(f"Esta aba já tem card ativo: {', '.join(s['task'] for s in outros)}.\n"
              f"Assunto novo nesta aba? Rode de novo com --trocar (pausa os outros, com 'retomar em outra aba') "
              f"ou --junto (a aba carrega os dois de propósito). Nada foi gravado.")
        sys.exit(3)
    if outros and a.trocar:
        for s in outros:
            c = ler_card(s["arquivo"])
            c["proximo_passo"] = f"retomar em outra aba (esta virou {a.task} em {agora():%d/%m}); {c.get('proximo_passo', '')}".rstrip("; ")
            c["estado"], c["estado_desde"], c["atualizado_em"] = "pausado", agora().isoformat(timespec="minutes"), agora().isoformat(timespec="minutes")
            escrever_card(s["arquivo"], c)
            historico({"task": s["task"], "de": s["_estado"], "para": "pausado", "nota": f"aba reaproveitada para {a.task}"})
    tipo = norm_tipo(a.tipo) or "codigo"
    atual.update({k: v for k, v in {"task": a.task, "link": a.link, "titulo": a.titulo, "tipo": tipo,
                                    "branch": a.branch, "pane": pane}.items() if v})
    if norm_estado(atual.get("estado")) is None:
        atual["estado"] = "rodando"
    for k in ("ultimo_passo", "proximo_passo", "bloqueio", "espera_de", "bloqueia"):
        atual.setdefault(k, "")
    atual["atualizado_em"] = agora().isoformat(timespec="minutes")
    atual.setdefault("estado_desde", atual["atualizado_em"])
    escrever_card(f, atual)
    historico({"task": a.task, "de": None if novo else atual.get("estado"), "para": atual["estado"],
               "nota": "registrado" if novo else "re-registrado"})
    print(f)
    print("Atualize este card com `torre.py atualizar` (não edite à mão). Leia regras.md da torre (conduta, WIP, publicação).")
    _, estouro, _ = wip(ler_status())
    if estouro:
        print("⚠️ WIP estourado: " + "; ".join(f"{k} {len(v)}/{LIMITE[k]} ({', '.join(v)})" for k, v in estouro.items()))


def cmd_atualizar(a):
    f = os.path.join(AGENTES, f"{a.task}.md")
    if not os.path.exists(f):
        print(f"Card {a.task} não existe. Use `torre.py registrar` primeiro.")
        sys.exit(2)
    c = ler_card(f)
    antes = norm_estado(c.get("estado"))
    if a.estado is not None:
        e = norm_estado(a.estado)
        if not e:
            print(f"Estado inválido: {a.estado!r}. Use um de: {', '.join(ESTADOS)}. Nada foi gravado.")
            sys.exit(2)
        if e != antes:
            c["estado_desde"] = agora().isoformat(timespec="minutes")
        c["estado"] = e
    if a.tipo is not None:
        t = norm_tipo(a.tipo)
        if not t:
            print(f"Tipo inválido: {a.tipo!r}. Use codigo ou pesquisa. Nada foi gravado.")
            sys.exit(2)
        c["tipo"] = t
    for campo, val in (("ultimo_passo", a.ultimo), ("proximo_passo", a.proximo), ("bloqueio", a.bloqueio),
                       ("espera_de", a.espera_de), ("bloqueia", a.bloqueia), ("titulo", a.titulo),
                       ("link", a.link), ("branch", a.branch)):
        if val is not None:
            c[campo] = val.replace("\n", " ").strip()
    c["atualizado_em"] = agora().isoformat(timespec="minutes")
    c.setdefault("estado_desde", c["atualizado_em"])
    escrever_card(f, c)
    if (a.estado is not None and c["estado"] != antes) or a.ultimo:
        historico({"task": a.task, "de": antes, "para": c["estado"], "nota": a.ultimo or ""})
    print(f"{a.task}: {c['estado']} ({c.get('atualizado_em')})")


def cmd_wip(a):
    status = ler_status()
    cont, estouro, decisoes = wip(status)
    for k, v in cont.items():
        print(f"{k}: {len(v)}/{LIMITE.get(k)} {', '.join(v)}")
    print(f"decisões (precisa-de-mim, fora do WIP): {len(decisoes)} {', '.join(decisoes)}")
    agentes, erro = ler_orca(a.fixture)
    n = len(vivos())
    acima = n > LIMITE_VIVOS
    print(f"agentes vivos: {n}/{LIMITE_VIVOS}" + (f" (aviso: {erro})" if erro else ""))
    if acima:
        cand, sem_card = sugerir_estacionar(status, agentes)
        print("estacionar, nesta ordem: " + (", ".join(f"{i.get('task')} [{i['_estado']}]" for i in cand) or "nenhum card com aba parada")
              + (f"; +{len(sem_card)} abas sem card ou de card concluído (registrar ou fechar)" if sem_card else ""))
    sys.exit(1 if estouro or acima else 0)


# ---------- estacionar / retomar ----------

def _card_ou_sai(task):
    f = os.path.join(AGENTES, f"{task}.md")
    if not os.path.exists(f):
        print(f"Card {task} não existe.")
        sys.exit(2)
    return f, ler_card(f)


def cmd_estacionar(a):
    f, c = _card_ou_sai(a.task)
    if norm_estado(c.get("estado")) == "concluido":
        print(f"{a.task} está concluído: não precisa estacionar, feche a aba (orca terminal close).")
        sys.exit(4)
    if c.get("estacionado_em"):
        print(f"{a.task} já está estacionado desde {c['estacionado_em']}. Para voltar: torre.py retomar --task {a.task}")
        sys.exit(4)
    pane = c.get("pane", "")
    if pane and pane == os.environ.get("ORCA_PANE_KEY"):
        print(f"{a.task} é esta aba: estacionar fecharia a sessão que roda o comando. Rode da aba da torre.")
        sys.exit(4)
    agentes, erro = ler_orca(a.fixture)
    if erro:
        print(f"{erro}: sem o Orca não dá para conferir se o agente está trabalhando. Nada foi feito.")
        sys.exit(4)
    ag = next((x for x in agentes if x["pane"] == pane), None) if pane else None
    if ag and ag["estado_orca"] == "working":
        ferr = f", ferramenta {ag['ferramenta']}" if ag.get("ferramenta") else ""
        print(f"Recusado: o agente de {a.task} está trabalhando (Orca: working{ferr}). Espere o turno acabar ou interrompa na aba.")
        sys.exit(4)
    viva = {} if a.sessao else sessao_do_pane(pane)
    sessao = a.sessao or viva.get("sessao") or c.get("sessao", "")
    if not sessao:
        print(f"Recusado: {a.task} não tem `sessao` no card nem processo claude vivo na aba. Rode um turno qualquer "
              f"naquela aba (o Stop hook grava) ou passe --sessao <id> (o /status do Claude mostra o id).")
        sys.exit(4)
    origem = "--sessao" if a.sessao else ("processo da aba" if viva.get("sessao") else "card")
    terms = lista_terminais()
    term = next((t for t in terms if f"{t.get('tabId')}:{t.get('leafId')}" == pane), None) if pane else None
    cwd = c.get("cwd") or viva.get("cwd") or (ag or {}).get("worktree", "")
    worktree = (ag or {}).get("worktree") or c.get("worktree") or (term or {}).get("worktreePath", "") or cwd
    repo = (ag or {}).get("repo_path") or c.get("repo") or worktree
    branch = c.get("branch") or (ag or {}).get("branch", "")
    fechar = None
    if term:
        sozinho = sum(1 for t in terms if t.get("tabId") == term.get("tabId")) == 1
        fechar = ["orca", "terminal", "close", "--terminal", term["handle"]] + (["--tab"] if sozinho else []) + ["--json"]
    print(f"{a.task} [{c.get('estado')}] → estacionar")
    print(f"  sessao: {sessao} ({origem})\n  cwd: {cwd or '-'}\n  worktree: {worktree or '-'} · branch: {branch or '-'}")
    print("  fechar: " + (" ".join(fechar) if fechar else "nada (aba já fechada)"))
    if not a.aplicar:
        print("\nPrévia: nada mudou. Rode com --aplicar.")
        return
    if fechar:
        rc, out = run(fechar)
        if rc != 0:
            print(f"orca terminal close falhou (exit {rc}): {out.strip()[:300]}\nO card não foi marcado.")
            sys.exit(5)
    ts = agora().isoformat(timespec="minutes")
    c.update({"estado_anterior": c.get("estado", ""), "estacionado_em": ts, "sessao": sessao, "cwd": cwd,
              "worktree": worktree, "repo": repo, "branch": branch, "atualizado_em": ts})
    escrever_card(f, c)
    historico({"task": a.task, "de": c.get("estado"), "para": c.get("estado"), "nota": "🅿 estacionado (aba fechada)"})
    print(f"\n🅿 {a.task} estacionado. Para voltar: torre.py retomar --task {a.task} --aplicar")


def _ajuda_recriar(c):
    branch, repo, wt = c.get("branch", ""), c.get("repo") or REPO_PADRAO or "<repo>", c.get("worktree") or c.get("cwd")
    print(f"O cwd {c.get('cwd')} não existe mais (worktree apagada?). Nada foi aberto.")
    if not branch:
        print("O card não tem branch: descubra a branch e recrie a worktree antes de retomar.")
        return
    print("Para recriar (não rodei; pode levar minutos):")
    print(f"  git -C {repo} fetch origin {branch}")
    print(f"  git -C {repo} worktree add {wt} {branch}")
    print(f"  depois {SETUP_REPO} e rode retomar de novo")
    if os.path.exists(PRS_SEM_WORKTREE):
        for l in open(PRS_SEM_WORKTREE, encoding="utf-8"):
            if f"`{branch}`" in l or f" {branch} " in l:
                print(f"Em {PRS_SEM_WORKTREE}:\n  {l.strip()[:300]}")


def cmd_retomar(a):
    f, c = _card_ou_sai(a.task)
    if not c.get("estacionado_em"):
        print(f"{a.task} não está estacionado. Para ir à aba: torre.py painel (botão ir pra aba).")
        sys.exit(4)
    sessao, cwd = c.get("sessao", ""), c.get("cwd", "")
    if not sessao or not cwd:
        print(f"{a.task} estacionado sem sessao ou cwd no card. Nada foi aberto.")
        sys.exit(4)
    if not os.path.isdir(cwd):
        _ajuda_recriar(c)
        sys.exit(4)
    wt = c.get("worktree") if c.get("worktree") and os.path.isdir(c["worktree"]) else cwd
    comando = f"cd {shlex.quote(cwd)} && claude --resume {shlex.quote(sessao)}"
    criar = ["orca", "terminal", "create", "--worktree", f"path:{wt}", "--title", a.task, "--command", comando,
             *(["--shell", "git-bash"] if WINDOWS else []), "--json"]  # o comando é POSIX; o padrão no Windows pode ser PowerShell
    print(f"{a.task} [{c.get('estado')}] estacionado {c['estacionado_em']} → retomar")
    print("  " + " ".join(shlex.quote(x) for x in criar))
    if not a.aplicar:
        print("\nPrévia: nada mudou. Rode com --aplicar.")
        return
    rc, out = run(criar)
    if rc != 0:
        print(f"orca terminal create falhou (exit {rc}): {out.strip()[:300]}\nO card continua estacionado.")
        sys.exit(5)
    m = re.search(r'"handle"\s*:\s*"([^"]+)"', out)
    handle = m.group(1) if m else ""
    novo = next((f"{t.get('tabId')}:{t.get('leafId')}" for t in lista_terminais() if handle and t.get("handle") == handle), "")
    ts = agora().isoformat(timespec="minutes")
    c.update({"estacionado_em": "", "estado_anterior": "", "atualizado_em": ts})
    if novo:
        c["pane"] = novo
    escrever_card(f, c)
    historico({"task": a.task, "de": c.get("estado"), "para": c.get("estado"), "nota": "retomado de 🅿"})
    print(f"\n{a.task} retomado no terminal {handle or '?'}" + (f" (pane {novo})" if novo else
          " — não achei o pane novo: rode `torre.py registrar --task " + a.task + "` dentro da aba nova"))


_NOME = r"[A-ZÁÉÍÓÚÂÊÔÃÕ][a-záéíóúâêôãõç]+"
_NAO_NOME = {"Ryan", "QA", "CI", "PR", "Ver", "Esperar", "Merge", "Build", "Retorno", "Nenhum", "Remedir", "Release"}


def chutar_espera_de(texto):
    nomes = []
    m = re.match(rf"^({_NOME})(?:\s+e\s+({_NOME}))?\s*[:(,]", texto or "")
    if m:
        nomes += [n for n in m.groups() if n]
    for m in re.finditer(rf"\(({_NOME})(?:/({_NOME}))?\)", texto or ""):
        nomes += [n for n in m.groups() if n]
    for m in re.finditer(rf"\b(?:do|da|o|a)\s+({_NOME})\b", texto or ""):
        nomes.append(m.group(1))
    out = []
    for n in nomes:
        if n not in _NAO_NOME and n not in out:
            out.append(n)
    return ", ".join(out)


def cmd_migrar(a):
    mudancas = so_desde = 0
    for s in ler_status():
        c, plano = ler_card(s["arquivo"]), []
        e_raw, e = c.get("estado", ""), norm_estado(c.get("estado"))
        if e is None:
            plano.append(("estado", e_raw, "aguardando", "chute: texto livre vai para o início do ultimo_passo"))
        elif e != e_raw:
            plano.append(("estado", e_raw, e, ""))
        t_raw, t = c.get("tipo", ""), norm_tipo(c.get("tipo"))
        if t != t_raw:
            plano.append(("tipo", t_raw, t or "codigo", "" if t else "chute"))
        if not c.get("estado_desde"):
            plano.append(("estado_desde", "", c.get("atualizado_em") or s["_desde"].isoformat(timespec="minutes"), "do atualizado_em"))
        estado_final = (plano[0][2] if plano and plano[0][0] == "estado" else e)
        if estado_final == "aguardando" and not c.get("espera_de"):
            chute = chutar_espera_de(c.get("bloqueio", ""))
            if chute:
                plano.append(("espera_de", "", chute, "chute pelo bloqueio"))
        if not plano:
            continue
        mudancas += 1
        visiveis = [x for x in plano if x[0] != "estado_desde"]
        so_desde += 0 if visiveis else 1
        if visiveis:
            print(f"{s['task']}:")
        for campo, de, para, nota in visiveis:
            print(f"  {campo}: {de!r} → {para!r}" + (f"  ({nota})" if nota else ""))
        if a.aplicar:
            for campo, de, para, nota in plano:
                if campo == "estado" and nota.startswith("chute"):
                    c["ultimo_passo"] = f"{de}; {c.get('ultimo_passo', '')}".strip("; ")
                c[campo] = para
            escrever_card(s["arquivo"], c)
    print(f"\n{mudancas} cards {'migrados' if a.aplicar else 'mudariam (prévia; rode com --aplicar)'}; "
          f"{so_desde} deles só ganham estado_desde (copiado do atualizado_em)")


def cmd_arquivar(a):
    os.makedirs(ARQUIVO, exist_ok=True) if a.aplicar else None
    alvo = [s for s in ler_status() if s["_estado"] == "concluido" and dias_uteis(s["_desde"]) >= a.dias]
    for s in alvo:
        print(f"{s['task']} (concluído {idade_txt(s['_desde'])})")
        if a.aplicar:
            shutil.move(s["arquivo"], os.path.join(ARQUIVO, os.path.basename(s["arquivo"])))
    print(f"\n{len(alvo)} cards {'arquivados em ' + ARQUIVO if a.aplicar else 'seriam arquivados (prévia; rode com --aplicar)'}")


# ---------- painel ----------

def dados_painel(fixture=None):
    status = ler_status()
    agentes, erro = ler_orca(fixture)
    itens, soltos, fila = montar_fila(status, agentes)
    handles = ler_terminais()
    cont, estouro, decisoes = wip(status)

    def card(i):
        o = i.get("orca") or {}
        h = handles.get(i.get("pane") or "")
        link = i.get("link") or ""
        return {"task": i.get("task"), "titulo": i.get("titulo", ""), "estado": i["_estado"] or f"inválido: {i.get('estado', '')}",
                "tipo": i["_tipo"], "idade": idade_txt(i["_desde"]), "dias_uteis": dias_uteis(i["_desde"]),
                "desde": i["_desde"].isoformat(timespec="minutes"), "handle": h or "", "aba_nome": o.get("nome", ""),
                "bloqueio": i.get("bloqueio", ""), "proximo": i.get("proximo_passo", ""), "ultimo": i.get("ultimo_passo", ""),
                "espera_de": i.get("espera_de", ""), "bloqueia": i.get("bloqueia", ""),
                "link": link if link.startswith("https://") else "", "pr_url": o.get("pr_url", ""), "checks": o.get("checks"),
                "aba_viva": i["_aba"], "estado_orca": o.get("estado_orca"), "modo": o.get("modo", ""),
                "ferramenta": o.get("ferramenta", ""), "fala": o.get("ultima_msg", ""), "orca_desde_ms": o.get("desde_ms", 0),
                "switch": f"orca terminal switch --terminal {h}" if h else "",
                "estacionado": bool(i.get("estacionado_em")), "estacionado_em": i.get("estacionado_em", ""), "retomar": f"python3 ~/.claude/skills/torre-de-controle/scripts/torre.py retomar --task {i.get('task')} --aplicar"}

    ordem = {e: n for n, e in enumerate(["precisa-de-mim", "travado", "pronto-pra-review", "rodando", "aguardando", None])}
    ativos = [i for i in itens if i["_estado"] not in INATIVOS]
    ativos.sort(key=lambda i: (ordem.get(i["_estado"], 9), i["_desde"]))
    por_pane = {}
    for i in itens:
        if i.get("pane") and i["_estado"] not in INATIVOS:
            por_pane.setdefault(i["pane"], []).append(i.get("task"))
    abas = [{"nome": a["nome"] or a["prompt"][:40], "estado_orca": a["estado_orca"], "branch": a["branch"],
             "modo": a["modo"], "ferramenta": a["ferramenta"], "fala": a["ultima_msg"], "desde_ms": a["desde_ms"],
             "handle": handles.get(a["pane"], ""),
             "cards": por_pane.get(a["pane"], []), "switch": f"orca terminal switch --terminal {handles[a['pane']]}" if a["pane"] in handles else ""}
            for a in sorted(agentes, key=lambda a: -a["atualizado_ms"])]
    cand, _ = sugerir_estacionar(status, agentes)
    auto = []
    try:
        auto = json.loads(sh(["orca", "automations", "list", "--json"]) or "{}").get("result", {}).get("automations", [])
    except Exception:
        pass
    return {"gerado": agora().isoformat(timespec="minutes"), "wip": cont, "limite": LIMITE, "estouro": estouro,
            "decisoes": decisoes, "linha_wip": linha_wip(status), "linha_teto": linha_teto(status, agentes) or "",
            "agentes_vivos": len(vivos()), "teto_vivos": LIMITE_VIVOS, "sugestao_estacionar": [i.get("task") for i in cand],
            "fila": [t for _, t in fila],
            "cards": [card(i) for i in ativos],
            "aguardando_por_pessoa": por_pessoa([i for i in itens if i["_estado"] == "aguardando"]),
            "abas": abas, "historico_hoje": ler_historico(), "conversa": ler_conversa(),
            "automacoes": [{"nome": x.get("name"), "agenda": x.get("schedule"), "ligada": x.get("enabled")} for x in auto],
            "aviso": erro}


_CSS = """
body{font:13px/1.45 -apple-system,system-ui,sans-serif;margin:16px;color:#1d1d1f;background:#fafafa}
h1{font-size:15px;margin:0 0 4px}h2{font-size:13px;margin:18px 0 6px;color:#444;text-transform:uppercase;letter-spacing:.04em}
.meta{color:#666}.warn{color:#b3261e;font-weight:600}
table{border-collapse:collapse;width:100%;background:#fff}td,th{border-bottom:1px solid #eee;padding:5px 6px;text-align:left;vertical-align:top}
th{font-weight:600;color:#555;font-size:12px}.tag{display:inline-block;padding:0 6px;border-radius:9px;font-size:11px;background:#eee}
.precisa-de-mim,.travado{background:#fde2e1}.pronto-pra-review{background:#fff3c4}.rodando{background:#dff3e4}.aguardando{background:#e6eefc}
.velho{color:#b3261e;font-weight:600}.fechada{color:#999}button{font-size:11px;cursor:pointer}a{color:#0a58ca}
code{font-size:11px;background:#f1f1f1;padding:1px 3px}
@media (prefers-color-scheme:dark){body{background:#1e1e1e;color:#ddd}table{background:#252526}td,th{border-color:#333}
.tag{background:#333}.precisa-de-mim,.travado{background:#5a2422}.pronto-pra-review{background:#4d4214}.rodando{background:#1f4029}
.aguardando{background:#22324d}code{background:#333}a{color:#6ea8fe}.meta{color:#999}}
"""
_JS = """function cp(b){navigator.clipboard.writeText(b.dataset.c).then(()=>{b.textContent='copiado'},()=>{prompt('Copie:',b.dataset.c)})}"""


def html_painel(d):
    e = lambda s: html.escape(str(s or ""))

    def botao(cmd):
        return f'<button data-c="{e(cmd)}" onclick="cp(this)" title="{e(cmd)}">ir pra aba</button>' if cmd else '<span class="fechada">aba fechada</span>'

    def botao_retomar(c):
        return f'🅿 <button data-c="{e(c["retomar"])}" onclick="cp(this)" title="{e(c["retomar"])}">retomar</button>'

    linhas = []
    for c in d["cards"]:
        velho = c["estado"] == "precisa-de-mim" and c["dias_uteis"] > DECISAO_VELHA
        links = " ".join(x for x in [f'<a href="{e(c["link"])}">task</a>' if c["link"] else "",
                                     f'<a href="{e(c["pr_url"])}">PR</a>' if c["pr_url"] else ""] if x)
        oque = c["bloqueio"] or c["proximo"]
        linhas.append(f'<tr><td><b>{e(c["task"])}</b><br><span class="meta">{e(c["titulo"])}</span></td>'
                      f'<td><span class="tag {e(c["estado"])}">{e(c["estado"])}</span><br><span class="{"velho" if velho else "meta"}">{e(c["idade"])}</span></td>'
                      f'<td>{e(oque)}{"<br><span class=meta>espera: " + e(c["espera_de"]) + "</span>" if c["espera_de"] else ""}'
                      f'{"<br><span class=meta>bloqueia: " + e(c["bloqueia"]) + "</span>" if c["bloqueia"] else ""}</td>'
                      f'<td>{botao_retomar(c) if c["estacionado"] else botao(c["switch"])} {links}</td></tr>')
    abas = "".join(f'<tr><td>{e(a["nome"])}</td><td><span class="tag">{e(a["estado_orca"])}</span></td>'
                   f'<td>{e(", ".join(a["cards"])) or "<span class=warn>sem card</span>"}'
                   f'{" <span class=warn>⚠ " + str(len(a["cards"])) + " cards</span>" if len(a["cards"]) > 1 else ""}</td>'
                   f'<td>{botao(a["switch"])}</td></tr>' for a in d["abas"])
    hist = "".join(f'<li><span class="meta">{e(h["ts"][11:16])}</span> <b>{e(h["task"])}</b> {e(h.get("de") or "novo")} → {e(h.get("para"))} '
                   f'<span class="meta">{e(h.get("nota", ""))}</span></li>' for h in reversed(d["historico_hoje"])) or "<li class=meta>nada registrado hoje</li>"
    pessoas = " · ".join(f'<b>{e(k)}</b> {len(v)} <span class="meta">({e(", ".join(v))})</span>' for k, v in d["aguardando_por_pessoa"].items()) or "ninguém"
    auto = ", ".join(f'{e(x["nome"])} ({e(x["agenda"])}{", desligada" if x["ligada"] is False else ""})' for x in d["automacoes"]) or "nenhuma"
    aviso = f'<p class="warn">{e(d["aviso"])}</p>' if d["aviso"] else ""
    return f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><title>Torre</title><style>{_CSS}</style><script>{_JS}</script></head><body>
<h1>Torre · <span class="meta">gerado {e(d["gerado"][8:10])}/{e(d["gerado"][5:7])} {e(d["gerado"][11:16])} (regenera em /varredura, /manha, /fim-do-dia ou torre.py painel)</span></h1>
<p class="{"warn" if d["estouro"] else "meta"}">{e(d["linha_wip"])}</p>{f'<p class="warn">{e(d["linha_teto"])}</p>' if d.get("linha_teto") else ""}{aviso}
<h2>Cards ativos</h2><table><tr><th>Task</th><th>Estado</th><th>O que falta</th><th></th></tr>{"".join(linhas)}</table>
<h2>Aguardando terceiros, por pessoa</h2><p>{pessoas}</p>
<h2>Abas do Orca</h2><table><tr><th>Aba</th><th>Orca</th><th>Cards</th><th></th></tr>{abas}</table>
<h2>Hoje</h2><ul>{hist}</ul>
<h2>Automações do Orca</h2><p>{auto}</p>
</body></html>"""


def cmd_painel(a):
    d = dados_painel(a.fixture)
    pj, ph = os.path.join(TORRE, "painel.json"), os.path.join(TORRE, "painel.html")
    with open(pj, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    with open(ph, "w", encoding="utf-8") as fh:
        fh.write(html_painel(d))
    print(ph)
    if a.abrir:
        url = pathlib.Path(ph).resolve().as_uri()
        abas = json.loads(sh(["orca", "tab", "list", "--json"]) or "{}")
        pagina = None
        for t in (abas.get("result") or {}).get("tabs", []):
            if (t.get("url") or "").startswith(url):
                pagina = t.get("browserPageId")
        if pagina:
            sh(["orca", "reload", "--page", pagina, "--json"])
            print(f"recarregado na aba do Orca ({pagina})")
        elif sh(["orca", "tab", "create", "--url", url, "--focus", "--json"]):
            print("aberto numa aba do navegador do Orca")
        else:
            os.startfile(ph) if WINDOWS else subprocess.run(["open", ph])
            print("Orca não abriu; aberto no navegador padrão")


def main():
    for s in (sys.stdout, sys.stderr):  # console do Windows é cp1252 e quebra nos emojis
        s.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="cmd", required=True)
    v = sp.add_parser("varredura"); v.add_argument("--fixture"); v.set_defaults(fn=cmd_varredura)
    c = sp.add_parser("coletar"); c.add_argument("--fixture"); c.add_argument("--git-desde"); c.add_argument("--prs", action="store_true"); c.set_defaults(fn=cmd_coletar)
    r = sp.add_parser("registrar"); r.add_argument("--task", required=True); r.add_argument("--titulo", default="")
    r.add_argument("--tipo", default="codigo"); r.add_argument("--link", default=""); r.add_argument("--branch", default="")
    g = r.add_mutually_exclusive_group(); g.add_argument("--trocar", action="store_true"); g.add_argument("--junto", action="store_true")
    r.set_defaults(fn=cmd_registrar)
    u = sp.add_parser("atualizar"); u.add_argument("--task", required=True)
    for o in ("--estado", "--tipo", "--ultimo", "--proximo", "--bloqueio", "--espera-de", "--bloqueia", "--titulo", "--link", "--branch"):
        u.add_argument(o)
    u.set_defaults(fn=cmd_atualizar)
    w = sp.add_parser("wip"); w.add_argument("--fixture"); w.set_defaults(fn=cmd_wip)
    es = sp.add_parser("estacionar"); es.add_argument("--task", required=True); es.add_argument("--sessao")
    es.add_argument("--fixture"); es.add_argument("--aplicar", action="store_true"); es.set_defaults(fn=cmd_estacionar)
    rt = sp.add_parser("retomar"); rt.add_argument("--task", required=True); rt.add_argument("--aplicar", action="store_true")
    rt.set_defaults(fn=cmd_retomar)
    m = sp.add_parser("migrar"); m.add_argument("--aplicar", action="store_true"); m.set_defaults(fn=cmd_migrar)
    ar = sp.add_parser("arquivar"); ar.add_argument("--aplicar", action="store_true"); ar.add_argument("--dias", type=int, default=2); ar.set_defaults(fn=cmd_arquivar)
    cv = sp.add_parser("conversa"); cv.add_argument("--texto", required=True); cv.add_argument("--task")
    cv.add_argument("--de", choices=["torre", "ryan"], default="torre")
    cv.add_argument("--para", choices=["torre", "agente"]); cv.set_defaults(fn=cmd_conversa)
    pa = sp.add_parser("painel"); pa.add_argument("--fixture"); pa.add_argument("--abrir", action="store_true"); pa.set_defaults(fn=cmd_painel)
    a = p.parse_args(); a.fn(a)


if __name__ == "__main__":
    main()
