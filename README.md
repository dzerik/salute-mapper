# salute-mapper

[![CI](https://github.com/dzerik/salute-mapper/actions/workflows/ci.yml/badge.svg)](https://github.com/dzerik/salute-mapper/actions/workflows/ci.yml) [![Аудит](https://github.com/dzerik/salute-mapper/actions/workflows/security.yml/badge.svg)](https://github.com/dzerik/salute-mapper/actions/workflows/security.yml)

Библиотека для обмена состояниями и командами между Home Assistant, Sber Gateway и Sber C2C. Для работы нужен Python 3.13 или новее. Справочник поставляется в пакете `salute-c2c-spec` 0.2.2 без Pydantic. Клиенты HTTP, WebSocket и MQTT, авторизация и регистрация сущностей в Home Assistant остаются в интеграциях.

В версии 1.0.0 изменены название дистрибутива и путь импорта. Для самостоятельных
скриптов установите `salute-mapper` и замените прежнее имя пакета в импортах
на `salute_mapper`. Имена классов и функций сохранены. Пользователям HACS
ничего устанавливать дополнительно не нужно. Интеграции включают готовые модули.

## Установка из исходников

Проект сообщества, неофициальная реализация. Python 3.13 или новее.
Выполните в пустом каталоге. В Windows активируйте окружение через `.venv\Scripts\Activate.ps1`.

```bash
git clone https://github.com/dzerik/salute-c2c-spec.git
git -C salute-c2c-spec checkout --detach 0c263d869846734872e4397070faf3f70ffd9c1e
git clone https://github.com/dzerik/salute-mapper.git
cd salute-mapper
python -m venv .venv
. .venv/bin/activate
python -m pip install ../salute-c2c-spec .
python -c "import salute_mapper"
```

## Быстрый старт

Для локальной разработки расположите `salute-c2c-spec` рядом с этим каталогом. Из корня проекта установите зависимости разработки и запустите [пример](https://github.com/dzerik/salute-mapper/blob/main/examples/roundtrip.py).

```bash
uv sync --locked --python 3.13
uv run --locked python examples/roundtrip.py
```

Пример работает без учётной записи, сети и подключённых устройств.

```python
from salute_mapper import Device, Feature
from salute_mapper.codecs import C2CCodec, GatewayCodec
from salute_mapper.ha import HomeAssistantMapper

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

## Какие устройства поддержаны

Версия 1.0.0 использует снимок из 29 категорий, 96 функций и 227 связей между ними. Кодеки преобразуют все связи из снимка с учётом допустимого направления. Категории Сбера и соответствующие домены HA перечислены ниже.

| Домен HA | Категории |
|---|---|
| `light` | `light`, `led_strip` |
| `switch` | `relay`, `socket`, `kettle` |
| `climate` | `hvac_ac`, `hvac_boiler`, `hvac_heater`, `hvac_radiator`, `hvac_underfloor_heating` |
| `fan`, `humidifier` | `hvac_fan`, `hvac_air_purifier`, `hvac_humidifier` |
| `cover`, `valve` | `curtain`, `gate`, `window_blind`, `valve` |
| `media_player`, `vacuum` | `tv`, `vacuum_cleaner` |
| `sensor` | `sensor_temp`, `sensor_air` |
| `binary_sensor` | `sensor_door`, `sensor_water_leak`, `sensor_gas`, `sensor_smoke`, `sensor_pir`, `intercom`, `hub` |
| `event` | `scenario_button` |

### Выбор функций

`Device.for_category("curtain")` возвращает полную эталонную модель. У конкретного устройства может быть меньше возможностей. Для него передайте в `features` только фактические дополнительные функции. Обязательные поля добавляются автоматически. Пустая условная группа, неизвестная функция, команда для датчика и значение вне диапазона приводят к `MappingError`.

```python
from salute_mapper import Device, Feature
from salute_mapper.codecs import GatewayCodec, C2CCodec
from salute_mapper.ha import HomeAssistantMapper, ServiceCall

device = Device.for_category(
    "curtain", features=["open_set"], choices={"open_set": ["open", "close", "stop"]}
)
ha = HomeAssistantMapper(device)
command = ha.from_service("stop_cover", {})
assert GatewayCodec(device).encode_command(command)[0]["key"] == "open_state"
assert C2CCodec(device).encode_command(command)[0]["key"] == "open_set"
assert ha.to_services(command) == [ServiceCall("cover", "stop_cover", {})]

socket = HomeAssistantMapper.from_ha("switch", {"device_class": "outlet"}, linked=["child_lock"])
assert socket.to_services([Feature("child_lock", True)])[0].target == "child_lock"
```

- `choices` ограничивает перечисления, `limits` задаёт числовые границы и целочисленный шаг в единицах C2C. Для яркости и цветовой температуры есть отдельные шкалы. Специализированные конструкторы `Device.light`, `Device.socket` и `Device.climate` сохранены.
- `HomeAssistantMapper.from_ha(domain, attributes, category=..., features=...)` выбирает профиль по домену, классу и атрибутам. При неоднозначности укажите категорию явно. Отсутствующие в метаданных возможности можно добавить через `features`. Для климатических устройств указывайте режимы и программы с исходным написанием.
- `GatewayCodec.from_device(record)` читает словарь Gateway с `full_categories`, `image_set_type`, `attributes` и `reported_state`. Ключи вне справочника доступны в результате распознавания. Для ламп со своими шкалами передавайте ограничения из `attributes`.
- `C2CCodec.model()` формирует поля `category`, `features` и `allowed_values`. Идентификаторы, зависимости модели и публикация остаются у моста.

### Состояния, события и команды

`Feature(key, value)` содержит одно нормализованное значение. `Device.properties`, `Device.capabilities` и `Device.events` отражают назначение функций в схеме. Физическая доступность зависит от привязок устройства.

- `read(state, attributes)` и `as_state(features)` работают с основной сущностью. `entities` описывает возможные проекции по ключам. `read_entity(key, state, attributes)` и `as_entities(features)` служат для отдельных датчиков и настроек. У показаний учитывается `unit_of_measurement`. Отсутствующее показание возвращается как `None`.
- `from_event(key, event_type)` и `as_event(feature)` обрабатывают нажатия и движение. Вызывайте их по факту события. Повторный опрос состояния не должен воспроизводить последнее нажатие. Отпускание после удержания игнорируется.
- `from_service(service, data, current=..., target=...)` принимает имя сервиса без домена, параметры и логическую цель. `to_services(features)` возвращает весь план из `ServiceCall`. Значение `target=None` указывает на основную сущность. Соответствие целей реальным `entity_id` задаёт интеграция.
- Для отдельной кнопки, переключателя, числа, выбора режима, пульта или створки укажите ключ в `linked`. Например, `linked=["unlock"]` связывает открытие домофона с `button.press` на цели `unlock`. Действия без однозначного сервиса HA задаются явно через `bindings={Feature("button_event", "double_click"): ServiceCall("script", "turn_on", {}, "kitchen")}`. При отсутствии привязки команда отклоняется. Режим света требует цвета или температуры. Отдельные функции Сбера могут иметь одинаковый результат в HA, например `resume` и `start` пылесоса.
- `encode` и `decode` преобразуют один атрибут. Для обмена используйте парные методы `encode_state` и `decode_state`, `encode_command` и `decode_command`, `encode_event` и `decode_event`. Они проверяют направление, конфликты и дубли. `GatewayCodec.read_reported` пропускает неизвестные и повреждённые атрибуты и возвращает их имена в `skipped`. Значения состояний находятся в `features`, отдельные события в `events`. При повторах сохраняется первое корректное значение состояния.

## Колонки и другие устройства StarOS

[Пример распознавания и команд](https://github.com/dzerik/salute-mapper/blob/main/examples/discovery.py) использует только демонстрационные записи. Модуль `salute_mapper.discovery` принимает уже собранные данные. Опрос сети и получение списка устройств выполняет интеграция.

| Функция | Входные данные |
|---|---|
| `identify(record)` | Словарь Gateway или DTO. Учитываются известные `full_categories[].slug`, `device_info.model`, распознанный `device_info.product_id`, `device_type_name` и токены `image_set_type` |
| `identify_staros(record)` | Поле `product` записи StarOS из `/v18/devices` |
| `identify_mdns(properties)` | Поле `type` из TXT сервиса `_staros._tcp`, включая байтовые ключи и значения |
| `discover(devices, staros=..., mdns=...)` | Одна запись на устройство Gateway в исходном порядке. Сопоставление по уникальным `serial_number`, `serialNumber` и `id` mDNS |

Поле `category` сохраняет группу `sber_speaker` для совместимости. Поля `kind` и `family` разделяют колонки Boom и Aura, экран Portal, приставки Box и Satellite. Эти устройства не входят в каталог C2C. `sources`, `model_source` и `conflicts` объясняют решение. При конфликте проверьте исходные данные до объединения сущностей.

Модель берётся из явного поля Gateway или подтверждённого кода продукта. Для `sberboom-r2` поле `display_model` содержит SberBoom Home, для `aura` — СберБум 2.0. Сырой код остаётся в `model`. Для остальных продуктов сохраняется исходный код. Картинка позволяет определить семейство, точная модель может остаться `None`. Имя, комната и диагностические возможности вроде `zigbee_ready` и `staros_has_hub` не используются как свидетельство конкретной модели. Поле `features` перечисляет ключи атрибутов и показаний, независимо от их значений.

Стереопара с моделью `stereopair` представлена отдельным логическим устройством `sber_stereo_pair`. Сопоставление по серийному номеру применяется только к физическим устройствам. Ключи `declared`, `commands` и `uninitialized` различают заявленные атрибуты, команды и показания с начальной датой синхронизации.

`GatewayCodec.read_reported` берёт поле по объявленному типу, пропускает начальные показания и учитывает строковые целые. При нулевом шаге целочисленного диапазона используется шаг 1. В профиле ТВ дополнительные значения `custom_key` доступны через `gateway_only_values`. Отправка команд через C2C ограничена каталогом.

## Устройства Gateway и стереопары

Функция `map_device_to_entities` принимает словарь из ответа Gateway или объект клиента.
Для каждой сущности она возвращает платформу, идентификатор, состояние и параметры.
Платформы и единицы измерения представлены строками. Интеграция связывает их с типами Home Assistant.

```python
from salute_mapper.gateway_entities import map_device_to_entities
from salute_mapper.gateway_profiles import primary_profile

fan = {
    "id": "fan-1",
    "full_categories": [{"slug": "hvac_fan"}],
    "reported_state": [
        {"key": "on_off", "type": "BOOL", "bool_value": True},
        {"key": "hvac_air_flow_power", "type": "ENUM", "enum_value": "low"},
    ],
}
(entity,) = map_device_to_entities(fan)
assert entity.unique_id == "fan-1" and entity.attributes["preset_mode"] == "low"
profile = primary_profile(entity.sber_category)
assert profile.choices["preset_mode"] == entity.options
assert profile.action("preset_mode", "auto") is None
assert profile.action("preset_mode", "high") == (("hvac_air_flow_power", "high"),)
```

Для дополнительных сущностей `feature_profile` учитывает варианты выбора, диапазоны и шаг.
При включении вентилятора с режимом передавайте в `GatewayCommands.fan_turn_on` параметр
`category`. Вызов без категории сохраняет поддержку нестандартных режимов старых клиентов.

Для снимка дома вызовите `index_pairs(devices, homes)` из `salute_mapper.records`.
Оба словаря индексируются по ID устройства. Первый хранит записи устройств, второй хранит
ID домов. Передайте результат для родителя через `pair=pairs.get(parent_id)` в
`map_device_to_entities`. У пары со статусом `confirmed` есть две физические колонки
с разными серийными номерами, подтверждёнными каналами и общим домом. Идентификатор
сохраняется при обмене каналами. Статусы `conflict` и `incomplete` не создают новую пару.
Перед записью канала проверяйте `entity.allows_command(device)` на свежем снимке.

Состояния лампы читаются через `light_state_from_device` с конфигурацией `light_config_from_device`
из `gateway_light`. Для климата используйте `ClimateConfig.read_device`, для приводов
используйте `cover_state_from_device` из `gateway_openings`. Они учитывают, какие показания
подтверждены устройством и какие переданы в запрошенном состоянии.

## Возврат устройств из HA и подбор связей

`origin.ExportIndex` строится заново на каждый запрос из активных экспортов локального моста. `resolve` сверяет `external_id`, `id` и `serial_number` с точным ID экспорта. Статус `confirmed` требует известного облаку экспорта по данным моста. Для устройств с непрозрачным `external_id` можно вызвать `index_hubs` перед `resolve`. Отдельно сохранён статус `legacy` для старого способа сопоставления по производителю и реестру. Метка установки или оборудования, совпадение имени, типа и модели дают только подсказку. Противоречащие ID и несколько кандидатов не выбирают источник.

Для `index_hubs` передайте снимок Gateway из `HubDevice`. Каждый локальный мост добавляйте с отдельным `bridge_id`. Проверяются модель VHub, производитель HA-SberBridge, родительские связи и общий префикс внешнего ID до `::`. Важен полный состав группы из двух или более дочерних устройств, включая количество экземпляров каждого сочетания категории, производителя и модели. Нужен хотя бы один однозначный пример с совпавшим именем и известной моделью. Неполные группы и мосты с неподтверждённым экспортом пропускаются.

| Причина | Что удалось определить |
|---|---|
| `vhub_model` | В группе есть единственное устройство данного типа, производителя и модели |
| `vhub_name` | Среди одинаковых моделей имя уникально с обеих сторон |
| `vhub_group` | Установлена принадлежность к группе. Отдельная сущность не выбрана |
| `multiple_hubs` | Подходят несколько мостов. Источник не определён |

Эти признаки предназначены для подсказок в интерфейсе. При изменении состава экспорта снимок пересчитывается. Подсказки не назначают цели команд.

`links.choose_channel` работает с кандидатами одной роли одного устройства. Он возвращает индекс и причину предложения. При неоднозначном выборе пользователь назначает датчик вручную. Для дальнейшего эксперимента с ИИ можно ранжировать этот короткий список локально и сравнить с ручными решениями. Сохранённая связь имеет приоритет. Отправки данных во внешние модели нет.

## Управление и показания устройства

Общий профиль `DeviceProfile` связывает описание модели, чтение состояния и команды.
`Capability` хранит поддерживаемые команды, параметры и функцию для подготовки действия.
`Property` хранит показание и отдельно разрешает чтение по запросу и отправку уведомлений.
У команды и у показания может быть общий ключ. Если текущее значение неизвестно, оно
пропускается при чтении.

### Клапаны и приводы

Профиль подключён к клапанам, шторам, жалюзи и обычным воротам. Импульсные ворота
с реле и отдельным датчиком положения сохраняют собственную логику.

```python
from salute_mapper.openings import opening_profile

valve = opening_profile("valve", "open", {"supported_features": 15, "current_position": 62})
assert "open_percentage" in valve.describe()
assert valve.read()["open_percentage"] == 62
assert valve.action("open_percentage", 37).data == {"position": 37}
```

В C2C для клапана требуется флаг HA `SET_POSITION`. Для ранее настроенных штор
без `supported_features` сохранено управление положением. Флаг `SET_TILT_POSITION`
управляет поворотом ламелей независимо от высоты жалюзи. Скорость привода остаётся
показанием. Диапазон модели с шагом 1 допускает, например, команду 37 %.
При отсутствии явного диапазона действует шаг справочника Сбера.

В Gateway команда открытия отправляется как `open_set` со значением 100, закрытия
со значением 0. Клапан поддерживает только эти две команды. Для штор, ворот и
жалюзи доступны также позиционирование и остановка.

### Климат

Для кондиционера, обогревателя, радиатора, бойлера и тёплого пола есть два источника
возможностей. При экспорте через MQTT `ClimateSnapshot` использует данные HA.
При импорте `climate_config_for(category, device)` учитывает категорию и схему конкретного устройства Gateway. Охлаждение
передаётся как `cooling` в C2C и как `cool` в Gateway.

```python
from salute_mapper.c2c_climate import ClimateSnapshot, Setpoint
from salute_mapper.gateway_climate import climate_config_for

ac = ClimateSnapshot(
    Setpoint("hvac_ac", 16, 30, step=0.5),
    mode="cool",
    modes=("off", "cool", "heat_cool"),
    target=21.5,
).profile()
assert ac.read()["hvac_work_mode"] == "cooling"
assert ac.read()["hvac_temp_set"] == 22
assert ac.action("hvac_work_mode", "auto").data == {"hvac_mode": "heat_cool"}

radiator = climate_config_for("hvac_radiator").profile({"on_off": True})
assert radiator.read()["hvac_mode"] == "heat"
assert radiator.action("hvac_mode", "cool") is None
assert radiator.action("target_temperature", 30) == (("hvac_temp_set", 30),)
```

`profile.action()` проверяет команды по опубликованной модели. Для старых прямых
команд MQTT у `ClimateSnapshot` есть отдельный метод `legacy_action()`. В частности,
он принимает 21,5 °C для термоголовки с шагом 0,5 °C. В модели Салюта и в отчётах
температура уставки остаётся целой.

При импорте из Gateway передайте в `climate_config_for` второй аргумент с DTO
или словарём устройства. Для `hvac_temp_set_float` профиль использует границы
и шаг из `float_values.range`. При отсутствии шага применяется 0,1 °C,
при отсутствии диапазона сохраняются границы категории. Показание из
`reported_state` имеет приоритет над сохранённой командой из `desired_state`.
Если заявлен только `hvac_temp_set`, действует прежняя целочисленная шкала.

```python
device = {
    "attributes": [
        {
            "key": "hvac_temp_set_float",
            "type": "FLOAT",
            "float_values": {"range": {"min": 16, "max": 32, "step": 0.5}},
        }
    ]
}
profile = climate_config_for("hvac_ac", device).profile()
assert profile.action("target_temperature", 21.5) == (("hvac_temp_set_float", 21.5),)
assert profile.action("target_temperature", 21.1) is None
```

При создании `GatewayCommands` укажите `floating` для записи значений типа
`FLOAT`. Если обработчик отсутствует, дробная команда отклоняется до отправки.

### Освещение

Профили работают с лампами и LED-лентами. В C2C `LightSnapshot.observe()` возвращает
новый снимок. Передавайте следующие показания в этот снимок, чтобы сохранить последние
известные цвет, яркость и диапазон при выключении. При первом запуске без показаний
профиль пропускает неизвестную яркость. Для яркости модели используется шкала 100–900,
для цветовой температуры 0–1000.

```python
from salute_mapper.c2c_light import LightSnapshot
from salute_mapper.gateway_light import LightConfig

lamp = LightSnapshot().observe(
    is_on=True,
    modes=("hs", "color_temp"),
    brightness=128,
    hs=(90, 50),
    color_mode="hs",
)
profile = lamp.profile()
assert profile.read()["light_brightness"] == 502
assert profile.action("light_brightness", 100).data == {"brightness": 1}

config = LightConfig(
    has_brightness=True,
    has_colour=True,
    has_color_temp=True,
    light_modes=("white", "colour", "scene"),
    scene_options=("sunset", "candle"),
)
assert config.profile().choices["effect"] == ("sunset", "candle")
assert config.command(is_on=True, effect="sunset") == {
    "light_mode": "scene",
    "light_scene": "sunset",
    "on_off": True,
}
```

В Gateway `LightConfig.from_attributes()` читает диапазоны и режимы из описаний атрибутов
устройства. Если список режимов отсутствует, используются доступные диапазоны.
`LightConfig.command()` проверяет параметры и учитывает текущее состояние. При изменении
яркости в цветном режиме передайте `current_state` с полями `light_mode` и `hs_color`.
Для общего LED-индикатора аккаунта применяется `Indicator` со шкалой 0–100.

## Единицы и точность

| Общее значение | Gateway | C2C |
|---|---|---|
| Температура воздуха 24,5 °C | числовое `24.5` | строка `"245"` |
| Целевая температура 22 °C | целое `22` | строка `"22"` |
| Режим охлаждения | `cool` | `cooling` |
| Ток 1,25 А | целое `1250` | строка `"1250"` |
| Давление 760 мм рт. ст. | целое `1013` гПа | строка `"760"` |
| Цвет | `COLOR` и `color_value` | `COLOUR` и `colour_value` |

Внутренняя шкала яркости составляет 1–255. Вызов `turn_on` с яркостью 0 превращается в выключение. Для цвета `HSV` используются градусы, проценты и яркость HA. В цветном режиме яркость задаётся компонентом V. При изменении одной яркости передайте текущие `hs_color` и `color_mode` в `current`, чтобы сохранить цвет.

Диапазоны Gateway задаются через `LightScale` или извлекаются методом `GatewayCodec.for_light(attributes, kelvin=(2700, 6500))` из метаданных конкретной лампы. C2C использует диапазон яркости 100–900 из MQTT-SberGate. Форматы используют разное округление. При преобразованиях с меньшей точностью возможны потери. Кондиционер передаёт температуру с отсечением дробной части десятых градуса. Датчик качества воздуха округляет её до ближайшей десятой.

## Разработка

```bash
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv build
```

Для дополнительной сверки с двумя доверенными локальными проектами служит [compare_projects.py](https://github.com/dzerik/salute-mapper/blob/main/tools/compare_projects.py). Скрипт запускает код из указанных каталогов в их собственных `.venv` и использует тестовые данные.

```bash
uv run --locked python tools/compare_projects.py --check-usage --check-catalog ../ha-sberhome ../MQTT-SberGate
```

Параметр `--check-usage` проверяет вызовы кода маппера при выполнении сценариев в дочерних процессах. Параметр `--check-catalog` сравнивает открытые константы сгенерированных справочников MQTT Bridge и библиотеки, кроме времени загрузки. Без этих параметров можно сравнивать расчёты с более ранними версиями интеграций.

| Исходник в `src/salute_mapper/` | Что использует интеграция |
| --- | --- |
| `categories.py`, `discovery.py` | SberHome определяет категорию и платформы. Для определения семейства устройства действуют более строгие правила, чем для сопоставления исторических имён иконок. |
| `gateway_registry.py` | В реестре Gateway 31 категория, включая колонки и стереопары, 104 описания сущностей и 86 описаний атрибутов. В C2C доступны 29 категорий из публичного справочника. |
| `records.py`, `gateway_entities.py` | Чтение JSON и объектов клиента, подтверждение состава стереопары и построение сущностей. |
| `gateway_profiles.py` | Доступные режимы, параметры команд и показания основных и дополнительных сущностей. |
| `gateway_state.py`, `gateway_commands.py` | Выбор между запрошенным и подтверждённым состоянием, дополнительные сущности и параметры команд Gateway. |
| `staros.py` | Обход дерева настроек, разбор пресетов и полос эквалайзера. При неполном наборе данных для стереопары редактирование эквалайзера недоступно. |
| `gateway_light.py`, `gateway_climate.py` | SberHome читает состояние лампы, формирует команды с учётом текущего цвета и выбирает режим климата. |
| `gateway_values.py` | SberHome преобразует значения атрибутов. Единицы и классы сущностей задаёт адаптер HA. |
| `modes.py` | MQTT Bridge определяет скорости, режимы, пресеты и параметры сервисов HA для климата и увлажнителей. |
| `c2c_controls.py`, `enum_matcher.py`, `media.py` | События кнопок, режимы, команды ТВ, штор, клапанов и пылесосов. Оба направления используют общий пересчёт громкости. |
| `c2c_measurements.py`, `ranges.py` | Перевод единиц, ограничения диапазонов. Для `hvac_boiler` можно задать температуру до 80 °C. По умолчанию сохраняется прежний диапазон 5–50 °C. |
| `c2c_light.py` | MQTT Bridge преобразует цвет и линейные шкалы в обе стороны. Границы HSV поступают из сгенерированного справочника Сбера. |

## Поставка в HACS

В исходниках маппера нет сборщика документации Сбера. Соберите wheel справочника в
`../salute-c2c-spec` командой `uv build --wheel`. Он уже содержит проверенные таблицы.
Затем выполните из каталога маппера следующие команды.

```bash
uv build --wheel
python tools/sync_integrations.py \
  --mapper-wheel dist/salute_mapper-1.2.2-py3-none-any.whl \
  --spec-wheel ../salute-c2c-spec/dist/salute_c2c_spec-0.2.2-py3-none-any.whl \
  --home ../ha-sberhome --bridge ../MQTT-SberGate --sboom ../sboom_ha
```

Для проверки добавьте `--check`. Разрешено указать один проект. SBoom нужен только wheel
маппера. Скрипт проверяет версию зависимости и копирует нужные модули без изменений.
Имена файлов и контрольные суммы записываются в `WHEEL.json`. Точки входа
`_salute_mapper/__init__.py` принадлежат интеграциям. В SberHome для распознавания
используется только список категорий. Bridge получает полный контракт и модели из
той же версии справочника, что и MQTT-клиент. Версии для HACS изолированы друг от
друга, загрузка пакетов из сети при запуске не нужна.

## Справочник C2C

Документацию проверяет `salute-c2c-spec`. При изменении схемы сначала обновите
справочник, затем версии зависимостей маппера и MQTT-клиента. Проверка интеграций
работает на тех же готовых таблицах.

```bash
uv run --locked python tools/compare_projects.py ../ha-sberhome ../MQTT-SberGate --check-usage --check-catalog
```

При чтении примеров Сбера маппер понимает строковые значения `hcho_float`
и `tvoc_float` и регистр `HDMI1`. При публикации он передаёт числа и `hdmi1`.

## Сообщество и лицензия

[Изменения](https://github.com/dzerik/salute-mapper/blob/main/CHANGELOG.md) · [Помощь](https://github.com/dzerik/salute-mapper/blob/main/SUPPORT.md) · [Участие](https://github.com/dzerik/salute-mapper/blob/main/CONTRIBUTING.md) · [Правила общения](https://github.com/dzerik/salute-mapper/blob/main/CODE_OF_CONDUCT.md) · [Безопасность](https://github.com/dzerik/salute-mapper/blob/main/SECURITY.md) · [MIT](https://github.com/dzerik/salute-mapper/blob/main/LICENSE) · [Правовые сведения](https://github.com/dzerik/salute-mapper/blob/main/LEGAL.md)
