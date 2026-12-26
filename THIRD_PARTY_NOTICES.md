# Происхождение кода и зависимости Garage 4.0

## Паспорт автомобиля

- NHTSA, открытые факты из [vPIC Lite](https://vpic.nhtsa.dot.gov/downloads/), 12 декабря 2026 г., рынок США. Только выборка данных, без кода сервиса и хранимых процедур.
- [vehicle-makes-models](https://github.com/gor3a/vehicle-makes-models/tree/ad1d97654d7ac50b393bfeafad3b8b21f5f15657) от gor3a, первичный источник [autoevolution.com](https://www.autoevolution.com/). Отдельные неизменённые `makes-models.csv` и `engines.csv` по [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). [Уведомление автора](garage/reference/notices/vehicles-ODbL.txt). При публичном использовании изменённой базы соблюдайте требование доступности такой базы на тех же условиях. MIT Garage Lab на эти CSV не распространяется.
- С версии 3.2 из исходной базы 3.1 читаются также таблицы wmi от opencars и vehicle_hint от OBDScanner. Правила для России составлены по фактам из технических документов. Копий руководств и изображений в поставке нет. [Источники и ограничения](SOURCES.md).

## Оформление Garage 2.0

Шрифт Inter 400 и 700 взят из [комплекта оформления](garage-plan/assets/fonts/). Copyright 2020 The Inter Project Authors. Применяется [SIL Open Font License 1.1](garage-plan/assets/fonts/OFL.txt). Текст включён в уведомления локальной сборки и поставляется вместе со шрифтами.

Палитры, контуры иконок и изображение адаптера предоставлены вместе с [прототипом](garage-plan/reference/Garage-Prototype.html). Учебная кривая воспроизводит расчёт прототипа в Python. Для этих материалов отдельная лицензия в комплекте не указана. Условия дальнейшего распространения графики следует уточнить до выпуска. Тестовые Playwright и Pillow не входят в программу.

Силуэты автомобилей в приложении нарисованы по собственным [векторным контурам](garage_qt/vehicle.py). Цветные изображения машин из прототипа в сборку не входят.

Для собственного кода Garage Lab выбрана открытая лицензия [MIT](LICENSE). [Описание MIT у Open Source Initiative](https://opensource.org/license/mit) содержит условия использования. Авторство указано коллективно как Garage contributors. При передаче копий сохраняйте уведомление об авторских правах и текст лицензии. Условия Garage Lab не меняют лицензий других проектов.

## Карточки кодов этапа 03

Краткие пояснения P0133, P0171, P0300–P0304 и P0420 и вопросы мастеру подготовлены в Garage Lab под MIT. [Источники и пределы проверки](SOURCES.md#пояснения-к-кодам-в-диагностике-по-адресу-блока) приведены отдельно. Закрытые каталоги DTC, документация автопроизводителей и тексты стандартов не поставляются. Дополнительных библиотек для разбора не требуется.

## Данные справочника Garage 3.1

Встроенная SQLite-база предоставлена вместе с заданием. Русские названия OBDScanner © 2026 Pavel Arkhipov, [MIT](garage/reference/notices/OBDScanner-LICENSE.txt). Английские названия по атрибуции комплекта происходят из OBDex, [CC0 1.0 для данных](garage/reference/notices/OBDex-LICENSE-DATA.txt). В файле сохранены также данные opencars © 2020, [MIT](garage/reference/notices/vin-decoder-api-LICENSE.txt). В версии 3.1 таблицы WMI, моделей и параметров не запрашиваются. [Зафиксированные версии и суммы](garage/reference/sources.lock.json) и три уведомления включены в поставку. Программа не использует код пересборки комплекта.

## Что входит в эту версию

Проверены файлы приложения в `garage/` и `garage_qt/`, модуль `garage_usb.py`, тесты, сценарии проверок, встроенный сценарий браузерного симулятора и перечень [источников](SOURCES.md). В папке проекта не обнаружено перенесённых реализаций сторонних библиотек, словарей ЭБУ, заводских баз или прошивок. Тесты и запуск в изолированных окружениях подтверждают, что учебные функции резервного окна и команд доступны без сторонних пакетов. Для USB используется отдельный модуль с зависимостью от pySerial. Разбор карт поддержки, показаний, кодов и стоп-кадра, журнал USB, экспорт и повторное чтение реализованы в Garage Lab на стандартной библиотеке Python. В 1.0 оконный запуск через Garage Lab.pyw, карточки, сверка и история используют стандартную библиотеку. При ошибке запуска в Windows используется системное окно сообщений. В 1.1 основной интерфейс вынесен в отдельный пакет `garage_qt`. Пиктограммы и условные силуэты нарисованы средствами Qt. Полное происхождение каждой строки ранее созданных файлов по истории изменений установить нельзя. На момент подготовки первой сборки у локальной папки проекта не было истории Git.

Сведения о 17 проектах в [реестре](sources.json) служат справочником. Идентификатор содержимого файла в этом реестре не фиксирует ревизию всего проекта. Не считаем перечисленные проекты зависимостями поставки. Копии кода python-OBD, pyOBD, DDT4All, PyRen и OpenDIAG не добавлялись. Словари ELM327-emulator не используются. Модель ELM327 получает учебные ответы из JSON Garage Lab.

## Переносимый файл для Windows x64

[Состав Garage Lab.exe](windows/components.txt) отличается от архива исходников. Python, Qt, PyQtGraph, NumPy, colorama, pySerial и их зависимости встроены. Встроенный NOTICE.txt доступен через «Настройки → О программе и лицензиях». См. [инструкцию по пересборке 2.0](windows/BUILD.md).

В сборке применён [PyInstaller 6.20.0](https://pyinstaller.org/en/stable/license.html). Загрузчик поставляется на условиях лицензии с исключением для собранных программ. Отдельно включены [GNU LGPL v3](windows/licenses/LGPL-3.0.txt), [GNU GPL v3](windows/licenses/GPL-3.0.txt), лицензии [pySerial](windows/licenses/pySerial-3.5.txt), [OpenSSL](windows/licenses/OpenSSL.txt), [Expat](windows/licenses/Expat.txt) и [zlib](windows/licenses/zlib.txt). Используются немодифицированные динамические библиотеки Qt и PySide6.

Исходные тексты динамических библиотек версии 6.10.2 доступны на сервере Qt. Их можно скачать и использовать для повторной сборки с изменениями.

[Qt Base](https://download.qt.io/archive/qt/6.10/6.10.2/submodules/qtbase-everywhere-src-6.10.2.tar.xz) · [Qt SVG](https://download.qt.io/archive/qt/6.10/6.10.2/submodules/qtsvg-everywhere-src-6.10.2.tar.xz) · [Переводы Qt](https://download.qt.io/archive/qt/6.10/6.10.2/submodules/qttranslations-everywhere-src-6.10.2.tar.xz) · [PySide6 и shiboken6](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.2-src/pyside-setup-everywhere-src-6.10.2.tar.xz)

[Условия использования Qt](https://www.qt.io/development/open-source-lgpl-obligations) · [Перечень компонентов Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html)

## Что устанавливается отдельно для запуска исходников

В архив исходного кода Garage Lab не включены интерпретатор, браузер, библиотеки этих программ или их установщики.

| Компонент | Использование и условия |
| --- | --- |
| CPython 3.12.12 и 3.13.15 | Интерпретатор и стандартная библиотека. [Лицензия PSF версии 2 и условия отдельных компонентов](https://docs.python.org/3/license.html) |
| Tcl/Tk 8.6.12 и 8.6.15 | Резервное окно через Python Tkinter. [Условия Tcl/Tk](https://www.tcl-lang.org/software/tcltk/license.html) и файл `license.terms` в установке |
| SQLite 3.50.4 | Хранение данных через модуль Python `sqlite3`. Авторы относят поставляемый движок к [общественному достоянию](https://www.sqlite.org/copyright.html) |

## Зависимости основного окна 2.0

Версии зафиксированы в [requirements-qt.txt](requirements-qt.txt). Локальные папки `.qt-runtime` исключены из архива. Для этой разработки в Windows проверены отдельные установки для Python 3.12 и 3.13. Библиотеки подключаются без изменения их кода.

| Пакет | Назначение и условия |
| --- | --- |
| [PySide6-Essentials 6.10.2](https://pypi.org/project/PySide6-Essentials/6.10.2/) и [shiboken6 6.10.2](https://pypi.org/project/shiboken6/6.10.2/) | Qt Widgets, SVG и связь с Python. В метаданных указаны LGPL-3.0-only, GPL-2.0-only или GPL-3.0-only. У компонентов Qt и вложенных библиотек свои уведомления |
| [PyQtGraph 0.14.0](https://pypi.org/project/pyqtgraph/0.14.0/) | Построение графиков, MIT |
| [NumPy 2.3.5](https://pypi.org/project/numpy/2.3.5/) | Массивы PyQtGraph, BSD-3-Clause и отдельные условия встроенных компонентов в лицензии установленного пакета |
| [colorama 0.4.6](https://pypi.org/project/colorama/0.4.6/) | Зависимость PyQtGraph в Windows, BSD-3-Clause |

## Дополнительные инструменты проверки

Версии пакетов зафиксированы в [requirements-qa.txt](requirements-qa.txt). Сверены метаданные и файлы лицензий установленных пакетов. Ruff использует MIT и содержит отдельные уведомления для компонентов. Playwright для Python использует Apache-2.0, pyee — MIT, greenlet — MIT и PSF-2.0, typing_extensions — PSF-2.0. Для проверки HTML использован внешний исполняемый файл Chrome for Testing 156.0.8078.4 из установки Chromium. В поставке Garage Lab этих инструментов нет.

## Дополнительный пакет для USB ELM327

В [garage_usb.py](garage_usb.py) подключается [pySerial 3.5](https://pypi.org/project/pyserial/3.5/) без изменений кода библиотеки. В [лицензии v3.5](https://github.com/pyserial/pyserial/blob/v3.5/LICENSE.txt) указаны Chris Liechti, 2001–2020 и BSD-3-Clause. Библиотека включена в Garage Lab.exe. Для запуска из исходников её устанавливают отдельно. Системные драйверы USB не входят ни в одну поставку.

В [requirements-usb.txt](requirements-usb.txt) зафиксированы версия и SHA-256 файла `pyserial-3.5-py2.py3-none-any.whl` по [метаданным PyPI](https://pypi.org/pypi/pyserial/3.5/json). Контрольная сумма применяется при установке пакета из этого файла зависимостей. Она не свидетельствует о повторной проверке ранее установленного пакета. Для учебных функций и основного набора тестов установка pySerial не требуется.

При первом заимствовании добавьте сюда отдельную запись с адресом проекта, точной ревизией, именем файла, авторством, лицензией, изменениями, местом использования и требуемыми уведомлениями. Условия для данных и словарей сверяйте отдельно.
