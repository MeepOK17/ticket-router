import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time

import joblib
import pandas as pd
import sklearn
from sklearn.metrics import f1_score, accuracy_score, confusion_matrix

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.model import build_model, predict

THRESHOLD = 0.8  # порог macro f1 для выпуска, выбран до сравнения
DATA = "data/tickets.csv"
EVAL = "eval/eval_v1.csv"
MODEL_NAME = "ticket-router"


def file_hash(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()[:10]


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "nogit"


def load_cfg(path):
    return json.load(open(path, encoding="utf-8"))


def out_dir(cfg):
    d = os.path.join("runs", cfg["version"])
    os.makedirs(d, exist_ok=True)
    return d


def prepare(cfg_path):
    cfg = load_cfg(cfg_path)
    d = out_dir(cfg)
    df = pd.read_csv(DATA)
    df["text"] = df["text"].str.lower().str.strip()
    df = df.drop_duplicates()
    df.to_csv(os.path.join(d, "train.csv"), index=False)
    meta = {"data_hash": file_hash(DATA), "eval_hash": file_hash(EVAL), "n_train": len(df),
            "git_commit": git_commit(), "python": platform.python_version(), "sklearn": sklearn.__version__}
    json.dump(meta, open(os.path.join(d, "prepare.json"), "w"), indent=2)
    print("prepare ok", meta)


def train(cfg_path):
    cfg = load_cfg(cfg_path)
    d = out_dir(cfg)
    df = pd.read_csv(os.path.join(d, "train.csv"))
    model = build_model(cfg)
    model.fit(df["text"], df["label"])
    joblib.dump(model, os.path.join(d, "model.joblib"))
    print("train ok")


def evaluate(cfg_path):
    import mlflow
    cfg = load_cfg(cfg_path)
    d = out_dir(cfg)
    model = joblib.load(os.path.join(d, "model.joblib"))
    ev = pd.read_csv(EVAL)
    preds, times = [], []
    for t in ev["text"]:
        s = time.time()
        preds.append(predict(model, str(t).lower(), cfg["min_proba"])[0])
        times.append((time.time() - s) * 1000)
    ev["pred"] = preds
    ev["ok"] = ev["pred"] == ev["expected"]
    f1 = f1_score(ev["expected"], ev["pred"], average="macro")
    acc = accuracy_score(ev["expected"], ev["pred"])
    labels = sorted(set(ev["expected"]) | set(ev["pred"]))
    cm = pd.DataFrame(confusion_matrix(ev["expected"], ev["pred"], labels=labels), index=labels, columns=labels)
    ev.to_csv(os.path.join(d, "eval_predictions.csv"), index=False)
    ev[~ev["ok"]].to_csv(os.path.join(d, "errors.csv"), index=False)
    cm.to_csv(os.path.join(d, "confusion_matrix.csv"))

    meta = json.load(open(os.path.join(d, "prepare.json")))
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    mlflow.set_experiment("ticket-router")
    with mlflow.start_run(run_name=cfg["version"]) as run:
        mlflow.log_params({"version": cfg["version"], "analyzer": cfg["features"]["analyzer"],
                           "ngram": f'{cfg["features"]["ngram_min"]}-{cfg["features"]["ngram_max"]}',
                           "max_features": cfg["features"]["max_features"], "C": cfg["model"]["C"],
                           "min_proba": cfg["min_proba"], "seed": cfg["seed"]})
        mlflow.log_metrics({"f1_macro": f1, "accuracy": acc, "latency_ms_mean": sum(times) / len(times)})
        mlflow.set_tags(meta)
        mlflow.log_artifact(cfg_path)
        for f in ["eval_predictions.csv", "errors.csv", "confusion_matrix.csv"]:
            mlflow.log_artifact(os.path.join(d, f))
        mlflow.sklearn.log_model(model, name="model")
        run_id = run.info.run_id
    res = {"version": cfg["version"], "f1_macro": round(f1, 3), "accuracy": round(acc, 3), "run_id": run_id}
    json.dump(res, open(os.path.join(d, "metrics.json"), "w"), indent=2)
    print("evaluate ok", res)


def validate(cfg_path):
    cfg = load_cfg(cfg_path)
    d = out_dir(cfg)
    m = json.load(open(os.path.join(d, "metrics.json")))
    passed = m["f1_macro"] >= THRESHOLD
    json.dump({"passed": passed, "f1_macro": m["f1_macro"], "threshold": THRESHOLD},
              open(os.path.join(d, "validate.json"), "w"), indent=2)
    if not passed:
        print(f"GATE FAILED: f1 {m['f1_macro']} < {THRESHOLD}")
        sys.exit(1)
    print(f"GATE PASSED: f1 {m['f1_macro']} >= {THRESHOLD}")


def publish(cfg_path):
    import mlflow
    cfg = load_cfg(cfg_path)
    d = out_dir(cfg)
    v = json.load(open(os.path.join(d, "validate.json")))
    if not v["passed"]:
        print("publish запрещен, gate не пройден")
        sys.exit(1)
    m = json.load(open(os.path.join(d, "metrics.json")))
    target = os.path.join("models", cfg["version"])
    os.makedirs(target, exist_ok=True)
    shutil.copy(os.path.join(d, "model.joblib"), os.path.join(target, "model.joblib"))
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    mv = mlflow.register_model(f"runs:/{m['run_id']}/model", MODEL_NAME)
    info = {"version": cfg["version"], "min_proba": cfg["min_proba"], "run_id": m["run_id"],
            "registry_version": mv.version, "f1_macro": m["f1_macro"]}
    info.update(json.load(open(os.path.join(d, "prepare.json"))))
    json.dump(info, open(os.path.join(target, "meta.json"), "w"), indent=2)
    print("publish ok", info)


STEPS = {"prepare": prepare, "train": train, "evaluate": evaluate, "validate": validate, "publish": publish}

if __name__ == "__main__":
    # python pipeline/steps.py <step|all> configs/v2.json
    step, cfg_path = sys.argv[1], sys.argv[2]
    if step == "all":
        for s in STEPS.values():
            s(cfg_path)
    else:
        STEPS[step](cfg_path)
