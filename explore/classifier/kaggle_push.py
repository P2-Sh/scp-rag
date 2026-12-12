"""Публикует выборку классификатора как приватный датасет Kaggle и запускает ноутбук-скрипт.

Зачем: ступени 2–3 лестницы считаются на GPU Kaggle (решение 12.12: нужна скорость).
Логин Kaggle берётся из локальных учётных данных API и в репозиторий не пишется: метаданные
датасета и ноутбука создаются в data/kaggle/ (в git не идёт).

Запуск:
    uv run --with kaggle --with six python -X utf8 explore/classifier/kaggle_push.py dataset   # создать/обновить датасет
    uv run --with kaggle --with six python -X utf8 explore/classifier/kaggle_push.py run <script.py>
    uv run --with kaggle --with six python -X utf8 explore/classifier/kaggle_push.py status <script.py>
    uv run --with kaggle --with six python -X utf8 explore/classifier/kaggle_push.py output <script.py>
"""
import json
import shutil
import sys
from pathlib import Path

from kaggle.api.kaggle_api_extended import KaggleApi

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "data" / "kaggle"
DS_SLUG = "scp-clearance-dataset"

api = KaggleApi()
api.authenticate()
USER = api.get_config_value("username")


def dataset():
    d = WORK / "dataset"
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "data" / "classifier" / "dataset.jsonl", d / "dataset.jsonl")
    (d / "dataset-metadata.json").write_text(json.dumps(
        {"title": "SCP clearance dataset", "id": f"{USER}/{DS_SLUG}", "licenses": [{"name": "CC-BY-SA-3.0"}]}))
    try:
        api.dataset_status(f"{USER}/{DS_SLUG}")
        api.dataset_create_version(str(d), "update", dir_mode="zip", quiet=False)
    except Exception:
        api.dataset_create_new(str(d), public=False, dir_mode="zip", quiet=False)


def kernel_dir(script: str) -> Path:
    name = Path(script).stem.replace("_", "-")
    return WORK / "kernels" / name


def run(script: str):
    k = kernel_dir(script)
    k.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / script, k / Path(script).name)
    (k / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{USER}/{k.name}", "title": k.name, "code_file": Path(script).name, "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "dataset_sources": [f"{USER}/{DS_SLUG}"], "competition_sources": [], "kernel_sources": []}))
    api.kernels_push(str(k))


def status(script: str):
    print(api.kernels_status(f"{USER}/{kernel_dir(script).name}"))


def output(script: str):
    k = kernel_dir(script)
    out = k / "output"
    out.mkdir(exist_ok=True)
    api.kernels_output(f"{USER}/{k.name}", str(out))
    print("скачано в", out)


if __name__ == "__main__":
    cmd = sys.argv[1]
    {"dataset": lambda: dataset(), "run": lambda: run(sys.argv[2]), "status": lambda: status(sys.argv[2]),
     "output": lambda: output(sys.argv[2])}[cmd]()
