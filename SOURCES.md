# Garage · справочник исходных проектов

Браузерный прототип запускается из HTML. Для запуска Garage 2.0 из исходников нужны Python 3.11+, SQLite и [зависимости Qt](requirements-qt.txt). Резервный интерфейс использует Tkinter. Для проверки USB отдельно нужен pySerial 3.5. Ни один сторонний проект из этого списка не нужно клонировать для запуска. В архив не включены чужой исходный код, заводские базы, образы ЭБУ и исполняемые файлы. Сведения о фактически используемых компонентах и проверке лицензий собраны в [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Как выбрать источник

1. Для готовых компонентов сначала смотри pySerial, uPlot, jsonschema, python-json-patch и udsoncan. Если подходит API, используй пакет с зафиксированной версией. Для модели обслуживания полезен LubeLogger.
2. Для сверки поведения смотри python-OBD, pyOBD, DDT4All, PyRen и Universal Diagnostic Tool. Сведения об одной комплектации не доказывают совместимость другой.
3. Перед заимствованием открой лицензию конкретной ревизии и заголовки файлов, проверь внешние данные и зависимости. Запиши URL, commit, путь, версию лицензии, авторство, список изменений и место использования в THIRD_PARTY_NOTICES.md. Сохрани требуемые уведомления вместе с кодом. Ветки по ссылкам могут обновляться.

## Список из 17 проектов

Названия ведут в корень репозитория, имена файлов — прямо в исходный текст. Для проверки ссылки и идентичности файла см. sources.json. Git blob SHA обозначает содержимое файла, а не ревизию всего проекта. Перед интеграцией зафиксируй конкретный commit.

### [CPython](https://github.com/python/cpython) · Основа • 0.2 и 0.4

Лицензия Python и условия отдельных файлов · [sqlite3.rst](https://github.com/python/cpython/blob/main/Doc/library/sqlite3.rst) · [loader.py](https://github.com/python/cpython/blob/main/Lib/unittest/loader.py)

Для Replay использовать стандартный unittest. Для истории — sqlite3 и транзакции. Сверять API с установленной версией Python. Исходники интерпретатора переносить не нужно.

### [python-OBD](https://github.com/brendan-w/python-OBD) · Диагностика • 0.2

GPL-2.0-or-later в этих файлах · [commands.py](https://github.com/brendan-w/python-OBD/blob/master/obd/commands.py) · [decoders.py](https://github.com/brendan-w/python-OBD/blob/master/obd/decoders.py)

Сверять соответствие 010C, 0105 и 010D параметрам, длине ответа и декодеру. Проверить формулы и ошибки на записях. Не переносить GPL-код в модуль с несовместимой лицензией.

### [pySerial](https://github.com/pyserial/pyserial) · Связь • 0.3 и 0.7–1.0

[BSD-3-Clause](https://github.com/pyserial/pyserial/blob/master/LICENSE.txt) · [list_ports.py](https://github.com/pyserial/pyserial/blob/master/serial/tools/list_ports.py) · [protocol_loop.py](https://github.com/pyserial/pyserial/blob/master/serial/urlhandler/protocol_loop.py)

На этапе 0.7 [модуль USB](garage_usb.py) подключает pySerial 3.5 только по явному действию. Сверены [лицензия](https://github.com/pyserial/pyserial/blob/v3.5/LICENSE.txt), [получение списка портов](https://pyserial.readthedocs.io/en/latest/tools.html) и [работа с Serial](https://pyserial.readthedocs.io/en/latest/pyserial_api.html). Используется конструктор с `port=None` и явное открытие после подтверждения. Учебный обмен выполняется в памяти. Запрос версии ATI сверён с [описанием ELM327, с. 8–10](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf).

В 0.8 для [последовательности чтения](garage/engine.py) сверены команды настройки, номер протокола и вид ответов с заголовками в [руководстве ELM327](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf). Для [разбора карт поддержки](garage/pids.py) использованы [описание порядка битов в ответе 01 00](https://en.wikipedia.org/wiki/OBD-II_PIDs#Service_01_PID_00_-_Show_PIDs_supported) и [таблица PID](https://python-obd.readthedocs.io/en/latest/Command%20Tables/). Примеры ответов для тестов составлены вручную. Совместимость с конкретным адаптером и автомобилем этими источниками не установлена.

В 0.9 для [разбора сообщений](garage/obd.py) и [плана чтения](garage/diagnostics.py) использованы описания форматов. Сверены [режимы OBD-II и примеры обмена с ELM327](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf), [формулы для PID режима 01](https://www.csselectronics.com/pages/obd2-pid-table-on-board-diagnostics-j1979), [номер кадра и карта режима 02](https://x-engineer.org/obd-diagnostic-service-mode-02-request-powertrain-freeze-frame-data/), [значение нулевого кода причины в режиме 02, таблицы 38–41](https://previewnorm.com/iso/ISO%2015031-5-2011%20PDF.pdf#page=55) и [формат кодов с байтом количества для CAN](https://icanhack.nl/knowledge-base/diagnostics/obd-ii/). Учебная запись составлена вручную, данные автомобилей не использовались.

### [ELM327-emulator](https://github.com/Ircama/ELM327-emulator) · Симуляция • 0.3

[CC BY-NC-SA 4.0](https://github.com/Ircama/ELM327-emulator/blob/master/LICENSE) · [obd_message.py](https://github.com/Ircama/ELM327-emulator/blob/master/elm/obd_message.py) · [elm.py](https://github.com/Ircama/ELM327-emulator/blob/master/elm/elm.py)

Проверить отдельным процессом тестовую последовательность, эхо, приглашение и неполный ответ. Учитывать запрет коммерческого использования. Не вкладывать его код и словари в Garage.

### [pyOBD](https://github.com/alexfare/pyobd) · Диагностика • 0.3

GPL-2.0 по репозиторию · [diagnostic_transport.py](https://github.com/alexfare/pyobd/blob/main/diagnostic_transport.py) · [THIRD_PARTY_NOTICES.md](https://github.com/alexfare/pyobd/blob/main/THIRD_PARTY_NOTICES.md)

Сравнить представление ошибок транспорта и взаимодействие с диагностическим слоем. До переноса фрагментов сверить заголовки конкретных файлов и список сторонних компонентов.

### [uPlot](https://github.com/leeoniya/uPlot) · Мониторинг • 0.4

[MIT](https://github.com/leeoniya/uPlot/blob/master/LICENSE) · [uPlot.js](https://github.com/leeoniya/uPlot/blob/master/src/uPlot.js)

При переходе на длинные записи подключить локальную сборку для временных рядов. Проверить разрывы при null, шкалы и отметку времени. Сейчас достаточно встроенного SVG.

### [LubeLogger](https://github.com/hargata/lubelog) · Обслуживание • 0.4

[MIT](https://github.com/hargata/lubelog/blob/main/LICENSE) · [ServiceRecordInput.cs](https://github.com/hargata/lubelog/blob/main/Models/ServiceRecord/ServiceRecordInput.cs)

В модели C# посмотреть VehicleId, ReminderRecordId, Mileage, Date, Cost. Адаптировать поля для SQLite, связать напоминание с автомобилем и работой.

### [python-json-patch](https://github.com/stefankoegl/python-json-patch) · Конфигурация • 0.4

[BSD-3-Clause](https://github.com/stefankoegl/python-json-patch/blob/master/LICENSE) · [jsonpatch.py](https://github.com/stefankoegl/python-json-patch/blob/master/jsonpatch.py)

В дальнейшем сравнивать две разрешённые модели настроек и показывать изменения до подтверждения. Не исполнять произвольные патчи из файла. В 0.1.1 собственное сравнение пяти полей.

### [jsonschema](https://github.com/python-jsonschema/jsonschema) · Конфигурация • 0.4

[MIT](https://github.com/python-jsonschema/jsonschema/blob/main/COPYING) · [validators.py](https://github.com/python-jsonschema/jsonschema/blob/main/jsonschema/validators.py)

Для расширенного формата описать обязательные поля, версию, варианты значений и запрет лишних ключей. Совпадение автомобиля и источника проверять отдельно. Для 0.2 хватает стандартного Python.

### [udsoncan](https://github.com/pylessard/python-udsoncan) · Прошивки и диагностика • после 1.0

[MIT](https://github.com/pylessard/python-udsoncan/blob/master/LICENSE.txt) · [ReadDataByIdentifier.py](https://github.com/pylessard/python-udsoncan/blob/master/udsoncan/services/ReadDataByIdentifier.py) · [ReadDTCInformation.py](https://github.com/pylessard/python-udsoncan/blob/master/udsoncan/services/ReadDTCInformation.py)

Изучить проверку ответа при чтении идентификатора ЭБУ и разбор статуса DTC. Для каждого идентификатора нужен документированный формат. Сначала использовать локальные фикстуры. Это не готовый драйвер ELM327.

### [DDT4All](https://github.com/cedricp/ddt4all) · Renault • после 1.0

GPL-3.0-or-later по README · [ecu_ident.py](https://github.com/cedricp/ddt4all/blob/master/src/ddt4all/core/ecu/ecu_ident.py) · [ecu_data.py](https://github.com/cedricp/ddt4all/blob/master/src/ddt4all/core/ecu/ecu_data.py) · [elm.py](https://github.com/cedricp/ddt4all/blob/master/src/ddt4all/core/elm/elm.py)

Для Logan изучить раздельные модели идентификации блока, описания параметров и связи ELM. Испытать совпадение и несовпадение виртуальных версий. Не переносить команды записи и базы ЭБУ.

### [PyRen 3](https://github.com/petrikvs/pyren) · Renault • после 1.0

Условия повторного использования не подтверждены · [mod_ecu.py](https://github.com/petrikvs/pyren/blob/main/pyren3/mod_ecu.py) · [mod_elm.py](https://github.com/petrikvs/pyren/blob/main/pyren3/mod_elm.py)

Для Logan сопоставить разделение логики ЭБУ и адаптера. Только справка. Без явного разрешения не переносить код, файлы баз и описания производителя.

### [Universal Diagnostic Tool](https://github.com/AristarhUcolov/universal-diagnostic-tool) · Lada • 0.3 и после 1.0

[AGPL-3.0](https://github.com/AristarhUcolov/universal-diagnostic-tool/blob/main/LICENSE) · [ADAPTERS.md](https://github.com/AristarhUcolov/universal-diagnostic-tool/blob/main/docs/ADAPTERS.md) · [README.md](https://github.com/AristarhUcolov/universal-diagnostic-tool/blob/main/README.md)

Для Kalina посмотреть таблицу адаптеров, примеры отечественных блоков ВАЗ, KWP2000 и работу с симулятором. В таблице автор прямо указывает на отсутствие проверки адаптеров на реальной машине. Для конкретной Kalina подтверждений пока нет.

### [cantools](https://github.com/cantools/cantools) · Мониторинг • опционально

[MIT](https://github.com/cantools/cantools/blob/master/LICENSE) · [message.py](https://github.com/cantools/cantools/blob/master/src/cantools/database/can/message.py)

Для будущего импорта CAN-записей рассмотреть готовую модель сообщения и декодирование сигналов по разрешённому описанию DBC. Текущий JSON уже содержит ответы OBD без кадров CAN.

### [python-can](https://github.com/hardbyte/python-can) · Стенд • опционально

[LGPL-3.0](https://github.com/hardbyte/python-can/blob/main/LICENSE.txt) · [virtual.py](https://github.com/hardbyte/python-can/blob/main/can/interfaces/virtual.py)

Проверять передачу и порядок виртуальных CAN-кадров в памяти, если появится такой источник данных. Виртуальная шина не моделирует последовательный протокол ELM327.

### [OpenDIAG Firmware](https://github.com/maximus64/opendiag-firmware) · Справочно • 0.3

GPL-3.0 · [CMakeLists.txt](https://github.com/maximus64/opendiag-firmware/blob/main/test/host/CMakeLists.txt)

Только для сопоставления сценариев тестирования адаптера на ПК. Изучить перечень тестов в файле сборки. Не собирать и не переносить прошивку на плату диктофона.

### [Playwright для Python](https://github.com/microsoft/playwright-python) · Проверка • 0.1.1

Apache-2.0 · [__init__.py](https://github.com/microsoft/playwright-python/blob/main/playwright/sync_api/__init__.py)

Для повторной проверки интерфейса использовать синхронный API и Chromium. В архиве есть собственный сценарий qa/simulator_check.py. Просмотру HTML эти пакеты не нужны.

## Проверки перед распространением

- [MIT](https://opensource.org/license/mit) и [BSD-3-Clause](https://opensource.org/license/bsd-3-clause) допускают адаптацию при выполнении условий. Включай текст лицензии и уведомления. Для BSD учитывай также запрет на использование имён авторов для продвижения без разрешения.
- Для [GPL](https://opensource.org/license/gpl-3-0), [LGPL](https://opensource.org/license/lgpl-3-0) и [AGPL](https://opensource.org/license/agpl-v3) заранее проверь совместимость, способ интеграции и обязательства по предоставлению исходного кода. У изменённого AGPL-проекта есть условия для сетевого взаимодействия. Не считай, что открытость Garage автоматически разрешает смешение лицензий.
- У [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) есть ограничения по назначению, требования к атрибуции и распространению адаптаций. Для коммерческих задач не применять без отдельного разрешения.
- [Публичный репозиторий без ясной лицензии](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) использовать только для ознакомления. Разрешение на код само по себе не даёт прав на базы DDT, DBC, справочники кодов и файлы производителя.

## Дополнительные материалы

[Таблицы python-OBD](https://python-obd.readthedocs.io/en/latest/Command%20Tables/) · [Описание ELM327](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf) · [API pySerial](https://pyserial.readthedocs.io/en/latest/pyserial_api.html) · [Перечень поддерживаемых блоков OpenDiag Mobile](https://opendiag.pro/android). Последний источник описывает возможности отдельного приложения, включая ограничения по K-Line. Это не лицензия на использование его данных и не перечень проверенных блоков Garage.

## Пояснения к кодам в диагностике по адресу блока

Общие обозначения и коды, зависящие от производителя, разделены в [SAE J2012](https://saemobilus.sae.org/standards/j2012_202509-diagnostic-trouble-code-definitions). Для этапа 03 сверены два обозначения из учебного примера.

- P0301 относится к пропускам воспламенения в первом цилиндре. [Бюллетень GM в архиве NHTSA, с. 1](https://static.nhtsa.gov/odi/tsbs/2023/MC-10234141-0001.pdf#page=1).
- P0133 означает замедленный отклик цепи первого датчика кислорода в ряду 1. [Описание OBD Ford, с. 42](https://www.fordservicecontent.com/ford_content/catalog/motorcraft/OBDSM1201_16.pdf#page=42).

Это сверка значений кодов. Пороги, причины и способы ремонта конкретных машин из этих документов на Logan и Kalina не переносятся. Пояснения и вопросы мастеру написаны для Garage самостоятельно. Разрешение на распространение чужих справочников и текстов не установлено. Они не включены в проект. Для остальных обозначений выводится исходный код без догадок.
