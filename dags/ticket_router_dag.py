import os
from datetime import datetime

from airflow import DAG

try:
    from airflow.providers.standard.operators.bash import BashOperator  # airflow 3
except ImportError:
    from airflow.operators.bash import BashOperator  # airflow 2

PROJECT_DIR = os.getenv("PROJECT_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = os.getenv("PIPELINE_PYTHON", f"{PROJECT_DIR}/.venv/bin/python")
CONFIG = "{{ dag_run.conf.get('config', 'configs/v2.json') if dag_run and dag_run.conf else 'configs/v2.json' }}"

with DAG(
    dag_id="ticket_router_pipeline",
    start_date=datetime(2026, 12, 1),
    schedule=None,  # запуск руками
    catchup=False,
    default_args={"retries": 1},
) as dag:
    steps = {}
    for name in ["prepare", "train", "evaluate", "validate", "publish"]:
        steps[name] = BashOperator(
            task_id=name,
            bash_command=f"cd {PROJECT_DIR} && {PY} pipeline/steps.py {name} {CONFIG}",
        )
    steps["prepare"] >> steps["train"] >> steps["evaluate"] >> steps["validate"] >> steps["publish"]
