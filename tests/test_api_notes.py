"""API tests for Phase 2: upload a lecture PDF -> chat with citations -> quiz -> answers logged through
/log_answer -> the review queue. Fast settings: hashed-keyword embeddings, offline (no Claude), keyword mood
model. SQLite by default; scripts/test_postgres.py runs this file on PostgreSQL + pgvector too."""

import os
import uuid
from datetime import UTC, datetime, timedelta

import pymupdf
import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.settings import Settings
from stressbuddies.notes.sample_lectures import build_deck_pdf
from stressbuddies.paths import MODELS

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    d = tmp_path_factory.mktemp("pdfs")
    return {k: build_deck_pdf(k, d / f"{k}.pdf").read_bytes() for k in ("opamp", "laplace")}


@pytest.fixture
def client(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    settings = Settings(database_url=url, models_dir=MODELS, mood_text_model="lexicon", notes_embedder="hashing",
                        llm_mode="offline")
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture
def user():
    return f"student-{uuid.uuid4().hex[:8]}"


def upload(client, user, data, name="opamp.pdf", course="EE 2xxx Electronics"):
    return client.post("/documents", data={"user_id": user, "course": course},
                       files={"file": (name, data, "application/pdf")})


def test_upload_parses_chunks_and_dedupes(client, user, pdfs):
    r = upload(client, user, pdfs["laplace"], "laplace.pdf", course="Signals")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["n_pages"] == 16 and doc["n_chunks"] == 15 and doc["pages_without_text"] == [15]
    assert doc["course"] == "signals" and doc["embedder"] == "hashing" and doc["created"]
    assert doc["languages"]["mixed"] > 5
    again = upload(client, user, pdfs["laplace"], "copy.pdf", course="Signals")
    assert again.status_code == 200 and again.json()["id"] == doc["id"] and not again.json()["created"]
    listed = client.get("/documents", params={"user_id": user}).json()["items"]
    assert [d["id"] for d in listed] == [doc["id"]]


def test_image_only_deck_is_searchable_and_quizzable(client, user):
    with pymupdf.open() as slides, pymupdf.open() as pdf:
        for title, body in [("Computer science", "Lecture notes"),
                            ("Data structures", "Stack: a collection where the last item added is removed first")]:
            slide = slides.new_page(width=960, height=540)
            slide.insert_text((60, 90), title, fontsize=36)
            slide.insert_text((60, 185), body, fontsize=24)
            page = pdf.new_page(width=960, height=540)
            page.insert_image(page.rect, pixmap=slide.get_pixmap(dpi=144))
        result = upload(client, user, pdf.tobytes(), "slides.pdf", course="CS")
    assert result.status_code == 201, result.text
    doc = result.json()
    assert doc["ocr_pages"] == [1, 2] and doc["pages_without_text"] == []
    assert client.get("/documents", params={"user_id": user}).json()["items"][0]["ocr_pages"] == [1, 2]
    chat = client.post("/chat", json={"user_id": user, "message": "What is a stack?"}).json()
    assert chat["citations"][0]["page"] == 2
    quiz = client.post(f"/documents/{doc['id']}/quiz", json={"user_id": user}).json()
    assert quiz["n_questions"] > 0 and quiz["concepts"][0]["pages"] == [2]


def test_bad_uploads(client, user):
    assert upload(client, user, b"hello, not a pdf", "a.txt").status_code == 415
    assert upload(client, user, b"%PDF-1.7 broken", "b.pdf").status_code == 422


def test_chat_cites_the_page_and_knows_what_is_not_in_the_notes(client, user, pdfs):
    upload(client, user, pdfs["opamp"])
    r = client.post("/chat", json={"user_id": user, "message": "What is slew rate?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "offline" and body["grounded"] and body["in_notes"]
    assert body["citations"][0]["page"] == 13 and "[1]" in body["answer"]
    assert body["retrieved"][0]["page"] == 13
    off = client.post("/chat", json={"user_id": user, "message": "How does TCP congestion control work?"}).json()
    assert not off["in_notes"] and not off["citations"]


def test_chat_distress_check_comes_first(client, user, pdfs):
    upload(client, user, pdfs["opamp"])
    body = client.post("/chat", json={"user_id": user, "message": "I want to kill myself"}).json()
    assert body["mode"] == "support" and not body["citations"]
    assert body["support"]["stop_study_tips"] and body["support"]["contacts"]


def test_other_users_documents_are_invisible(client, user, pdfs):
    doc = upload(client, user, pdfs["opamp"]).json()
    other = f"{user}-other"
    r = client.post("/chat", json={"user_id": other, "message": "slew rate?", "document_ids": [doc["id"]]})
    assert r.status_code == 404
    assert client.delete(f"/documents/{doc['id']}", params={"user_id": other}).status_code == 404
    assert client.get("/documents", params={"user_id": other}).json()["items"] == []


def test_quiz_loop_feeds_the_models(client, user, pdfs):
    doc = upload(client, user, pdfs["opamp"]).json()
    gen = client.post(f"/documents/{doc['id']}/quiz", json={"user_id": user}).json()
    assert gen["mode"] == "rules" and gen["n_questions"] >= 12
    assert all(c["concept_id"].startswith("ee-2xxx-electronics:") for c in gen["concepts"])
    assert client.post(f"/documents/{doc['id']}/quiz", json={"user_id": user}).json()["mode"] == "existing"

    quiz = client.get("/quiz/next", params={"user_id": user, "n": 5, "at": T0.isoformat()}).json()["items"]
    assert len(quiz) == 5 and {q["reason"] for q in quiz} == {"new concept"}
    assert {q["reason_kind"] for q in quiz} == {"new"}
    assert len({q["concept_id"] for q in quiz}) == 5  # one question per concept
    assert all("answer" not in q for q in quiz)  # no answer key in the quiz

    mcq = next(q for q in quiz if q["kind"] == "mcq")
    wrong = (client.get("/quiz/next", params={"user_id": user, "n": 50, "at": T0.isoformat()}).json()["items"])
    short = next(q for q in wrong if q["kind"] == "short")
    # answer the multiple-choice one right (the answer key comes back after answering)
    first = client.post("/quiz/answer", json={"user_id": user, "question_id": mcq["question_id"], "choice": 0,
                                              "response_time": 6.5, "timestamp": T0.isoformat()}).json()
    right_choice = first["answer_index"]
    if not first["correct"]:
        first = client.post("/quiz/answer", json={"user_id": user, "question_id": mcq["question_id"],
                                                  "choice": right_choice, "response_time": 5.0,
                                                  "timestamp": (T0 + timedelta(minutes=1)).isoformat()}).json()
    assert first["correct"] and first["graded_by"] == "choice"
    assert first["citation"]["page"] == mcq["page"] and first["logged"]["concept_id"] == mcq["concept_id"]
    assert 0 < first["logged"]["p_recall_now"] < 1 and 0 < first["logged"]["mastery"] < 1
    # a wrong short answer
    bad = client.post("/quiz/answer", json={"user_id": user, "question_id": short["question_id"],
                                            "answer": "no idea", "timestamp": T0.isoformat()}).json()
    assert not bad["correct"] and bad["correct_answer"]
    # both answers are in the Phase 1 answer log -> mastery + review queue know these concepts
    mastery = {m["concept_id"] for m in client.get("/mastery", params={"user_id": user}).json()["items"]}
    assert {mcq["concept_id"], short["concept_id"]} <= mastery
    # a day later the concept answered wrong is fading: it comes first, as a review
    later = client.get("/quiz/next", params={"user_id": user, "n": 3,
                                             "at": (T0 + timedelta(days=1)).isoformat()}).json()["items"]
    assert later[0]["concept_id"] == short["concept_id"] and later[0]["reason"].startswith("review")
    assert later[0]["reason_kind"] == "review"
    assert later[0]["p_recall"] < 0.9


def test_quiz_kind_filters_before_limiting_the_round(client, user, pdfs):
    doc = upload(client, user, pdfs["opamp"]).json()
    client.post(f"/documents/{doc['id']}/quiz", json={"user_id": user})
    params = {"user_id": user, "document_id": doc["id"], "n": 2}
    for kind in ("short", "mcq"):
        items = client.get("/quiz/next", params={**params, "kind": kind}).json()["items"]
        assert len(items) == 2 and {q["kind"] for q in items} == {kind}
    assert client.get("/quiz/next", params={**params, "kind": "bad"}).status_code == 422


def test_rebuild_quiz_keeps_history_and_scopes_new_questions(client, user, pdfs):
    ids = [upload(client, user, pdfs[k], f"{k}.pdf", course=k).json()["id"] for k in ("laplace", "opamp")]
    for doc_id in ids:
        client.post(f"/documents/{doc_id}/quiz", json={"user_id": user})
    url = f"/documents/{ids[1]}/quiz"
    params = {"user_id": user, "document_id": ids[1], "n": 50}
    original = client.get("/quiz/next", params=params).json()["items"]
    qid = original[0]["question_id"]
    assert client.post("/quiz/answer", json={"user_id": user, "question_id": qid, "choice": 0}).is_success
    empty = client.post(url, json={"user_id": user, "regenerate": True, "pages": [999]}).json()
    assert empty["mode"] == "existing" and empty["n_questions"] == len(original)
    result = client.post(url, json={"user_id": user, "regenerate": True}).json()
    updated = client.get("/quiz/next", params=params).json()["items"]
    assert len(updated) == result["n_questions"] == len(original)
    assert {q["document_id"] for q in updated} == {ids[1]}
    assert not {q["question_id"] for q in updated}.intersection(q["question_id"] for q in original)
    assert client.get("/documents", params={"user_id": user}).json()["items"][1]["n_questions"] == len(updated)
    assert client.get("/mastery", params={"user_id": user}).json()["items"]


def test_new_concepts_interleave_lectures(client, user, pdfs):
    ids = [upload(client, user, pdfs[k], f"{k}.pdf", course=k).json()["id"] for k in ("laplace", "opamp")]
    for i in ids:
        client.post(f"/documents/{i}/quiz", json={"user_id": user})
    quiz = client.get("/quiz/next", params={"user_id": user, "n": 4}).json()["items"]
    assert [q["document_id"] for q in quiz] == [ids[0], ids[1], ids[0], ids[1]]


def test_mcq_needs_a_choice_and_unknown_question_is_404(client, user, pdfs):
    doc = upload(client, user, pdfs["opamp"]).json()
    client.post(f"/documents/{doc['id']}/quiz", json={"user_id": user})
    quiz = client.get("/quiz/next", params={"user_id": user, "n": 20}).json()["items"]
    mcq = next(q for q in quiz if q["kind"] == "mcq")
    assert client.post("/quiz/answer", json={"user_id": user, "question_id": mcq["question_id"]}).status_code == 422
    assert client.post("/quiz/answer", json={"user_id": f"{user}-x", "question_id": mcq["question_id"],
                                             "choice": 0}).status_code == 404


def test_delete_document_keeps_the_learning_history(client, user, pdfs):
    doc = upload(client, user, pdfs["opamp"]).json()
    client.post(f"/documents/{doc['id']}/quiz", json={"user_id": user})
    q = client.get("/quiz/next", params={"user_id": user, "n": 1}).json()["items"][0]
    client.post("/quiz/answer", json={"user_id": user, "question_id": q["question_id"], "choice": 0,
                                      "answer": None})
    r = client.delete(f"/documents/{doc['id']}", params={"user_id": user}).json()
    assert r["chunks_deleted"] == 15 and r["questions_deleted"] >= 12 and r["answers_kept"] == 1
    assert client.get("/documents", params={"user_id": user}).json()["items"] == []
    assert client.get("/quiz/next", params={"user_id": user}).json()["items"] == []
    chat = client.post("/chat", json={"user_id": user, "message": "slew rate?"}).json()
    assert not chat["in_notes"] and not chat["retrieved"]


def test_health_lists_notes_models(client):
    models = client.get("/health").json()["models"]
    assert models["notes_search"].startswith("hashing") and models["llm"].startswith("offline")


def test_concept_catalog_and_single_concept_quiz(client, user, pdfs):
    assert client.get("/concepts", params={"user_id": user}).json()["items"] == []
    doc = upload(client, user, pdfs["opamp"]).json()
    client.post(f"/documents/{doc['id']}/quiz", json={"user_id": user})
    items = client.get("/concepts", params={"user_id": user}).json()["items"]
    assert len(items) >= 6 and all(c["name"] for c in items)
    assert sum(c["n_questions"] for c in items) == client.get("/documents", params={"user_id": user}).json()[
        "items"][0]["n_questions"]  # concepts whose questions all failed validation show 0
    assert items[0]["documents"][0]["document_id"] == doc["id"] and items[0]["documents"][0]["pages"]
    pick = next(c for c in items if c["n_questions"] >= 2)
    quiz = client.get("/quiz/next", params={"user_id": user, "n": 10, "concept_id": pick["concept_id"]}).json()
    assert {q["concept_id"] for q in quiz["items"]} == {pick["concept_id"]}
    assert len(quiz["items"]) == pick["n_questions"]  # every question of that concept, nothing else
    assert client.get("/quiz/next", params={"user_id": user, "concept_id": "nope:x"}).json()["items"] == []
    assert client.get("/concepts", params={"user_id": f"{user}-other"}).json()["items"] == []
