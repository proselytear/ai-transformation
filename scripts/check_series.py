"""Проверить третье занятие из чистой копии. В CI нет обращения к модели."""

import re
import subprocess
import tempfile
from pathlib import Path

from check_labs import APP, HARNESS, LABS, read, require

EXPECTED = {"D01": ("edges", 13), "R01": ("tie_ids", 11), "B01": ("repeat_done", 19)}


def commands(versions, lesson):
    tag = versions["tag"]
    require(re.fullmatch(r"v\d+\.\d+\.\d+", tag), "Проверьте тег стенда")
    for field in ("app_commit", "harness_commit"):
        require(re.fullmatch(r"[a-f0-9]{40}", versions[field]), f"Нужен SHA в {field}")
    expected = [
        [f"git clone --branch {tag} --depth 1 {HARNESS}", "cd ai-harness", "make prepare",
         "python3 -m runner series --fixtures --tasks D01 R01 B01 --repeat 2 --name control"],
        ["python3 -m runner review control --slot 1 --minutes 0 --accept",
         "python3 -m runner review control --slot 2 --minutes 0 --patch fixtures/D01/correct.patch",
         "python3 -m runner compare control"],
        ["python3 -m runner task --task D01",
         "python3 -m runner series --codex --tasks D01 --profiles developer focused "
         "--repeat 2 --name titles --max-calls 4 --dry-run"],
    ]
    blocks = re.findall(r"^```sh\n(.*?)^```$", lesson, flags=re.MULTILINE | re.DOTALL)
    require([b.splitlines() for b in blocks] == expected, "Команды в третьем занятии изменились")
    # Выполняем только известные команды, текст урока в оболочку не передаётся.
    return [[line.split() for line in block] for block in expected]


def checks(folder, versions):
    plan = read(folder / "plan.json")
    for field in ("app_commit", "archive_sha256", "harness_commit", "versions"):
        require(plan[field] == versions[field], f"В плане изменилось поле {field}")
    require(plan["mode"] == "fixtures" and plan["repeat"] == 2, "Ожидается контрольная серия")
    files = sorted((folder / "attempts").glob("*/run.json"))
    require(len(files) == 12, "Ожидаются 12 попыток")
    for index, file in enumerate(files):
        task = list(EXPECTED)[index % 6 // 2]
        wrong = bool(index % 2) != (index >= 6)
        name = f"{index + 1:03d}-{task}-{'wrong' if wrong else 'correct'}"
        record = read(file)
        require(record["adapter"] == "fixture" and file.parent.name == record["run_id"] == name,
                f"Изменены порядок или источник патча {name}")
        reason, count = EXPECTED[task]
        failures = [r["id"] for r in record["checks"] if not r["passed"]]
        require(len(record["checks"]) == count and failures == ([reason] if wrong else []),
                f"{task} не воспроизводит ожидаемый результат")
        require(record["status"] == ("FAIL" if wrong else "PASS"), "Изменился исход попытки")
        require((file.parent / "report.html").is_file(), "Нет отчёта для ревью")
    public = folder / "public"
    require({p.name for p in public.iterdir()} == {"comparison.json", "report.md"},
            "Проверьте состав публичных файлов")
    summary = read(public / "comparison.json")
    require(len(summary["groups"]) == 6 and len(summary["pairs"]) == 3, "Не хватает групп или пар")
    require(all(p["left_only"] == 2 and not p["unresolved"] for p in summary["pairs"]),
            "Неверное сопоставление пар")
    for group in summary["groups"]:
        require(group["passed"] + group["failed"] == group["planned"] == 2, "Неполная группа")
        require(group["duration_ms"]["n"] == 2 and group["input_tokens"]["n"] == 0,
                "Проверьте учёт доступных метрик")
    return summary


def main():
    versions = read(LABS / "versions.json")["series"]
    lesson = (LABS / "series/README.md").read_text(encoding="utf-8")
    (clone, cd, prepare, control), reviews, preview = commands(versions, lesson)
    with tempfile.TemporaryDirectory(prefix="lab-series-") as tmp:
        subprocess.run(clone, cwd=tmp, timeout=100, check=True)
        project = Path(tmp) / cd[1]
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project, text=True)
        require(sha.strip() == versions["harness_commit"], "Тег стенда указывает на другой коммит")
        require(read(project / "locks/app.json") == dict(repository=APP, commit=versions["app_commit"],
                sha256=versions["archive_sha256"]), "Версия приложения не совпадает")

        for cmd in (prepare, control):
            subprocess.run(cmd, cwd=project, timeout=1200, check=True)
        folder = project / "runs/series/control"
        before = checks(folder, versions)
        require(all(g["review"]["minutes"] is None for g in before["groups"]),
                "До ревью трудозатраты неизвестны")
        for cmd in reviews:
            subprocess.run(cmd, cwd=project, timeout=480, check=True)
        after = checks(folder, versions)
        require(before["pairs"] == after["pairs"], "Доработка изменила исходную приёмку")
        rows = {g["variant"]: g for g in after["groups"] if g["task"] == "D01"}
        require(rows["correct"]["review"]["accepted"] == 1, "Не учтено принятие патча")
        review = rows["wrong"]["review"]
        require(rows["wrong"]["failed"] == 2 and review["revised"] == 1 and review["minutes"] == 0
                and review["added"] + review["removed"] > 0, "Проверьте учёт исправлений")
        for cmd in preview:
            output = subprocess.check_output(cmd, cwd=project, timeout=30, text=True)
        require(len(output.splitlines()) == 5 and not (folder.parent / "titles").exists(),
                "Просмотр плана не должен запускать серию")
    print("Три задания, 12 попыток, два ревью и предварительный просмотр плана проверены.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Серия не прошла проверку. {error}") from error
