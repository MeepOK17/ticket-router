#!/bin/sh
# smoke test запущенного сервиса
URL=${1:-http://localhost:8000}
curl -sf $URL/health && echo
curl -sf $URL/version && echo
curl -sf -X POST $URL/predict -H "Content-Type: application/json" -d '{"text":"где мой заказ"}' && echo
