# ticket-router

классификатор обращений в поддержку интернет магазина
пользователь: оператор поддержки, которому надо сразу кинуть заявку в нужную очередь
вход: текст обращения, выход: категория (оплата / доставка / аккаунт / возврат / другое) + уверенность
выбран путь В: маленькая ml модель на scikit-learn (tfidf + logreg), все локально на cpu

## архитектура

```
data/tickets.csv ─► prepare ─► train ─► evaluate (mlflow run) ─► validate (gate f1>=0.8) ─► publish (models/<v>, mlflow registry)
                                                                                                │
                                                     FastAPI app/main.py  ◄── MODEL_VERSION ─────┘
```

- configs/v1.json baseline (tfidf по словам)
- configs/v2.json кандидат (tfidf по символьным n-граммам)
- configs/v3_bad.json специально плохая версия, ее блокирует gate

## требования

python 3.12, docker, ~1 гб диска, gpu не нужен
данные свои синтетические (data/tickets.csv), скачивать ничего не надо

## установка

```
git clone <repo> && cd ticket-router
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## pipeline и eval

```
python pipeline/steps.py all configs/v1.json      # baseline
python pipeline/steps.py all configs/v2.json      # кандидат
python pipeline/steps.py all configs/v3_bad.json  # падает на validate, publish не делается
```
можно по шагам: `python pipeline/steps.py prepare configs/v2.json` и тд
результаты в runs/<версия>/ (metrics.json, errors.csv, confusion_matrix.csv), опубликованная модель в models/<версия>/

## mlflow

```
mlflow ui --backend-store-uri sqlite:///mlflow.db
```
открыть http://localhost:5000, эксперимент ticket-router, модель в registry ticket-router

## airflow

```
pip install apache-airflow
export AIRFLOW_HOME=~/airflow PROJECT_DIR=$(pwd)
export AIRFLOW__CORE__DAGS_FOLDER=$(pwd)/dags
airflow standalone
```
dag ticket_router_pipeline, запуск руками. конфиг через trigger with config: `{"config": "configs/v3_bad.json"}` чтобы увидеть заблокированный validate

## тесты

```
pytest -q
```
перед тестами, сервисом и docker надо прогнать pipeline для v1 и v2, чтобы появились models/v1 и models/v2 (в git их нет)

## сервис

```
uvicorn app.main:app --port 8000
sh scripts/smoke.sh
```

примеры
```
curl -X POST localhost:8000/predict -H "Content-Type: application/json" -d '{"text":"где мой заказ"}'
# {"request_id":"...","category":"доставка","confidence":0.818,"model_version":"v2"}
curl localhost:8000/version
curl localhost:8000/health
```
ошибки: пустой текст или нет поля text -> 422, текст длиннее MAX_TEXT_LEN -> 422, ошибка модели -> 500 без traceback

## docker

```
docker build -t ticket-router:v2 .
docker run -p 8000:8000 ticket-router:v2
sh scripts/smoke.sh
```

## выпуск и откат

текущая версия задается MODEL_VERSION (по умолчанию v2)
откат на v1:
```
docker run -p 8000:8000 -e MODEL_VERSION=v1 ticket-router:v2
sh scripts/smoke.sh   # в /version должно быть v1
```

## логи и мониторинг

каждый запрос пишется в logs/requests.jsonl: request_id, status, version, latency_ms, text_len, category, confidence. сам текст не пишется
сводка: `python scripts/log_summary.py`

## ci

.github/workflows/ci.yml: ставит зависимости, гоняет pipeline v2, проверяет что v3_bad блокируется, pytest, docker build и smoke test. ключи и gpu не нужны

## типичные проблемы

- `FileNotFoundError models/v2/model.joblib` -> сначала запустить pipeline для v2
- порт 8000 занят -> `--port 8001`
- mlflow ui пустой -> не тот путь к mlflow.db, запускать из корня проекта
- версия sklearn другая -> модель из models/ может не загрузиться, переобучить pipeline

## ограничения

- данные маленькие и синтетические, на реальных заявках качество будет хуже
- eval всего 16 примеров, метрика шумная
- модель не понимает обращения сразу про две темы (см ошибки в паспорте)
