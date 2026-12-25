# Сборка Garage.exe для Windows x64

Для запуска готового приложения достаточно [краткой инструкции](START.txt). Для повторной сборки нужны 64-разрядный CPython 3.13, PowerShell 7 и доступ к пакетам. Проверены Windows 10 x64, CPython 3.13.15, PyInstaller 6.20.0. Все команды выполняются из папки Garage с исходниками.

## Отдельное окружение

Устанавливайте пакеты в собственную папку сборки. При первой установке необходим доступ к каталогу пакетов. Зафиксированные версии приведены в [requirements-windows.txt](../requirements-windows.txt), [requirements-qt.txt](../requirements-qt.txt) и [requirements-usb.txt](../requirements-usb.txt). Последний файл используют отдельно, поскольку для pySerial указана контрольная сумма.

```powershell
$env:UV_CACHE_DIR = "$PWD\tmp\uv-cache"
$base = python -c "import sys; print(sys.executable)"
uv venv --python "$base" .win-build/env --no-project
$python = "$PWD\.win-build\env\Scripts\python.exe"
uv pip install --python $python --only-binary=:all: -r requirements-windows.txt
uv pip install --python $python --only-binary=:all: -r requirements-usb.txt
uv pip check --python $python
```

Можно также использовать `python -m venv .win-build/env` и две команды `install` через `& $python -m pip` в этом окружении.

## Сборка и проверка

```powershell
& ./windows/build.ps1
& $python -m qa.windows_archive .win-build/dist/Garage.exe
& ./qa/windows_check.ps1 -Executable .win-build/dist/Garage.exe
```

Результат находится в `.win-build/dist/Garage.exe`. Скопируйте проверенную программу в локальную папку для запуска. Стенды, база владельца и папка `.qt-runtime` в поставку не входят.

- [build.ps1](build.ps1) ограничивает поиск библиотек папками окружения, Python и Windows. Временные файлы сборки сохраняются в `.win-build`. Сценарий обновляет `garage_qt/Garage.ico` по [рисунку](Garage.svg) и [укрупнённому варианту для малых размеров](make_icon.py).
- [Garage.spec](Garage.spec) формирует оконный файл x64 без консоли. В набор входят только явно перечисленные учебные записи, значок, лицензия приложения, уведомления и метаданные pySerial. Разрешены только двоичные зависимости из окружения и базового Python. Значки и строка версии задаются в [resources.py](resources.py).
- [launcher.py](launcher.py) запускает то же окно Qt. Приложение берёт примеры из временной распаковки, данные пользователя из папки рядом с исполняемым файлом. [Объяснение путей PyInstaller](https://pyinstaller.org/en/stable/runtime-information.html).
- [windows_archive.py](../qa/windows_archive.py) читает ресурсы PE, сравнивает десять значков, исходные JSON и проверяет модули для Windows. Эти проверки запускайте без параметра Python `-O`.
- [windows_check.ps1](../qa/windows_check.ps1) копирует только EXE в уникальную папку. Выполняет самопроверку, дважды открывает и закрывает главное окно этой копии, проверяет пути загруженных библиотек и создание базы рядом с EXE. Исходная папка владельца не нужна.
- Для отдельной диагностики ключ `--self-check` запускает [проверки](self_check.py) на временных вымышленных данных без работы с USB. Результат записывается в новый `Garage-check.json` в текущем рабочем каталоге. При успехе код завершения 0, при ошибке 1, если отчёт уже существует или недоступен 2. При обычном открытии EXE отчёт не создаётся.

## Повторная сборка с другими библиотеками

Используются динамические модули Qt. Вариант запуска из исходников позволяет подменить библиотеки в своём окружении без упаковки. Для пересборки измените соответствующие версии в файлах зависимостей, создайте свежее окружение и повторите сборку и проверки. Вручную обновите [перечень компонентов](components.txt) и соответствующие уведомления. Не используйте ранее установленный каталог `.qt-runtime` при проверке других версий. Инструкции по проверке исходников приведены в [README](../README.md).

Тексты уведомлений в [licenses](licenses) взяты из [Qt 6.10.2](https://github.com/qt/qtbase/tree/v6.10.2/LICENSES), [pySerial 3.5](https://github.com/pyserial/pyserial/blob/v3.5/LICENSE.txt), [OpenSSL 3.0.21](https://github.com/openssl/openssl/blob/openssl-3.0.21/LICENSE.txt), [Expat 2.8.2](https://github.com/libexpat/libexpat/blob/R_2_8_2/expat/COPYING) и [zlib 1.3.1](https://github.com/madler/zlib/blob/v1.3.1/LICENSE). Другие тексты берутся из установленного Python и пакетов при сборке. Итоги конкретной сборки и фактические команды сохранены в [протоколе](../qa/windows.md).
