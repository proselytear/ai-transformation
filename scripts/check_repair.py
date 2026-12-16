"""Воспроизвести четвёртое занятие из закреплённого тега, без обращения к модели."""

import os
import re
import subprocess
import tempfile
from pathlib import Path

from check_labs import APP, HARNESS, LABS, read, require

EXPECTED = {
    "001-D01-signal": ("FAIL", "holdout", "FAIL", "verified"),
    "002-D01-example": ("PASS", "ok", "PASS", "verified"),
    "003-D01-example": ("FAIL", "weak", "PASS", "weak"),
    "004-D01-signal": ("PASS", "ok", "PASS", "verified"),
}


def commands(versions, lesson):
    require(versions["tag"] == "v0.4.0", "Проверьте тег стенда")
    for field in ("app_commit", "harness_commit", "archive_sha256"):
        size = 64 if field == "archive_sha256" else 40
        require(re.fullmatch(f"[a-f0-9]{{{size}}}", versions[field]), f"Неверный хеш {field}")
    expected = [
        [f"git clone --branch v0.4.0 --depth 1 {HARNESS}", "cd ai-harness", "make prepare",
         "python3 -m runner series --experiment repair --fixtures --tasks D01 --repeat 2 --name repair-lab"],
        ["python3 -m runner review repair-lab --slot 2 --minutes 0 --accept",
         "python3 -m runner compare repair-lab"],
        ['python3 -m runner series --experiment repair --codex --model "$MODEL" --tasks D01 B01 '
         '--repeat 2 --name repair-pilot --max-calls 8 --dry-run'],
    ]
    blocks = re.findall(r"^```sh\n(.*?)^```$", lesson, flags=re.MULTILINE | re.DOTALL)
    require([b.splitlines() for b in blocks] == expected, "Команды четвёртого занятия изменились")
    # Не исполняем текст Markdown и не читаем реальные настройки модели.
    return [[line.replace('"$MODEL"', 'test-model').split() for line in block] for block in expected]


def checks(folder, versions):
    plan = read(folder / "plan.json")
    for field in ("app_commit", "archive_sha256", "harness_commit"):
        require(plan[field] == versions[field], f"В плане изменилось поле {field}")
    require(plan["experiment"] == "repair" and plan["mode"] == "fixtures" and plan["repeat"] == 2,
            "Нужны два повтора с контрольными ответами")
    attempts = folder / "attempts"
    require(sorted(p.name for p in attempts.iterdir()) == sorted(EXPECTED), "Изменился порядок попыток")
    start = read(folder / "calibration/D01.json")["start_sha256"]
    for name, result in EXPECTED.items():
        path = attempts / name
        run = read(path / "run.json")
        require(run["run_id"] == name and run["start_sha256"] == start, f"{name} другой стартовый патч")
        actual = tuple(run[key] for key in ("status", "reason", "behavior", "regression"))
        require(result == actual, f"{name} ожидалось {result}, получено {actual}")
        suites = run["suites"]
        require(all(item["passed"] for item in suites["diagnostic"]), f"{name} не прошёл показанный пример")
        failed = [r["id"] for r in suites["holdout"] if not r["passed"]]
        require(failed == (["title_roundtrip"] if run["reason"] == "holdout" else []),
                f"{name} другой результат отложенной проверки")
        probes = [run["probes"][key]["outcome"] for key in ("wrong", "correct", "candidate")]
        expected = "assertion" if run["regression"] == "verified" else "pass"
        require(probes == [expected, "pass", "pass"], f"{name} не совпали результаты теста")
        for file in ("patch.diff", "change.diff", "report.md"):
            require((path / file).stat().st_size > 0, f"{name} пустой файл {file}")

    public = folder / "public"
    require({p.name for p in public.iterdir()} == {"comparison.json", "report.md"},
            "Проверьте состав публичных файлов")
    summary = read(public / "comparison.json")
    require(len(summary["pairs"]) == 1 and len(summary["groups"]) == 2, "Ожидаются два варианта D01")
    pair, = summary["pairs"]
    require(pair["left_only"] == pair["right_only"] == 1 and pair["unresolved"] == 0,
            "В каждом повторе должен пройти только один вариант")
    for group in summary["groups"]:
        require(group["task"] == "D01" and group["planned"] == 2 and group["passed"] == group["failed"] == 1,
                "Проверьте знаменатель и исходы попыток")
        require(group["input_tokens"]["n"] == 0 and group["cost_usd"]["sum"] is None,
                "Контрольные ответы не расходуют токены")
    groups = {g["variant"]: g for g in summary["groups"]}
    require(groups["signal"]["partial"] == 1 and groups["signal"]["verified"] == 2
            and groups["example"]["behavior_passed"] == 2 and groups["example"]["weak"] == 1,
            "Частичное исправление и слабый тест должны различаться")
    return groups


def main():
    versions = read(LABS / "versions.json")["repair"]
    lesson = (LABS / "repair/README.md").read_text(encoding="utf-8")
    (clone, cd, prepare, control), reviews, (preview,) = commands(versions, lesson)
    with tempfile.TemporaryDirectory(prefix="lab-repair-") as tmp:
        subprocess.run(clone, cwd=tmp, timeout=100, check=True)
        project = Path(tmp) / cd[1]
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project, text=True)
        require(sha.strip() == versions["harness_commit"], "Тег стенда указывает на другой коммит")
        require(read(project / "locks/app.json") == dict(repository=APP, commit=versions["app_commit"],
                sha256=versions["archive_sha256"]), "Версия приложения не совпадает")

        # Блокируем даже случайный вызов настоящего CLI при изменении логики стенда.
        stub = Path(tmp) / "codex"
        stub.write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n', encoding="utf-8")
        stub.chmod(0o700)
        env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"])
        for cmd in (prepare, control):
            subprocess.run(cmd, cwd=project, env=env, timeout=1800, check=True)
        folder = project / "runs/series/repair-lab"
        before = checks(folder, versions)
        require(all(g["review"]["minutes"] is None for g in before.values()),
                "До ревью нет данных о трудозатратах")
        for cmd in reviews:
            subprocess.run(cmd, cwd=project, env=env, timeout=120, check=True)
        after = checks(folder, versions)
        review = read(folder / "attempts/002-D01-example/review.json")
        require(review["kind"] == "accepted" and review["minutes"] == 0
                and after["example"]["review"]["accepted"] == 1, "Не учтено решение по ревью")
        output = subprocess.check_output(preview, cwd=project, env=env, timeout=30, text=True)
        require(len(output.splitlines()) == 9 and not (folder.parent / "repair-pilot").exists(),
                "Ожидается предварительный просмотр восьми попыток")
        require(not (Path(tmp) / "codex.called").exists(), "Занятие вызвало CLI")
    print("Проверены четыре попытки, регрессионные тесты, ревью и предварительный просмотр восьми вызовов.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Проверка занятия прервана. {error}") from error
