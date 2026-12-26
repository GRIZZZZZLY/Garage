# Garage · матрица этапа 13

В таблице сохранён порядок всех 41 строк действий, полей и форм из [комплекта](../garage-plan/COVERAGE.md). Статус отражает проверенный сценарий. Слово «модель» означает код без устройств. Методы тестов указаны без начала `test_`. Без имени модуля имеется в виду [release_tests](../qa/release_tests.py). Проверки хранения и обмена собраны в [test_release](../tests/test_release.py), [test_history](../tests/test_history.py) и [test_identify](../tests/test_identify.py). Перед каждым учебным маршрутом выберите **Демо-режим**. Статус EXE для проверенного подмножества ведётся отдельно в [журнале](garage-progress.md).

| Этап | Действия | Уровень | Маршрут | Проверка |
|---|---|---|---|---|
| 01 | `nav more close` | Qt проверен | Ещё → раздел → Esc | overview_tests · more_and_all_sections, keyboard_scroll_and_focus |
| 01 | `themeQuick theme settings` | Qt проверен | Настройки → тема → повторный запуск | overview_tests · themes_geometry_and_edits |
| 02 | `help system` | Qt проверен | Справка → проверка ПК | connection_tests · help_reminders_and_environment |
| 02 | `demo case` | Qt проверен | Демо-режим → сценарий → выход | connection_tests · all_nine_through_both_steps, overview_tests · demo_return_and_archive |
| 02 | `connect transport verify` | Qt проверен | Подключиться → демо → способ → проверить | connection_tests · no_driver_and_no_hidden_switch |
| 02 | `scan read` | Qt проверен | Подключиться → демо → считать → повторить | connection_tests · cancel_decline_close_and_late_results, only_checked_endpoint_and_one_shot |
| 02 | `connected disconnect returnLive` | Qt проверен | Верхняя строка → отключиться. История → запись → вернуться | connection_tests · repeat_archive_and_return |
| 02 | `resetConfirm doReset` | Qt проверен | Настройки → восстановить примеры | connection_tests · reset_does_not_touch_owner_or_files |
| 03 | `diag issue` | Qt проверен | Диагностика → Ошибки → код | diagnosis_tests · same_code_at_two_addresses_opens_exact_card, select_block_and_keep_on_theme_and_resize |
| 04 | `open manage carEdit editVehicle` | Qt проверен | История → запись или карточка → правка | history_tests · edit_twice_does_not_change_archive |
| 04 | `filterCar clearHistoryFilter` | Qt проверен | История → фильтр → сброс | history_tests · find_filter_reset_and_open_exact |
| 04 | `recognize assign` | Qt проверен | Новый автомобиль или нет VIN → Привязка | history_tests · recognize_decline_new_and_private, manual_create_detach_and_next_session |
| 04 | `memo compare` | Qt проверен | Диагностика → Заметка. Обзор → Сравнить | history_tests · memo_cancel_limit_save_and_reset, compare_prior_change_group_partial_and_repair |
| 06 | `metric flow play restart zoom` | Qt проверен | Мониторинг → прибор → Поток → Пуск | graph, mark_export_pause |
| 06 | `record mark snapshot` | Qt проверен | Мониторинг → Начать запись → Снимок или Заметил проблему | graph, mark_export_pause |
| 06 | `clip jump eraseClip eraseYes` | Qt проверен | Мониторинг → событие → На график или Удалить | graph |
| 06 | `saveTrip` | Qt проверен | Мониторинг → событие → CSV или JSON | mark_export_pause, trace_window, test_release · intervals |
| 07 | `exportSession importSession` | Qt проверен | Отчёты → Ответы JSON → Открыть JSON | reports, history · unlabelled_export_and_v1_strictness |
| 07 | `report print saveReport` | Частично, открыто | Отчёты → Для сервиса → PDF A4 | reports, self_check · to_pdf. Системное окно печати и принтер не проверялись |
| 08 | `carService cat job` | Qt проверен | Обслуживание → категория → работа | book |
| 08 | `newJob editJob complete` | Qt проверен | Обслуживание → Добавить работу → Изменить → Выполнить повторно | book, test_release · jobs |
| 08 | `compareJob delJob removeJob` | Qt проверен | Обслуживание → работа → сравнить или удалить | book, history_tests · compare_prior_change_group_partial_and_repair |
| 08 | `bell notify` | Qt проверен | Колокольчик → работа → Журнал работ | book, overview_tests · metrics_and_service |
| 09 | `unit extended doExtended` | Qt проверен | Диагностика → Системы и тесты → Расширенная проверка | systems |
| 09 | `fwfile` | Qt проверен | Прошивки ЭБУ → Сохранить JSON | systems |
| 10 | `ask prompt clearChat noteChat` | Qt проверен | Код → Спросить → В заметку | assistant |
| 11 | `config makecopy restore` | Qt проверен | Конфигурация → Создать копию → Копии → Восстановить | config |
| 11 | `backup importConfig` | На модели | Конфигурация → Экспорт JSON → Открыть копию | test_release · virtual_roundtrip |
| 11 | `rev undo factory` | Qt проверен | Конфигурация → Журнал → Предыдущие или Исходные | config, test_release · virtual_roundtrip |
| 11 | `discard preview apply` | Qt проверен | Конфигурация → переключатели → Проверить изменения → Применить | config |
| 02 | `baud port sim` | Qt проверен | Демо → Подключиться → порт, скорость, сценарий | connection_tests · unknown_selection_and_ports, device_labels_are_visible |
| 02 | `prefMethod privacyPref` | Qt проверен | Настройки → способ связи, приватность | connection_tests · privacy_is_separate_from_consent, usb_route_without_profile |
| 04 | `before filter assignCar` | Qt проверен | История → фильтр, Привязка, сравнение | history_tests · find_filter_reset_and_open_exact, compare_prior_change_group_partial_and_repair |
| 06 | `speed second` | Qt проверен | Мониторинг → скорость и второй график | graph |
| 07 | `reportSelect incNotes incService` | Qt проверен | Отчёты → проверка → Заметки, Обслуживание | reports |
| 07 | `importer` | Qt проверен | Открыть JSON в соответствующем разделе | reports, test_release · clock_readback, virtual_roundtrip, intervals |
| 04 | `recognize assign vehicle memo` | Qt проверен | История → карточка или проверка → заметка | history_tests · memo_cancel_limit_save_and_reset, test_history · limits |
| 06 | `mark` | Qt проверен | Мониторинг → Заметил проблему → Сохранить событие | mark_export_pause |
| 08 | `job` | Qt проверен | Обслуживание → Добавить работу | book, test_release · job_validation |
| 10 | `chat` | Qt проверен | Помощник → вопрос → Enter | assistant |
| 11 | `copy` | Qt проверен | Конфигурация → Создать копию → Сохранить | config, test_release · virtual_roundtrip |

## События без отдельной кнопки

- `seek` и выбор точки проверяются в Qt в `graph` и прежних проверках графиков, смена темы в `overview_tests`. В записи перемотка недоступна.
- `find` и сохранение фильтра проверены в `history_tests`. Поиск относится к журналу выбранного источника.
- `data-setting` проверен в Qt в `config`. Пять переключателей и два ползунка управляются с клавиатуры. Сравнение семи значений до применения и повторное открытие проверены на модели.
- Возврат фокуса, Esc, двойной щелчок и поздний ответ проверены в `overview_tests`, `connection_tests`, `assistant`. PDF формируется из документа. Физической печати не было.

## Сценарии, значения и границы

Девять строк матрицы проверяет `connection_tests.test_all_nine_through_both_steps` с уточнениями в `diagnosis_tests` и `history_tests`. Снимки в локальной галерее `tmp/garage-ui/13/index.html` соответствуют ключам исходной матрицы.

- Logan · два кода · log · home · Qt проверен
- Kalina · без кодов · ok · kalina · Qt проверен
- Logan · после ремонта · repair · repaired · Qt проверен
- Новый VIN · fresh · unknown · Qt проверен
- VIN недоступен · missing · no-vin, assign · Qt проверен
- Разные VIN · conflict · conflict · Qt проверен
- Связь прервалась · partial · partial, gap · Qt проверен
- Нет ответа от ЭБУ · noecu · no-ecu · Qt проверен
- Адаптер не найден · absent · no-adapter · Qt проверен

Восемь значений Logan на 05:00 проверяет `graph`, сырые формулы и отличие чтения нагрузки 0104 от запрещённой команды 04 проверяют `eight_parameters` и `transport_contract`. Сопоставление VIN, одинаковое окончание, отмена, обрыв и потеря ключа проверены на модели. Отдельные USB, SPP и BLE проверены на программных каналах в `transport_contract`, `timeout_and_reopen` и `discovery_separate`. Любая реальная совместимость открыта.

Переключатели `trip`, `temp`, `clock`, `comfort`, `follow` и ползунки `light`, `delay` проверяются в `config` и `virtual_roundtrip`. Сторонние форматы браузерного прототипа не поддерживаются. Учебные и внешние файлы не регистрируются как результаты физического опроса.

Обычный запуск проверяют `overview_tests` и `windows_check.ps1`. Учебные статусы и версии отделены от подтверждённых сведений по каждому сеансу. Совместимость с конкретной машиной, сверка с прибором и любые предполагаемые причины неисправностей остаются неподтверждёнными.
