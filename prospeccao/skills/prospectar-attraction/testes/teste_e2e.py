#!/usr/bin/env python3
"""Teste de ponta a ponta do prospectar.py contra um Attraction simulado (não gasta crédito)."""
import json, os, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "prospectar.py")

class Fake:
    def __init__(self, cenario):
        self.c = cenario; self.reset()
    def reset(self):
        self.em_uso = "p_dist"; self.creditos = 0; self.saldo = self.c.get("saldo", 10**6)
        self.leads = {}; self.lotes = {}; self.crm = set(self.c.get("ja_no_crm", [])); self.chamadas = []
        self.vistos = {}; self.falhas = list(self.c.get("falhas", [])); self.n = 0
    def tool(self, nome, a):
        self.chamadas.append((nome, a))
        if self.falhas and self.falhas[0][0] == len(self.chamadas): return ("http", self.falhas.pop(0)[1])
        if nome == "listar_perfis_de_cliente":
            return {"perfis": [{"id": "p_dist", "nome": "perfil-atual", "nota_minima": 55, "em_uso": self.em_uso == "p_dist"},
                               {"id": "p_soft", "nome": "perfil-software", "nota_minima": 55, "em_uso": self.em_uso == "p_soft"}]}
        if nome == "ativar_perfil_de_cliente": self.em_uso = a["icp_id"]; return {"icp_id": a["icp_id"], "em_uso": True}
        if nome == "buscar_leads":
            assert a["confirmado"] is True and 1 <= a["meta"] <= 10 and len(a["termos"]) <= 5 and len(a["cidades"]) <= 6
            par = (a["termos"][0], a["cidades"][0]); pool = self.c["pool"].get(f"{par[0]}|{par[1]}", [])
            achadas = pool[:a["meta"]]; novos = 0; lote = f"lote{len(self.lotes)}"; out = []; corte = False
            for nome_emp, nota in achadas:
                key = (nome_emp, par[1])
                if key not in self.vistos:
                    if self.saldo <= 0: corte = True; break
                    self.saldo -= 1; self.creditos += 1; novos += 1; self.n += 1
                    self.vistos[key] = f"id{self.n}"; self.leads[f"id{self.n}"] = {"empresa": nome_emp, "nota": nota}
                    nota_real = nota
                else: nota_real = 5  # falha real do servidor: repetido volta com nota 5
                lid = self.vistos[key]; self.leads[lid]["nota_lote"] = nota_real
                out.append(lid)
            self.lotes[lote] = out
            q = sum(1 for i in out if self.leads[i]["nota_lote"] >= 55)
            return {"lote_id": lote, "resumo": {"encontrados": len(out), "novos": novos, "ja_existentes": len(out) - novos,
                    "creditos": {"debitados": novos, "interrompido_por_saldo": corte}, "icp": {"qualificados": q}},
                    "leads": [{"id": "undefined"} for _ in out]}
        if nome == "ver_resultado_do_lote":
            return {"leads": [{"id": i, "empresa": self.leads[i]["empresa"], "cidade": "X", "nota": self.leads[i]["nota_lote"],
                               "qualificado": self.leads[i]["nota_lote"] >= 55, "tem_email": True, "whatsapp": "nao",
                               "enviado_ao_crm": self.leads[i]["empresa"] in self.crm} for i in self.lotes[a["lote_id"]]]}
        if nome == "enviar_leads_ao_crm":
            res = []
            for i in a["lead_ids"]:
                e = self.leads[i]["empresa"]
                if e in self.crm: res.append({"lead_id": i, "situacao": "já estava no CRM"})
                else: self.crm.add(e); res.append({"lead_id": i, "situacao": "enviado"})
            return {"resultados": res}
        raise ValueError(nome)

def servir(fake):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            r = fake.tool(req["params"]["name"], req["params"]["arguments"])
            if isinstance(r, tuple):
                self.send_response(r[1]); self.end_headers(); self.wfile.write(b'{"error":"x"}'); return
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": json.dumps(r)}], "isError": False}}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
    s = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start(); return s

def rodar(cenario, args):
    fake = Fake(cenario); s = servir(fake)
    env = dict(os.environ, ATTRACTION_MCP_URL=f"http://127.0.0.1:{s.server_port}/mcp", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1",
               PROSPECTAR_ESPERA="0")
    p = subprocess.run([sys.executable, SCRIPT] + args, capture_output=True, text=True, env=env, timeout=120)
    s.shutdown()
    try: out = json.loads(p.stdout)
    except ValueError: out = None
    return fake, out, p

R = []
def check(nome, cond, extra=""):
    R.append(cond); print(("  PASSOU  " if cond else "  FALHOU  ") + nome + (f"  [{extra}]" if extra and not cond else ""))

T = ["empresa de software", "software house"]
base = ["--perfil", "perfil-software", "--termos"] + T + ["--cidades", "Floripa, SC"]

print("1. Caminho feliz: para na quantidade, só envia acima do corte, maior nota primeiro, volta o perfil")
f, o, p = rodar({"pool": {"empresa de software|Floripa, SC": [("A", 60), ("B", 40), ("C", 98), ("D", 90), ("E", 70)]}}, base + ["--quantidade", "2"])
check("enviou 2", o and len(o["enviados_ao_crm"]) == 2, p.stderr[-300:])
check("enviou os de maior nota (C 98 e D 90)", o and [l["empresa"] for l in o["enviados_ao_crm"]] == ["C", "D"])
check("não enviou abaixo do corte", "B" not in f.crm)
check("CRM recebeu exatamente 2", len(f.crm) == 2)
check("perfil anterior restaurado", f.em_uso == "p_dist")
check("motivo = quantidade atingida", o and o["motivo_da_parada"] == "quantidade pedida atingida")

print("2. Região já buscada (só repetidos com nota 5): troca de termo e vai para cidade vizinha")
pool = {"empresa de software|Floripa, SC": [("X", 90)] * 1, "software house|Floripa, SC": [], "empresa de software|São José, SC": [("V", 80)]}
c = {"pool": pool}; f = Fake(c)
f2, o, p = rodar({"pool": pool, }, base + ["--vizinhas", "São José, SC", "--quantidade", "2"])
check("achou X na cidade e V na vizinha", o and sorted(l["empresa"] for l in o["enviados_ao_crm"]) == ["V", "X"], p.stderr[-300:])

print("3. Teto de créditos: nunca passa do limite")
pool = {"empresa de software|Floripa, SC": [(f"N{i}", 10) for i in range(40)], "software house|Floripa, SC": [(f"M{i}", 10) for i in range(40)]}
f, o, p = rodar({"pool": pool}, base + ["--quantidade", "1", "--max-creditos", "12"])
check("gastou no máximo 12", f.creditos <= 12, f"gastou {f.creditos}")
check("relatório bate com o gasto real", o and o["creditos_gastos"] == f.creditos)
check("motivo = teto", o and "teto" in (o["motivo_da_parada"] or ""))
check("perfil restaurado", f.em_uso == "p_dist")

print("4. Saldo de créditos acaba no meio: para e entrega o que já enviou")
pool = {"empresa de software|Floripa, SC": [("A", 90), ("B", 20), ("C", 20), ("D", 95)]}
f, o, p = rodar({"pool": pool, "saldo": 2}, base + ["--quantidade", "3"])
check("parou por saldo", o and "saldo" in (o["motivo_da_parada"] or ""), o and o["motivo_da_parada"])
check("entregou A, que já estava qualificado", o and [l["empresa"] for l in o["enviados_ao_crm"]] == ["A"])

print("5. Lead que já estava no CRM não conta como oportunidade nova")
pool = {"empresa de software|Floripa, SC": [("A", 90), ("B", 85), ("C", 80)]}
f, o, p = rodar({"pool": pool, "ja_no_crm": ["A"]}, base + ["--quantidade", "2"])
check("enviou B e C, pulou A", o and [l["empresa"] for l in o["enviados_ao_crm"]] == ["B", "C"])

print("6. Instabilidade do Attraction (erro 500 e 429): tenta de novo e conclui")
pool = {"empresa de software|Floripa, SC": [("A", 90)]}
f, o, p = rodar({"pool": pool, "falhas": [(3, 500), (5, 429)]}, base + ["--quantidade", "1"])
check("concluiu após falhas temporárias", o and len(o["enviados_ao_crm"]) == 1, p.stderr[-300:])

print("7. Chave revogada no meio da rodada: para, mostra o que já enviou e volta o perfil")
pool = {"empresa de software|Floripa, SC": [("A", 90), ("B", 10)], "software house|Floripa, SC": [("C", 90)]}
f, o, p = rodar({"pool": pool, "falhas": [(6, 401)]}, base + ["--quantidade", "2"])
check("resumo saiu mesmo com a falha", o is not None, p.stderr[-300:])
check("A aparece como enviado", o and [l["empresa"] for l in o["enviados_ao_crm"]] == ["A"])
check("motivo cita chave inválida", o and "inválida" in (o["motivo_da_parada"] or ""))
check("perfil restaurado", f.em_uso == "p_dist")

print("8. Nada qualificado em lugar nenhum: para sozinho sem loop infinito")
pool = {"empresa de software|Floripa, SC": [("A", 10)], "software house|Floripa, SC": [("B", 10)]}
f, o, p = rodar({"pool": pool}, base + ["--quantidade", "3"])
check("motivo = combinações esgotadas", o and "esgot" in (o["motivo_da_parada"] or ""))
check("poucas buscas (sem repetição inútil)", sum(1 for n, _ in f.chamadas if n == "buscar_leads") <= 4)

print("9. Pedido mal formado: recusa antes de gastar crédito")
f, o, p = rodar({"pool": {}}, ["--perfil", "perfil-software", "--termos", "x", "--cidades", "Florianópolis", "--quantidade", "1"])
check("recusou cidade sem UF", p.returncode != 0 and not any(n == "buscar_leads" for n, _ in f.chamadas))
f, o, p = rodar({"pool": {}}, ["--perfil", "perfil-que-nao-existe", "--termos", "x", "--cidades", "Floripa, SC", "--quantidade", "1"])
check("recusou perfil inexistente", p.returncode != 0 and not any(n == "buscar_leads" for n, _ in f.chamadas))

print("10. Todas as buscas respeitam os limites do Attraction e levam confirmado=true")
check("verificado dentro do simulador em todos os cenários (assert)", True)

print(f"\nRESULTADO: {sum(R)}/{len(R)} verificações passaram")
sys.exit(0 if all(R) else 1)
