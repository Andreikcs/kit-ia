---
name: prospectar-attraction
description: Prospecção automática com o Attraction (pack smark.). Use sempre que a pessoa pedir para buscar, prospectar ou encontrar clientes, leads ou oportunidades de um segmento numa cidade ou região e mandar para o CRM (ex.: "encontre 3 empresas de software em Joinville"). Busca até achar a quantidade pedida de empresas aprovadas pelo perfil de cliente, envia ao CRM e grava as mensagens de abordagem no card.
---

# Prospecção automática (pack smark.)

Fale simples, sem termos técnicos. Antes de cada etapa, diga em uma frase o que está fazendo.

Quando a pessoa disser **segmento + cidade/região + quantidade**, isso já é a autorização para
gastar créditos e enviar ao CRM (ela concordou com isso na instalação). Não peça confirmação no
meio do caminho: rode até o fim e mostre os cards prontos. Só pergunte se faltar um dos três
dados. Sem quantidade, use 3.

`<SKILL>` = a pasta desta skill (o "Base directory" mostrado ao carregá-la).

## 0. Acesso ao Attraction
O endereço do conector (com a chave) fica só no computador, em `~/.claude/attraction/url`.
Se o script responder `SEM_CHAVE`, peça à pessoa o endereço do conector Attraction dela, uma vez,
e grave:
`mkdir -p ~/.claude/attraction && chmod 700 ~/.claude/attraction && printf '%s' '<ENDEREÇO>' > ~/.claude/attraction/url && chmod 600 ~/.claude/attraction/url`
Resposta 401 = chave inválida ou revogada: peça um endereço novo. Conexão recusada pela rede do
ambiente: o domínio do Attraction precisa ser liberado na lista de sites permitidos.

## 1. Perfil de cliente
Ver perfis: `python3 -c "import sys,json;sys.path.insert(0,'<SKILL>');import prospectar as p;print(json.dumps(p.chamar('listar_perfis_de_cliente'),ensure_ascii=False,indent=1))"`
Escolha o perfil cujo nicho bate com o pedido. A nota de corte é a do próprio perfil.
Se nenhum servir e for um segmento que a pessoa vai prospectar de verdade, crie com
`criar_perfil_de_cliente` (nota mínima 55, termos e cidades do pedido). Perfis não podem ser
excluídos depois: não crie perfil para teste nem para variações do mesmo nicho.

## 2. Termos e cidades
3 a 5 termos de busca do segmento (os do perfil + sinônimos comerciais). A cidade pedida vai em
`--cidades`; cidades vizinhas reais vão em `--vizinhas` (só usadas se a principal se esgotar).
Formato: `"Cidade, UF"`. Para um estado inteiro, use a capital em `--cidades` e as maiores
cidades do estado em `--vizinhas`.

## 3. Rodar (pode levar alguns minutos; use timeout alto)
```bash
python3 <SKILL>/prospectar.py --perfil <perfil> --termos "<t1>" "<t2>" ... \
  --cidades "<Cidade, UF>" --vizinhas "<V1, UF>" ... --quantidade <N>
```
O script coloca o perfil em uso, busca, envia ao CRM quem passa no corte (maior nota primeiro),
para ao chegar em N e volta o perfil que estava em uso antes. Teto: 15 créditos por empresa
pedida (mínimo 30); mude com `--max-creditos` se a pessoa pedir. A saída final (JSON) traz
`enviados_ao_crm`, `motivo_da_parada`, `creditos_gastos` e as aprovadas que sobraram.

## 4. Mensagens no card (sem perguntar)
Para cada empresa de `enviados_ao_crm`: `pedir_dados_para_mensagem` → escreva os 4 textos seguindo
as `regras` que o Attraction devolve (texto próprio para cada empresa) → `salvar_mensagens_no_card`.
Se reprovar, reescreva conforme o motivo e salve de novo. Para chamar uma ferramenta:
`python3 -c "import sys,json;sys.path.insert(0,'<SKILL>');import prospectar as p;print(json.dumps(p.chamar(sys.argv[1],json.loads(sys.argv[2])),ensure_ascii=False,indent=1))" <ferramenta> '<json>'`

## 5. Relatório curto
Tabela: empresa, cidade, nota, contato e data da retomada; créditos gastos; onde ver no CRM
(use o funil e a etapa que `ver_estado_do_crm` informar). Se parou antes da quantidade, diga
quantas achou, por quê, e como ampliar (mais cidades ou termos), em uma linha.

## Comportamentos conhecidos do Attraction (o script já trata)
- Empresa que já estava na base pode voltar com nota baixa fixa e sem dados novos: por isso o
  script troca de termo e de cidade quando só aparecem repetidas.
- A busca avisa que envia ao CRM sozinha, mas o envio é feito pelo script.
- A busca pode devolver o código da empresa vazio: o script pega o código certo no resultado do lote.

## Teste
`python3 <SKILL>/testes/teste_e2e.py`: 24 verificações com um Attraction simulado, sem gastar
crédito. Histórico das buscas reais: `~/.claude/attraction/historico.jsonl`.
