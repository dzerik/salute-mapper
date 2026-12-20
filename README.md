# sberhome-mapper

Локальная библиотека для обмена состояниями и командами между Home Assistant, Sber Gateway и Sber C2C. Для работы нужен Python 3.13 или новее. Пакет использует только стандартную библиотеку Python. Клиенты HTTP, WebSocket и MQTT, авторизация, идентификаторы устройств и создание сущностей остаются в интеграциях.

## Быстрый старт

Из корня проекта установите зависимости разработки и запустите [пример](examples/roundtrip.py).

```bash
uv sync --locked --python 3.13
uv run --locked python examples/roundtrip.py
```

Пример работает без учётной записи, сети и подключённых устройств.

```python
from sberhome_mapper import Device, Feature
from sberhome_mapper.codecs import C2CCodec, GatewayCodec
from sberhome_mapper.ha import HomeAssistantMapper

device = Device.climate(
    fan_modes=("Auto", "LOW", "High"),
    presets=("Boost", "Sleep"),
    target=(16, 30, 1),
)
ha = HomeAssistantMapper(device)
gateway = GatewayCodec(device)
c2c = C2CCodec(device)

temperature = Feature("temperature", 24.5)
assert gateway.encode(temperature)["float_value"] == 24.5
assert c2c.encode(temperature)["value"]["integer_value"] == "245"

requested = ha.from_service("set_hvac_mode", {"hvac_mode": "cool"})
assert gateway.encode_command(requested)[1]["enum_value"] == "cool"
assert c2c.encode_command(requested)[1]["value"]["enum_value"] == "cooling"

packet = {"key": "hvac_air_flow_power", "value": {"type": "ENUM", "enum_value": "turbo"}}
calls = ha.to_services(c2c.decode_command([packet]))
assert calls[0].service == "set_preset_mode"
assert calls[0].data == {"preset_mode": "Boost"}
```

## Границы прототипа

Снимок справочника C2C содержит 29 категорий и 96 функций. Исполняемые преобразования версии 0.1.0 охватывают следующие три категории.

| Категория | Фабрика | Возможности |
|---|---|---|
| `light` | `Device.light()` | Питание, яркость, HSV, белый свет, цветовая температура |
| `hvac_ac` | `Device.climate()` | Питание, измеренная и целевая температуры, пять режимов работы, скорости вентилятора и программы Boost и Sleep |
| `socket` | `Device.socket()` | Питание, ток, напряжение, мощность и опциональный `child_lock` |

Набор функций конкретной модели задаёт вызывающий код. Для выключателя без измерителей используйте `Device.socket(measurements=())`. Для климатического устройства укажите реально поддерживаемые `modes`, `fan_modes`, `presets` и целочисленную сетку `target=(min, max, step)`. При совпадении программы и скорости обратная команда предпочитает скорость. Если у устройства нет соответствующего режима, библиотека отклоняет команду. Для `child_lock` поддержаны форматы Сбера, привязку к отдельной сущности HA определяет интеграция.

## Как передавать данные

- `Feature(key, value)` содержит одно значение в общих единицах. `Device.properties` перечисляет ключи только для чтения, `Device.capabilities` — доступные для записи в протоколе.
- `HomeAssistantMapper.read(state, attributes)` читает состояние HA. `as_state(features)` возвращает словарь с состоянием и атрибутами. Приведение единиц и сбор показаний связанных датчиков выполняются до вызова. Передавайте ток в амперах, напряжение в вольтах, мощность в ваттах и температуру в градусах Цельсия.
- `from_service(service, data, current=...)` принимает имя сервиса без домена, параметры без идентификатора сущности и при необходимости текущие атрибуты света. `to_services(features)` возвращает список планов `ServiceCall`. Вызов сервиса и выбор цели выполняет интеграция.
- `encode` и `decode` преобразуют один атрибут. Для списка состояний используйте `encode_state` и `decode_state`. Для команд всегда используйте `encode_command` и `decode_command`. Они дополнительно проверяют доступность записи, конфликтующие команды и дубли. При ошибке возбуждается `MappingError`.
- `GatewayCodec.read_reported` обрабатывает неоднородный список `reported_state`, включая строковые целые числа. В результате `Report` доступны корректные `features` и имена пропущенных `skipped`. При дублировании остаётся первое корректное значение. Выбор между `reported_state` и `desired_state` остаётся за интеграцией.
- `C2CCodec.model()` формирует поля `category`, `features` и `allowed_values` для описания модели. Остальные поля, зависимости и идентификатор добавляет мост.

## Единицы и точность

| Общее значение | Gateway | C2C |
|---|---|---|
| Температура воздуха 24,5 °C | числовое `24.5` | строка `"245"` |
| Целевая температура 22 °C | целое `22` | строка `"22"` |
| Режим охлаждения | `cool` | `cooling` |
| Ток 1,25 А | целое `1250` | строка `"1250"` |
| Цвет | `COLOR` и `color_value` | `COLOUR` и `colour_value` |

Внутренняя шкала яркости составляет 1–255. Вызов `turn_on` с яркостью 0 превращается в выключение. Для цвета `HSV` используются градусы, проценты и яркость HA. В цветном режиме яркость задаётся компонентом V. При изменении одной яркости передайте текущие `hs_color` и `color_mode` в `current`, чтобы сохранить цвет.

Диапазоны Gateway задаются через `LightScale` или извлекаются методом `GatewayCodec.for_light(attributes, kelvin=(2700, 6500))` из метаданных конкретной лампы. C2C использует диапазон яркости 100–900 из MQTT-SberGate. Форматы используют разное округление. При преобразованиях с меньшей точностью возможны потери. Для C2C дробная часть десятых градуса отбрасывается так же, как в адаптере кондиционера моста.

## Разработка

```bash
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv build
```

Для дополнительной сверки с двумя доверенными локальными проектами служит [compare_projects.py](tools/compare_projects.py). Скрипт запускает код из указанных каталогов в их собственных `.venv` и использует тестовые данные.

```bash
uv run --locked python tools/compare_projects.py ../ha-sberhome ../MQTT-SberGate
```

## Обновление справочника

Источник — [документация Сбера](https://developers.sber.ru/docs/ru/smarthome/c2c/functions), обработанная `tools/fetch_sber_schemas.py` из MQTT-SberGate. В пакет входят факты о функциях, ограничениях и категориях из снимка. Для `reject_call` и `unlock` сохранены примеры без объявления исчерпывающего перечня. Время снимка и источник находятся в `sberhome_mapper.spec`.

```bash
spec=../MQTT-SberGate/tests/hacs/__snapshots__/sber_full_spec.json
uv run --locked python tools/import_catalog.py "$spec" --check
```

Для обновления повторите последнюю команду без `--check`, изучите изменения `catalog.json` и повторите тесты. Во время обычной работы пакету исходный снимок и соседние проекты не нужны.
