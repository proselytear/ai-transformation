"""Проверка второго занятия на двух известных патчах, без вызова модели."""

import re
import subprocess
import tempfile
from pathlib import Path

from check_labs import APP, HARNESS, LABS, read, require


def commands(versions, lesson):
    tag = versions["tag"]
    require(re.fullmatch(r"v\d+\.\d+\.\d+", tag), "Неверный тег стенда")
    for key in ("app_commit", "harness_commit"):
        require(re.fullmatch(r"[a-f0-9]{40}", versions[key]), f"Нужен SHA в {key}")
    lines = [f"git clone --branch {tag} --depth 1 {HARNESS}", "cd ai-harness",
             "make prepare", "python3 -m runner run --fixture correct",
             "python3 -m runner run --fixture wrong-order"]
    block = re.search(r"^```sh\n(.*?)^```$", lesson, flags=re.MULTILINE | re.DOTALL)
    require(block and block[1].splitlines() == lines, "Проверьте команды второго занятия")
    for text in (versions["app_commit"], versions["harness_commit"],
                 "python3 -m runner run --patch ../solution.patch",
                 "python3 -m runner run --codex"):
        require(text in lesson, "В инструкции пропущена команда или версия приложения")
    return [line.split() for line in lines]


def verify_attempt(worktree, command, status, reason, versions):
    root = worktree / "runs/attempts"
    before = set(root.glob("*"))
    result = subprocess.run(command, cwd=worktree, timeout=600)
    require(result.returncode == (0 if status == "PASS" else 1), "Неверный код выхода")
    folder, = set(root.glob("*")) - before
    row = read(folder / "run.json")
    require(row["adapter"] == "fixture" and row["run_id"] == folder.name, "Другая попытка")
    for key in ("app_commit", "archive_sha256", "harness_commit", "task_version", "grader_version"):
        require(row[key] == versions[key], f"Изменена версия {key}")
    require((row["status"], row["reason"]) == (status, reason), "Не совпала причина")
    expected = [] if status == "PASS" else ["order"]
    checks = row["checks"]
    require(len({c["id"] for c in checks}) == len(checks) == 17, "Пропущены проверки")
    require([c["id"] for c in checks if not c["passed"]] == expected, "Иной набор ошибок")
    public = read(folder / "public/run.json")
    require(public["status"] == status and public["reason"] == reason, "Расхождение отчётов")
    require(public["checks"] == [{"id": c["id"], "passed": c["passed"]} for c in checks],
            "Проверьте экспорт проверок")
    require({"run.json", "report.md"} == {f.name for f in (folder / "public").iterdir()},
            "В public есть посторонние файлы")
    for name in ("report.html", "patch.diff", "public/report.md"):
        require((folder / name).stat().st_size, f"Пустой файл {name}")


def main():
    versions = read(LABS / "versions.json")["first-patch"]
    lesson = (LABS / "first-patch/README.md").read_text(encoding="utf-8")
    clone, cd, prepare, correct, wrong = commands(versions, lesson)
    with tempfile.TemporaryDirectory(prefix="lab-patch-") as tmp:
        subprocess.run(clone, cwd=tmp, check=True, timeout=100)
        worktree = Path(tmp) / cd[1]
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=worktree, text=True)
        require(sha.strip() == versions["harness_commit"], "Тег стенда указывает на другой SHA")
        app = read(worktree / "locks/app.json")
        require(app == dict(repository=APP, commit=versions["app_commit"],
                            sha256=versions["archive_sha256"]), "Версия приложения не совпадает")
        subprocess.run(prepare, cwd=worktree, check=True, timeout=900)
        verify_attempt(worktree, correct, "PASS", "ok", versions)
        verify_attempt(worktree, wrong, "FAIL", "order", versions)
    print("F01: оба патча, коды выхода и отчёты совпадают с уроком.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"F01: {error}") from error
