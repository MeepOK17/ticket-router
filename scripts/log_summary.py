import json
import sys

import pandas as pd

path = sys.argv[1] if len(sys.argv) > 1 else "logs/requests.jsonl"
rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
df = pd.DataFrame(rows)
print("всего запросов:", len(df))
print("по статусам:\n", df["status"].value_counts().to_string())
ok = df[df["status"] == 200]
print("latency p50 ms:", round(ok["latency_ms"].quantile(0.5), 2))
print("latency p95 ms:", round(ok["latency_ms"].quantile(0.95), 2))
print("доля ошибок:", round((df["status"] != 200).mean(), 3))
print("доля 'другое':", round((ok["category"] == "другое").mean(), 3))
print("по версиям:\n", df["version"].value_counts().to_string())
