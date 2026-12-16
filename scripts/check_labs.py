"""Повторить F01 по опубликованной инструкции в чистом каталоге."""

import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABS = ROOT / "practice/labs"
GITHUB = "https://github.com/proselytear"
HARNESS = GITHUB + "/ai-harness.git"
APP = GITHUB + "/ai-reference-app.git"
EXPECTED = {
    "baseline": ("FAIL", "filter"),
    "correct": ("PASS", "ok"),
    "wrong-order": ("FAIL", "order"),
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def commands(versions, lesson):
    tag = versions["tag"]
    require(re.fullmatch(r"v\d+\.\d+\.\d+", tag), "Некорректный тег урока")
    for field in ("app_commit", "harness_commit"):
        require(re.fullmatch("[0-9a-f]{40}", versions[field]), f"Нужен полный SHA в {field}")
        require(versions[field] in lesson, f"В уроке изменился {field}")
    expected = [f"git clone --branch {tag} --depth 1 {HARNESS}", "cd ai-harness",
                "make doctor", "make demo"]
    blocks = re.findall(r"^```sh\n(.*?)^```$", lesson, flags=re.MULTILINE | re.DOTALL)
    require(len(blocks) == 1 and blocks[0].splitlines() == expected,
            "Проверьте команды быстрого запуска в уроке")
    return expected


def check_run(worktree, versions):
    folders = list((worktree / "runs/demo").glob("*"))
    require(len(folders) == 1, "Ожидается отчёт одного нового запуска")
    folder = folders[0]
    info = read(folder / "run.json")
    require(info["run_id"] == folder.name and info["task_id"] == "F01"
            and info["mode"] == "fixtures", "Другой запуск или задание")
    for key in ("app_commit", "archive_sha256", "harness_commit", "task_version", "grader_version"):
        require(info[key] == versions[key], f"В отчёте не совпал {key}")
    summary = read(folder / "summary.json")
    require(summary["calibrated"] is True, "Проверка стенда завершилась ошибкой")
    results = summary["results"]
    require([row["candidate"] for row in results] == list(EXPECTED), "Изменился набор вариантов")
    for row in results:
        name = row["candidate"]
        require(row["run_id"] == folder.name and row == read(folder / name / "verdict.json"),
                f"{name}: сводка не совпадает с вердиктом")
        require((row["status"], row["reason"]) == EXPECTED[name], f"{name}: другой исход")
        checks = {item["id"]: item for item in row["checks"]}
        require(len(checks) == len(row["checks"]) == 17, f"{name}: неполный набор проверок")
        if name == "wrong-order":
            require(checks["filter"]["passed"] and not checks["order"]["passed"]
                    and checks["order"]["expected"] == "HTTP 200, ID [3, 4, 1]"
                    and checks["order"]["actual"] == "HTTP 200, ID [1, 3, 4]",
                    "Изменился пример нарушения порядка")
    report = (folder / "report.md").read_bytes()
    require(report and report == (worktree / "examples/F01/report.md").read_bytes(),
            "Урок и опубликованный отчёт расходятся")


def main():
    versions = read(LABS / "versions.json")["F01"]
    lesson = (LABS / "filter/README.md").read_text(encoding="utf-8")
    clone, cd, doctor, demo = commands(versions, lesson)
    with tempfile.TemporaryDirectory(prefix="lab-f01-") as tmp:
        # В Markdown допускаем только четыре заранее известные команды.
        subprocess.run(clone.split(), cwd=tmp, check=True, timeout=100)
        worktree = Path(tmp) / cd.split()[1]
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=worktree, text=True)
        require(sha.strip() == versions["harness_commit"], "Тег стенда указывает на другой SHA")
        app = read(worktree / "locks/app.json")
        require(app["repository"] == APP and app["commit"] == versions["app_commit"]
                and app["sha256"] == versions["archive_sha256"], "Версия приложения не совпадает")
        for cmd in (doctor, demo):
            subprocess.run(cmd.split(), cwd=worktree, check=True, timeout=1200)
        check_run(worktree, versions)
    print("F01: версии, 51 проверка и сохранённый отчёт совпали.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"F01: {error}") from error
