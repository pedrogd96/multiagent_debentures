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
    quote: str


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
# Consultas curtas, próximas das rubricas e expressões das escrituras.
INITIAL_QUERIES = {
    'identification': [
        'preâmbulo OR "qualificação da emissora" OR "denominada Emissora"',
        '"inscrita no CNPJ" OR "inscrita no Cadastro Nacional da Pessoa Jurídica"',
        '"número de séries" OR "série única" OR "primeira série"',
    ],
    'dates_values': [
        '"data de emissão"',
        '"data de vencimento" OR "prazo de vencimento"',
        '"valor nominal unitário"',
        '"valor total da emissão" OR "montante da emissão"',
        '"quantidade de debêntures" OR "serão emitidas"',
    ],
    'interest_correction': [
        '"atualização monetária" OR "corrigido monetariamente"',
        '"remuneração das debêntures" OR "juros remuneratórios"',
        '"Taxa DI" OR CDI OR IPCA OR spread OR "taxa prefixada"',
        '"fator juros" OR "fator DI" OR "dias úteis" OR "pagamento da remuneração"',
    ],
    'amortization': [
        '"amortização do valor nominal unitário" OR "amortização do principal"',
        '"datas de amortização" OR "percentuais de amortização"',
        '"parcela única" OR "saldo do valor nominal unitário"',
    ],
}

FIELD_QUERIES = {
    'emissor': 'qualificação da emissora razão social preâmbulo escritura',
    'cnpj': 'inscrita no CNPJ doravante denominada Emissora',
    'serie': 'número de séries primeira série série única',
    'data_emissao': 'para todos os fins e efeitos legais data de emissão',
    'data_vencimento': 'prazo e data de vencimento debêntures primeira série',
    'valor_total_emissao_maximo': 'valor total da emissão montante até',
    'valor_nominal_unitario': 'valor nominal unitário na data de emissão',
    'quantidade_maxima_debentures': 'quantidade de debêntures serão emitidas até',
    'moeda': 'valor nominal unitário reais moeda nacional',
    'possui_correcao_monetaria': 'valor nominal unitário será ou não atualizado monetariamente',
    'indice_correcao': 'índice de atualização monetária do valor nominal unitário',
    'indexador': 'taxa DI CDI IPCA remuneração primeira série',
    'percentual_indexador': 'percentual das taxas DI remuneração',
    'spread_anual_percentual': 'sobretaxa spread ao ano remuneração primeira série',
    'taxa_prefixada_anual_percentual': 'juros remuneratórios taxa prefixada ao ano',
    'base_dias_uteis': 'base 252 dias úteis fórmula remuneração',
    'capitalizacao': 'exponencial cumulativa pro rata temporis capitalização',
    'metodologia_juros': 'metodologia cálculo juros remuneratórios',
    'formula_juros': 'fórmula cálculo juros fator juros fator DI fator spread',
    'periodicidade_juros': 'datas de pagamento da remuneração periodicidade',
    'metodologia_amortizacao': 'amortização do principal valor nominal unitário',
    'parcelas_amortizacao': 'tabela datas percentuais amortização primeira série saldo',
}


def queries_for_fields(stage, fields):
    queries = [FIELD_QUERIES[field] for field in fields if field in FIELD_QUERIES]
    return list(dict.fromkeys(queries)) or INITIAL_QUERIES[stage]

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
    return [field for field in fields if data.get(field) is None or data.get(field) == []
            or (isinstance(data.get(field),str) and not data[field].strip())]


class Finding(StrictModel):
    stage: str
    field: str
    kind: Literal['missing', 'conflict', 'unsupported', 'unconfirmed', 'instruction']
    reason: str
    extracted_value: object = None
    proposed_value: object = None


class RouteDecision(StrictModel):
    action: Literal['REEXTRACT', 'REVALIDATE', 'CONSENSUS', 'AUDIT', 'HUMAN']
    stage: Literal['identification', 'dates_values', 'interest_correction', 'amortization']
    reason: str


class AuditDecision(StrictModel):
    violations: list[str] = Field(default_factory=list)
    confirmed_fields: list[str] = Field(default_factory=list)
    pending_fields: list[str] = Field(default_factory=list)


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
