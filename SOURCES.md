# Garage Lab · справочник исходных проектов

## Разбор и каталог 3.4–4.0

Правила 3.4 опираются на локальное задание, записи Garage Lab, выбранные условия владельца и расшифровки прежнего справочника. Никаких порогов пригодности, вероятностей или рекомендаций заменить деталь они не вводят. Сопоставляются только достоверно разобранные ответы по одному адресу и группе. Проверки подготовлены отдельно от логики анализа.

Файл [model-catalog.json](garage/reference/model-catalog.json) создан в Garage Lab для испытаний по дорожной карте, лицензия MIT. Шесть описаний, номера версий, сочетания семейств ЭБУ, адреса и комплектации вымышлены. Идентификаторы испытаний в описаниях отсылают к G36–G38. Это не сведения от производителей. Сверка SHA-256 в [catalog.py](garage/catalog.py) ограничивает установку содержимым комплекта. Самостоятельной подписи пакетов и доверия к произвольным источникам нет. Каталог стандартных параметров OBD-II версии 3.3 не изменялся.

## Мониторинг и готовность самотестов 3.3

Режим 01 OBD-II. Обозначения PID приведены в шестнадцатеричном виде. A, B, C, D — байты данных после 41 и номера параметра. Контрольные примеры составлены для тестов. Использованы открытые описания [таблицы параметров CSS Electronics](https://www.csselectronics.com/pages/obd2-pid-table-on-board-diagnostics-j1979) и [битовых полей OBD-II](https://en.wikipedia.org/wiki/OBD-II_PIDs#Service_01_PID_01_-_Monitor_status_since_DTCs_cleared). Сверка с полной платной редакцией SAE J1979 и с заводским прибором не проводилась.

| PID | Данные | Расчёт или трактовка | Контрольный ответ без заголовка |
| --- | --- | --- | --- |
| 0B | 1 байт | Абсолютное давление во впуске A кПа | 41 0B 65 → 101 кПа |
| 11 | 1 байт | Положение дросселя A × 100 / 255 % | 41 11 33 → 20 % |
| 10 | 2 байта | Массовый расход (256A + B) / 100 г/с | 41 10 04 D2 → 12,34 г/с |
| 1F | 2 байта | Время с запуска 256A + B секунд | 41 1F 0E 10 → 3 600 с |
| 03 | 2 байта | [Режим регулирования смеси](https://en.wikipedia.org/wiki/OBD-II_PIDs#Service_01_PID_03_-_Fuel_system_status), отдельное состояние каждой системы, без единицы измерения | 41 03 02 01 → первая по датчику кислорода, вторая прогревается |
| 01 | 4 байта | Лампа, количество кодов и состояние самотестов, без единицы измерения | 41 01 82 17 05 04 → лампа включена, два кода, завершено 3 из 5 |

В 0101 старший бит A задаёт состояние индикатора, семь младших — счётчик. B3 выбирает искровое зажигание или воспламенение от сжатия. B0…B2 задают общие проверки, B4…B6 показывают незавершённые. Биты C и D сопоставляются попарно согласно типу двигателя. У дизеля зарезервированные позиции 2 и 4 исключаются. У искрового двигателя для C4 используется обозначение бензинового сажевого фильтра из современной открытой таблицы. В старых реализациях этот бит мог резервироваться. Вывод ограничен сведениями, которые передал блок. Запрошенные неподдержанные параметры не добавляются в опрос. Код 0103 означает чтение состояния регулирования смеси. Команда чтения сохранённых кодов 03 относится к отдельной базовой проверке.

[Декодеры](garage/readiness.py) · [Чтение и пересчёт](garage/series.py) · [Контрольные значения и проверки запретов](tests/test_monitor33.py)

## Паспорт автомобиля 3.2

Справочники читаются локально. Программа не отправляет VIN в интернет и не загружает обновления. Проверка целостности выполняется по SHA-256 в [passport.py](garage/passport.py). Хранение готовых характеристик отделено от сопоставления по локальному признаку VIN. Ни одна запись каталога не разрешает команды диагностики.

### Правила VIN

- [NHTSA vPIC Lite](https://vpic.nhtsa.dot.gov/downloads/), [архив PostgreSQL plain от 12.12.2026](https://vpic.nhtsa.dot.gov/downloads/vPICList_lite_2026_12.plain.zip), SHA-256 `53ddb895add3fa4224db580c34dc7163197b44ccadaefc7d22cd539d74ddb2ef`. [Описание NHTSA](https://www.nhtsa.gov/sites/nhtsa.gov/files/frenchik-vin-vpic.pdf#page=13) и [ограничение по рынку США](https://vpic.nhtsa.dot.gov/mfrportal/Manufacturers/displayfile/8678?guid=7ab19640-df05-4662-8567-1f889b4674ae#page=47). Использованы общедоступные факты федеральной службы США для свободного использования. Программа не содержит SQL-кода NHTSA, сервера или копии сетевого декодера.
- [Преобразователь](qa/build_vpic.py) читает табличные строки COPY как текст, не исполняя SQL. Для повторения укажите скачанный исходный ZIP и свободный путь результата, например `py -3.13 qa/build_vpic.py tmp/garage-ui/32/vpic.zip tmp/vpic-check.sqlite3`. Хеш поставляемого vpic.sqlite3 — `9f0e0ad69d4491c5e5fae7ed2e28ccbc51af26ee02d70fecb7367ccf1637b356`. Повторная сборка с другой SQLite может различаться побайтно. Приложение принимает только зафиксированный выпуск.
- В выборке 893 кода производителя, 9 131 схема, 43 395 масок модели и 22 686 масок двигателя для легковых, грузовых и многоцелевых автомобилей. Маски могут перекрываться. Это не число машин или уникальных двигателей. Поддержано подмножество позиционных масок, включая наборы символов. Формулы, произвольные выражения и служебные процедуры не интерпретируются. Нет гарантии совпадения с полным результатом vPIC. Сверяются контрольный знак, применимый период, год и описание модели, для легковых учитывается седьмой знак по [49 CFR 565.15](https://www.law.cornell.edu/cfr/text/49/565.15). Период ограничен модельными годами 1981–2027. При неоднозначности предлагаются варианты. Объём и число цилиндров сами по себе не определяют индекс двигателя.
- [Руководство LADA Kalina](https://static.lada.ru/files/manuals/re_lada_kalina_07-06-2016.pdf), [одобрение семейства 2192/2194](https://hpt.su/documents/otts/e-ru.%D0%BC%D1%8202.%D0%B2.00232.%D1%805.html), [одобрение для перехода Kalina и Granta](https://bazaotts.ru/download-pdf/ts-ru-e-ru-mt02-00270-r6). Отдельные модификации 1117/1118/1119 и 2192/2194. Десятый знак трактуется как модельный год только в заданных диапазонах. Для 2192/2194 в 2018 году модель оставлена на уточнение.
- [Маркировка Renault Logan II](https://autosecret.net/images/stories/Renault_Logan/Renault%20Logan%202%202014.pdf#page=15) и [перечень модификаций SR](https://otts-baza.ru/otts/34150/). Отдельные российские варианты 4SR, включая 4SRAV4 и 4SRAT4. Год по десятому знаку не вычисляется. Похожие коды 5SR не распознаются как Logan. Для обеих российских машин варианты двигателей нужно сверять с документами, рынком и маркировкой. Заводской состав мог измениться при ремонте.

### Подсказки владельцу

- Из базы Garage 3.1 используются 920 записей wmi (opencars, MIT) и 273 карточки vehicle_hint (OBDScanner, MIT). Производитель по одному префиксу предлагается для уточнения. Он не подтверждает модель. Подсказки не заменяют описания конкретного блока.
- [vehicle-makes-models от gor3a](https://github.com/gor3a/vehicle-makes-models/tree/ad1d97654d7ac50b393bfeafad3b8b21f5f15657), исходные сведения [autoevolution.com](https://www.autoevolution.com/), отдельные неизменённые файлы по [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). [Условия автора](garage/reference/notices/vehicles-ODbL.txt). В makes-models.csv 3 640 пар марка–модель, 216 марок, SHA-256 `a5b14e3a2a5c847c460b2912893ddf3f585bf39f367e88f8d098cef0c18fbbd5`. В engines.csv 31 520 строк, 161 марка, 2 993 пары марка–модель и 7 298 сочетаний с обозначением поколения и кузова, SHA-256 `7a540dd03c2f0a009f88355c7b22997e186b15beb67e4a3258a9b06cf40bd43e`. Числа получены подсчётом строк поставки. Каталог неполон по рынкам и модификациям. Он используется для ручного поиска по марке, модели и модельному году. В нём нет однозначной связи с конкретным VIN.

## Локальный справочник кодов 3.1

[SQLite](garage/reference/garage-reference.sqlite3) из комплекта Garage 3.1, схема 1, SHA-256 `0828b6017cdb2c49b20c229574526f3b7a79eea7dfad135377bc7bf355cd3b05`. [Перечень файлов, ревизий и сумм](garage/reference/sources.lock.json) · [Уведомления](garage/reference/notices/).

Источник названий — parhipov/OBDScanner, `core/data/dtc/generic.json`, ревизия `af1ca44704281e1ff3e2ed84cb55bd92dd9bb996`. Русский текст MIT. Английские названия согласно атрибуции в таблице source — OBDex, CC0 1.0. Программа использует dtc, source и notice. Файл поставляется целиком, уведомления сохранены также для неиспользуемых таблиц. Проверка по предоставленному комплекту выполнялась локально. Сверка всех названий с документацией производителя не проводилась.

По полному совпадению кода выбирается одно из восьми встроенных общих пояснений ниже или название из базы. Второе название сохраняется для поиска и показывается в карточке справочника. Для P0FFF показывается пометка о резерве. Для P1337 и C1234 в этой редакции нет общего пояснения. Фирменные соответствия проверены только на синтетических профилях из тестов. Подтверждённых в программе реальных фирменных описаний нет.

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

Проверить отдельным процессом тестовую последовательность, эхо, приглашение и неполный ответ. Учитывать запрет коммерческого использования. Не вкладывать его код и словари в Garage Lab.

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
- Для [GPL](https://opensource.org/license/gpl-3-0), [LGPL](https://opensource.org/license/lgpl-3-0) и [AGPL](https://opensource.org/license/agpl-v3) заранее проверь совместимость, способ интеграции и обязательства по предоставлению исходного кода. У изменённого AGPL-проекта есть условия для сетевого взаимодействия. Не считай, что открытость Garage Lab автоматически разрешает смешение лицензий.
- У [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) есть ограничения по назначению, требования к атрибуции и распространению адаптаций. Для коммерческих задач не применять без отдельного разрешения.
- [Публичный репозиторий без ясной лицензии](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) использовать только для ознакомления. Разрешение на код само по себе не даёт прав на базы DDT, DBC, справочники кодов и файлы производителя.

## Дополнительные материалы

[Таблицы python-OBD](https://python-obd.readthedocs.io/en/latest/Command%20Tables/) · [Описание ELM327](https://www.elmelectronics.com/wp-content/uploads/2016/07/ELM327DS.pdf) · [API pySerial](https://pyserial.readthedocs.io/en/latest/pyserial_api.html) · [Перечень поддерживаемых блоков OpenDiag Mobile](https://opendiag.pro/android). Последний источник описывает возможности отдельного приложения, включая ограничения по K-Line. Это не лицензия на использование его данных и не перечень проверенных блоков Garage Lab.

## Пояснения к кодам в диагностике по адресу блока

Общие обозначения и коды, зависящие от производителя, разделены в [SAE J2012](https://saemobilus.sae.org/standards/j2012_202509-diagnostic-trouble-code-definitions). Для этапа 03 сверены два обозначения из учебного примера.

- P0301 относится к пропускам воспламенения в первом цилиндре. [Бюллетень GM в архиве NHTSA, с. 1](https://static.nhtsa.gov/odi/tsbs/2023/MC-10234141-0001.pdf#page=1).
- P0133 означает замедленный отклик цепи первого датчика кислорода в ряду 1. [Описание OBD Ford, с. 42](https://www.fordservicecontent.com/ford_content/catalog/motorcraft/OBDSM1201_16.pdf#page=42).

Это сверка значений кодов. Пороги, причины и способы ремонта конкретных машин из этих документов на Logan и Kalina не переносятся. Пояснения и вопросы мастеру написаны для Garage Lab самостоятельно. Разрешение на распространение чужих справочников и текстов не установлено. Они не включены в проект. Для остальных обозначений выводится исходный код без догадок.


## Общие коды OBD-II в Garage 3.0

Справочник 3.0 включает восемь авторских кратких формулировок на русском языке. Лицензия на собственный текст и код Garage Lab — [MIT](LICENSE). В программу не включены бюллетени, переводы таблиц, заводские пороги или предписания по ремонту. Номера документов используются только для сверки общих обозначений.

- P0300 и P0301–P0304 сверены с [GM 19-NA-219, март 2023, с. 1](https://static.nhtsa.gov/odi/tsbs/2023/MC-10234141-0001.pdf#page=1). P0300 указывает на пропуски воспламенения, остальные четыре кода указывают номер цилиндра.
- P0171 и P0420 сверены с [Hyundai 16-FL-005, сентябрь 2016, с. 1](https://static.nhtsa.gov/odi/tsbs/2016/SB-10082724-0699.pdf#page=1). Первый обозначает бедную смесь, второй — эффективность каталитической системы ниже порога. Оба относятся к первому ряду цилиндров.
- P0133 сохранён по указанному выше документу Ford OBDSM1201, с. 42. Область применения, как и для остальных позиций, ограничена смыслом общего кода в стандартном ответе OBD-II.

Реальных описаний моделей и фирменных функций в 3.0 нет. Вымышленные правила и данные проверок написаны для тестов Garage Lab под MIT. Принадлежность кода проверке определяется ответами по адресу и группе. Поддержка стандартных параметров следует из карт конкретной записи. Привязка VIN и поля владельца не меняют набор разрешённых запросов.
