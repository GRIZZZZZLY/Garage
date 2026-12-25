# Garage для Windows x64 · протокол сборки 1.1.0.1

![Значок из ресурса Garage.exe](windows-icon.png)

**Итог** — один файл Garage.exe с окном без консоли. Контрольная сумма относится к выданной сборке. Повторная сборка может отличаться побайтно.

- Windows 10 x64, сборка 19045. Интерпретатор для сборки CPython 3.13.15. Окружение из [инструкции](../windows/BUILD.md) создано через uv 0.12.17. Установлено 13 пакетов, `uv pip check` завершился сообщением `All installed packages are compatible`.
- Проверка содержимого PE подтверждает архитектуру x64, графическую подсистему, таблицу версий и совпадение всех десяти изображений с [Garage.ico](../garage_qt/Garage.ico). Примеры и копии настроек сравнены побайтно. Проверены модули Windows для pySerial. Файл не подписан сертификатом издателя.
- Для испытаний в отдельную папку с пробелами и кириллицей скопирован **только EXE**. Текущий рабочий каталог отделён от каталога программы. В PATH оставлена только системная папка System32. Переменные Python не передавались. Проверены фактические пути загруженных библиотек Python, Qt, платформы Windows и SQLite в частной временной папке процесса.
- Самопроверка использовала вымышленные данные во временных базах. Для каждого профиля проверены учебный пример с P0301, 1 500 об/мин, все разделы, три темы, отрисовка графиков, снимки, CSV, виртуальный обмен и отчёты для владельца и сервиса. При открытии диалога USB проверены пустой выбор порта и неактивная кнопка чтения. Загрузка драйвера запрещена на время самопроверки. Два обычных запуска проверены отдельно с завершением через закрытие окна.
- Старые тесты и записи не менялись. В обоих установленных Python проверены 217 прежних и 14 дополнительных тестов Qt. Для каждого Python отдельно повторён запуск 217 тестов из копии без внешних пакетов.
- Испытания выполнялись на одном компьютере с установленным Python. Не проверены другой физический компьютер, чистая Windows без Python, Windows 11, ARM, корпоративные ограничения, физический адаптер, драйвер и автомобили. Реальные порты не открывались. Базы владельца в сборку не включены, использовались временные библиотеки.

## Сборка

В первой пробной упаковке сборщик нашёл дополнительные системные библиотеки в каталогах сторонних программ из PATH. В окончательной сборке область поиска ограничена, пути двоичных зависимостей проверяются. Убраны неиспользуемые модули для других платформ и программный эмулятор OpenGL. Зависимости QtOpenGL, которые импортирует PyQtGraph, сохранены.

### Оконная сборка и предупреждение сборщика

```powershell
$ErrorActionPreference = 'Stop'
& ./windows/build.ps1
```

```text
833 WARNING: Failed to collect submodules for 'pyqtgraph.opengl' because importing 'pyqtgraph.opengl' raised: ModuleNotFoundError: No module named 'OpenGL'
53322 INFO: Building EXE from EXE-00.toc completed successfully.
```

Код завершения 0.

В логе приведены предупреждение и последняя строка создания EXE. Необязательный пакет PyOpenGL для трёхмерных графиков не установлен. Для штатных двумерных графиков Garage применяет QPainter с отключённым аппаратным режимом PyQtGraph. Отрисовка проверена в собранном EXE.

### Структура и контрольная сумма

```powershell
& ./.win-build/env/Scripts/python.exe -m qa.windows_archive .win-build/dist/Garage.exe
```

```text
PE x64 GUI, иконки 16 20 24 32 40 48 64 96 128 256
Совпали 14 поездок, 4 настройки, 2 примера OBD-II, лицензия и значок.
Встроенные модули Windows и pySerial есть, личных баз и настроек нет.
Garage.exe 43996767 байт
SHA-256 84791bf54db23596746c929408bd102dc038e1f5089365ba993a77d4abed95cd
```

Код завершения 0.

### Запуск перенесённого файла

```powershell
& ./qa/windows_check.ps1 -Executable .win-build/dist/Garage.exe
```

```text
Windows x64 / Garage 1.1.0.1
Python 3.13.15   ·   PySide6 6.10.2   ·   PyQtGraph 0.14.0
SQLite 3.50.4   ·   учебных поездок 14, копий настроек 4
Примеры Logan и Kalina проверены.

pySerial — 3.5. Для USB нужна версия 3.5.
Порты не запрашивались. Адаптер и автомобили не проверялись.
Окно открыто. Встроенные библиотеки python3.DLL, python313.dll, Qt6Core.dll, Qt6Widgets.dll, qwindows.dll, sqlite3.dll
Окно открыто. Встроенные библиотеки python3.DLL, python313.dll, Qt6Core.dll, Qt6Widgets.dll, qwindows.dll, sqlite3.dll
Два запуска, семь разделов, три темы, обе машины, хранение рядом с EXE. Проверка пройдена.
{
  "step": "complete",
  "ok": true,
  "preflight": "Python 3.13.15   ·   PySide6 6.10.2   ·   PyQtGraph 0.14.0\nSQLite 3.50.4   ·   учебных поездок 14, копий настроек 4\nПримеры Logan и Kalina проверены.\n\npySerial — 3.5. Для USB нужна версия 3.5.\nПорты не запрашивались. Адаптер и автомобили не проверялись.",
  "profiles": [
    "logan",
    "kalina"
  ],
  "pages": 7,
  "themes": 3,
  "reports": 4,
  "virtual_elm": true,
  "storage": true,
  "usb_loaded": false
}
```

Код завершения 0.

## Проверка исходников

Для длинных списков тестов приведены итоговые строки. Повторные запуски не прибавлены к числу тестов.

### Основные тесты Python 3.12

```powershell
py -V:Astral/CPython3.12.12 -V
py -V:Astral/CPython3.12.12 -m unittest discover -s tests -v
```

```text
Python 3.12.12
Ran 217 tests in 14.827s

OK
```

Код завершения 0.

### Окно Qt на Python 3.12

```powershell
py -V:Astral/CPython3.12.12 -m unittest qa.qt_tests -v
```

```text
Ran 14 tests in 8.263s

OK
```

Код завершения 0.

### Запуск .pyw на Python 3.12

```powershell
py -V:Astral/CPython3.12.12 qa/window_check.py
```

```text
Python 3.12.12 · PySide6 · окно открыто, консоли нет, примеры Logan и Kalina показаны, USB не загружен.
```

Код завершения 0.

### Чистая копия на Python 3.12

```powershell
py -V:Astral/CPython3.12.12 qa/clean_check.py
```

```text
Ran 217 tests in 15.603s

OK
Проверка чистой копии Garage без сторонних пакетов пройдена.
```

Код завершения 0.

### Основные тесты Python 3.13

```powershell
python --version
python -m unittest discover -s tests -v
```

```text
Python 3.13.15
Ran 217 tests in 13.379s

OK
```

Код завершения 0.

### Окно Qt на Python 3.13

```powershell
python -m unittest qa.qt_tests -v
```

```text
Ran 14 tests in 12.096s

OK
```

Код завершения 0.

### Запуск .pyw на Python 3.13

```powershell
python qa/window_check.py
```

```text
Python 3.13.15 · PySide6 · окно открыто, консоли нет, примеры Logan и Kalina показаны, USB не загружен.
```

Код завершения 0.

### Чистая копия на Python 3.13

```powershell
python qa/clean_check.py
```

```text
Ran 217 tests in 15.385s

OK
Проверка чистой копии Garage без сторонних пакетов пройдена.
```

Код завершения 0.

### Проверка кода

```powershell
ruff check garage garage_qt windows tests qa garage_usb.py Garage.pyw
```

```text
All checks passed!
```

Код завершения 0.

### Форматирование

```powershell
ruff format --check garage garage_usb.py tests qa/clean_check.py qa/usb_check.py qa/report_check.py qa/engine_check.py qa/basic_check.py Garage.pyw qa/window_check.py qa/inspection_check.py garage_qt qa/qt_tests.py qa/qt_views.py windows windows/Garage.spec qa/windows_archive.py
```

```text
80 files already formatted
```

Код завершения 0.
