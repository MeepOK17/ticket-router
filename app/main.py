import json
import logging
import os
import time
import uuid

import joblib
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.model import predict

MODEL_VERSION = os.getenv("MODEL_VERSION", "v2")
MODELS_DIR = os.getenv("MODELS_DIR", "models")
LOG_FILE = os.getenv("LOG_FILE", "logs/requests.jsonl")
MAX_LEN = int(os.getenv("MAX_TEXT_LEN", "500"))

model_dir = os.path.join(MODELS_DIR, MODEL_VERSION)
model = joblib.load(os.path.join(model_dir, "model.joblib"))
meta = json.load(open(os.path.join(model_dir, "meta.json"), encoding="utf-8"))

os.makedirs(os.path.dirname(LOG_FILE) or ".", exist_ok=True)
log = logging.getLogger("requests")
log.setLevel(logging.INFO)
log.addHandler(logging.FileHandler(LOG_FILE, encoding="utf-8"))
log.addHandler(logging.StreamHandler())

app = FastAPI(title="ticket-router")


class PredictIn(BaseModel):
    text: str = Field(..., max_length=MAX_LEN)


class PredictOut(BaseModel):
    request_id: str
    category: str
    confidence: float
    model_version: str


def write_log(**kw):
    # сам текст не пишем в лог, только длину (там могут быть перс данные)
    log.info(json.dumps(kw, ensure_ascii=False))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/version")
def version():
    return {"model_version": MODEL_VERSION, "run_id": meta["run_id"],
            "registry_version": meta["registry_version"], "git_commit": meta["git_commit"]}


@app.post("/predict", response_model=PredictOut)
def do_predict(body: PredictIn):
    rid = str(uuid.uuid4())
    start = time.time()
    text = body.text.strip().lower()
    if not text:
        write_log(request_id=rid, status=422, version=MODEL_VERSION, latency_ms=0, text_len=0)
        raise HTTPException(status_code=422, detail="text is empty")
    try:
        label, conf = predict(model, text, meta["min_proba"])
    except Exception:
        write_log(request_id=rid, status=500, version=MODEL_VERSION, text_len=len(text))
        raise HTTPException(status_code=500, detail="model error")
    ms = round((time.time() - start) * 1000, 2)
    write_log(request_id=rid, status=200, version=MODEL_VERSION, latency_ms=ms,
              text_len=len(text), category=label, confidence=round(conf, 3))
    return PredictOut(request_id=rid, category=label, confidence=round(conf, 3), model_version=MODEL_VERSION)
