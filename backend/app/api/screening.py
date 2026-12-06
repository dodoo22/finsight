from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import available_periods, dataset_dep, parse_definition
from app.explain.explainer import explain_result
from app.indicators.dataset import Dataset
from app.interaction.diagnostics import analyze
from app.research.sensitivity import weight_sensitivity
from app.rules.engine import RuleEngine
from app.rules.validator import validate_definition
from app.screening.ranking import evaluate_company, screen

router = APIRouter(prefix="/api", tags=["screening"])


class DefinitionBody(BaseModel):
    definition: dict


class PreviewBody(DefinitionBody):
    include_results: bool = True
    include_conditions: bool = True


class ExplainBody(DefinitionBody):
    code: str


@router.post("/rules/validate")
def validate(body: DefinitionBody, ds: Dataset = Depends(dataset_dep)):
    return validate_definition(body.definition, available_periods(ds), ds.industries).public()


@router.post("/screen/preview")
def preview(body: PreviewBody, ds: Dataset = Depends(dataset_dep)):
    """Run an unsaved definition (used by the builder for live counts). Nothing is stored."""
    res = validate_definition(body.definition, available_periods(ds), ds.industries)
    if not res.valid:
        return {"validation": res.public(), "counts": None, "results": []}
    out = screen(ds, res.definition)
    if not body.include_results:
        out["results"] = []
    elif not body.include_conditions:
        for r in out["results"]:
            r.pop("conditions", None)
    out["validation"] = res.public()
    return out


@router.post("/screen/diagnose")
def diagnose(body: DefinitionBody, ds: Dataset = Depends(dataset_dep)):
    d, _ = parse_definition(body.definition, ds)
    return analyze(ds, d)


@router.post("/screen/explain")
def explain(body: ExplainBody, ds: Dataset = Depends(dataset_dep)):
    if body.code not in ds.companies:
        raise HTTPException(404, "找不到公司")
    d, _ = parse_definition(body.definition, ds)
    r = evaluate_company(RuleEngine(ds, d), body.code)
    return {"result": r, "explanation": explain_result(r, d, ds)}


@router.post("/screen/sensitivity")
def sensitivity(body: DefinitionBody, ds: Dataset = Depends(dataset_dep)):
    d, _ = parse_definition(body.definition, ds)
    return weight_sensitivity(RuleEngine(ds, d))
