"""Run from backend with python evaluation/evaluate.py --live baseline.jsonl."""
import argparse
import json
import time
from contextlib import nullcontext
import sys
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

HERE = Path(__file__).parent
API = "https://tadimetre-backend.onrender.com/api/v1"
FIELDS = ("id", "name", "district", "city", "category", "overall_rating", "price_score",
          "taste_score", "location_score", "atmosphere_score", "short_review")


def production_catalogue():
    with urlopen(API + "/places?limit=100", timeout=45) as response:
        places = json.load(response)["items"]
    if len(places) >= 100:
        raise ValueError("Check catalogue pagination before running the benchmark")
    return [{k: p[k] for k in FIELDS} for p in places]


def cases(filename="cases.txt"):
    for number, line in enumerate((HERE / filename).read_text(encoding="utf-8").splitlines(), 1):
        group, text, ids, *options = line.split("|")
        checks, parent = (options + ["", ""])[:2]
        yield number, group, text, [] if ids == "-" else list(map(int, ids.split(","))), checks, int(parent or 0)


def evaluate(reply, expected, checks, catalogue):
    cards = reply.get("sources", [])
    ids = [card["venue_id"] for card in cards]
    answer = reply.get("answer", "").lower()
    if reply.get("status") == "error":
        return "api_error"
    for card in cards:
        venue = catalogue.get(card["venue_id"])
        if not venue or any(card[k] != venue[k] for k in ("name", "district", "category")):
            return "invalid_source"
        if card["rating"] != venue["overall_rating"] or card["snippet"] not in venue["short_review"]:
            return "invalid_evidence"
    if ids != expected:
        if checks == "!partial" and ids and all(catalogue[i]["category"] == "Pizza" for i in ids):
            pass
        else:
            return "wrong_venues" if ids else "missing_venues"
    if expected and reply["status"] not in {"retrieval_only", "success"}:
        return "wrong_status"
    if not expected and reply["status"] not in {"no_matching_venue", "insufficient_evidence"}:
        return "wrong_status"
    for check in filter(None, checks.split("&")):
        if check.startswith("~"):
            if not any(check[1:] in card["snippet"].lower() for card in cards):
                return "missing_review_support"
        elif check == "!partial":
            if "doğrulayamadım" not in answer or any(card["snippet"] for card in cards):
                return "unsupported_review_claim"
        elif check == "!price":
            if not any(word in answer for word in ("karşılaştıram", "doğrulayam", "bilinmiyor")):
                return "unverified_price"
        elif check == "!missing":
            if reply["status"] != "no_matching_venue" and "eşleşme bulamadım" not in answer:
                return "generic_clarification"
        elif check == "!unsupported":
            if "doğrulayam" not in answer and "bilgi yok" not in answer:
                return "generic_clarification"
        elif check not in answer:
            return "missing_answer_detail"
    return "pass"


def live(payload):
    body = json.dumps(payload, ensure_ascii=False).encode()
    request = Request(API + "/assistant/chat", body, {"Content-Type": "application/json; charset=utf-8"})
    try:
        with urlopen(request, timeout=60) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        return exc.code, json.load(exc)


def run(send, output, filename="cases.txt", interval=0, *, offline=False):
    catalogue = {p["id"]: p for p in json.loads((HERE / "catalogue.json").read_text(encoding="utf-8"))}
    states = {0: {}}
    counts = Counter()
    with (nullcontext(sys.stdout) if output == Path("-") else output.open("x", encoding="utf-8")) as log:
        for number, group, text, expected, checks, parent in cases(filename):
            payload = {"message": text, "conversation": states[parent]}
            start = time.monotonic()
            http, reply = send(payload)
            elapsed = round(time.monotonic() - start, 3)
            states[number] = reply.get("conversation", {})
            verdict = "requires_hosted" if offline and http == 503 else evaluate(reply, expected, checks, catalogue)
            counts[verdict] += 1
            result = dict(id=number, group=group, parent=parent, question=text, expected=expected,
                          checks=checks, http=http, seconds=elapsed, verdict=verdict, reply=reply)
            log.write(json.dumps(result, ensure_ascii=False) + "\n")
            log.flush()
            if log is not sys.stdout:
                print(number, verdict, [c["venue_id"] for c in reply.get("sources", [])], flush=True)
            time.sleep(max(0, interval - elapsed))
    print(counts, file=sys.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", type=Path, required=True, help="New JSONL file for public production results")
    args = parser.parse_args()
    if production_catalogue() != json.loads((HERE / "catalogue.json").read_text(encoding="utf-8")):
        raise SystemExit("Production catalogue drifted. Review expectations before evaluating.")
    run(live, args.live, interval=6.5)
