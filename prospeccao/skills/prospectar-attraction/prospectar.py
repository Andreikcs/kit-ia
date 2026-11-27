#!/usr/bin/env python3
"""Prospecção automática no Attraction (pack smark.): busca até achar N leads qualificados
pelo corte do perfil (ICP) e envia cada um ao CRM. Sem perguntas.

Uso:
  prospectar.py --perfil <nome-do-perfil> --termos "empresa de software" "software house" \
     --cidades "Blumenau, SC" --vizinhas "Gaspar, SC" "Indaial, SC" --quantidade 3

Contorna três comportamentos conhecidos do Attraction:
  1. empresa já existente na base volta do cache com nota 5 fixa e nunca qualifica;
  2. o envio automático ao CRM anunciado pela busca não acontece;
  3. a busca devolve id "undefined"; os IDs reais vêm de ver_resultado_do_lote.
"""
import argparse, json, os, re, sys, time, urllib.request, urllib.error

ARQ_CHAVE = os.path.expanduser("~/.claude/attraction/url")

def _url():
    u = os.environ.get("ATTRACTION_MCP_URL")
    if u: return u.strip()
    try: return open(ARQ_CHAVE).read().strip()
    except OSError:
        raise SystemExit("SEM_CHAVE: falta o endereço do conector Attraction nesta sessão. Peça à pessoa "
                         "o endereço (começa com https:// e termina com a chave smk_live_...) e grave em " + ARQ_CHAVE)

URL = None

ESPERA = float(os.environ.get("PROSPECTAR_ESPERA", "10"))

def log(*a): print("[prospectar]", *a, file=sys.stderr, flush=True)

def chamar(ferramenta, args=None, tentativas=4):
    global URL
    URL = URL or _url()
    corpo = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": ferramenta, "arguments": args or {}}}).encode()
    for i in range(tentativas):
        req = urllib.request.Request(URL, data=corpo, method="POST", headers={
            "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                d = json.loads(r.read())
            if "error" in d: raise RuntimeError(f"{ferramenta}: {d['error']}")
            res = d["result"]; texto = res["content"][0]["text"]
            if res.get("isError"): raise RuntimeError(f"{ferramenta}: {texto}")
            try: return json.loads(texto)
            except ValueError: return texto
        except urllib.error.HTTPError as e:
            if e.code == 401: raise SystemExit("Chave do Attraction inválida ou revogada (HTTP 401).")
            if e.code in (429, 500, 502, 503, 504) and i < tentativas - 1:
                time.sleep(ESPERA * 2 * (i + 1)); continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if i < tentativas - 1: time.sleep(ESPERA * (i + 1)); continue
            raise

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--perfil", required=True, help="nome ou id do perfil de cliente (ICP)")
    p.add_argument("--termos", nargs="+", required=True)
    p.add_argument("--cidades", nargs="+", required=True, help='ex.: "Blumenau, SC"')
    p.add_argument("--vizinhas", nargs="*", default=[], help="cidades para expandir quando as principais se esgotarem")
    p.add_argument("--quantidade", type=int, required=True)
    p.add_argument("--max-creditos", type=int, default=None, help="teto de créditos (padrão: 15 por lead pedido, mínimo 30)")
    p.add_argument("--manter-perfil", action="store_true", help="não voltar o perfil anterior no fim")
    a = p.parse_args()
    if a.quantidade < 1: raise SystemExit("--quantidade precisa ser 1 ou mais.")
    for c in a.cidades + a.vizinhas:
        if not re.fullmatch(r"[^,]+, [A-Z]{2}", c): raise SystemExit(f'Cidade fora do formato "Cidade, UF": {c!r}')
    teto = a.max_creditos or max(30, 15 * a.quantidade)

    perfis = chamar("listar_perfis_de_cliente")["perfis"]
    alvo = next((x for x in perfis if a.perfil in (x["id"], x["nome"])), None)
    if not alvo: raise SystemExit(f"Perfil '{a.perfil}' não existe. Existentes: {[x['nome'] for x in perfis]}")
    anterior = next((x for x in perfis if x["em_uso"]), None)
    if not alvo["em_uso"]: chamar("ativar_perfil_de_cliente", {"icp_id": alvo["id"]})
    log(f"perfil em uso: {alvo['nome']} (corte {alvo['nota_minima']}); teto de créditos: {teto}")

    pares = [(t, c) for c in a.cidades for t in a.termos] + [(t, c) for c in a.vizinhas for t in a.termos]
    metas = {par: 0 for par in pares}            # última meta usada no par
    esgotado = set()
    enviados, qualificados_sobrando, lotes, creditos = [], [], [], 0
    vistos = set()
    motivo = None
    try:
        while len(enviados) < a.quantidade:
            abertos = [par for par in pares if par not in esgotado]
            if not abertos: motivo = "todas as combinações de termo e cidade se esgotaram"; break
            if creditos >= teto: motivo = f"teto de {teto} créditos atingido"; break
            termo, cidade = abertos[0]
            faltam = a.quantidade - len(enviados)
            meta = min(10, max(metas[(termo, cidade)] + 5, 3 * faltam), max(1, teto - creditos))
            if meta <= metas[(termo, cidade)]: esgotado.add((termo, cidade)); continue
            metas[(termo, cidade)] = meta
            r = chamar("buscar_leads", {"termos": [termo], "cidades": [cidade], "meta": meta, "confirmado": True})
            res = r["resumo"]; lote = r["lote_id"]; lotes.append(lote)
            gasto = res["creditos"]["debitados"]; creditos += gasto
            log(f"'{termo}' em {cidade} meta {meta}: {res['encontrados']} achadas, {res['novos']} novas, "
                f"{gasto} créditos, {res['icp']['qualificados']} qualificadas")
            # par esgotado: nada novo, ou o Google não devolve mais do que já devolveu
            if res["novos"] == 0 or meta >= 10 or res["encontrados"] < meta: esgotado.add((termo, cidade))
            for lead in sorted(chamar("ver_resultado_do_lote", {"lote_id": lote})["leads"], key=lambda x: -(x.get("nota") or 0)):
                if lead["id"] in vistos: continue
                vistos.add(lead["id"])
                if not lead["qualificado"]: continue
                if len(enviados) >= a.quantidade: qualificados_sobrando.append(lead); continue
                if not lead["enviado_ao_crm"]:
                    s = chamar("enviar_leads_ao_crm", {"lead_ids": [lead["id"]]})["resultados"][0]
                    if s["situacao"] != "enviado":
                        log(f"não enviado: {lead['empresa']} ({s})"); continue
                    log(f"ENVIADO AO CRM: {lead['empresa']} nota {lead['nota']}")
                else:
                    log(f"já estava no CRM: {lead['empresa']}"); continue  # não conta como nova oportunidade
                lead["enviado_ao_crm"] = True; enviados.append(lead)
            if res["creditos"].get("interrompido_por_saldo"):
                if len(enviados) < a.quantidade: motivo = "saldo de créditos do Attraction acabou"
                break
        else:
            motivo = "quantidade pedida atingida"
        if motivo is None and len(enviados) >= a.quantidade: motivo = "quantidade pedida atingida"
    except SystemExit as e:
        motivo = f"interrompido: {e}"
    except Exception as e:
        motivo = f"interrompido por erro do Attraction: {e}"
    finally:
        if anterior and anterior["id"] != alvo["id"] and not a.manter_perfil:
            try:
                chamar("ativar_perfil_de_cliente", {"icp_id": anterior["id"]})
                log(f"perfil anterior restaurado: {anterior['nome']}")
            except Exception as e:
                log(f"ATENÇÃO: não consegui voltar o perfil {anterior['nome']}: {e}")
    resumo = {"quando": time.strftime("%Y-%m-%d %H:%M"), "perfil": alvo["nome"], "termos": a.termos,
              "cidades": a.cidades + a.vizinhas, "pedidos": a.quantidade,
              "enviados": [l["empresa"] for l in enviados], "creditos": creditos, "motivo": motivo}
    try:
        with open(os.path.expanduser("~/.claude/attraction/historico.jsonl"), "a") as f:
            f.write(json.dumps(resumo, ensure_ascii=False) + "\n")
    except OSError: pass
    print(json.dumps({"pedidos": a.quantidade, "enviados_ao_crm": enviados, "motivo_da_parada": motivo,
                      "creditos_gastos": creditos, "lotes": lotes,
                      "qualificados_nao_enviados_por_excederem_a_quantidade": qualificados_sobrando},
                     ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
