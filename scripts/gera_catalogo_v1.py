"""Gera catalogo/v1/{taxonomia_motivos,bloco_c_fechamento}.yaml e completa os blocos A/B (T039–T041).

Fontes do legado (Cardápio v7 e livro de critérios v4.2 do motivo):
  ~/.claude/cockpit-atendimento/arquitetura-v2/cardapio/cardapio_dados.json
  ~/.claude/cockpit-atendimento/arquitetura-v2/livro/criterios_v4_motivo.json
Rodar: uv run python scripts/gera_catalogo_v1.py
"""

import json
import re
import unicodedata
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
LEG = Path.home() / ".claude/cockpit-atendimento/arquitetura-v2"
CAT = RAIZ / "catalogo/v1"


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def dump(path: Path, cabecalho: str, itens) -> None:
    txt = yaml.safe_dump(itens, allow_unicode=True, sort_keys=False, width=110)
    path.write_text(cabecalho + "\n" + txt)


cardapio = {f["campo"]: f for f in json.loads((LEG / "cardapio/cardapio_dados.json").read_text())["campos"]}
livro = json.loads((LEG / "livro/criterios_v4_motivo.json").read_text())
MOTIVOS = list(livro["criteria"].keys())  # 14, com critérios v4.2 em inglês

# ---------- taxonomia (referência para A12, C1, C2) ----------
sub_por_motivo: dict[str, list[str]] = {}
for o in cardapio["submotivo"]["opcoes"]:
    sub_por_motivo.setdefault(o["pai"], []).append(o["nome"])
tax = {"versao": "v1", "fonte": f"Cardápio v7 + livro {livro.get('versao')}",
       "motivos": [{"nome": m, "criterio": livro["criteria"][m], "submotivos": sub_por_motivo.get(m, [])}
                   for m in MOTIVOS]}
(CAT / "taxonomia_motivos.yaml").write_text(
    "# Taxonomia de motivos v1 (gerada por scripts/gera_catalogo_v1.py). Submotivos serão refeitos por cluster.\n"
    + yaml.safe_dump(tax, allow_unicode=True, sort_keys=False, width=110))

MOTIVO_CRIT = {m: livro["criteria"][m] for m in MOTIVOS}
# "outro" = motivo claro que não cabe em nenhuma categoria (medido pela SC-007: deve ficar < 10%)
MOTIVO_CRIT["outro"] = "A clear reason that fits none of the categories above."
PADRAO = {"cortes": {"alto": 0.85, "baixo": 0.65}, "meta_acuracia": 0.90, "status": "em_certificacao"}


def q(codigo, bloco, tipo, instrucao, criterios, alimenta, **kw):
    d = {"codigo": codigo, "bloco": bloco, "tipo": tipo, "instrucao": instrucao.strip(), "criterios": criterios}
    d.update({"cortes": dict(PADRAO["cortes"]), "meta_acuracia": PADRAO["meta_acuracia"], "status": PADRAO["status"]} | kw)
    d["alimenta"] = alimenta
    return d


ALVO_C = "Read the conversation for context, then judge ONLY the customer message marked TARGET. "
ALVO_A = "Read the conversation for context, then judge ONLY the agent message marked TARGET. "

# ---------- bloco A (completa A2/A3 já existentes) ----------
bloco_a = yaml.safe_load((CAT / "bloco_a_cliente.yaml").read_text())
cods = {x["codigo"] for x in bloco_a}
novos_a = [
    q("A1", "A_cliente", "choice", ALVO_C + "What is the main intent of this message?",
      {"rastreio": "Where is my order / tracking / delivery status.",
       "duvida_uso": "How to use the product, dosage, ingredients.",
       "pedido_reembolso": "Asks for a refund or money back.",
       "cancelamento_assinatura": "Asks to cancel a subscription or future shipments.",
       "reclamacao": "Complains without a clear request.",
       "resposta_oferta": "Answers or reacts to an offer from the agent.",
       "comprar_mais": "Wants to buy more or reorder.",
       "outro": "None of the above."}, ["intencao_inicial", "funil"]),
    q("A4", "A_cliente", "score", ALVO_C + "How irritated is the customer in this message?",
      ["calm", "slightly annoyed", "annoyed", "angry", "furious (threats, insults, caps)"],
      ["curva_irritacao", "como_chega", "como_termina"]),
    q("A5", "A_cliente", "noul", ALVO_C + "Does the customer threaten a dispute or escalation (bank, card "
      "chargeback, platform complaint, PayPal, lawyer, public review, BBB)?",
      {"true": "Mentions or threatens any dispute/escalation channel.", "false": "No such threat."},
      ["risco", "era_salvavel"]),
    q("A6", "A_cliente", "noul", ALVO_C + "Does the customer report a health problem or a bodily reaction to "
      "the product (side effect, doctor advice, medication)?",
      {"true": "Reports health issue, reaction, doctor or medication concern.", "false": "No health mention."},
      ["trajetoria_motivo"]),
    q("A7", "A_cliente", "noul", ALVO_C + "Does the customer say they do not recognize the purchase or suspect fraud?",
      {"true": "Does not recognize the charge/order, or suspects fraud/scam.", "false": "Recognizes the purchase."},
      ["fraude", "upstream_afiliado"]),
    q("A8", "A_cliente", "noul", ALVO_C + "Does the customer show an opening to keep the product (hesitates, asks "
      "'what if', asks about the product, asks what options exist)?",
      {"true": "Shows hesitation or openness to alternatives.", "false": "Firm, no opening."},
      ["oportunidade_perdida"]),
    q("A9", "A_cliente", "noul", ALVO_C + "Does the customer cite a promise from the ad or sales page "
      "(e.g. 'they said I would lose X lbs', 'the video said free')?",
      {"true": "Cites an ad/sales-page promise.", "false": "No ad promise cited."}, ["upstream_criativo"]),
    q("A10", "A_cliente", "noul", ALVO_C + "Does the customer say they returned the product or give a return "
      "tracking number?",
      {"true": "Says the product was sent back or gives return tracking.", "false": "No return information."},
      ["status_devolucao"]),
    q("A11", "A_cliente", "noul", ALVO_C + "Does the customer say they already received a refund or reversal "
      "elsewhere (bank, platform, another agent)?",
      {"true": "Says money was already refunded/reversed.", "false": "No such statement."},
      ["reconciliacao_banco"]),
    q("A12", "A_cliente", "choice", ALVO_C + "Which contact reason does the customer DECLARE in this message? "
      "Answer 'nenhum' if this message declares no reason.",
      {**MOTIVO_CRIT, "nenhum": "This message declares no reason (greeting, data, 'ok', answer to an offer)."},
      ["trajetoria_motivo", "trocou_motivo_pos_oferta"]),
]
bloco_a += [x for x in novos_a if x["codigo"] not in cods]
bloco_a.sort(key=lambda x: int(x["codigo"][1:]))
dump(CAT / "bloco_a_cliente.yaml", "# Bloco A — perguntas por mensagem do CLIENTE (contracts/catalogo-perguntas.md)", bloco_a)

# ---------- bloco B (completa B1–B3) ----------
bloco_b = yaml.safe_load((CAT / "bloco_b_agente.yaml").read_text())
cods = {x["codigo"] for x in bloco_b}
just = {slug(o["nome"]): o["nome"] for o in cardapio["justificativa"]["opcoes"]}
novos_b = [
    q("B4", "B_agente", "noul", ALVO_A + "Does the agent ask the customer to send the product back or to provide "
      "the return tracking number?",
      {"true": "Asks for the physical return or the return tracking.", "false": "No such request."},
      ["status_devolucao"]),
    q("B5", "B_agente", "noul", ALVO_A + "Does the agent promise something outside normal policy (a refund amount, "
      "timing or benefit that looks non-standard or unrealistic)?",
      {"true": "Promises something non-standard or unrealistic.", "false": "Stays within normal policy."},
      ["auditoria"]),
    q("B6", "B_agente", "noul", ALVO_A + "Does the agent answer what the customer actually asked in the previous "
      "customer message?",
      {"true": "Addresses the customer's question/request.", "false": "Ignores or answers something else."},
      ["qualidade_resposta"]),
    q("B7", "B_agente", "score", ALVO_A + "Tone and empathy of the agent message.",
      ["cold/robotic", "neutral", "polite", "warm", "very empathetic"], ["qualidade", "coaching"]),
    q("B8", "B_agente", "choice", ALVO_A + "If the message makes an offer, what argument justifies it? "
      "Answer 'nenhuma' if there is no offer or no justification.",
      {**{k: v for k, v in just.items()}, "nenhuma": "No offer or no justification.", "outro": "Other argument."},
      ["o_que_funciona"]),
]
bloco_b += [x for x in novos_b if x["codigo"] not in cods]
bloco_b.sort(key=lambda x: int(x["codigo"][1:]))
dump(CAT / "bloco_b_agente.yaml", "# Bloco B — perguntas por mensagem do AGENTE (contracts/catalogo-perguntas.md)", bloco_b)

# ---------- bloco C (fechamento do caso) ----------
FECHO = "Read the WHOLE case (all conversations and the case timeline). "
bloco_c = [
    q("C1", "C_fechamento", "choice", FECHO + "What is the MAIN contact reason of the case? When the customer gives "
      "several reasons, pick the one that best explains why they want what they ask for.",
      MOTIVO_CRIT, ["motivo_principal"], meta_acuracia=0.85),
]
for m in MOTIVOS:
    subs = sub_por_motivo.get(m, [])
    crit = {s: s for s in subs}
    crit.setdefault("Não declarou", "The customer declares no specific sub-reason.")
    crit["outro"] = "A clear sub-reason that fits none of the options."
    bloco_c.append(q(f"C2_{slug(m)}", "C_fechamento", "choice",
                     FECHO + f"The main reason is '{m}'. Which sub-reason fits best?", crit, ["submotivo"]))
bloco_c += [
    q("C3", "C_fechamento", "noul", FECHO + "Is the real reason different from the one the customer first declared "
      "(e.g. says 'did not work' but the issue is money)?",
      {"true": "Real reason differs from the declared one.", "false": "Declared reason is the real one."},
      ["motivo_real_diferente"]),
    q("C4", "C_fechamento", "noul", FECHO + "Was this case saveable? Not saveable: dispute already open, product "
      "never arrived, refund already done before contact.",
      {"true": "There was room to retain.", "false": "Nothing could be retained."}, ["era_salvavel"]),
    q("C5", "C_fechamento", "choice", FECHO + "If the case was lost (money went back), why?",
      {"nao_ofertou": "No offer was made.", "ofertou_tarde": "Offer came late.",
       "oferta_fraca": "Offer was too weak.", "demorou_responder": "Our reply took too long.",
       "problema_real": "Real problem not solved.", "irredutivel": "Customer would not accept anything.",
       "ja_tinha_disputa": "Dispute already open.", "nao_se_aplica": "Case was not lost.",
       "outro": "Other."}, ["por_que_perdeu"]),
    q("C13", "C_fechamento", "score", FECHO + "How satisfied does the customer seem at the end?",
      ["very unhappy", "unhappy", "neutral", "satisfied", "very satisfied"], ["como_termina"]),
]
dump(CAT / "bloco_c_fechamento.yaml",
     "# Bloco C — fechamento do caso (checklist do playbook C6–C12 fora do MVP)", bloco_c)
print("ok:", len(bloco_a), "A ·", len(bloco_b), "B ·", len(bloco_c), "C")
