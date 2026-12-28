"""Testes de estacionar/retomar, teto de agentes vivos e sessao no Stop hook.

Rodar: cd ~/.claude/skills/torre-de-controle/scripts/tests && nice -n 19 python3 -m unittest -v test_torre_estacionar
Nada toca o Orca de verdade: um `orca` falso no PATH responde com fixtures e anota as chamadas.
"""
import io, json, os, shlex, subprocess, sys, tempfile, textwrap, time, unittest


def open(f, mode="r"):  # UTF-8 e LF em qualquer sistema
    return io.open(f, mode, encoding="utf-8", newline="\n" if "w" in mode else None)


AQUI = os.path.dirname(os.path.abspath(__file__))
TORRE = os.path.join(os.path.dirname(AQUI), "torre.py")
HOOK = os.path.join(os.path.dirname(AQUI), "stop-hook.sh")
BOTS = os.path.expanduser("~/.orca/bots")

FAKE_ORCA = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    d = os.environ["FAKE_ORCA_DIR"]
    with open(os.path.join(d, "calls.log"), "a") as fh:
        fh.write(json.dumps(sys.argv[1:]) + "\\n")
    cmd = " ".join(sys.argv[1:3])
    if os.environ.get("FAKE_ORCA_FAIL") and cmd in ("terminal close", "terminal create"):
        print("boom"); sys.exit(3)
    arq = {"worktree ps": "ps.json", "terminal list": "terminals.json", "terminal create": "create.json"}.get(cmd)
    print(open(os.path.join(d, arq)).read() if arq and os.path.exists(os.path.join(d, arq)) else "{}")
""")

def ler(f):
    with open(f) as fh:
        return fh.read()


PANE_A = "tabA:leafA"    # agente parado, sozinho na aba
PANE_B = "tabB:leafB"    # agente trabalhando
PANE_C = "tabC:leafC1"   # aba com 2 terminais
EU = "tabEu:leafEu"


def card(**kw):
    base = {"task": "T", "titulo": "x", "tipo": "pesquisa", "estado": "aguardando", "estado_desde": "2026-12-10T10:00-03:00",
            "branch": "", "pane": "", "ultimo_passo": "", "proximo_passo": "p", "bloqueio": "b", "espera_de": "",
            "bloqueia": "", "atualizado_em": "2026-12-18T10:00-03:00"}
    base.update(kw)
    return "".join(f"{k}: {v}\n" for k, v in base.items())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="torre-test-")
        self.dir = os.path.join(self.tmp, "torre")
        self.ag = os.path.join(self.dir, "agentes")
        os.makedirs(self.ag)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        self.fake = os.path.join(self.tmp, "orca")
        os.makedirs(self.fake)
        with open(os.path.join(self.bin, "orca"), "w") as fh:
            fh.write(FAKE_ORCA)
        os.chmod(os.path.join(self.bin, "orca"), 0o755)
        with open(os.path.join(self.bin, "orca.cmd"), "w") as fh:  # Windows não executa shebang
            fh.write(f'@"{sys.executable}" "%~dp0orca" %*\n')
        self.wt = os.path.join(self.tmp, "wt")
        os.makedirs(self.wt)
        self.ps([("w", PANE_A, "done"), ("w", PANE_B, "working"), ("w", PANE_C, "done")])
        self.terms([(PANE_A, "term_a"), (PANE_B, "term_b"), (PANE_C, "term_c1"), ("tabC:leafC2", "term_c2")])
        self.procs(3)

    def ps(self, agentes, bots=0):
        wts = [{"repoId": "r1", "path": self.wt, "isMainWorktree": True, "branch": "refs/heads/main", "repo": "app",
                "agents": [{"paneKey": p, "state": s, "conversationName": p} for _, p, s in agentes]}]
        if bots:
            wts.append({"repoId": "bot", "path": os.path.join(BOTS, "bot-exemplo"), "agents": [{"paneKey": "bot:1", "state": "done"}]})
        self._json("ps.json", {"result": {"worktrees": wts}})

    def terms(self, pares):
        self._json("terminals.json", {"result": {"terminals": [
            {"handle": h, "tabId": p.split(":")[0], "leafId": p.split(":")[1], "worktreePath": self.wt} for p, h in pares]}})

    def procs(self, n, bots=0):
        lista = [{"pid": str(100 + i), "cwd": self.wt} for i in range(n)]
        lista += [{"pid": str(900 + i), "cwd": os.path.join(BOTS, "bot-exemplo")} for i in range(bots)]
        self._json("procs.json", lista)

    def _json(self, nome, obj):
        with open(os.path.join(self.fake, nome), "w") as fh:
            json.dump(obj, fh)

    def escreve(self, task, **kw):
        f = os.path.join(self.ag, f"{task}.md")
        with open(f, "w") as fh:
            fh.write(card(task=task, **kw))
        return f

    def le(self, task):
        out = {}
        for l in ler(os.path.join(self.ag, f"{task}.md")).splitlines():
            k, _, v = l.rstrip("\n").partition(": ")
            out[k.rstrip(":")] = v
        return out

    def env(self, **kw):
        e = dict(os.environ, TORRE_DIR=self.dir, FAKE_ORCA_DIR=self.fake, PATH=self.bin + os.pathsep + os.environ["PATH"],
                 ORCA_PANE_KEY=EU, TORRE_FIXTURE_PROCS=os.path.join(self.fake, "procs.json"),
                 TORRE_FIXTURE_SESSOES=os.path.join(self.fake, "sessoes.json"))
        e.pop("TORRE_FIXTURE_TERMINAIS", None)
        e.update(kw)
        return e

    def torre(self, *args, **kw):
        return subprocess.run([sys.executable, TORRE, *args], capture_output=True, text=True, encoding="utf-8", env=self.env(**kw), timeout=30)

    def chamadas(self):
        f = os.path.join(self.fake, "calls.log")
        return [json.loads(l) for l in ler(f).splitlines()] if os.path.exists(f) else []

    def mudancas(self):
        return [c for c in self.chamadas() if c[:2] in (["terminal", "close"], ["terminal", "create"])]


class HookTest(Base):
    def hook(self, payload, pane=PANE_A, **kw):
        e = self.env(ORCA_PANE_KEY=pane, **kw)
        return subprocess.run(["sh", HOOK], input=payload, capture_output=True, text=True, encoding="utf-8", env=e, timeout=10)

    def payload(self, sid="11111111-aaaa", cwd=None, ativo=False):
        return json.dumps({"session_id": sid, "cwd": cwd or self.wt, "stop_hook_active": ativo,
                           "transcript_path": "/x/y.jsonl", "hook_event_name": "Stop"})

    def test_grava_sessao_e_cwd_no_card_ativo_do_pane(self):
        self.escreve("A", pane=PANE_A)
        self.escreve("P", pane=PANE_A, estado="pausado")
        self.escreve("O", pane="outra:aba")
        self.hook(self.payload())
        self.assertEqual(self.le("A")["sessao"], "11111111-aaaa")
        self.assertEqual(self.le("A")["cwd"], self.wt)
        self.assertNotIn("sessao", self.le("P"))
        self.assertNotIn("sessao", self.le("O"))

    def test_mantem_mtime_ao_gravar(self):
        f = self.escreve("A", pane=PANE_A)
        velho = time.time() - 300
        os.utime(f, (velho, velho))
        self.hook(self.payload())
        self.assertIn("sessao", self.le("A"))
        self.assertAlmostEqual(os.path.getmtime(f), velho, delta=1)

    def test_nao_reescreve_quando_igual(self):
        f = self.escreve("A", pane=PANE_A)
        self.hook(self.payload())
        ino = os.stat(f).st_ino
        self.hook(self.payload())
        self.assertEqual(os.stat(f).st_ino, ino)
        self.assertEqual(ler(f).count("sessao:"), 1)

    def test_troca_sessao_quando_muda(self):
        self.escreve("A", pane=PANE_A)
        self.hook(self.payload(sid="aaa-1"))
        self.hook(self.payload(sid="bbb-2"))
        self.assertEqual(self.le("A")["sessao"], "bbb-2")
        self.assertEqual(ler(os.path.join(self.ag, "A.md")).count("sessao:"), 1)

    def test_continua_cobrando_status_velho(self):
        f = self.escreve("A", pane=PANE_A)
        velho = time.time() - 25 * 60
        os.utime(f, (velho, velho))
        r = self.hook(self.payload())
        self.assertIn('"decision":"block"', r.stdout)
        self.assertIn("A (25 min)", r.stdout)

    def test_nao_cobra_status_novo(self):
        self.escreve("A", pane=PANE_A)
        r = self.hook(self.payload())
        self.assertEqual(r.stdout, "")

    def test_stop_hook_active_grava_mas_nao_cobra(self):
        f = self.escreve("A", pane=PANE_A)
        velho = time.time() - 25 * 60
        os.utime(f, (velho, velho))
        r = self.hook(self.payload(ativo=True))
        self.assertEqual(r.stdout, "")
        self.assertEqual(self.le("A")["sessao"], "11111111-aaaa")

    def test_sem_pane_nao_faz_nada(self):
        f = self.escreve("A", pane=PANE_A)
        e = self.env(); e.pop("ORCA_PANE_KEY")
        r = subprocess.run(["sh", HOOK], input=self.payload(), capture_output=True, text=True, encoding="utf-8", env=e)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertNotIn("sessao", ler(f))


class EstacionarTest(Base):
    def test_previa_nao_muda_nada(self):
        f = self.escreve("A", pane=PANE_A, sessao="s-1", cwd=self.wt)
        antes = ler(f)
        r = self.torre("estacionar", "--task", "A")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Prévia", r.stdout)
        self.assertIn("orca terminal close --terminal term_a --tab", r.stdout)
        self.assertEqual(ler(f), antes)
        self.assertEqual(self.mudancas(), [])

    def test_recusa_agente_trabalhando(self):
        self.escreve("B", pane=PANE_B, sessao="s-1")
        r = self.torre("estacionar", "--task", "B", "--aplicar")
        self.assertEqual(r.returncode, 4)
        self.assertIn("trabalhando", r.stdout)
        self.assertEqual(self.mudancas(), [])
        self.assertNotIn("estacionado_em", ler(os.path.join(self.ag, "B.md")).replace("estacionado_em: \n", ""))

    def test_recusa_sem_sessao(self):
        self.escreve("A", pane=PANE_A)
        r = self.torre("estacionar", "--task", "A", "--aplicar")
        self.assertEqual(r.returncode, 4)
        self.assertIn("--sessao", r.stdout)
        self.assertEqual(self.mudancas(), [])

    def test_sem_sessao_no_card_usa_a_do_processo_da_aba(self):
        self.escreve("A", pane=PANE_A, estado="aguardando")
        with open(os.path.join(self.fake, "sessoes.json"), "w") as fh:
            json.dump({PANE_A: {"sessao": "viva-1", "cwd": self.wt}}, fh)
        r = self.torre("estacionar", "--task", "A", "--aplicar")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("processo da aba", r.stdout)
        c = self.le("A")
        self.assertEqual(c["sessao"], "viva-1")
        self.assertEqual(c["cwd"], self.wt)
        self.assertEqual(len(self.mudancas()), 1)

    def test_sessao_do_processo_vence_a_velha_do_card(self):
        self.escreve("A", pane=PANE_A, sessao="velha", cwd=self.wt)
        with open(os.path.join(self.fake, "sessoes.json"), "w") as fh:
            json.dump({PANE_A: {"sessao": "nova", "cwd": self.wt}}, fh)
        r = self.torre("estacionar", "--task", "A", "--aplicar")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.le("A")["sessao"], "nova")

    def test_recusa_a_propria_aba(self):
        self.escreve("A", pane=EU, sessao="s-1")
        r = self.torre("estacionar", "--task", "A", "--aplicar")
        self.assertEqual(r.returncode, 4)
        self.assertIn("é esta aba", r.stdout)
        self.assertEqual(self.mudancas(), [])

    def test_aplicar_grava_card_e_fecha_a_aba(self):
        self.escreve("A", pane=PANE_A, sessao="s-1", cwd=self.wt, estado="precisa-de-mim", branch="feat/X")
        r = self.torre("estacionar", "--task", "A", "--aplicar")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.mudancas(), [["terminal", "close", "--terminal", "term_a", "--tab", "--json"]])
        c = self.le("A")
        self.assertEqual(c["estado"], "precisa-de-mim")
        self.assertEqual(c["estado_anterior"], "precisa-de-mim")
        self.assertTrue(c["estacionado_em"])
        self.assertEqual((c["sessao"], c["cwd"], c["worktree"], c["repo"]), ("s-1", self.wt, self.wt, self.wt))
        hist = os.listdir(os.path.join(self.dir, "historico"))
        self.assertTrue(any("estacionado" in ler(os.path.join(self.dir, "historico", h)) for h in hist))

    def test_aba_com_dois_terminais_fecha_so_o_terminal(self):
        self.escreve("C", pane=PANE_C, sessao="s-1", cwd=self.wt)
        r = self.torre("estacionar", "--task", "C", "--aplicar")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.mudancas(), [["terminal", "close", "--terminal", "term_c1", "--json"]])

    def test_falha_do_orca_nao_marca_o_card(self):
        self.escreve("A", pane=PANE_A, sessao="s-1", cwd=self.wt)
        r = self.torre("estacionar", "--task", "A", "--aplicar", FAKE_ORCA_FAIL="1")
        self.assertEqual(r.returncode, 5)
        self.assertFalse(self.le("A").get("estacionado_em"))

    def test_varredura_marca_estacionado_na_fila(self):
        self.escreve("A", pane="sumiu:x", estado="precisa-de-mim", estacionado_em="2026-12-18T11:00-03:00", sessao="s")
        self.escreve("G", pane="sumiu:y", estado="aguardando", espera_de="Fulana", estacionado_em="2026-12-18T11:00-03:00")
        self.escreve("F", pane="sumiu:z", estado="precisa-de-mim")
        out = self.torre("varredura").stdout
        linha_a = next(l for l in out.splitlines() if l.startswith("🔴 A "))
        self.assertIn("🅿 estacionado", linha_a)
        self.assertNotIn("aba fechada", linha_a)
        self.assertIn("aba fechada", next(l for l in out.splitlines() if l.startswith("🔴 F ")))
        self.assertIn("⏳ 1 aguardando terceiros: Fulana 1 · 🅿 G", out)


    def test_aba_fechada_segue_o_terminal_quando_o_ps_omite_o_agente(self):
        self.ps([])
        self._json("terminals.json", {"result": {"terminals": [
            {"handle": "h1", "tabId": "viva", "leafId": "l", "verdict": "live"},
            {"handle": "h2", "tabId": "morta", "leafId": "l", "verdict": "exited"}]}})
        self.escreve("V", pane="viva:l", estado="precisa-de-mim")
        self.escreve("M", pane="morta:l", estado="precisa-de-mim")
        out = self.torre("varredura").stdout.splitlines()
        self.assertNotIn("aba fechada", next(l for l in out if l.startswith("🔴 V ")))
        self.assertIn("aba fechada", next(l for l in out if l.startswith("🔴 M ")))


class RetomarTest(Base):
    def estacionado(self, **kw):
        base = dict(pane=PANE_A, sessao="sess-9", cwd=self.wt, worktree=self.wt, repo=self.wt, branch="feat/X",
                    estacionado_em="2026-12-18T11:00-03:00", estado_anterior="aguardando")
        base.update(kw)
        return self.escreve("A", **base)

    def test_previa_nao_abre_aba(self):
        self.estacionado()
        r = self.torre("retomar", "--task", "A")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("claude --resume sess-9", r.stdout)
        self.assertEqual(self.mudancas(), [])
        self.assertTrue(self.le("A")["estacionado_em"])

    def test_aplicar_abre_terminal_e_atualiza_pane(self):
        self.estacionado()
        self._json("create.json", {"result": {"terminal": {"handle": "term_novo"}}})
        self.terms([("tabN:leafN", "term_novo")])
        r = self.torre("retomar", "--task", "A", "--aplicar")
        self.assertEqual(r.returncode, 0, r.stdout)
        cria = self.mudancas()
        self.assertEqual(len(cria), 1)
        self.assertEqual(cria[0][:4], ["terminal", "create", "--worktree", f"path:{self.wt}"])
        self.assertEqual(cria[0][cria[0].index("--command") + 1], f"cd {shlex.quote(self.wt)} && claude --resume sess-9")
        self.assertEqual(cria[0][cria[0].index("--title") + 1], "A")
        c = self.le("A")
        self.assertEqual((c["pane"], c["estacionado_em"], c["estado"]), ("tabN:leafN", "", "aguardando"))

    def test_cwd_sumiu_mostra_como_recriar_e_nao_abre(self):
        sumiu = os.path.join(self.tmp, "apagada")
        self.estacionado(cwd=sumiu, worktree=sumiu, branch="fix/PROJ-1")
        with open(os.path.join(self.dir, "prs-sem-worktree.md"), "w") as fh:
            fh.write("| #1 | fix (`fix/PROJ-1`) | main | aprovado | mergear | PROJ-1 |\n")
        r = self.torre("retomar", "--task", "A", "--aplicar")
        self.assertEqual(r.returncode, 4)
        self.assertIn(f"git -C {self.wt} worktree add {sumiu} fix/PROJ-1", r.stdout)
        self.assertIn("prs-sem-worktree.md", r.stdout)
        self.assertEqual(self.mudancas(), [])
        self.assertTrue(self.le("A")["estacionado_em"])

    def test_recusa_card_nao_estacionado(self):
        self.escreve("A", pane=PANE_A, sessao="s")
        r = self.torre("retomar", "--task", "A", "--aplicar")
        self.assertEqual(r.returncode, 4)
        self.assertEqual(self.mudancas(), [])


class TetoTest(Base):
    def cenario(self):
        # 3 abas paradas com card: aguardando antigo, precisa-de-mim antigo, rodando
        self.ps([("w", "t1:l", "done"), ("w", "t2:l", "done"), ("w", "t3:l", "done"), ("w", "t4:l", "done"), ("w", PANE_B, "working")])
        self.terms([("t1:l", "h1"), ("t2:l", "h2"), ("t3:l", "h3"), ("t4:l", "h4"), (PANE_B, "hb")])
        self.escreve("RODA", pane="t1:l", estado="rodando", estado_desde="2026-12-01T10:00-03:00", tipo="pesquisa")
        self.escreve("DECIDE", pane="t2:l", estado="precisa-de-mim", estado_desde="2026-12-05T10:00-03:00")
        self.escreve("ESPERA_NOVO", pane="t3:l", estado="aguardando", estado_desde="2026-12-17T10:00-03:00")
        self.escreve("ESPERA_VELHO", pane="t4:l", estado="aguardando", estado_desde="2026-12-02T10:00-03:00")
        self.escreve("TRABALHA", pane=PANE_B, estado="aguardando", estado_desde="2026-11-01T10:00-03:00")

    def test_le_limite_de_regras(self):
        r = subprocess.run([sys.executable, "-c", "import torre; print(torre.LIMITE_VIVOS)"], capture_output=True, text=True, encoding="utf-8",
                           cwd=os.path.dirname(TORRE))
        self.assertEqual(r.stdout.strip(), "6")

    def test_wip_acima_do_teto_sem_contar_bots(self):
        self.cenario()
        self.procs(7, bots=3)
        r = self.torre("wip")
        self.assertEqual(r.returncode, 1)
        self.assertIn("agentes vivos: 7/6", r.stdout)
        self.assertIn("estacionar, nesta ordem: ESPERA_VELHO [aguardando], ESPERA_NOVO [aguardando], DECIDE [precisa-de-mim], RODA [rodando]", r.stdout)
        self.assertNotIn("TRABALHA", r.stdout.split("estacionar, nesta ordem:")[1])

    def test_wip_no_teto_sai_zero(self):
        self.cenario()
        self.procs(6, bots=4)
        r = self.torre("wip")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("agentes vivos: 6/6", r.stdout)

    def test_varredura_uma_linha_com_n_menos_teto_sugestoes(self):
        self.cenario()
        self.procs(8)
        out = self.torre("varredura").stdout.splitlines()
        teto = [l for l in out if l.startswith("🅿")]
        self.assertEqual(teto, ["🅿 8 agentes vivos (teto 6): estacionar ESPERA_VELHO, ESPERA_NOVO (torre.py estacionar --task X)"])

    def test_varredura_sem_linha_no_teto(self):
        self.cenario()
        self.procs(6)
        self.assertFalse([l for l in self.torre("varredura").stdout.splitlines() if l.startswith("🅿")])

    def test_varredura_continua_com_15_linhas(self):
        self.cenario()
        self.procs(30)
        for i in range(25):
            self.escreve(f"D{i:02d}", pane=f"x{i}:y", estado="precisa-de-mim")
        out = self.torre("varredura").stdout.splitlines()
        self.assertLessEqual(len(out), 15)
        self.assertTrue(out[-2].startswith("🅿 30 agentes vivos"))
        self.assertEqual(len([l for l in out if l.startswith("🅿")]), 1)


@unittest.skipUnless(os.name == "nt", "só Windows")
class WindowsTest(Base):
    def setUp(self):
        super().setUp()
        sys.path.insert(0, os.path.dirname(TORRE))
        import torre
        self.mod = torre
        self.addCleanup(setattr, torre, "SESSOES_CLAUDE", torre.SESSOES_CLAUDE)
        torre.SESSOES_CLAUDE = self.fake
        self.filho = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE,
                                      env=dict(os.environ, ORCA_PANE_KEY="tabÇ:leaf"))
        self.addCleanup(self.filho.communicate, b"\n")
        time.sleep(0.5)

    def test_le_ambiente_de_outro_processo(self):
        exe, env = self.mod._processo_windows(self.filho.pid, True)
        self.assertTrue(exe.lower().endswith("python.exe"), exe)
        self.assertEqual(env.get("ORCA_PANE_KEY"), "tabÇ:leaf")

    def test_sessao_de_pid_que_nao_e_claude_nao_conta(self):
        self._json(f"{self.filho.pid}.json", {"sessionId": "s", "cwd": self.wt})
        self.assertEqual(self.mod._sessoes_windows(), [])

    def test_reconhece_claude_atualizado_em_uso(self):
        for exe, ok in (("C:\\x\\claude.exe", True), ("C:\\x\\claude.exe.old.1798467580387", True),
                        ("C:\\x\\python.exe", False), ("C:\\x\\claude.exe.bak", False), (None, False)):
            self.assertEqual(self.mod.eh_claude(exe), ok, exe)

    def test_sessao_do_pane_recusa_conversa_em_job(self):
        self.mod.eh_claude, antes = (lambda exe: True), self.mod.eh_claude
        self.addCleanup(setattr, self.mod, "eh_claude", antes)
        d = {"sessionId": "s", "cwd": self.wt, "kind": "interactive"}
        self._json(f"{self.filho.pid}.json", d)
        self.assertEqual(self.mod.sessao_do_pane("tabÇ:leaf"), {"sessao": "s", "cwd": self.wt})
        self._json(f"{self.filho.pid}.json", {**d, "parkedJobId": "j"})
        self.assertEqual(self.mod.sessao_do_pane("tabÇ:leaf"), {})

    def test_de_bot_ignora_barra_e_maiuscula(self):
        self.assertTrue(self.mod.de_bot(os.path.join(BOTS, "x").replace("\\", "/").upper()))
        self.assertFalse(self.mod.de_bot(self.wt))
        self.assertFalse(self.mod.de_bot(""))

    def test_card_sai_em_lf(self):
        f = os.path.join(self.ag, "L.md")
        self.mod.escrever_card(f, {"task": "L"})
        with io.open(f, "rb") as fh:
            self.assertNotIn(b"\r", fh.read())


if __name__ == "__main__":
    unittest.main()
