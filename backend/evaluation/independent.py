"""Serve the frozen independent prompts through the disposable catalogue and HTTP contract.

Run from backend: python -m evaluation.independent - --intent-timeout
Score against independent.txt and catalogue.json, including the actual parent responses.
"""
import json
import time

from evaluation import local


PARENTS = {5: 4, 6: 5, 8: 7, 13: 12}


def run(send, output, *args, **kwargs):
    if str(output) != "-":
        raise SystemExit("Use stdout and redirect to a new JSONL file")
    states = {0: {}}
    rows = (local.HERE / "independent.txt").read_text(encoding="utf-8").splitlines()
    for row in rows:
        _, number, question, _, _ = row.split("|")
        number = int(number)
        parent = PARENTS.get(number, 0)
        start = time.monotonic()
        http, reply = send({"message": question, "conversation": states[parent]})
        seconds = round(time.monotonic() - start, 3)
        states[number] = reply.get("conversation", {})
        print(json.dumps(dict(id=number, parent=parent, question=question, http=http,
                              seconds=seconds, reply=reply), ensure_ascii=False))


if __name__ == "__main__":
    local.run = run
    local.main()
