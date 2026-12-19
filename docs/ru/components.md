# Происхождение материалов и сторонние компоненты

Академический прототип 2026 года задал основу контракта взаимодействия и работы с историей диалога. В этой редакции используются заново подготовленные вымышленные записи, краткие учебные справочники и оригинальная графика интерфейса. На скриншотах показаны только синтетические демонстрационные данные, включая отдельный учебный экземпляр Odoo в профиле Full. В репозиторий не включены сторонние руководства, шрифты, веса моделей, данные клиентов, чужие визуальные материалы и исходная история Git. Odoo Community работает в отдельном зафиксированном образе для профиля Full. Внешние бинарные файлы в этом дереве не распространяются, а названия продуктов обозначают только совместимость.

**Лицензия.** Код приложения в этом репозитории распространяется по [лицензии MIT](../../LICENSE). Отдельный модуль чтения для Odoo 19 Community (`odoo_demo/addons/erp_analyst_reader`) распространяется по лицензии `LGPL-3`. Сторонние зависимости сохраняют собственные лицензии, перечисленные ниже.

## Зависимости

[Зависимости среды выполнения](../../requirements.txt) | [Зависимости для тестирования](../../requirements-dev.txt). В таблице указаны зафиксированные выпуски с PyPI и лицензии из метаданных пакетов. Ссылки ведут на страницы проектов. Перед распространением wheel-пакетов или образов изучите уведомления каждого дистрибутива и лицензии встроенных нативных библиотек. Это зависимости для установки, а не включённые в репозиторий исходники.

| Пакет | Назначение | Лицензия по метаданным |
|---|---|---|
| [annotated-doc 0.0.7](https://pypi.org/project/annotated-doc/0.0.7/) | Среда выполнения | MIT |
| [annotated-types 0.8.0](https://pypi.org/project/annotated-types/0.8.0/) | Среда выполнения | MIT |
| [anyio 4.16.0](https://pypi.org/project/anyio/4.16.0/) | Среда выполнения | MIT |
| [click 8.5.1](https://pypi.org/project/click/8.5.1/) | Среда выполнения | BSD-3-Clause |
| [colorama 0.4.6](https://pypi.org/project/colorama/0.4.6/) | Проверка | BSD License |
| [fastapi 0.168.1](https://pypi.org/project/fastapi/0.168.1/) | Среда выполнения | MIT |
| [h11 0.16.0](https://pypi.org/project/h11/0.16.0/) | Среда выполнения | MIT License |
| [httpcore2 2.18.1](https://pypi.org/project/httpcore2/2.18.1/) | Проверка | BSD-3-Clause |
| [httpx2 2.18.1](https://pypi.org/project/httpx2/2.18.1/) | Проверка | BSD-3-Clause |
| [httpx2-jsfetch 1.0](https://pypi.org/project/httpx2-jsfetch/1.0/) | Проверка | BSD-3-Clause |
| [idna 3.22](https://pypi.org/project/idna/3.22/) | Среда выполнения | BSD-3-Clause |
| [iniconfig 2.3.1](https://pypi.org/project/iniconfig/2.3.1/) | Проверка | MIT |
| [opentelemetry-api 1.46.1](https://pypi.org/project/opentelemetry-api/1.46.1/) | Среда выполнения | Apache-2.0 |
| [packaging 26.4](https://pypi.org/project/packaging/26.4/) | Проверка | Apache-2.0 OR BSD-2-Clause |
| [pluggy 1.7.0](https://pypi.org/project/pluggy/1.7.0/) | Проверка | MIT License |
| [psycopg2-binary 2.9.13](https://pypi.org/project/psycopg2-binary/2.9.13/) | Среда выполнения | LGPL with exceptions |
| [pydantic 2.14.4](https://pypi.org/project/pydantic/2.14.4/) | Среда выполнения | MIT |
| [pydantic-core 2.50.5](https://pypi.org/project/pydantic-core/2.50.5/) | Среда выполнения | MIT |
| [pygments 2.21.0](https://pypi.org/project/pygments/2.21.0/) | Проверка | BSD-2-Clause |
| [pytest 9.2.0](https://pypi.org/project/pytest/9.2.0/) | Проверка | MIT |
| [ruff 0.17.7](https://pypi.org/project/ruff/0.17.7/) | Проверка | MIT |
| [starlette 1.10.0](https://pypi.org/project/starlette/1.10.0/) | Среда выполнения | BSD-3-Clause |
| [truststore 0.10.5](https://pypi.org/project/truststore/0.10.5/) | Проверка | MIT |
| [typing-extensions 4.16.0](https://pypi.org/project/typing-extensions/4.16.0/) | Среда выполнения | PSF-2.0 |
| [typing-inspection 0.4.5](https://pypi.org/project/typing-inspection/0.4.5/) | Среда выполнения | MIT |
| [uvicorn 0.57.0](https://pypi.org/project/uvicorn/0.57.0/) | Среда выполнения | BSD-3-Clause |

Python, PostgreSQL и необязательные контейнерные образы на базе Debian сохраняют собственные условия лицензирования. В частности, `psycopg2-binary` может включать нативные клиентские библиотеки, поэтому нельзя судить об их уведомлениях только по обёртке. PostgreSQL 18 устанавливается оператором, а необязательный локальный сервис модели выбирается оператором. Отдельной среды выполнения JavaScript-пакетов или CDN здесь нет. Описание CI использует зафиксированные официальные actions для checkout и setup, а также архив Gitleaks с проверкой контрольной суммы. Эти инструменты в самом приложении не распространяются.

## Зависимости, предоставляемые оператором

- [Odoo 19 Community](https://github.com/odoo/odoo/tree/19.0), [лицензия](https://github.com/odoo/odoo/blob/19.0/LICENSE), [официальный образ](https://hub.docker.com/_/odoo). Собственный модуль только на чтение (`odoo_demo/addons/erp_analyst_reader`) явно указывает `LGPL-3` в манифесте для совместимости с Odoo 19 Community.
- Образы [PostgreSQL](https://www.postgresql.org/about/licence/) 16 (ERP) или 18 (Quick и Portable) и Python 3.13 загружаются оператором. Для Debian и входящих в них библиотек действуют отдельные уведомления. Фиксация digest не гарантирует наличие будущих исправлений безопасности.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) является необязательным локальным исполняемым файлом. Он не прилинкован к бэкенду и здесь не распространяется. Веса моделей и их лицензии, включая Gemma, поставляются отдельно. Не распространяйте производные права, файлы GGUF, сгенерированный ключевой материал или локальные реестры.
- [Playwright](https://github.com/microsoft/playwright-python) и совместимый браузер являются необязательными инструментами тестирования. Встроенные стили используют системные шрифты, а также оригинальные SVG и CSS вместо загруженных наборов шаблонов.
- [Эксперименты по оркестрации](orchestration.md) запускаются только в отдельной исследовательской среде и не импортируются рабочим приложением. Облачные API и подписки не требуются для запуска.

**Примечание:** перед запуском вне изолированной локальной рабочей станции проверьте бюллетени безопасности для базовых образов и пакетов.
