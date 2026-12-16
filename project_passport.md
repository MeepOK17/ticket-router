# паспорт проекта ticket-router

## задача
- задача: классификация обращений в поддержку интернет магазина на 4 категории (оплата, доставка, аккаунт, возврат) + "другое" если модель не уверена
- пользователь: оператор поддержки, которому надо сразу кинуть заявку в нужную очередь
- путь: В (scikit-learn, cpu, все локально)
- версия проекта: git тег `v2`

## версии
- репозиторий: https://github.com/MeepOK17/ticket-router, тег `v2`
- окружение: python 3.14 локально (wsl ubuntu), python 3.12 в ci и docker, scikit-learn 1.9.1, mlflow 3.18.1, fastapi 0.168.0 (requirements.txt). airflow 3.4.1 в отдельном окружении на python 3.12
- данные: data/tickets.csv, 64 примера, md5 4409b5aac5, придуманы мной, персональных данных нет
- eval: eval/eval_v1.csv, 16 случаев (8 normal, 5 edge, 3 invalid), md5 95b3a8f545, рубрика в eval/README.md
- признаки: v1 tfidf по словам, v2 tfidf char_wb 2-4 + C=10 + порог уверенности 0.45, v3_bad tfidf всего 5 признаков. конфиги в configs/
- seed 42
- git commit, хеши данных и eval, версии python и sklearn пишутся в теги каждого mlflow run, в models/<версия>/meta.json и отдаются в GET /version

## качество
- главная метрика: macro f1 на eval_v1
- порог: 0.8, выбран до сравнения. для роутинга ошибка не критична (оператор может перекинуть заявку), но меньше 0.8 значит примерно каждая 5я заявка уходит не туда
- baseline v1: f1 0.863, accuracy 0.875
- кандидат v2: f1 0.931, accuracy 0.938 -> выпущен
- v3_bad: f1 0.316 -> заблокирован gate, publish не выполнился
- ошибка 1 (v2, e11) "списали деньги после удаления аккаунта": ожидалось оплата, модель сказала аккаунт. в тексте две темы, слово аккаунт перевесило. надо больше примеров про списания связанные с аккаунтом
- ошибка 2 (v1, e09) "вернул заказ а деньги так и не вернули": ожидалось возврат, v1 сказала оплата. словная модель видит "деньги" и не знает форм "вернул/вернули", их нет в train. v2 на символьных n-граммах это исправила

## mlflow
- experiment: ticket-router (sqlite:///mlflow.db)
- runs: v1 `25b4a8aebaf04b24acbf1e4b5b899381`, v2 `bafc5a25c29e4038bb14fbcf1197a0cd`, v3_bad `6575dfd6e7a74605b27d214109f9c998`, повторы v2 через airflow (последний `d830133dc3eb48c9a25564d09aed0174`)
- registry ticket-router: version 1 = v1 (алиас prev), version 2 = v2 ручной запуск, version 3 и 4 = v2 повторы через airflow с теми же data_hash и eval_hash. v3_bad в registry нет
- выпуск: run `d830133dc3eb48c9a25564d09aed0174`, registry version 4, алиас prod, commit `cd311d0`. именно эта модель лежит в models/v2 и в docker образе, видно в /version
- артефакты run: конфиг, eval_predictions.csv, errors.csv, confusion_matrix.csv, модель
- скрины: artifacts/mlflow_runs.png, mlflow_compare.png, mlflow_artifacts.png, mlflow_registry.png
- лог запроса с версией: artifacts/requests_log_sample.jsonl (request_id, version, latency_ms, status)

## pipeline и airflow
- шаги: prepare -> train -> evaluate -> validate -> publish (pipeline/steps.py), запуск `python pipeline/steps.py all configs/v2.json`
- выходы: runs/<версия>/ (train.csv, prepare.json, model.joblib, metrics.json, validate.json), models/<версия>/ только после validate passed=true
- dag: ticket_router_pipeline (dags/ticket_router_dag.py), ручной запуск, retries=1, шаги идут через python из .venv проекта
- успешный запуск: artifacts/airflow_success.png
- заблокированный: конфиг {"config": "configs/v3_bad.json"}, validate упал 2 раза (retry), publish upstream_failed: artifacts/airflow_retry.png, airflow_validate_log.png, airflow_blocked.png
- повтор: v2 запускался еще раз, все зеленое, в mlflow новый run и новая версия registry с теми же хешами, модель та же (seed). artifacts/airflow_runs.png

## сервис
- маршруты: GET /health, GET /version, POST /predict {"text": str} -> {request_id, category, confidence, model_version}
- ошибки: пустой текст или нет поля -> 422, текст > 500 символов -> 422, ошибка модели -> 500 без traceback
- docker образ: ticket-router:v2 (image id 9cb4b6359b6b), smoke: artifacts/docker_smoke_v2.txt
- тесты: tests/test_api.py, 8 штук (health, version, успешный запрос, пустой/без поля/длинный ввод, мусорный ввод, блок gate)
- ci: .github/workflows/ci.yml на github actions, зеленый: pipeline v2, проверка что v3_bad блокируется, pytest, docker build + smoke. без ключей и gpu

## эксплуатация
- метрики (artifacts/log_summary.txt): latency p50 ~0.8 мс, p95 ~30 мс (первый запрос после старта), 422 только на пустой ввод, доля "другое" ~0.33 на тестовых запросах
- сигнал качества: доля "другое" > 30% на реальном трафике или операторы перекидывают > 20% заявок в другую очередь -> разбираюсь, если хуже чем у прошлой версии -> откат. истинные метки приходят с задержкой: это очередь куда оператор в итоге перекинул заявку, раз в неделю собираю их в новый eval
- откат: `docker rm -f <контейнер>` -> `docker run -d -p 8001:8000 -e MODEL_VERSION=v1 ticket-router:v2` -> `sh scripts/smoke.sh http://localhost:8001` -> в /version должно быть v1 -> в mlflow перевесить алиас prod на version 1. проверено: artifacts/smoke_rollback_v1.txt, artifacts/docker_smoke_rollback_v1.txt
- ресурсы: модель меньше 1 мб, сервис ~100 мб ram, образ 569 мб, inference меньше 1 мс на cpu, денег не стоит
- безопасность: текст ограничен 500 символами, пустой ввод не идет в модель, текст обращения не пишется в лог (только длина), секретов нет, .env в .gitignore. тест с sql/html инъекцией в tests, "ignore previous instructions" модель отправляет в "другое"
