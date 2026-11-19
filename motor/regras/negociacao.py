"""Negociação do caso (T067, FR-020, US4) — regra determinística sobre as marcas por mensagem.

Entrada: o caso como lista ORDENADA de `Mensagem` (cliente/agente), cada uma com as marcas do Jev
`{codigo: Marca(resp, p, faixa)}`. Perguntas usadas: A2 (pediu reembolso), A3 (estágio), B1 (fez oferta),
B2 (tipo da oferta). O valor da oferta (`pc_oferta`, fração 0–1 do valor em jogo) vem da extração (T066).

Confiança (data-model §4): marca com faixa `indefinido` NUNCA acende nada (é tratada como ausente);
`a_confirmar` acende, mas rebaixa o `cd_faixa_min` do resultado para `a_confirmar`.

Rodadas: rodada nova quando a oferta MUDA (tipo ou valor), com ou sem mensagem do cliente no meio;
a mesma oferta repetida é reforço. O agente costuma subir a oferta no silêncio (10%, sem resposta;
15%, sem resposta; 20%) e cada degrau fica na trajetória (C10, decisão do Gabriel em 01/10; antes a
última substituía as anteriores).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

AUTORES = ("cliente", "agente")
ORDEM_FAIXA = {"alta": 0, "a_confirmar": 1, "indefinido": 2}

# pc padrão quando a extração não trouxe valor: o tipo já diz quanto volta
PC_PADRAO_TIPO = {"reembolso_total": 1.0, "restocking": 0.8}
# ofertas sem dinheiro de volta: valem 0 na comparação do escalonamento
TIPOS_SEM_DINHEIRO = frozenset({"reenvio", "troca", "bonus", "desconto_proxima", "prazo", "outro"})
# estágios A3 que não mudam o estágio da negociação (um "obrigado" depois do aceite não apaga o aceite)
ESTAGIOS_NEUTROS = frozenset({"nao_se_aplica", "outro"})

PC_TOTAL = 0.995  # mesmo corte de motor/regras/dinheiro.py


def para_utc(v: datetime | str) -> datetime:
    """ISO ('...Z' aceito) ou datetime → datetime aware em UTC. Naive é lido como UTC."""
    d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return d.replace(tzinfo=UTC) if d.tzinfo is None else d.astimezone(UTC)


def pior_faixa(*faixas: str | None) -> str:
    validas = [f for f in faixas if f]
    return max(validas, key=ORDEM_FAIXA.__getitem__) if validas else "alta"


@dataclass(frozen=True)
class Marca:
    resp: str | None
    p: float | None = None
    faixa: str = "alta"
    conf: float | None = None  # confidence do Jev (choice/score); no noul, max(p, 1-p)
    probs: Mapping[str, float] | None = None  # distribuição completa (usada na irritação, 002/US3)
    versao: str | None = None  # versão do catálogo da leitura (rastreio do indicador, 002)

    @classmethod
    def de(cls, v: Marca | Mapping) -> Marca:
        if isinstance(v, Marca):
            return v
        return cls(resp=v.get("resp"), p=v.get("p"), faixa=v.get("faixa") or "alta", conf=v.get("conf"),
                   probs=v.get("probs"), versao=v.get("versao"))

    @property
    def sim(self) -> bool:
        return str(self.resp).lower() in ("sim", "true")


@dataclass
class Mensagem:
    autor: str
    dt_utc: datetime | str
    marcas: dict[str, Marca] = field(default_factory=dict)
    id_agente: int | str | None = None
    id_mensagem: int | str | None = None
    pc_oferta: float | None = None  # só em mensagem com B1 = sim (extração T066)
    vl_oferta: tuple[float, str] | None = None  # valor como foi lido (ex.: (60.0, "usd")), mesmo sem pedido no lake

    def __post_init__(self) -> None:
        if self.autor not in AUTORES:
            raise ValueError(f"autor inválido: {self.autor!r}")
        self.dt_utc = para_utc(self.dt_utc)
        self.marcas = {k: Marca.de(v) for k, v in (self.marcas or {}).items()}

    def marca(self, codigo: str) -> Marca | None:
        """A marca que pode ser usada: `indefinido` conta como ausente."""
        m = self.marcas.get(codigo)
        return m if m is not None and m.faixa != "indefinido" else None


@dataclass(frozen=True)
class EventoBanco:
    """Evento do lake. `pc` = fração do valor em jogo estornada neste evento."""

    dt_utc: datetime | str
    cd_tipo: str  # refund · chargeback · alerta_chargeback …
    pc: float = 0.0
    cd_autor: str | None = None  # gex · logicall · buygoods · self_service · disputa

    def __post_init__(self) -> None:
        object.__setattr__(self, "dt_utc", para_utc(self.dt_utc))

    @property
    def disputa(self) -> bool:
        return "chargeback" in (self.cd_tipo or "").lower()


@dataclass(frozen=True)
class Oferta:
    seq: int
    tipo: str
    pc: float | None
    faixa: str | None  # faixa de VALOR (cat_faixa_oferta), não a de confiança
    id_agente: int | str | None
    dt: datetime
    idx: int  # posição da mensagem no caso
    cd_origem_aceite: str | None = None  # 'cliente' (A3=aceitou) ou 'agente_aceitou_contra'
    vl: float | None = None  # valor lido no texto (sem converter): base da comparação quando não há % (002)
    unidade: str | None = None  # "pc" | "usd"

    def json(self) -> dict:
        return {"seq": self.seq, "tipo": self.tipo, "pc": self.pc, "faixa": self.faixa, "vl": self.vl,
                "unidade": self.unidade, "id_agente": self.id_agente, "dt": self.dt.isoformat()}

    def mesma_que(self, outra: Oferta) -> bool:
        """Mesma oferta reapresentada: mesmo tipo e mesmo valor. Sem % (oferta em dólar e sem pedido no lake), compara o
        valor lido; 'US$ 60' e 'US$ 80' são ofertas diferentes mesmo com os dois % desconhecidos (erro do caso 745354)."""
        if self.tipo != outra.tipo:
            return False
        if self.pc is not None and outra.pc is not None:
            return self.pc == outra.pc
        return (self.vl, self.unidade) == (outra.vl, outra.unidade)


@dataclass(frozen=True)
class Negociacao:
    fl_pediu_reembolso: bool = False
    fl_teve_oportunidade: bool = False
    fl_tentou_reter: bool = False
    idx_primeira_oferta: int | None = None
    qt_min_ate_1a_oferta: float | None = None
    qt_msgs_ate_1a_oferta: int | None = None
    qt_rodadas: int = 0
    qt_reforcos: int = 0  # a mesma oferta (tipo + valor) repetida, depois de reação ou em follow-up
    fl_escalonou: bool = False
    trajetoria: tuple[Oferta, ...] = ()
    oferta_aceita: Oferta | None = None
    dt_aceite: datetime | None = None
    cd_estagio_final: str | None = None
    fl_concedeu_total_direto: bool = False
    fl_concedeu_total: bool = False
    fl_retido_falso: bool = False
    fl_so_mensagens_nossas: bool = False
    cd_faixa_min: str = "alta"

    @property
    def js_trajetoria_ofertas(self) -> list[dict]:
        return [o.json() for o in self.trajetoria]

    @property
    def cd_oferta_aceita(self) -> str | None:
        return self.oferta_aceita.tipo if self.oferta_aceita else None


def _valor_escalonamento(tipo: str, pc: float | None) -> float | None:
    if pc is not None:
        return pc
    return 0.0 if tipo in TIPOS_SEM_DINHEIRO else None


def retido_falso(eventos: Iterable[EventoBanco], dt_aceite_retencao: datetime | None = None) -> bool:
    """Retido (estorno parcial/restocking, ou aceite de oferta de retenção) seguido de disputa, sem prazo."""
    evs = sorted(eventos, key=lambda e: e.dt_utc)
    acumulado = 0.0
    for e in evs:
        if e.disputa:
            retido = acumulado < PC_TOTAL and (
                acumulado > 0 or (dt_aceite_retencao is not None and dt_aceite_retencao <= e.dt_utc))
            if retido:
                return True
        acumulado += e.pc or 0.0
    return False


def negociar(
    msgs: Sequence[Mensagem],
    *,
    dt_reembolso_total: datetime | str | None = None,
    eventos_banco: Iterable[EventoBanco] = (),
    faixa_oferta: Callable[[float], str | None] | None = None,
) -> Negociacao:
    """Deriva o funil de negociação do caso.

    - `dt_reembolso_total`: quando o dinheiro saiu todo (None = não saiu). Pedido depois não é oportunidade.
    - `eventos_banco`: para o retido falso.
    - `faixa_oferta`: pc → faixa de valor (cat_faixa_oferta); sem ela a faixa fica None.
    """
    i0 = next((i for i, m in enumerate(msgs) if m.autor == "cliente"), None)
    if i0 is None:  # edge case "só mensagens nossas": nenhuma oferta é contada
        return Negociacao(fl_so_mensagens_nossas=True)
    dt_total = para_utc(dt_reembolso_total) if dt_reembolso_total is not None else None
    dt0 = msgs[i0].dt_utc

    faixas: list[str] = []
    pediu = oportunidade = escalou = False
    em_cadeia = False  # há oferta nossa sem mensagem do cliente depois dela
    rodadas: list[Oferta] = []
    reforcos = 0
    contra_pendente = False  # cliente contrapropôs e o agente ainda não respondeu com oferta
    idx_1a = qt_min = qt_msgs = None
    valor_ant: float | None = None
    valor_ant_usd: float | None = None
    estagio: Marca | None = None
    aceita: Oferta | None = None
    dt_aceite = None
    marca_aceite: Marca | None = None

    for i in range(i0, len(msgs)):
        m = msgs[i]
        if m.autor == "cliente":
            a2 = m.marca("A2")
            if a2 is not None and a2.sim:
                pediu = True
                faixas.append(a2.faixa)
                if not em_cadeia and (dt_total is None or m.dt_utc < dt_total):
                    oportunidade = True
            a3 = m.marca("A3")
            if a3 is not None and a3.resp and a3.resp not in ESTAGIOS_NEUTROS:
                estagio = a3
                if a3.resp == "aceitou" and rodadas:
                    aceita, dt_aceite, marca_aceite = rodadas[-1], m.dt_utc, a3
                    contra_pendente = False
                elif a3.resp == "contra_proposta":
                    contra_pendente = True
                elif a3.resp == "recusou_firme" and aceita is not None and aceita.cd_origem_aceite == "agente_aceitou_contra":
                    aceita, dt_aceite, marca_aceite = None, None, None  # cliente recusou o que o agente concedeu
            em_cadeia = False
            continue

        b1 = m.marca("B1")
        if b1 is None or not b1.sim:
            continue
        faixas.append(b1.faixa)
        b2 = m.marca("B2")
        tipo = b2.resp if b2 is not None and b2.resp and b2.resp != "nenhuma" else "outro"
        if b2 is not None:
            faixas.append(b2.faixa)
        pc = m.pc_oferta if m.pc_oferta is not None else PC_PADRAO_TIPO.get(tipo)
        vl, unidade = m.vl_oferta if m.vl_oferta else (None, None)

        valor = _valor_escalonamento(tipo, pc)
        if idx_1a is None and tipo == "reembolso_total":
            escalou = True  # direto no total
        if valor is not None:
            if valor_ant is not None and valor > valor_ant:
                escalou = True
            valor_ant = valor
        elif unidade == "usd" and vl is not None:  # sem %: compara dólar com dólar
            if valor_ant_usd is not None and vl > valor_ant_usd:
                escalou = True
            valor_ant_usd = vl

        faixa_valor = faixa_oferta(pc) if (faixa_oferta and pc is not None) else None
        of = Oferta(seq=len(rodadas) + 1, tipo=tipo, pc=pc, faixa=faixa_valor, id_agente=m.id_agente,
                    dt=m.dt_utc, idx=i, vl=vl, unidade=unidade)
        mesma = bool(rodadas) and rodadas[-1].mesma_que(of)
        if mesma:
            reforcos += 1  # mesma oferta reapresentada: insistência, não é rodada nova (Gabriel, 29/09)
        else:
            rodadas.append(of)
        if contra_pendente:
            # agente responde a contraproposta com oferta: aceitou a contraproposta (ac_contra), até o cliente recusar
            aceita, dt_aceite, marca_aceite = replace(rodadas[-1], cd_origem_aceite="agente_aceitou_contra"), m.dt_utc, b1
            contra_pendente = False
        if idx_1a is None:
            idx_1a, qt_msgs = i, i - i0
            qt_min = (m.dt_utc - dt0).total_seconds() / 60
        em_cadeia = True

    if estagio is not None:
        faixas.append(estagio.faixa)
    if marca_aceite is not None:
        faixas.append(marca_aceite.faixa)
    dt_retencao = dt_aceite if aceita is not None and aceita.tipo != "reembolso_total" else None

    return Negociacao(
        fl_pediu_reembolso=pediu,
        fl_teve_oportunidade=oportunidade,
        fl_tentou_reter=bool(rodadas),
        idx_primeira_oferta=idx_1a,
        qt_min_ate_1a_oferta=qt_min,
        qt_msgs_ate_1a_oferta=qt_msgs,
        qt_rodadas=len(rodadas),
        qt_reforcos=reforcos,
        fl_escalonou=escalou,
        trajetoria=tuple(rodadas),
        oferta_aceita=aceita,
        dt_aceite=dt_aceite,
        cd_estagio_final=estagio.resp if estagio else None,
        fl_concedeu_total_direto=bool(rodadas) and rodadas[0].tipo == "reembolso_total",
        fl_concedeu_total=bool(rodadas) and rodadas[-1].tipo == "reembolso_total",
        fl_retido_falso=retido_falso(eventos_banco, dt_retencao),
        cd_faixa_min=pior_faixa(*faixas),
    )
