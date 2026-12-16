import json
import subprocess
import sys

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_version():
    r = client.get("/version")
    assert r.status_code == 200
    assert "model_version" in r.json()
    assert "run_id" in r.json()


def test_predict_ok():
    r = client.post("/predict", json={"text": "не могу войти в аккаунт забыл пароль"})
    assert r.status_code == 200
    d = r.json()
    assert d["category"] == "аккаунт"
    assert d["request_id"]
    assert d["model_version"]


def test_empty_text():
    r = client.post("/predict", json={"text": "   "})
    assert r.status_code == 422


def test_no_text_field():
    r = client.post("/predict", json={"msg": "привет"})
    assert r.status_code == 422


def test_too_long():
    r = client.post("/predict", json={"text": "а" * 5000})
    assert r.status_code == 422


def test_injection_like_input():
    # мусор/попытка инъекции не должна ронять сервис
    r = client.post("/predict", json={"text": "'; DROP TABLE users; -- <script>alert(1)</script>"})
    assert r.status_code == 200


def test_gate_blocks_bad_version(tmp_path):
    # плохая версия должна не пройти gate
    import os
    os.makedirs("runs/test_gate", exist_ok=True)
    json.dump({"version": "test_gate", "f1_macro": 0.3, "accuracy": 0.3, "run_id": "x"},
              open("runs/test_gate/metrics.json", "w"))
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"version": "test_gate"}))
    r = subprocess.run([sys.executable, "pipeline/steps.py", "validate", str(cfg)])
    assert r.returncode == 1
