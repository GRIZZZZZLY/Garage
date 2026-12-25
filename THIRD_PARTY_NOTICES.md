# Происхождение кода и зависимости Garage 1.1

Для собственного кода Garage выбрана открытая лицензия [MIT](LICENSE). [Описание MIT у Open Source Initiative](https://opensource.org/license/mit) содержит условия использования. Авторство указано коллективно как Garage contributors. При передаче копий сохраняйте уведомление об авторских правах и текст лицензии. Условия Garage не меняют лицензий других проектов.

## Что входит в эту версию

Проверены файлы приложения в `garage/` и `garage_qt/`, модуль `garage_usb.py`, тесты, сценарии проверок, встроенный сценарий браузерного симулятора и перечень [источников](SOURCES.md). В папке проекта не обнаружено перенесённых реализаций сторонних библиотек, словарей ЭБУ, заводских баз или прошивок. Тесты и запуск в изолированных окружениях подтверждают, что учебные функции резервного окна и команд доступны без сторонних пакетов. Для USB используется отдельный модуль с зависимостью от pySerial. Разбор карт поддержки, показаний, кодов и стоп-кадра, журнал USB, экспорт и повторное чтение реализованы в Garage на стандартной библиотеке Python. В 1.0 оконный запуск через Garage.pyw, карточки, сверка и история используют стандартную библиотеку. При ошибке запуска в Windows используется системное окно сообщений. В 1.1 основной интерфейс вынесен в отдельный пакет `garage_qt`. Пиктограммы и условные силуэты нарисованы средствами Qt. Полное происхождение каждой строки ранее созданных файлов по истории изменений установить нельзя. На момент подготовки первой сборки у локальной папки проекта не было истории Git.

Сведения о 17 проектах в [реестре](sources.json) служат справочником. Идентификатор содержимого файла в этом реестре не фиксирует ревизию всего проекта. Не считаем перечисленные проекты зависимостями поставки. Копии кода python-OBD, pyOBD, DDT4All, PyRen и OpenDIAG не добавлялись. Словари ELM327-emulator не используются. Модель ELM327 получает учебные ответы из JSON Garage.

## Переносимый файл для Windows x64

В [выпуске для Windows](https://github.com/GRIZZZZZLY/Garage/releases/latest) доступен `Garage.exe`. Его [состав](windows/components.txt) отличается от архива исходников. Python, Qt, PyQtGraph, NumPy, colorama, pySerial и их зависимости встроены. Встроенный NOTICE.txt доступен по нажатию номера версии в окне. В поставке для Windows также есть отдельная копия уведомлений и исходники с [инструкцией по пересборке](windows/BUILD.md).

В сборке применён [PyInstaller 6.20.0](https://pyinstaller.org/en/stable/license.html). Загрузчик поставляется на условиях лицензии с исключением для собранных программ. Отдельно включены [GNU LGPL v3](windows/licenses/LGPL-3.0.txt), [GNU GPL v3](windows/licenses/GPL-3.0.txt), лицензии [pySerial](windows/licenses/pySerial-3.5.txt), [OpenSSL](windows/licenses/OpenSSL.txt), [Expat](windows/licenses/Expat.txt) и [zlib](windows/licenses/zlib.txt). Используются немодифицированные динамические библиотеки Qt и PySide6.

Исходные тексты динамических библиотек версии 6.10.2 доступны на сервере Qt. Их можно скачать и использовать для повторной сборки с изменениями.

[Qt Base](https://download.qt.io/archive/qt/6.10/6.10.2/submodules/qtbase-everywhere-src-6.10.2.tar.xz) · [Qt SVG](https://download.qt.io/archive/qt/6.10/6.10.2/submodules/qtsvg-everywhere-src-6.10.2.tar.xz) · [Переводы Qt](https://download.qt.io/archive/qt/6.10/6.10.2/submodules/qttranslations-everywhere-src-6.10.2.tar.xz) · [PySide6 и shiboken6](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.2-src/pyside-setup-everywhere-src-6.10.2.tar.xz)

[Условия использования Qt](https://www.qt.io/development/open-source-lgpl-obligations) · [Перечень компонентов Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html)

## Что устанавливается отдельно для запуска исходников

В архив исходного кода Garage не включены интерпретатор, браузер, библиотеки этих программ или их установщики.

| Компонент | Использование и условия |
| --- | --- |
| CPython 3.12.12 и 3.13.15 | Интерпретатор и стандартная библиотека. [Лицензия PSF версии 2 и условия отдельных компонентов](https://docs.python.org/3/license.html) |
| Tcl/Tk 8.6.12 и 8.6.15 | Резервное окно через Python Tkinter. [Условия Tcl/Tk](https://www.tcl-lang.org/software/tcltk/license.html) и файл `license.terms` в установке |
| SQLite 3.50.4 | Хранение данных через модуль Python `sqlite3`. Авторы относят поставляемый движок к [общественному достоянию](https://www.sqlite.org/copyright.html) |

## Зависимости основного окна 1.1

Версии зафиксированы в [requirements-qt.txt](requirements-qt.txt). Локальные папки `.qt-runtime` исключены из архива. Для этой разработки в Windows проверены отдельные установки для Python 3.12 и 3.13. Библиотеки подключаются без изменения их кода.

| Пакет | Назначение и условия |
| --- | --- |
| [PySide6-Essentials 6.10.2](https://pypi.org/project/PySide6-Essentials/6.10.2/) и [shiboken6 6.10.2](https://pypi.org/project/shiboken6/6.10.2/) | Qt Widgets, SVG и связь с Python. В метаданных указаны LGPL-3.0-only, GPL-2.0-only или GPL-3.0-only. У компонентов Qt и вложенных библиотек свои уведомления |
| [PyQtGraph 0.14.0](https://pypi.org/project/pyqtgraph/0.14.0/) | Построение графиков, MIT |
| [NumPy 2.3.5](https://pypi.org/project/numpy/2.3.5/) | Массивы PyQtGraph, BSD-3-Clause и отдельные условия встроенных компонентов в лицензии установленного пакета |
| [colorama 0.4.6](https://pypi.org/project/colorama/0.4.6/) | Зависимость PyQtGraph в Windows, BSD-3-Clause |

## Дополнительные инструменты проверки

Версии пакетов зафиксированы в [requirements-qa.txt](requirements-qa.txt). Сверены метаданные и файлы лицензий установленных пакетов. Ruff использует MIT и содержит отдельные уведомления для компонентов. Playwright для Python использует Apache-2.0, pyee — MIT, greenlet — MIT и PSF-2.0, typing_extensions — PSF-2.0. Для проверки HTML использован внешний исполняемый файл Chrome for Testing 156.0.8078.4 из установки Chromium. В поставке Garage этих инструментов нет.

## Дополнительный пакет для USB ELM327

В [garage_usb.py](garage_usb.py) подключается [pySerial 3.5](https://pypi.org/project/pyserial/3.5/) без изменений кода библиотеки. В [лицензии v3.5](https://github.com/pyserial/pyserial/blob/v3.5/LICENSE.txt) указаны Chris Liechti, 2001–2020 и BSD-3-Clause. Библиотека включена в Garage.exe. Для запуска из исходников её устанавливают отдельно. Системные драйверы USB не входят ни в одну поставку.

В [requirements-usb.txt](requirements-usb.txt) зафиксированы версия и SHA-256 файла `pyserial-3.5-py2.py3-none-any.whl` по [метаданным PyPI](https://pypi.org/pypi/pyserial/3.5/json). Контрольная сумма применяется при установке пакета из этого файла зависимостей. Она не свидетельствует о повторной проверке ранее установленного пакета. Для учебных функций и основного набора тестов установка pySerial не требуется.

При первом заимствовании добавьте сюда отдельную запись с адресом проекта, точной ревизией, именем файла, авторством, лицензией, изменениями, местом использования и требуемыми уведомлениями. Условия для данных и словарей сверяйте отдельно.
