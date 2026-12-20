from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


# Os nomes dos campos de domínio preservam o contrato JSON anterior.
class IdentificationData(StrictModel):
    emissor: str | None = None
    cnpj: str | None = None
    serie: str | None = None


class DatesValuesData(StrictModel):
    data_emissao: date | None = None
    data_vencimento: date | None = None
    valor_total_emissao_maximo: float | None = Field(None, gt=0)
    valor_nominal_unitario: float | None = Field(None, gt=0)
    quantidade_maxima_debentures: int | None = Field(None, gt=0)
    moeda: str | None = None


class InterestCorrectionData(StrictModel):
    possui_correcao_monetaria: bool | None = None
    indice_correcao: str | None = None
    indexador: str | None = None
    percentual_indexador: float | None = None
    spread_anual_percentual: float | None = None
    taxa_prefixada_anual_percentual: float | None = None
    base_dias_uteis: int | None = Field(None, gt=0)
    capitalizacao: str | None = None
    metodologia_juros: str | None = None
    formula_juros: str | None = None
    periodicidade_juros: str | None = None


class AmortizationInstallment(StrictModel):
    data: date
    percentual: float = Field(ge=0, le=100)
    base: str


class AmortizationData(StrictModel):
    metodologia_amortizacao: str | None = None
    parcelas_amortizacao: list[AmortizationInstallment] = Field(default_factory=list)


class Evidence(StrictModel):
    field: str
    chunk_id: str
    quote: str = Field(min_length=12)


class ExtractionResponse(StrictModel):
    evidence: list[Evidence] = Field(default_factory=list)
    needs_more_context: bool = False
    search_query: str | None = None


class IdentificationResponse(ExtractionResponse):
    data: IdentificationData


class DatesValuesResponse(ExtractionResponse):
    data: DatesValuesData


class InterestCorrectionResponse(ExtractionResponse):
    data: InterestCorrectionData


class AmortizationResponse(ExtractionResponse):
    data: AmortizationData


SCHEMAS = {'identification': IdentificationResponse, 'dates_values': DatesValuesResponse,
           'interest_correction': InterestCorrectionResponse, 'amortization': AmortizationResponse}

DATA_SCHEMAS = {'identification': IdentificationData, 'dates_values': DatesValuesData,
                'interest_correction': InterestCorrectionData, 'amortization': AmortizationData}

STAGES = tuple(SCHEMAS)

INITIAL_QUERIES = {
    "identification": [
        "Preâmbulo da escritura identificação "
        "qualificação e razão social da emissora CNPJ",

        "Características da emissão quantidade "
        "de séries Primeira Série ou Série Única"
    ],

    "dates_values": [
        "Data de emissão das debêntures",

        "Prazo e data de vencimento das "
        "debêntures da Primeira Série",

        "Valor Nominal Unitário das debêntures "
        "na data de emissão",

        "Valor total da emissão quantidade "
        "de debêntures da Primeira Série"
    ],

    "interest_correction": [
        "Atualização monetária do Valor Nominal "
        "Unitário índice de correção monetária",

        "Remuneração juros remuneratórios "
        "Taxa DI CDI IPCA spread taxa prefixada",

        "Metodologia de cálculo dos juros "
        "capitalização fórmula base de dias úteis",

        "Periodicidade e datas de pagamento "
        "da remuneração da Primeira Série"
    ],

    "amortization": [
        "Amortização do Valor Nominal Unitário "
        "das debêntures da Primeira Série",

        "Cronograma tabela de amortização "
        "datas parcelas percentuais",

        "Base de incidência das parcelas "
        "de amortização saldo devedor "
        "ou valor nominal original"
    ]
}

FIELD_QUERIES = {
    'data_emissao':
        'para todos os fins e efeitos legais data de emissão',

    'data_vencimento':
        'prazo e data de vencimento debêntures primeira série',

    'valor_nominal_unitario':
        'valor nominal unitário na data de emissão',

    'spread_anual_percentual':
        'sobretaxa spread ao ano remuneração primeira série',

    'parcelas_amortizacao':
        'tabela datas percentuais amortização primeira série saldo'
}

REQUIRED_FIELDS = {'identification': ['emissor', 'serie'],
                   'dates_values': ['data_emissao', 'data_vencimento', 'valor_nominal_unitario'],
                   'interest_correction': ['possui_correcao_monetaria', 'metodologia_juros'],
                   'amortization': ['metodologia_amortizacao', 'parcelas_amortizacao']}


def missing_fields(stage: str, data: dict) -> list[str]:
    fields = list(REQUIRED_FIELDS[stage])
    if stage == 'interest_correction':
        if data.get('possui_correcao_monetaria') is True:
            fields.append('indice_correcao')
        if data.get('taxa_prefixada_anual_percentual') is None:
            fields.append('indexador')
    return [field for field in fields if data.get(field) is None or data.get(field) == [] or data.get(field) == '']


class Finding(StrictModel):
    stage: str
    field: str
    kind: Literal['missing', 'conflict', 'unsupported', 'instruction']
    reason: str
    extracted_value: object = None
    proposed_value: object = None


class RouteDecision(StrictModel):
    action: Literal['REEXTRACT', 'REVALIDATE', 'CONSENSUS', 'AUDIT', 'HUMAN']
    stage: Literal['identification', 'dates_values', 'interest_correction', 'amortization']
    reason: str


class AuditDecision(StrictModel):
    violations: list[str] = Field(default_factory=list)


class ReviewEdit(StrictModel):
    stage: Literal['identification', 'dates_values', 'interest_correction', 'amortization']
    field: str
    value: object
    evidence: list[Evidence] = Field(default_factory=list)


class ReviewDecision(StrictModel):
    decision: Literal['APPROVE', 'REJECT', 'EDIT']
    reason: str = Field(min_length=3, max_length=2000)
    edits: list[ReviewEdit] = Field(default_factory=list)


class ContractResult(StrictModel):
    contract_id: str
    status: Literal['APPROVED', 'REJECTED', 'NEEDS_REVIEW', 'FAILED']
    stages: dict
    findings: list[dict]
    consensus: list[dict]
    audit: dict
    review: dict | None = None
    errors: list[str] = Field(default_factory=list)