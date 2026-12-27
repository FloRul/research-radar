"""Nightly step 1: find new items on the topic and store their text in S3.

Event (all optional): {"from": "2026-10-01", "to": "2026-10-07", "max_items": 100}
Without dates, it looks at the last few days. Items already processed are skipped, so
running it again is safe and picks up whatever a previous run left behind.
"""
import datetime as dt
import json
import os
import pathlib
import re

from radar import aws, sources

# arXiv can take four days to announce a paper submitted before a weekend.
LOOKBACK_DAYS = 7
MIN_TEXT_LENGTH = 400
STOP_BEFORE_TIMEOUT_MS = 60_000
PROGRESS_EVERY = 20
FEEDS = json.loads(pathlib.Path(__file__).with_name("feeds.json").read_text(encoding="utf-8"))


def find_candidates(start, end):
    """List items from every source. One broken source must not stop the others."""
    topic = re.compile(os.environ["TOPIC_PATTERN"], re.I)
    days = [start + dt.timedelta(days=n) for n in range((end - start).days + 1)]
    readers = [(f"huggingface {day}", lambda day=day: sources.huggingface_daily(day)) for day in days]
    readers += [(name, lambda name=name, url=url: sources.read_feed(name, url)) for name, url in FEEDS.items()]

    found, failed = {}, []
    for label, read in readers:
        try:
            for item in read():
                in_range = start.isoformat() <= item["published"] <= end.isoformat()
                # Hugging Face often lists a paper a few days after its publication.
                if (in_range or label.startswith("huggingface")) and topic.search(f"{item['title']} {item['text']}"):
                    found.setdefault(item["id"], item)
        except Exception as error:
            print(f"Source failed: {label}: {error!r}")
            failed.append(label)
    try:
        for item in sources.search_arxiv(os.environ["ARXIV_QUERY"], start, end, limit=300):
            found.setdefault(item["id"], item)
    except Exception as error:
        print(f"Source failed: arxiv: {error!r}")
        failed.append("arxiv")

    if len(failed) == len(readers) + 1:
        raise RuntimeError("Every source failed")
    return list(found.values()), failed


def handler(event, context):
    today = dt.datetime.now(dt.timezone.utc).date()
    end = dt.date.fromisoformat(event["to"]) if event.get("to") else today
    start = dt.date.fromisoformat(event["from"]) if event.get("from") else end - dt.timedelta(days=LOOKBACK_DAYS)
    max_items = min(int(event.get("max_items", os.environ["MAX_ITEMS"])), int(os.environ["MAX_ITEMS_LIMIT"]))

    candidates, failed = find_candidates(start, end)
    done, stored = aws.list_ids("extracted/"), aws.list_ids("raw/")
    pending = [item for item in candidates if item["id"] not in done]

    target = min(len(pending), max_items)
    print(f"Collecting: {len(candidates)} items found, {target} to prepare")

    selected = []
    for item in pending:
        if len(selected) >= max_items or context.get_remaining_time_in_millis() < STOP_BEFORE_TIMEOUT_MS:
            break
        if item["id"] not in stored:
            if item["source"] == "arxiv":
                try:
                    item["text"] += "\n\n" + sources.fetch_limitation_sections(item)
                except Exception as error:
                    print(f"Full text failed, will retry next run: {item['id']}: {error!r}")
                    continue
            if len(item["text"]) < MIN_TEXT_LENGTH:
                continue
            aws.write_json(f"raw/{item['id']}.json", item)
        selected.append({"id": item["id"]})
        if len(selected) % PROGRESS_EVERY == 0:
            print(f"Collecting: {len(selected)} of {target} ready")

    result = {"items": selected, "found": len(candidates), "pending": len(pending), "failed_sources": failed}
    print(json.dumps({**result, "items": len(selected)}))
    return result
