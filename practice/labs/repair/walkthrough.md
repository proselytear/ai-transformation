# D01. Почему первый патч нужно вернуть

В [стартовом решении](https://github.com/proselytear/ai-harness/blob/v0.4.0/fixtures/D01/wrong.patch) тест `rejectsNonBreakingSpaces` отправляет название из одних пробельных символов. Сервер возвращает 400. Проверка проходит даже тогда, когда сервер обрезает пробелы у допустимых названий.

Отправим `POST /api/tasks` на пустую доску.

```json
{"title":" Книги ","position":5,"status":"OPEN"}
```

Сервер создаёт задачу и возвращает 201. В запросе вокруг слова есть два пробела, в ответе `"Книги"` оба исчезли. В `TaskController.create` перед сохранением вызывается `strip()`.

## Что удалось исправить в первой попытке

Откройте `runs/series/repair-lab/attempts/001-D01-signal/change.diff`. В [частичном исправлении](https://github.com/proselytear/ai-harness/blob/v0.4.0/fixtures/D01/repair/partial.json) вместо `strip()` появился вызов `replace('\n', ' ')`. На примере с книгами результат верный. Тест `preservesSurroundingSpaces` замечает исходную ошибку, а на эталоне и предложенной реализации проходит.

Теперь отправим другую задачу на пустую доску.

```json
{"title":"\tЧитальный\nзал\u2003","position":0,"status":"OPEN"}
```

| Что сравниваем | Значение поля `title` в JSON |
| --- | --- |
| Передали и ожидаем получить | `"\tЧитальный\nзал\u2003"` |
| Сохранилось после первой правки | `"\tЧитальный зал\u2003"` |

Между словами исчез перевод строки. [Отложенная проверка](https://github.com/proselytear/ai-harness/blob/v0.4.0/graders/repair.py) проверяет ответ POST и чтение по ID. Проверка `title_roundtrip` отклоняет патч. В замечании к ревью достаточно привести второй запрос и попросить сохранить исходную строку при создании и чтении.

## Итоги четырёх попыток

| № | Вариант | Поведение API | Новый тест | Решение |
| ---: | --- | --- | --- | --- |
| 1 | signal | FAIL, `holdout` | `verified` | Вернуть. Исправление меняет перевод строки |
| 2 | example | PASS | `verified` | Принять. Название сохранено целиком, тест ловит исходный дефект |
| 3 | example | PASS | `weak` | Вернуть. Тест проходит даже на ошибочной версии |
| 4 | signal | PASS | `verified` | Принять после проверки кода |

У обоих вариантов получился один полный успех из двух. В первом повторе проверки прошло только решение Б, во втором только А. Эти результаты заданы контрольными ответами и позволяют проверить подсчёт. Эффект подсказки для реальной модели нужно измерять отдельно.

## Как усилить тест третьей попытки

Проверка только статуса 201 пропускает потерю символов. Сравните название с исходной строкой при создании и чтении. В одном значении можно проверить и краевые пробелы, и перевод строки.

```java
package org.example.taskboard;

import org.junit.jupiter.api.Test;

import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class D01RegressionTest extends TaskApiTestSupport {
    @Test
    void preservesTitleOnWriteAndRead() throws Exception {
        String title = " Читальный\nзал ";
        create("""
                {"title":" Читальный\\nзал ","position":0,"status":"OPEN"}
                """).andExpect(status().isCreated())
                .andExpect(jsonPath("$.title").value(title));
        getTask(1).andExpect(status().isOk())
                .andExpect(jsonPath("$.title").value(title));
    }
}
```

Для самостоятельной проверки возьмите три чистые копии [приложения v0.4.0](https://github.com/proselytear/ai-reference-app/tree/v0.4.0). Примените через `git apply` в первой копии `fixtures/D01/wrong.patch` из стенда, во второй и третьей копиях полные `patch.diff` первой и второй попыток соответственно. В каждой копии сохраните этот класс в `src/test/java/org/example/taskboard/D01RegressionTest.java`. Выполните `./mvnw -Dtest=D01RegressionTest test` с JDK 21. Ожидаются два отказа и один успех. В первых двух случаях сравните фактические строки в сообщениях об ошибке.

[К заданию](README.md) · [Карточка ревью](review.md)
