---
translation:
  sections: [a838d57f003aed44, 4cbb50dd093bab6d, 42d9efcb9f542867, 7dea0ab08c0bf6ec, 91be9b73602abcf1, 6cdbad079f7b47f0, 5655ce552c12f75d, a2acf69ee0a51f7b, 1e3200649d4d888b, 35e0c9af6f89c40f, c851964bb3301907, 67affcf4d4f33626, d715db6f8dccc9cc, bbe63f3b131c72ae]
  tool: 1
---
# Структурований вивід {#structured-output}

Інструмент, що повертає звичайний `str`, видає результат двічі: як текст у `content` і як `{"result": "..."}` у `structured_content`.

Ця сторінка — про той другий канал: звідки він береться, яких форм може набувати і як SDK стежить, щоб він не брехав.

Коротко: **анотація типу, що повертається, і є схемою виводу**. Ви її вже написали.

## Схема виводу {#the-output-schema}

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial001.py"
```

Важливий рядок — сигнатура: `-> int`.

Завдяки їй інструмент, який SDK надсилає під час `tools/list`, несе `output_schema` поруч зі схемою вводу, побудованою з параметрів (її описано на сторінці **[Інструменти](tools.md)**):

```json
{
  "properties": {
    "result": {"type": "integer"}
  },
  "required": ["result"],
  "type": "object"
}
```

Голий `int` — це не JSON-об'єкт, тому SDK **загортає** його в `{"result": ...}`. Викличте інструмент — і обидва канали заповнені:

```python
result.content             # [TextContent(text="17")]
result.structured_content  # {"result": 17}
```

Таку саму обгортку отримує кожен скаляр: `str`, `int`, `float`, `bool`, `bytes`, `None`.

Значення `bytes` надсилається як текст, а не як base64, тому воно має бути коректним UTF-8, інакше виклик завершиться помилкою. Для двійкових даних натомість повертайте `Image`, `Audio` або `EmbeddedResource` (див. **[Зображення, аудіо та іконки](media.md)**).

## Два канали {#two-channels}

Навіщо надсилати те саме значення двічі?

* `content` — для **моделі**. Мовна модель читає текст; це єдина частина результату, яку вона бачить.
* `structured_content` — для **застосунку**, усередині якого працює модель: коду, якому потрібне `17`, а не речення зі словом «17».
* `output_schema` — це контракт між ними, опублікований ще до першого виклику інструмента.

Ви повертаєте одне значення Python. SDK заповнює всі три.

## Повернення моделі {#return-a-model}

Оголосіть форму як `BaseModel` з Pydantic і поверніть екземпляр:

```python title="server.py" hl_lines="8-11 15"
--8<-- "docs_src/structured_output/tutorial002.py"
```

Тепер схемою **є** сам `WeatherData`. Без обгортки, без ключа `result`:

```json
{
  "properties": {
    "temperature": {"description": "Degrees Celsius.", "type": "number"},
    "humidity": {"description": "Relative humidity, 0 to 1.", "type": "number"},
    "conditions": {"type": "string"}
  },
  "required": ["temperature", "humidity", "conditions"],
  "title": "WeatherData",
  "type": "object"
}
```

`structured_content` — це сам об'єкт, поле в поле:

```python
result.structured_content  # {"temperature": 16.2, "humidity": 0.83, "conditions": "Overcast"}
```

І модель не лишається осторонь. SDK серіалізує той самий об'єкт у JSON-текст для `content`:

```json
{
  "temperature": 16.2,
  "humidity": 0.83,
  "conditions": "Overcast"
}
```

Зверніть увагу: `Field(description=...)` на `temperature` і `humidity` потрапили до схеми. Той самий `Field`, що описував **вхідні дані**, описує й вихідні.

!!! info
    Якщо ви користувалися `response_model` у FastAPI, це вам знайомо: модель Pydantic як оголошена
    відповідь, серіалізована й задокументована за вас. Єдина відмінність — тут усе оголошення
    вичерпується анотацією типу, що повертається.

## `TypedDict` {#a-typeddict}

Не кожна форма заслуговує на клас. `TypedDict` дає таку саму схему:

```python title="server.py" hl_lines="8"
--8<-- "docs_src/structured_output/tutorial003.py"
```

Під час виконання `TypedDict` — це звичайний `dict`, тож саме його ви будуєте й повертаєте. Схема, валідація і `structured_content` підпорядковуються тим самим правилам, що й у версії з `BaseModel`: додайте docstring класу або `Annotated[..., Field(description=...)]` — і вони стануть описами, а ключ `NotRequired`, якого немає в словнику, не потрапить і до `structured_content`.

## Dataclass {#a-dataclass}

Dataclass теж підходять, як і будь-який звичайний клас, атрибути якого мають анотації типів. SDK усередині будує з анотацій модель Pydantic.

```python title="server.py" hl_lines="8-9"
--8<-- "docs_src/structured_output/tutorial004.py"
```

Три записи — одна схема. Беріть той, що вже є у вашій кодовій базі.

## Списки {#lists}

`list[...]` — теж не JSON-об'єкт, тому він отримує обгортку `{"result": ...}`, а тип елемента всередині неї — посилання на `$defs`:

```python title="server.py" hl_lines="15"
--8<-- "docs_src/structured_output/tutorial005.py"
```

```json
{
  "$defs": {
    "WeatherData": {
      "properties": {
        "temperature": {"type": "number"},
        "humidity": {"type": "number"},
        "conditions": {"type": "string"}
      },
      "required": ["temperature", "humidity", "conditions"],
      "title": "WeatherData",
      "type": "object"
    }
  },
  "properties": {
    "result": {"items": {"$ref": "#/$defs/WeatherData"}, "type": "array"}
  },
  "required": ["result"],
  "type": "object"
}
```

Запитайте прогноз на два дні — і `structured_content` буде `{"result": [{...}, {...}]}`. `content` перетворюється на **два** блоки `TextContent`, по одному на елемент: список для моделі розгортається, а не зливається в один рядок. Порожній список стає одним блоком `[]`, тож модель усе одно отримує відповідь.

`tuple[...]`, `set[...]`, `frozenset[...]`, об'єднання типів і `Optional[...]` загортаються так само. `list`, `tuple`, `set` чи `frozenset` без параметрів типу не отримує структурованого виводу, якщо не передати `structured_output=True`. Якщо йдеться про `list` або `tuple`, спершу прочитайте розділ **[Блоки вмісту й медіа](#content-blocks-and-media)**.

## Словники {#dictionaries}

`dict[str, ...]` (або `typing.Dict[str, ...]`) — єдиний узагальнений тип, що вже *є* JSON-об'єктом, тому він не загортається:

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial006.py"
```

```json
{
  "additionalProperties": {"type": "number"},
  "type": "object"
}
```

```python
result.structured_content  # {"London": 16.2, "Reykjavik": 4.4}
```

Ключі мають бути `str`. `dict[int, float]` не може бути JSON-об'єктом, тож він усе-таки отримує обгортку `{"result": ...}`. `dict` без параметрів типу нічого не каже ні про ключі, ні про значення, тому лишається без структурованого виводу. Щоб отримати схему, напишіть `dict[str, Any]` або передайте `structured_output=True` — тоді `dict` трактується як `dict[str, Any]`.

Для валідації й серіалізації словникових результатів використовується `TypeAdapter` з Pydantic. Якщо зазирнути в `FuncMetadata.output_model` інструмента, там зберігається сама анотація типу словника.

## `RootModel` {#a-rootmodel}

`RootModel` з Pydantic — це модель, тому вона не загортається, навіть коли її корінь — список, скаляр чи об'єднання типів. Поверніть `RootModel[list[str]]` — і в `structured_content` буде сам список: `["rain", "wind"]`.

**[Клієнти старого покоління](../run/legacy-clients.md)** приймають у цьому полі лише об'єкт, тому для них SDK загортає і схему, і значення: `{"result": ["rain", "wind"]}`.

## Валідація {#validation}

`output_schema` — це не документація. Усе, що повертає функція, **перевіряється на відповідність їй** перед тим, як залишити сервер.

Поки значення будується вручну, це непомітно: Pydantic уже подбав, щоб `WeatherData` був `WeatherData`. Помітно стає того дня, коли дані приходять із джерела, якого ви не контролюєте:

```python title="server.py" hl_lines="9 21"
--8<-- "docs_src/structured_output/tutorial007.py"
```

Анотація обіцяє `WeatherData`. Відповідь зовнішнього сервісу перестала надсилати `humidity`.

!!! check
    Викличте `get_weather` — і він не передасть клієнту тихцем напівпорожній об'єкт. Виклик завершується помилкою:
    клієнт отримує `is_error=True` з `Error executing tool get_weather`, тож модель знає, що виклик
    не вдався, замість того щоб упевнено читати погоду, якої немає. Назва поля — для вас,
    у лозі сервера на рівні `ERROR`:

    ```text
    Tool 'get_weather' raised an unexpected exception
    ...
    pydantic_core._pydantic_core.ValidationError: 1 validation error for WeatherData
    humidity
      Field required [type=missing, input_value={'temperature': 16.2, 'conditions': 'Overcast'}, input_type=dict]
    ```

До речі, повертати звичайний `dict` з інструмента з `-> WeatherData` цілком можна. Саме це й видав `json.loads`. Перевіряється значення, а не тип Python.

### NaN і нескінченність {#nan-and-infinity}

У JSON неможливо записати `nan` чи `inf`, тому в `structured_content` вони надсилаються як `null`.

Сервер цього не виявляє, бо в Python обидва значення — коректні числа з рухомою комою. Але схема звичайного `float` не допускає `null`, тож клієнт, який перевіряє результат, його відхиляє. `Client` із цього SDK викидає `RuntimeError`.

Якщо число може бути невизначеним, оголосіть його як `float | None`:

```python title="server.py" hl_lines="11"
--8<-- "docs_src/structured_output/tutorial010.py"
```

Запитайте дані для Рейк'явіка — і виклик завершиться успішно:

```python
result.structured_content  # {"result": None}
```

## Відмова від структурованого виводу {#opting-out}

Іноді анотація типу, що повертається, призначена для перевірки типів, а не для протоколу. Передайте `structured_output=False` — і інструмент стане лише текстовим:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/structured_output/tutorial008.py"
```

Ні `output_schema`, ні обгортки, ні валідації. `structured_content` дорівнює `None`, а `content` — рядок, який ви повернули.

Протилежне, `structured_output=True`, перетворює автоматичне визначення на вимогу: інструмент, чий тип повернення не може дати схему, викидає виняток під час імпорту замість відкоту до тексту.

## Блоки вмісту й медіа {#content-blocks-and-media}

Для блоків вмісту й медіа (`TextContent`, `EmbeddedResource`, `Image`, `Audio` та подібні — самі по собі, як елементи `list`, `tuple` чи `Sequence` або як варіанти об'єднання типів) структурований вивід вимкнено за вас: вони призначені для читання моделлю, тож автоматичне визначення не виводить із них схеми (`Image` та `Audio` описано на сторінці **[Зображення, аудіо та іконки](media.md)**). `structured_output=True` усе одно примусово створює схему для класів блоків вмісту.

Для `list` чи `tuple` без параметрів типу структурований вивід теж вимкнено, бо їхні елементи можуть бути блоками вмісту. Зі схемою виводу SDK надсилав би кожне зображення двічі: раз як блок для моделі й ще раз як base64 у `structured_content`. Укажіть тип елементів (`list[str]`, `tuple[int, ...]`), щоб отримати схему, або передайте `structured_output=True`, щоб дозволити елементи будь-якого типу. Тоді SDK мусить серіалізувати кожен елемент у JSON, тож через елемент `Image` чи `Audio` виклик завершиться помилкою. Структурований вивід вимикається, лише коли `list` чи `tuple` без параметрів типу становить усю анотацію: `list | None` загортається, як і будь-яке інше об'єднання типів.

## Клас без анотацій типів {#a-class-without-type-hints}

Є один спосіб опинитися без структурованого виводу, не просивши про це: повернути клас, у **тілі якого немає анотацій**.

```python title="server.py" hl_lines="6-9"
--8<-- "docs_src/structured_output/tutorial009.py"
```

`Station` задає `name` і `online` всередині `__init__`, але сам *клас* нічого не оголошує. SDK читає анотації класу, не знаходить жодної й здається.

!!! warning
    Здається він **мовчки**. `output_schema` — `None`, `structured_content` — `None`, а текст,
    який читає модель, — це `repr` об'єкта:

    ```text
    "<server.Station object at 0x7f539d75b230>"
    ```

    Ні помилки, ні попередження — непридатний інструмент. Перенесіть анотації в тіло класу або передайте
    `structured_output=True`, що перетворює це на жорстку помилку в момент імпорту модуля:
    `Function get_station: return type <class 'server.Station'> is not serializable for structured output`.

!!! tip
    Потрібен повний контроль (самостійно збудувати `CallToolResult` або додати `_meta`, які
    застосунок бачить, а модель — ні)? Це — **[Низькорівневий Server](../advanced/low-level-server.md)**.

## Підсумки {#recap}

* **Анотація типу, що повертається**, — це схема виводу. Вона публікується в `tools/list` як `output_schema`.
* Скаляри, `list[...]`, `tuple[...]`, `set[...]` і об'єднання типів загортаються в `{"result": ...}`. Моделі, `TypedDict`, dataclass, анотовані класи й `dict[str, ...]` — уже об'єкти й лишаються як є.
* Кожен результат несе `content` (текст, для моделі) **і** `structured_content` (дані, для застосунку).
* Те, що ви повертаєте, перевіряється на відповідність схемі. Невідповідність — це помилка інструмента, а не зіпсований результат.
* `structured_output=False` вимикає структурований вивід для інструмента. Для блоків вмісту, `Image`, `Audio`, а також для `dict`, `list`, `tuple`, `set` чи `frozenset` без параметрів типу його вимкнено за замовчуванням; клас без анотацій типів вимикає його мовчки, тож пильнуйте.

Тепер ви володієте всім, що інструмент може сказати у відповідь. Далі — другий примітив: **[Ресурси](resources.md)**.
