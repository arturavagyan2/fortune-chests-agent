"""Typed graph state and strict, provider-neutral function schemas."""
from typing import Literal, TypedDict


class ExperimentConfig(TypedDict):
    target_spins: int
    benchmark_percent: str
    return_unit: int
    currency_interpretation: str
    checkpoints: list[int]


class AgentState(TypedDict, total=False):
    run_id: str
    request: str
    mode: Literal['offline', 'llm']
    execution_backend: str
    real_llm_calls: int
    config: ExperimentConfig
    inventory: list[dict]
    experiment_id: str
    source_id: str
    progress: dict
    progress_inspected: bool
    validation: dict
    diagnosis: dict
    analysis: dict
    analysis_revision: str
    checkpoints: list[dict]
    interpretation: dict
    used_sources: list[str]
    recovery_count: int
    steps: int
    failures: int
    status: str
    error: dict
    pending: dict
    conversation: list[dict]
    report_path: str
    report_ready: bool
    fatal: bool


CONCLUSIONS = {
    'incomplete_evidence': 'Missing records, unknown bounds or unresolved issues prevent a complete-sample claim.',
    'target_unfinished': 'The requested collection target has not been demonstrated as complete.',
    'small_sample': 'The available sample is too small to characterize rare outcomes reliably.',
    'synthetic_data': 'These inputs are synthetic test fixtures, not observed game outcomes.',
    'observed_net_loss': 'The analyzed observations show a net loss over their explicitly reported scope.',
    'observed_net_gain': 'The analyzed observations show a net gain over their explicitly reported scope.',
    'intervals_withheld': 'Population confidence intervals are withheld under the stated validation or modeling conditions.',
    'benchmark_not_guaranteed': 'A theoretical benchmark does not guarantee sample convergence or future returns.',
    'no_prediction': 'The experiment describes collected outcomes and does not predict future random outcomes.',
}


def function(name, description, properties=None):
    properties = properties or {}
    return {'type':'function','name':name,'description':description,'strict':True,
            'parameters':{'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}}


SOURCE = {'source_id': {'type':'string','minLength':1,'maxLength':80}}
TOOLS = [
    function('configure_experiment','Translate the request into a validated collection goal; source configuration remains authoritative.',
             {'target_spins':{'type':'integer','minimum':1,'maximum':20000}}),
    function('discover_sources','List host-registered datasets and authorized observation sources; no arbitrary paths.'),
    function('load_dataset','Load a registered replay or existing SQLite experiment.',SOURCE),
    function('collect_live','Start one bounded, explicitly authorized observation-only workflow. Never starts spins.',SOURCE),
    function('inspect_progress','Read aggregate completed/missing counts and checkpoint coverage.'),
    function('validate_data','Validate ledger integrity and completeness without exposing rows.'),
    function('diagnose_data','Diagnose gaps, unknown bounds, errors and target shortfall; identify evidence-backed repair sources.'),
    function('recover_dataset','Replay an unused registered evidence source for the same experiment. Never fabricate repairs.',SOURCE),
    function('calculate_statistics','Invoke the deterministic engine. Partial analysis and IID assumptions require host CLI opt-ins.'),
    function('compare_checkpoints','Calculate deterministic prefix statistics only for verified reached checkpoints.'),
    function('interpret_results','Select only conclusions supported by the tool evidence. Do not calculate numbers or write predictions.',
             {'conclusions':{'type':'array','items':{'type':'string','enum':list(CONCLUSIONS)},'minItems':1,'uniqueItems':True}}),
    function('generate_report','Generate the complete local experimental report after validation, analysis, checkpoint comparison and interpretation.'),
]
SCHEMAS = {t['name']:t for t in TOOLS}
