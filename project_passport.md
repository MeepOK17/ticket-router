# паспорт проекта ticket-router

## задача
- задача: классификация обращений в поддержку на 4 категории + "другое"
- пользователь: оператор поддержки
- путь: В (scikit-learn)
- версия проекта: v2 (тег git `v2`)

## версии
- репозиторий: https://github.com/MeepOK17/ticket-router, commit `94b5d71`, tag `v2`
- окружение: python 3.14 локально (3.12 в ci и docker), scikit-learn 1.9.1, mlflow 3.18.1, fastapi 0.168.0 (requirements.txt)
- данные: data/tickets.csv, 64 примера, md5 4409b5aac5
- eval: eval/eval_v1.csv, 16 случаев, md5 95b3a8f545
- признаки: v1 tfidf по словам, v2 tfidf char_wb 2-4, конфиги в configs/
- seed 42

## качество
- главная метрика: macro f1 на eval_v1
- порог: 0.8, выбран до сравнения. для роутинга ошибка не критична (оператор может перекинуть заявку) но меньше 0.8 значит каждая 5я заявка уходит не туда
- baseline v1: f1 0.863, accuracy 0.875
- кандидат v2: f1 0.931, accuracy 0.938
- v3_bad: f1 0.316 -> заблокирована gate
- ошибка 1 (v2, e11) "списали деньги после удаления аккаунта" ожидалось оплата, модель сказала аккаунт. в тексте две темы, слово аккаунт перевесило. надо больше примеров про списания связанные с аккаунтом
- ошибка 2 (v1, e09) "вернул заказ а деньги так и не вернули" ожидалось возврат, v1 сказала оплата. словная модель видит "деньги" и не видит форм слова "вернул/вернули" тк их нет в train. v2 на символьных n-граммах это исправила

## mlflow
- experiment: ticket-router
- run v1: `25b4a8aebaf04b24acbf1e4b5b899381`, run v2 (выпуск): `bafc5a25c29e4038bb14fbcf1197a0cd`, run v3_bad (заблокирован): `6575dfd6e7a74605b27d214109f9c998`
- registry: модель ticket-router, версия `2` = v2 алиас prod, версия `1` = v1 алиас prev
- артефакты run: конфиг, eval_predictions.csv, errors.csv, confusion_matrix.csv, модель
- связь: в тегах run git_commit, data_hash, eval_hash, python, sklearn. то же самое в models/v2/meta.json и в /version
- лог запроса: logs/requests.jsonl (request_id, version, latency_ms, status)

## pipeline и airflow
- шаги: prepare -> train -> evaluate -> validate -> publish (pipeline/steps.py)
- publish идет только если validate.json passed=true
- dag: ticket_router_pipeline (dags/ticket_router_dag.py), retries=1
- успешный запуск: configs/v2.json, скрин artifacts/airflow_success.png
- заблокированный: configs/v3_bad.json, validate failed, publish upstream_failed, скрин artifacts/airflow_blocked.png
- повтор: перезапуск с теми же входами перезаписывает runs/v2 теми же файлами, модель та же (seed), в mlflow появляется новый run и новая версия в registry с теми же хешами

## сервис
- маршруты: GET /health, GET /version, POST /predict {"text": str} -> {request_id, category, confidence, model_version}
- docker образ: ticket-router:v2
- тесты: tests/test_api.py (health, version, успешный запрос, пустой/без поля/длинный ввод, мусорный ввод, блок gate)
- ci: .github/workflows/ci.yml (pipeline, gate, pytest, docker build, smoke)
- smoke: scripts/smoke.sh

## эксплуатация
- метрики: latency p50 ~1 мс p95 ~15 мс на cpu, доля ошибок, доля "другое" (scripts/log_summary.py)
- сигнал качества: доля "другое" > 30% или операторы перекидывают > 20% заявок в другую очередь -> разбираюсь. истинные метки появляются с задержкой: это финальная очередь куда оператор перекинул заявку, их раз в неделю собираю в новый eval
- откат: перезапуск контейнера с MODEL_VERSION=v1 (или образ с прошлым тегом), потом scripts/smoke.sh и проверка /version
- ресурсы: модель < 1 мб, ~100 мб ram на сервис, денег не стоит
- безопасность: текст ограничен 500 символами, пустой ввод не идет в модель, текст обращения не логируется (только длина), секретов нет, .env в .gitignore. тест с sql/html инъекцией в tests (сервис отвечает нормально, ничего не исполняется)
- скрины mlflow: artifacts/mlflow_runs.png, mlflow_compare.png, mlflow_artifacts.png, mlflow_registry.png
- скрины airflow: artifacts/airflow_success.png, airflow_retry.png, airflow_validate_log.png, airflow_blocked.png, airflow_runs.png. повторный запуск v2 через airflow создал новые mlflow runs и версии registry с теми же data_hash и eval_hash, prod алиас остался на версии 2
