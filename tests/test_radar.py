"""Offline tests. AWS is replaced by in-memory fakes that still check every call against
the real SDK definitions, so a misspelled parameter fails here and not after deployment."""
import gzip
import io
import json
import math
import pathlib
import re
import urllib.error

import boto3
import pytest
from botocore.validate import validate_parameters

from radar import analyze, aws, collect, process, sources

WORDS = ["memory", "stale", "approval", "cost"]


def fake_embedding(text):
    vector = [float(len(re.findall(word, text.lower()))) for word in WORDS] + [0.05]
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector]


class FakeAws:
    def __init__(self):
        self.objects, self.vectors, self.published = {}, {}, []
        self.stop_reason = "end_turn"
        self.answer = None  # function(modelId, prompt) -> dict

    def client(self, service):
        model = boto3.client(service, region_name="us-east-1").meta.service_model
        fake = self

        class Client:
            def __getattr__(self, name):
                operation = next(o for o in model.operation_names
                                 if o.lower() == name.replace("_", "").lower())

                def call(**kwargs):
                    validate_parameters(kwargs, model.operation_model(operation).input_shape)
                    return getattr(fake, name)(**kwargs)
                return call
        return Client()

    def put_object(self, Key, Body, **_):
        self.objects[Key] = Body

    def get_object(self, Key, **_):
        return {"Body": io.BytesIO(self.objects[Key])}

    def list_objects_v2(self, Prefix, ContinuationToken="0", **_):
        keys, start = sorted(k for k in self.objects if k.startswith(Prefix)), int(ContinuationToken)
        page = {"Contents": [{"Key": k} for k in keys[start:start + 2]]}  # tiny pages test the pagination
        return page | ({"NextContinuationToken": str(start + 2)} if start + 2 < len(keys) else {})

    def invoke_model(self, body, **_):
        return {"body": io.BytesIO(json.dumps({"embedding": fake_embedding(json.loads(body)["inputText"])}).encode())}

    def converse(self, modelId, messages, **_):
        answer = self.answer(modelId, messages[0]["content"][0]["text"])
        return {"stopReason": self.stop_reason, "output": {"message": {"content": [
            {"reasoningContent": {}}, {"text": json.dumps(answer)}]}}}

    def put_vectors(self, vectors, **_):
        self.vectors.update((v["key"], v) for v in vectors)

    def get_vectors(self, keys, **_):
        return {"vectors": [self.vectors[k] for k in keys]}

    def query_vectors(self, topK, queryVector, filter, **_):
        kind, first, last = (next(iter(next(iter(c.values())).values())) for c in filter["$and"])
        matches = [
            {"key": v["key"], "metadata": v["metadata"],
             "distance": 1 - sum(a * b for a, b in zip(v["data"]["float32"], queryVector["float32"]))}
            for v in self.vectors.values()
            if v["metadata"]["kind"] == kind and first <= v["metadata"]["published"] <= last]
        return {"vectors": sorted(matches, key=lambda m: m["distance"])[:topK]}

    def publish(self, **kwargs):
        self.published.append(kwargs)


class Context:
    def get_remaining_time_in_millis(self):
        return 900_000


@pytest.fixture
def fake(monkeypatch):
    fake = FakeAws()
    monkeypatch.setattr(aws, "client", fake.client)
    for name, value in {
        "DATA_BUCKET": "data", "VECTOR_BUCKET": "vectors", "VECTOR_INDEX": "statements",
        "EMBEDDING_MODEL_ID": "embed", "EMBEDDING_DIMENSION": "1024", "EXTRACTION_MODEL_ID": "small",
        "JUDGE_MODEL_ID": "judge", "EXTRACTION_EFFORT": "", "JUDGE_EFFORT": "medium", "MAX_DISTANCE": "0.2", "MIN_ITEMS": "3", "MAX_ITEMS": "40",
        "MAX_ITEMS_LIMIT": "200", "TOPIC_PATTERN": r"\bagent", "ARXIV_QUERY": "abs:agent",
        "TOPIC_ARN": "arn:aws:sns:us-east-1:123456789012:reports",
    }.items():
        monkeypatch.setenv(name, value)
    # Stand-in for the trained filter: rejects statements about cost only.
    monkeypatch.setattr(analyze, "load_filter", lambda: {"weights": [0, 0, 0, -1, 0], "threshold": -0.9})
    return fake


def paper(number, published="2026-10-05", text="agent " * 100):
    return sources.arxiv_item(f"2610.{number:05}v2", f"Agent paper {number}", text, published)


# --- sources ---------------------------------------------------------------

def test_section_parser_keeps_only_relevant_sections():
    parser = sources.SectionParser()
    parser.feed("""<h2>1 Introduction</h2><p>Intro text</p>
      <h2>5 Discussion</h2><p>Main point <math alttext="x">x y z</math>.</p>
      <h3>5.1 Scope</h3><p>Nested text</p>
      <h2>References</h2><p>Someone 2020</p>
      <h2>6 <span>Limitations</span></h2><p>Only two tools.</p>
      <h2>Appendix A</h2><p>Prompt</p>""")
    text = parser.text()
    assert all(wanted in text for wanted in ("Main point", "Nested text", "Only two tools."))
    assert not any(other in text for other in ("Intro text", "Someone 2020", "Prompt", "x y z"))


def test_arxiv_item_drops_the_version():
    item = paper(7)
    assert item["id"] == "arxiv-2610.00007"
    assert item["url"] == "https://arxiv.org/abs/2610.00007"


def test_read_feed_handles_rss_and_atom(monkeypatch):
    rss = b"""<rss xmlns:c="http://purl.org/rss/1.0/modules/content/"><channel><item><title>A &amp;amp; B</title>
      <link>https://example.com/a</link><pubDate>Mon, 05 Oct 2026 10:00:00 GMT</pubDate>
      <description>short</description><c:encoded>&lt;p&gt;the full body&lt;/p&gt;</c:encoded></item>
      <item><title>No date</title><link>https://example.com/b</link></item></channel></rss>"""
    atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>C</title><link href="https://example.com/c"/>
      <updated>2026-10-06T00:00:00Z</updated><summary>text</summary></entry></feed>"""
    monkeypatch.setattr(sources, "fetch", lambda url: rss)
    (post,) = sources.read_feed("x", "u")
    assert (post["title"], post["published"], post["text"]) == ("A & B", "2026-10-05", "the full body")
    monkeypatch.setattr(sources, "fetch", lambda url: atom)
    (post,) = sources.read_feed("x", "u")
    assert (post["url"], post["published"]) == ("https://example.com/c", "2026-10-06")


@pytest.mark.parametrize("encode", [lambda body: body, gzip.compress])
def test_fetch_accepts_compressed_responses(monkeypatch, encode):
    monkeypatch.setattr(sources.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(encode(b"<rss/>")))
    assert sources.fetch("https://example.com/feed") == b"<rss/>"


# --- collect ---------------------------------------------------------------

@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(sources, "huggingface_daily", lambda day: [paper(1), paper(2)])
    monkeypatch.setattr(sources, "read_feed", lambda name, url: [])
    monkeypatch.setattr(sources, "search_arxiv", lambda *a, **k: [paper(2), paper(3), paper(4)])
    monkeypatch.setattr(sources, "fetch_limitation_sections", lambda item: "Limitations text")


def test_collect_skips_done_items_and_respects_the_cap(fake, web):
    fake.objects["extracted/arxiv-2610.00001.json"] = b"{}"
    result = collect.handler({"max_items": 2}, Context())
    assert result["items"] == [{"id": "arxiv-2610.00002"}, {"id": "arxiv-2610.00003"}]
    assert result["pending"] == 3
    assert "Limitations text" in json.loads(fake.objects["raw/arxiv-2610.00002.json"])["text"]


def test_collect_cannot_exceed_the_hard_limit(fake, web, monkeypatch):
    monkeypatch.setenv("MAX_ITEMS_LIMIT", "1")
    assert len(collect.handler({"max_items": 999}, Context())["items"]) == 1


def test_collect_survives_one_broken_source_but_not_all(fake, web, monkeypatch):
    def broken(*args, **kwargs):
        raise urllib.error.URLError("down")
    monkeypatch.setattr(sources, "read_feed", broken)
    result = collect.handler({}, Context())
    assert len(result["items"]) == 4 and len(result["failed_sources"]) == len(collect.FEEDS)
    monkeypatch.setattr(sources, "huggingface_daily", broken)
    monkeypatch.setattr(sources, "search_arxiv", broken)
    with pytest.raises(RuntimeError):
        collect.handler({}, Context())


# --- process ---------------------------------------------------------------

def process_item(fake, number, claims, limitations, published="2026-10-05"):
    item = paper(number, published)
    aws.write_json(f"raw/{item['id']}.json", item)
    fake.answer = lambda model, prompt: {"problem": "cost", "claims": claims, "limitations": limitations}
    return process.handler({"id": item["id"]}, Context())


def test_process_stores_vectors_and_marks_the_item_done(fake):
    assert process_item(fake, 1, ["cost is lower"], ["stale data", " "])["statements"] == 3
    metadata = fake.vectors["arxiv-2610.00001#2"]["metadata"]
    assert (metadata["kind"], metadata["published"], metadata["text"]) == ("limitation", 20261005, "stale data")
    assert "extracted/arxiv-2610.00001.json" in fake.objects


def test_process_rejects_malformed_output(fake):
    with pytest.raises(ValueError):
        process_item(fake, 1, "not a list", [])
    assert not fake.vectors and "extracted/arxiv-2610.00001.json" not in fake.objects


def test_process_rejects_a_refusal_or_cut_off_answer(fake):
    fake.stop_reason = "content_filtered"
    with pytest.raises(ValueError, match="content_filtered"):
        process_item(fake, 1, [], [])
    assert not fake.vectors


# --- analyze ---------------------------------------------------------------

@pytest.fixture
def corpus(fake, monkeypatch):
    for number in (1, 2, 3):
        process_item(fake, number, [], ["agents act on stale data", "memory grows"])
    process_item(fake, 4, ["memory growth is fixed"], ["approval fatigue"], "2026-10-20")
    process_item(fake, 5, ["stale data is detected"], [], "2026-11-20")
    searches = []

    def search(query, start, end, limit, sort):
        searches.append((query, end.isoformat()))
        return [paper(9)]
    monkeypatch.setattr(sources, "search_arxiv", search)

    def answer(model, prompt):
        evidence = prompt.split("<evidence>")[1]
        limitation = prompt.split("<evidence>")[0]
        solved = ("stale" in limitation and "stale" in evidence) or ("memory" in limitation and "fixed" in evidence)
        return {"question": "Q stale" if "stale" in limitation else "Q memory",
                "status": "solved" if solved else "open", "reason": "r", "evidence": [1, 99],
                "search_terms": ['stale "data"', "agents"]}
    fake.answer = answer
    return searches


def test_analyze_reports_a_gap_that_was_only_solved_after_the_cutoff(fake, corpus):
    result = analyze.handler({"cutoff": "2026-10-31", "notify": False}, Context())
    assert result["gaps"] == ["Q stale"]  # memory is solved, approval is stated only once
    report = json.loads(fake.objects["reports/backtest/2026-10-31.json"])
    assert len(report["gaps"][0]["stated_by"]) == 3
    assert [r["url"] for r in report["gaps"][0]["related"]] == ["https://arxiv.org/abs/2610.00009"]
    assert corpus == [("((all:stale AND all:data) OR (all:agents))", "2026-10-31")]
    assert report["dropped"] == {"solved": 1, "vague": 0}
    assert not fake.published


def test_analyze_drops_the_gap_once_it_is_solved(fake, corpus):
    result = analyze.handler({"cutoff": "2026-12-01"}, Context())
    assert result["gaps"] == []
    assert len(fake.published) == 1


def test_analyze_ignores_limits_of_the_study(fake, corpus):
    answer = fake.answer
    for number in (6, 7, 8):
        process_item(fake, number, [], ["we could not afford the cost of more runs"])
    fake.answer = answer
    result = analyze.handler({"cutoff": "2026-10-31", "notify": False}, Context())
    assert (result["limitations"], result["open_problems"], result["recurring"]) == (10, 7, 2)
    assert result["gaps"] == ["Q stale"]


def test_analyze_drops_and_counts_vague_limitations(fake, corpus):
    answer = fake.answer
    fake.answer = lambda model, prompt: answer(model, prompt) | {"status": "vague"}
    result = analyze.handler({"cutoff": "2026-10-31", "notify": False}, Context())
    assert result["gaps"] == [] and result["dropped"]["vague"] == result["judged"] == 2


def unit(*values):
    norm = math.sqrt(sum(v * v for v in values))
    return [v / norm for v in values]


def test_analyze_ranks_a_specific_group_above_a_bigger_vague_one(fake):
    vectors = {f"vague-{n}#0": unit(1, 0.1 * n, 0) for n in range(4)}
    vectors |= {f"near-{n}#0": unit(1, 0, 0.8) for n in range(2)}  # too far to join, close enough to count
    vectors |= {f"specific-{n}#0": unit(0, 0.02 * n, 1) for n in range(3)}
    for key, vector in vectors.items():
        fake.vectors[key] = {"key": key, "data": {"float32": vector}, "metadata": {
            "kind": "limitation", "published": 20261005, "item_id": key.split("#")[0], "text": key}}
    groups = analyze.find_recurring(vectors, 20261001, 20261031)
    assert [len(group["members"]) for group in groups] == [3, 4]
    assert groups[0]["separation"] > groups[1]["separation"]


def test_separation_ignores_other_statements_of_the_same_items():
    vectors = {"a#0": unit(1, 0), "b#0": unit(1, 0), "a#1": unit(1, 0), "c#0": unit(0, 1)}
    members = [{"key": "a#0", "item_id": "a"}, {"key": "b#0", "item_id": "b"}]
    assert analyze.separation(members, vectors) == pytest.approx(1)


def test_analyze_judges_every_candidate_then_reports_the_open_ones_first(fake, monkeypatch):
    ranked = [{"name": n} for n in range(30)]
    monkeypatch.setattr(analyze, "find_recurring", lambda *args: ranked)

    def assess(group, last_day):
        status = "open" if group["name"] in (6, 19) else "partly"
        return status, {"question": str(group["name"]), "status": status, "reason": "r", "related": [],
                        "papers_checked": 1, "stated_by": []}
    monkeypatch.setattr(analyze, "assess", assess)
    result = analyze.handler({"cutoff": "2026-10-31", "notify": False}, Context())
    assert result["gaps"] == ["6", "19", "0", "1", "2"]
    assert (result["judged"], result["passed"]) == (20, 20)


def test_trained_filter_matches_the_vector_size():
    model = json.loads(pathlib.Path(analyze.__file__).with_name("problem_filter.json").read_text())
    assert len(model["weights"]) == 1024


def test_analyze_with_no_data(fake):
    assert analyze.handler({"notify": False}, Context())["gaps"] == []
