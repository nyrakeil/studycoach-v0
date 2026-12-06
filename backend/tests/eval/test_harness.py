# Owner: B
"""S-040: metrics, dataset validation and the harness, offline (fake LLM; fixture data in tmp dirs only).
The fixture datasets below exist only to test the code; they are never written to eval/results/."""
import json
import logging
import uuid

import pytest
import yaml

from app.contracts.common import LLMError
from eval import agreement, harness, metrics
from eval.configs import CONFIGS, parse_configs
from eval.datasets import DatasetError, gold_label, load


# ---- metrics ----------------------------------------------------------------------------

def test_ranking_metrics():
    ranks = [1, 3, None, 2]
    assert metrics.hit_at_k(ranks, 1) == 0.25 and metrics.hit_at_k(ranks, 3) == 0.75
    assert metrics.mrr(ranks) == pytest.approx((1 + 1 / 3 + 0 + 0.5) / 4)
    assert metrics.percentile([1, 2, 3, 4], 50) == 2.5 and metrics.percentile([5], 95) == 5


def test_kappa_known_values():
    # po = 35/50 = 0.7; pe = 0.7*0.6 + 0.3*0.4 = 0.54 -> kappa = 0.16/0.46
    a = ["y"] * 25 + ["y"] * 10 + ["n"] * 5 + ["n"] * 10
    b = ["y"] * 25 + ["n"] * 10 + ["y"] * 5 + ["n"] * 10
    assert metrics.cohens_kappa(a, b) == pytest.approx(0.16 / 0.46)
    assert metrics.cohens_kappa(["x", "x"], ["x", "x"]) == 1.0
    with pytest.raises(ValueError):
        metrics.cohens_kappa(["a"], [])


def test_bootstrap_needs_five_items_and_is_deterministic():
    assert metrics.bootstrap_ci([1.0, 0.0]) is None
    vals = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0]
    lo, hi = metrics.bootstrap_ci(vals)
    assert 0.0 <= lo <= metrics.mean(vals) <= hi <= 1.0 and metrics.bootstrap_ci(vals) == (lo, hi)
    assert metrics.summary([])["value"] is None


def test_configs():
    assert list(CONFIGS) == ["C0", "C1", "C2", "A1", "A2", "A3", "A4"]
    assert not CONFIGS["A4"].retrieval and not CONFIGS["A1"].memory
    with pytest.raises(ValueError):
        parse_configs("C1,X9")


# ---- datasets ---------------------------------------------------------------------------

def write(tmp_path, data, name="d.yaml"):
    p = tmp_path / name
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    return p


GRADING_ITEM = {"id": "g1", "split": "test", "question": "q?", "expected_answer": "e", "rubric": ["r"],
                "answer": "a", "labels": {"A": "correct", "B": "correct"}}


@pytest.mark.parametrize("change,msg", [
    ({"split": "train"}, "split"), ({"labels": {"A": "maybe"}}, "label"), ({"rubric": "r"}, "rubric"),
    ({"answer": ""}, "missing"),
])
def test_dataset_validation_errors(tmp_path, change, msg):
    with pytest.raises(DatasetError, match=msg):
        load(write(tmp_path, {"dataset": "grading", "items": [{**GRADING_ITEM, **change}]}))


def test_dataset_structure_errors(tmp_path):
    with pytest.raises(DatasetError):
        load(write(tmp_path, {"dataset": "nope", "items": [GRADING_ITEM]}))
    with pytest.raises(DatasetError):
        load(write(tmp_path, {"dataset": "grading", "items": [GRADING_ITEM, GRADING_ITEM]}))
    with pytest.raises(DatasetError):
        load(write(tmp_path, {"dataset": "retrieval", "documents": [],
                              "items": [{"id": "r1", "split": "dev", "question": "q", "gold": [{"doc_key": "x",
                                                                                                 "pages": [1]}]}]}))
    with pytest.raises(DatasetError):
        load(write(tmp_path, {"dataset": "qa", "items": [{"id": "q1", "split": "dev", "question": "q",
                                                          "in_scope": True}]}))


@pytest.mark.parametrize("kind,item", [
    ("diagnosis", {"question": "q", "student_answer": "a", "labels": {"A": "llm.x.y"}}),
    ("recurrence", {"learner": "l1", "steps": [{"q": "q"}]}),
    ("policy", {"signals": {"repeat_count": 2}, "gold_intervention": "contrastive"}),
])
def test_a_dataset_kinds_are_validated(tmp_path, kind, item):
    """INTEGRATION_PLAN §6.2: A's kinds go through the same checks as B's."""
    ok = load(write(tmp_path, {"dataset": kind, "items": [{"id": "1", "split": "dev", **item}]}))
    assert ok.kind == kind and ok.review_status == "draft"
    first = next(iter(item))
    bad = {k: v for k, v in item.items() if k != first}
    with pytest.raises(DatasetError, match="missing"):
        load(write(tmp_path, {"dataset": kind, "items": [{"id": "1", "split": "dev", **bad}]}, "b.yaml"))
    with pytest.raises(DatasetError, match="split"):
        load(write(tmp_path, {"dataset": kind, "items": [{"id": "1", "split": "x", **item}]}, "c.yaml"))


def test_gold_label():
    assert gold_label(GRADING_ITEM) == "correct"
    assert gold_label({**GRADING_ITEM, "labels": {"A": "correct", "B": "incorrect"}}) is None
    assert gold_label({**GRADING_ITEM, "labels": {"A": "correct", "B": "incorrect"}, "gold": "incorrect"}) == "incorrect"


def test_templates_load():
    for name in ("qa.template.yaml", "grading.template.yaml"):
        assert load(f"eval/datasets/{name}").review_status == "draft"


def test_agreement(tmp_path, capsys):
    items = [{**GRADING_ITEM, "id": f"g{i}", "labels": {"A": a, "B": b}}
             for i, (a, b) in enumerate([("correct", "correct"), ("incorrect", "incorrect"),
                                         ("correct", "incorrect"), ("partially_correct", "partially_correct")])]
    r = agreement.agreement(items, "A", "B")
    assert r["n"] == 4 and r["raw_agreement"] == 0.75 and [d["id"] for d in r["disagreements"]] == ["g2"]
    assert agreement.main([str(write(tmp_path, {"dataset": "grading", "items": items}))]) == 0
    assert json.loads(capsys.readouterr().out)["n"] == 4


# ---- harness ----------------------------------------------------------------------------

class FakeLLM:
    def __init__(self, fn):
        self.fn, self.calls = fn, []

    def __call__(self, *, task, system, blocks, output_model, max_tokens):
        self.calls.append(task)
        r = self.fn(task, blocks)
        if isinstance(r, Exception):
            raise r
        return output_model.model_validate(r)


def grading_ds(tmp_path, status="reviewed"):
    items = [{**GRADING_ITEM, "id": f"g{i}", "answer": ans, "labels": labels}
             for i, (ans, labels) in enumerate([
                 ("right", {"A": "correct", "B": "correct"}), ("wrong", {"A": "incorrect", "B": "incorrect"}),
                 ("boom", {"A": "incorrect", "B": "partially_correct"}), ("right", {"A": "correct"})])]
    items.append({**GRADING_ITEM, "id": "dev1", "split": "dev"})
    return write(tmp_path, {"dataset": "grading", "review_status": status, "items": items})


def grader(task, blocks):
    ans = blocks[-1].text
    if ans == "boom":
        return LLMError("unavailable")
    return {"verdict": "correct" if ans == "right" else "incorrect", "score": 1.0, "feedback": "f"}


def results(out_dir):
    return {p.name.split("_")[1]: json.loads(p.read_text(encoding="utf-8")) for p in out_dir.glob("*.json")}


def test_grading_run_writes_results_with_failures_counted(tmp_path):
    out = tmp_path / "out"
    llm = FakeLLM(grader)
    assert harness.main(["--dataset", str(grading_ds(tmp_path)), "--configs", "C2,C0", "--split", "test",
                         "--live", "--out-dir", str(out)], call_llm=llm) == 0
    r = results(out)
    c2, c0 = r["C2"], r["C0"]
    assert c2["status"] == "completed" and c2["n_items"] == 4 and c2["draft"] is False
    m = c2["metrics"]
    assert m["failure_rate"] == 0.25 and m["llm_vs_gold_accuracy"]["value"] == 1.0
    assert m["human_human"] == {"kappa": pytest.approx(m["human_human"]["kappa"]), "n": 3}
    assert m["needs_adjudication"] == 1  # g2 disagrees and has no gold
    assert c2["usage"]["llm_calls"] == 0 and c2["dataset_sha256"] and "git_commit" in c2
    assert c0["status"] == "not_available"


def test_test_split_refuses_draft_and_no_live_skips(tmp_path):
    out = tmp_path / "out"
    llm = FakeLLM(grader)
    harness.main(["--dataset", str(grading_ds(tmp_path, "draft")), "--configs", "C2", "--split", "test", "--live",
                  "--out-dir", str(out)], call_llm=llm)
    assert results(out)["C2"]["status"] == "refused" and llm.calls == []
    out2 = tmp_path / "out2"
    harness.main(["--dataset", str(grading_ds(tmp_path)), "--configs", "C2", "--split", "test",
                  "--out-dir", str(out2)], call_llm=llm)
    assert results(out2)["C2"]["status"] == "skipped" and llm.calls == []


def test_cli_errors(tmp_path, capsys):
    assert harness.main(["--dataset", str(tmp_path / "missing.yaml")]) == 2
    qa = write(tmp_path, {"dataset": "qa", "items": [{"id": "q", "split": "dev", "question": "q", "in_scope": False}]})
    assert harness.main(["--dataset", str(qa)]) == 2  # --user-id required


def test_token_counter_reads_llm_usage_records():
    c = harness.TokenCounter()
    log = logging.getLogger(harness.USAGE_LOGGER)
    log.addHandler(c)
    log.setLevel(logging.INFO)
    try:
        log.info("llm usage task=%s", "t", extra={"llm_usage": {"input_tokens": 120, "output_tokens": 30}})
        log.info("llm usage task=%s", "t", extra={"llm_usage": {"input_tokens": None, "output_tokens": 5}})
        log.info("something else")  # no llm_usage -> ignored
        log.info("claude call model=%s stop_reason=%s input_tokens=%s output_tokens=%s", "m", "end_turn", 9, 9)
    finally:
        log.removeHandler(c)
        log.setLevel(logging.NOTSET)
    assert c.as_dict() == {"llm_calls": 2, "input_tokens": 120, "output_tokens": 35}


def test_harness_counts_tokens_through_the_real_llm_client(tmp_path, mock_api):
    """INTEGRATION_PLAN §6.3: a run through ports.call_structured -> app.llm.client (HTTP mocked) counts
    non-zero tokens. Before the switch, every run after the merge would have reported 0."""
    from app.learning import ports

    mock_api.respond(text=json.dumps({"verdict": "correct", "score": 1.0, "feedback": "f"}))
    out = tmp_path / "out"
    assert harness.main(["--dataset", str(grading_ds(tmp_path)), "--configs", "C2", "--split", "test",
                         "--live", "--out-dir", str(out)], call_llm=ports.call_structured) == 0
    c2 = results(out)["C2"]
    assert c2["status"] == "completed"
    n = len(mock_api.requests)
    assert n >= 4  # one per graded test item (repairs would add more)
    assert c2["usage"] == {"llm_calls": n, "input_tokens": 100 * n, "output_tokens": 50 * n}


# ---- DB-backed runners (needs TEST_DATABASE_URL) -----------------------------------------

SDPA = ("Scaled dot-product attention divides query-key scores by the square root of d_k so the softmax does not "
        "saturate. ")
TEMP = "Sampling temperature divides logits before the softmax; higher temperature flattens the distribution. "


@pytest.fixture
def eval_db(llm_db, b_pending_schema, monkeypatch):
    import hashlib

    from app import config
    from app.knowledge import ingestion, retrieval
    from app.knowledge.embeddings import HashEmbedder
    from eval.synthetic_pdf import make_pdf_from_pages

    # hash embedder scores are low; zero thresholds so sufficiency never decides these runner tests
    monkeypatch.setenv("RETRIEVAL_TAU1", "0.0")
    monkeypatch.setenv("RETRIEVAL_TAU2", "-1")  # signed hashing can score below 0
    config.get_settings.cache_clear()
    emb = HashEmbedder()
    monkeypatch.setattr(retrieval, "get_embedder", lambda: emb)
    user = uuid.uuid4()
    data = make_pdf_from_pages([SDPA * 10, TEMP * 10, "Logistics and exam dates. " * 40])
    acc = ingestion.accept_upload(llm_db, user_id=user, course_id="llm", filename="f.pdf", data=data)
    ingestion.ingest_document(llm_db, document_id=acc.document.id, user_id=user, data=data, embedder=emb)
    yield llm_db, user, hashlib.sha256(data).hexdigest()
    monkeypatch.undo()
    config.get_settings.cache_clear()


def test_retrieval_runner_hit_at_k(eval_db, tmp_path):
    db, user, sha = eval_db
    ds = write(tmp_path, {"dataset": "retrieval", "review_status": "reviewed",
                          "documents": [{"doc_key": "lec", "sha256": sha}],
                          "items": [{"id": "r1", "split": "test", "question": "why divide by square root of d_k",
                                     "gold": [{"doc_key": "lec", "pages": [1]}]},
                                    {"id": "r2", "split": "test", "question": "sampling temperature flattens logits",
                                     "gold": [{"doc_key": "lec", "pages": [2]}]}]})
    out = tmp_path / "out"
    assert harness.main(["--dataset", str(ds), "--configs", "C1,C0", "--split", "test", "--user-id", str(user),
                         "--out-dir", str(out)], session_factory=lambda: db) == 0
    r = results(out)
    assert r["C1"]["metrics"]["hit@1"]["value"] == 1.0 and r["C1"]["metrics"]["mrr"]["value"] == 1.0
    assert r["C0"]["status"] == "not_available"  # no retrieval in C0


def test_retrieval_runner_requires_ingested_documents(eval_db, tmp_path):
    db, _, sha = eval_db
    ds = write(tmp_path, {"dataset": "retrieval", "review_status": "reviewed",
                          "documents": [{"doc_key": "lec", "sha256": sha}],
                          "items": [{"id": "r1", "split": "test", "question": "q",
                                     "gold": [{"doc_key": "lec", "pages": [1]}]}]})
    with pytest.raises(RuntimeError, match="not ingested"):
        harness.main(["--dataset", str(ds), "--configs", "C1", "--split", "test", "--user-id", str(uuid.uuid4()),
                      "--out-dir", str(tmp_path / "o")], session_factory=lambda: db)


def test_qa_runner_c0_c1(eval_db, tmp_path):
    db, user, _ = eval_db

    def llm(task, blocks):
        if task == "eval_qa_judge":
            return {"correct": "flatten" in blocks[-1].text}
        q = blocks[0].text
        if "Australia" in q:
            return {"abstain": True}
        chunks = [b for b in blocks if b.kind == "course_material"]
        cits = [{"chunk_id": chunks[0].label.split(":", 1)[1], "quote": "Sampling temperature divides logits"}] \
            if chunks else []
        return {"abstain": False, "answer": "It flattens the distribution.", "citations": cits}

    ds = write(tmp_path, {"dataset": "qa", "review_status": "reviewed", "items": [
        {"id": "q1", "split": "test", "question": "What does sampling temperature do to the logits?", "in_scope": True,
         "reference_answer": "It divides logits and flattens the distribution."},
        {"id": "q2", "split": "test", "question": "What is the capital of Australia?", "in_scope": False}]})
    out = tmp_path / "out"
    harness.main(["--dataset", str(ds), "--configs", "C0,C1,C2", "--split", "test", "--user-id", str(user), "--live",
                  "--out-dir", str(out)], session_factory=lambda: db, call_llm=FakeLLM(llm))
    r = results(out)
    for c in ("C0", "C1"):
        m = r[c]["metrics"]
        assert m["answer_correctness_llm_judged"]["value"] == 1.0
        assert m["correct_abstention_out_of_scope"]["value"] == 1.0
    assert r["C0"]["metrics"]["citation_valid"] is None
    assert r["C1"]["metrics"]["citation_valid"]["value"] == 1.0
    assert r["C2"]["status"] == "not_available"


# ---- blind label sheets, unlabelled drafts (S-043) ------------------------------------------

UNLABELLED = {**GRADING_ITEM, "labels": {}}


def test_unlabelled_items_only_while_draft(tmp_path):
    ds = load(write(tmp_path, {"dataset": "grading", "review_status": "draft", "items": [UNLABELLED]}))
    assert gold_label(ds.items[0]) is None
    with pytest.raises(DatasetError, match="empty only while draft"):
        load(write(tmp_path, {"dataset": "grading", "review_status": "reviewed", "items": [UNLABELLED]}, "r.yaml"))


def sheet(tmp_path, who, rows, name=None):
    return write(tmp_path, {"annotator": who, "items": rows}, name or f"sheet_{who}.yaml").name


def test_label_sheets_merge_per_annotator(tmp_path):
    a = sheet(tmp_path, "A", [{"id": "g1", "answer": "a", "label": "correct"}])
    b = sheet(tmp_path, "B", [{"id": "g1", "answer": "a", "label": "partially_correct"}, ])
    ds = load(write(tmp_path, {"dataset": "grading", "label_sheets": [a, b],
                               "items": [UNLABELLED, {**UNLABELLED, "id": "g2"}]}))
    assert ds.items[0]["labels"] == {"A": "correct", "B": "partially_correct"} and ds.items[1]["labels"] == {}
    assert gold_label(ds.items[0]) is None  # disagreement -> needs adjudication
    assert agreement.agreement(ds.items, "A", "B")["n"] == 1


def test_label_sheet_null_labels_are_skipped(tmp_path):
    s = sheet(tmp_path, "B", [{"id": "g1", "label": None}])
    ds = load(write(tmp_path, {"dataset": "grading", "label_sheets": [s], "items": [UNLABELLED]}))
    assert ds.items[0]["labels"] == {}


@pytest.mark.parametrize("sheet_data,msg", [
    ({"items": [{"id": "g1", "label": "correct"}]}, "needs an annotator"),
    ({"annotator": "B", "items": [{"id": "nope", "label": "correct"}]}, "unknown item"),
    ({"annotator": "B", "items": [{"id": "g1", "label": "maybe"}]}, "not in"),
    ({"annotator": "B", "items": [{"id": "g1", "answer": "edited", "label": "correct"}]}, "answer differs"),
    ({"annotator": "A", "items": [{"id": "g1", "label": "incorrect"}]}, "differently"),
])
def test_label_sheet_errors(tmp_path, sheet_data, msg):
    s = write(tmp_path, sheet_data, "s.yaml").name
    with pytest.raises(DatasetError, match=msg):
        load(write(tmp_path, {"dataset": "grading", "label_sheets": [s], "items": [GRADING_ITEM]}))


def test_missing_label_sheet_is_an_error(tmp_path):
    with pytest.raises(DatasetError, match="label sheet"):
        load(write(tmp_path, {"dataset": "grading", "label_sheets": ["missing.yaml"], "items": [UNLABELLED]}))


def test_b_datasets_load_and_are_drafts():
    """S-042: Claude-drafted, not human-verified (verification descoped for time); held-out split present."""
    r, q, g = (load(f"eval/datasets/{n}.yaml") for n in ("retrieval", "qa", "assessment_grading"))
    assert {d.review_status for d in (r, q, g)} == {"draft"}
    assert {d.verification for d in (r, q, g)} == {"Claude-drafted, not human-verified"}
    assert len(r.items) == len(q.items) == len(g.items) == 30
    assert all(d.split("dev") and d.split("test") for d in (r, q, g))
    assert sum(1 for i in q.items if i["in_scope"] is False) == 8
    golds = [gold_label(i) for i in g.items]  # drafter's labels only, 10 of each
    assert {w for i in g.items for w in i["labels"]} == {"draft-ai"}
    assert sorted(golds.count(v) for v in ("correct", "partially_correct", "incorrect")) == [10, 10, 10]


# ---- draft datasets run with every result labelled -------------------------------------------

def test_draft_test_split_runs_with_allow_draft_and_is_labelled_everywhere(tmp_path, capsys):
    out = tmp_path / "out"
    ds = grading_ds(tmp_path, "draft")
    assert harness.main(["--dataset", str(ds), "--configs", "C2", "--split", "test", "--live", "--allow-draft",
                         "--out-dir", str(out)], call_llm=FakeLLM(grader)) == 0
    [path] = list(out.glob("*.json"))
    res = json.loads(path.read_text(encoding="utf-8"))
    assert res["status"] == "completed" and res["draft"] is True
    assert res["verification"] == harness.DRAFT_LABEL == "draft, not human-verified"
    assert res["dataset_verification"] == harness.DRAFT_LABEL  # dataset declares none -> the label
    assert path.name.endswith("_DRAFT.json") and "[draft, not human-verified]" in capsys.readouterr().out
    assert res["metrics"]["gold_annotators"] == ["A", "B"]


def test_draft_dev_split_is_labelled_and_dataset_verification_is_copied(tmp_path):
    out = tmp_path / "out"
    data = yaml.safe_load(grading_ds(tmp_path, "draft").read_text(encoding="utf-8"))
    data["verification"] = "Claude-drafted, not human-verified"
    data["items"] = [{**i, "split": "dev"} for i in data["items"]]
    ds = write(tmp_path, data, "dv.yaml")
    harness.main(["--dataset", str(ds), "--configs", "C2", "--split", "dev", "--live", "--out-dir", str(out)],
                 call_llm=FakeLLM(grader))
    res = results(out)["C2"]
    assert res["status"] == "completed" and res["verification"] == "draft, not human-verified"
    assert res["dataset_verification"] == "Claude-drafted, not human-verified"


def test_reviewed_results_carry_no_draft_label(tmp_path):
    out = tmp_path / "out"
    harness.main(["--dataset", str(grading_ds(tmp_path)), "--configs", "C2", "--split", "test", "--live",
                  "--out-dir", str(out)], call_llm=FakeLLM(grader))
    [path] = list(out.glob("*.json"))
    res = json.loads(path.read_text(encoding="utf-8"))
    assert res["draft"] is False and "verification" not in res and not path.name.endswith("_DRAFT.json")


def test_refused_draft_says_how_to_run_it(tmp_path):
    out = tmp_path / "out"
    harness.main(["--dataset", str(grading_ds(tmp_path, "draft")), "--configs", "C2", "--split", "test", "--live",
                  "--out-dir", str(out)], call_llm=FakeLLM(grader))
    res = results(out)["C2"]
    assert res["status"] == "refused" and "--allow-draft" in res["reason"] and res["draft"] is True
