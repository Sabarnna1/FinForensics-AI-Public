from pathlib import Path
import shutil

import pytest

from scripts import evaluate_phase25 as evaluation


def test_frozen_scope_is_reproducible_and_rejects_key_edits(tmp_path, monkeypatch):
    cases, key, design, freeze = evaluation.checked_inputs()
    assert evaluation.frozen_identity(cases) == freeze["identity"]
    assert len(key["cases"]) == 5
    assert design["proposed_hosted_cases"] == ["E25-CASH", "E25-AUDIT"]
    assert all(case["issuer"].startswith("Synthetic ") for case in cases["cases"])
    for name in (*evaluation.IDENTITY_FILES, "freeze.json"):
        shutil.copy(evaluation.FIXTURES / name, tmp_path / name)
    monkeypatch.setattr(evaluation, "FIXTURES", tmp_path)
    key["cases"]["E25-CASH"]["flags"] = []
    evaluation.save(tmp_path / "reviewer-key.json", key)
    with pytest.raises(ValueError, match="Frozen inputs"):
        evaluation.checked_inputs()


def test_retrieval_denominators_preserve_negatives_and_duplicate_anchors():
    assert evaluation.retrieval_score([[1]], [1])["precision"] == 1
    result = evaluation.retrieval_score([[2], [2], [1]], [1, 2])
    assert result["precision"] == pytest.approx(2 / 3)
    assert result["recall"] == 1 and result["rr"] == 1
    result = evaluation.retrieval_score([], [1])
    assert result["precision"] is None and result["hit"] == 0
    result = evaluation.retrieval_score([[2]], [])
    assert result["state"] == "negative" and result["returned"] == 1 and result["recall"] is None


def test_independent_missingness_and_no_gold_in_source():
    cases, key, _, _ = evaluation.checked_inputs()
    case = next(row for row in cases["cases"] if row["id"] == "E25-SCOPE")
    previous, current = (evaluation.statement(cases, case, latest) for latest in (False, True))
    values, flags = evaluation.reference_values(previous, current)
    assert values["CASH"] is values["ACC"] is values["BENEISH"] is None
    assert flags == key["cases"][case["id"]]["flags"]
    assert set(case) == {"id", "issuer", "task", "previous", "current", "filing_year", "pages"}
    assert Path(evaluation.FIXTURES / "reviewer-key.json").read_bytes() not in evaluation.source_pdf(case)
