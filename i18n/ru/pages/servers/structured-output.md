---
translation:
  sections: [a838d57f003aed44, 4cbb50dd093bab6d, 42d9efcb9f542867, 7dea0ab08c0bf6ec, 91be9b73602abcf1, 6cdbad079f7b47f0, 5655ce552c12f75d, a2acf69ee0a51f7b, 1e3200649d4d888b, 35e0c9af6f89c40f, c851964bb3301907, 67affcf4d4f33626, d715db6f8dccc9cc, bbe63f3b131c72ae]
  tool: 1
---
# Структурированный вывод {#structured-output}

Инструмент, возвращающий обычную строку `str`, выдаёт результат дважды: как текст в `content` и как `{"result": "..."}` в `structured_content`.

Эта страница посвящена второму каналу: откуда он берётся, какие формы может принимать и как SDK следит за его корректностью.

Если коротко: **аннотация возвращаемого типа и есть выходная схема**. Вы её уже написали.

## Выходная схема {#the-output-schema}

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial001.py"
```

Важна строка с сигнатурой: `-> int`.

Благодаря ей инструмент, который SDK отправляет в ответ на `tools/list`, несёт `output_schema` рядом с входной схемой, построенной по параметрам (о ней — на странице **[Инструменты](tools.md)**):

```json
{
  "properties": {
    "result": {"type": "integer"}
  },
  "required": ["result"],
  "type": "object"
}
```

Голое значение `int` — не JSON-объект, поэтому SDK **оборачивает** его в `{"result": ...}`. Вызовите инструмент — и оба канала заполнены:

```python
result.content             # [TextContent(text="17")]
result.structured_content  # {"result": 17}
```

Ту же обёртку получает любой скаляр: `str`, `int`, `float`, `bool`, `bytes`, `None`.

Значение `bytes` отправляется как текст, а не в base64, поэтому оно должно быть корректной последовательностью UTF-8, иначе вызов завершится ошибкой. Для двоичных данных возвращайте вместо него `Image`, `Audio` или `EmbeddedResource` (см. страницу **[Изображения, аудио и значки](media.md)**).

## Два канала {#two-channels}

Зачем отправлять одно и то же значение дважды?

* `content` — для **модели**. Языковая модель читает текст; это единственная часть результата, которую она видит.
* `structured_content` — для **приложения**, внутри которого работает модель: для кода, которому нужно `17`, а не предложение, содержащее «17».
* `output_schema` — контракт между ними, опубликованный ещё до первого вызова инструмента.

Вы возвращаете одно значение Python. SDK заполняет все три.

## Возврат модели {#return-a-model}

Объявите форму как Pydantic `BaseModel` и верните экземпляр:

```python title="server.py" hl_lines="8-11 15"
--8<-- "docs_src/structured_output/tutorial002.py"
```

Теперь `WeatherData` **и есть** схема. Ни обёртки, ни ключа `result`:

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

`structured_content` — это сам объект, поле за полем:

```python
result.structured_content  # {"temperature": 16.2, "humidity": 0.83, "conditions": "Overcast"}
```

И модель не остаётся в стороне. SDK сериализует тот же объект в JSON-текст для `content`:

```json
{
  "temperature": 16.2,
  "humidity": 0.83,
  "conditions": "Overcast"
}
```

Обратите внимание: `Field(description=...)` у `temperature` и `humidity` попали в схему. Тот же `Field`, который описывал **входы**, описывает и выходы.

!!! info
    Если вы пользовались `response_model` в FastAPI, это уже знакомый приём: модель Pydantic как объявленный
    ответ, который автоматически сериализуется и документируется. Единственное отличие — здесь всё объявление
    сводится к аннотации возвращаемого типа.

## `TypedDict` {#a-typeddict}

Не каждая форма заслуживает класса. `TypedDict` даёт ту же схему:

```python title="server.py" hl_lines="8"
--8<-- "docs_src/structured_output/tutorial003.py"
```

Во время выполнения `TypedDict` — обычный `dict`, его вы и собираете и возвращаете. Схема, валидация и `structured_content` подчиняются тем же правилам, что и в варианте с `BaseModel`: добавьте docstring класса или `Annotated[..., Field(description=...)]` — и они станут описаниями, а ключ `NotRequired`, который вы не включили в словарь, не попадёт и в `structured_content`.

## Dataclass {#a-dataclass}

Dataclass тоже подходят, как и любой обычный класс, атрибуты которого снабжены аннотациями типов. SDK незаметно строит модель Pydantic по этим аннотациям.

```python title="server.py" hl_lines="8-9"
--8<-- "docs_src/structured_output/tutorial004.py"
```

Три способа записи — одна схема. Используйте тот, что уже принят в вашей кодовой базе.

## Списки {#lists}

`list[...]` тоже не JSON-объект, поэтому получает обёртку `{"result": ...}`, а тип элемента попадает внутрь как ссылка `$defs`:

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

Запросите прогноз на два дня — и `structured_content` будет `{"result": [{...}, {...}]}`. `content` превращается в **два** блока `TextContent`, по одному на элемент: для модели список раскладывается поэлементно, а не сваливается в одну строку. Пустой список превращается в один блок `[]`, так что модель всё равно получает ответ.

`tuple[...]`, `set[...]`, `frozenset[...]`, объединения и `Optional[...]` оборачиваются так же. У `list`, `tuple`, `set` и `frozenset` без параметров типа структурированного вывода не будет, если не передать `structured_output=True`. В случае `list` или `tuple` сначала прочитайте раздел **[Блоки контента и медиа](#content-blocks-and-media)**.

## Словари {#dictionaries}

`dict[str, ...]` (или `typing.Dict[str, ...]`) — единственный дженерик, который уже *и есть* JSON-объект, поэтому он не оборачивается:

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

Ключи должны быть `str`. `dict[int, float]` не может быть JSON-объектом, поэтому для него применяется запасной вариант — обёртка `{"result": ...}`. `dict` без параметров типа ничего не говорит ни о ключах, ни о значениях, поэтому структурированного вывода у него нет. Чтобы получить схему, напишите `dict[str, Any]` или передайте `structured_output=True` — тогда `dict` трактуется как `dict[str, Any]`.

Результаты-словари валидируются и сериализуются с помощью `TypeAdapter` из Pydantic. Если заглянуть в `FuncMetadata.output_model` инструмента, там хранится сама аннотация типа словаря.

## `RootModel` {#a-rootmodel}

`RootModel` из Pydantic — это модель, поэтому она не оборачивается, даже если в её корне список, скаляр или объединение. Верните `RootModel[list[str]]` — и в `structured_content` окажется сам список: `["rain", "wind"]`.

**[Клиенты старого поколения](../run/legacy-clients.md)** принимают в этом поле только объект, поэтому для них SDK оборачивает и схему, и значение: `{"result": ["rain", "wind"]}`.

## Валидация {#validation}

`output_schema` — не документация. Всё, что возвращает функция, **проверяется на соответствие схеме** до того, как покинет сервер.

Пока значение собирается вручную, это незаметно: Pydantic уже позаботился о том, чтобы `WeatherData` был `WeatherData`. Заметно становится в тот день, когда данные приходят из источника, который вы не контролируете:

```python title="server.py" hl_lines="9 21"
--8<-- "docs_src/structured_output/tutorial007.py"
```

Аннотация обещает `WeatherData`. Ответ вышестоящего сервиса перестал присылать `humidity`.

!!! check
    Вызовите `get_weather` — и он не передаст клиенту молча полупустой объект. Вызов завершается ошибкой:
    клиент получает `is_error=True` с текстом `Error executing tool get_weather`, так что модель знает, что
    вызов не удался, а не уверенно читает погоду, которой нет. Имя поля — для вас, в логе сервера
    на уровне `ERROR`:

    ```text
    Tool 'get_weather' raised an unexpected exception
    ...
    pydantic_core._pydantic_core.ValidationError: 1 validation error for WeatherData
    humidity
      Field required [type=missing, input_value={'temperature': 16.2, 'conditions': 'Overcast'}, input_type=dict]
    ```

Кстати, вернуть обычный `dict` из инструмента с `-> WeatherData` вполне допустимо. Именно это и выдал `json.loads`. Проверяется значение, а не тип Python.

### NaN и бесконечность {#nan-and-infinity}

В JSON нельзя записать `nan` или `inf`, поэтому в `structured_content` они отправляются как `null`.

Сервер этого не замечает: в Python оба значения — допустимые числа с плавающей точкой. Но схема для обычного `float` не допускает `null`, поэтому клиент, который проверяет результат, его отклоняет. `Client` из этого SDK выбрасывает исключение `RuntimeError`.

Если число может быть не определено, объявите его как `float | None`:

```python title="server.py" hl_lines="11"
--8<-- "docs_src/structured_output/tutorial010.py"
```

Запросите данные для города Reykjavik — и вызов пройдёт успешно:

```python
result.structured_content  # {"result": None}
```

## Отказ от структурированного вывода {#opting-out}

Иногда аннотация возвращаемого типа нужна для проверки типов, а не для протокола. Передайте `structured_output=False` — и инструмент станет чисто текстовым:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/structured_output/tutorial008.py"
```

Ни `output_schema`, ни обёртки, ни валидации. `structured_content` равен `None`, а `content` — строка, которую вы вернули.

Обратный вариант, `structured_output=True`, превращает автоматическое определение в требование: инструмент, по возвращаемому типу которого нельзя построить схему, выбрасывает исключение при импорте, а не переключается на текст.

## Блоки контента и медиа {#content-blocks-and-media}

Блоки контента и медиа (`TextContent`, `EmbeddedResource`, `Image`, `Audio` и им подобные — сами по себе, как элементы `list`, `tuple` или `Sequence` либо как варианты объединения) исключаются из структурированного вывода за вас: они предназначены для чтения моделью, поэтому автоматическое определение не выводит по ним схему (об `Image` и `Audio` — на странице **[Изображения, аудио и значки](media.md)**). `structured_output=True` по-прежнему принудительно строит схему для классов блоков контента.

`list` и `tuple` без параметров типа тоже исключаются, потому что их элементы могут оказаться блоками контента. С выходной схемой SDK отправлял бы каждое изображение дважды: один раз как блок для модели и ещё раз в виде base64 в `structured_content`. Укажите тип элементов (`list[str]`, `tuple[int, ...]`), чтобы получить схему, или передайте `structured_output=True`, чтобы разрешить элементы любого типа. Тогда SDK придётся сериализовать каждый элемент в JSON, поэтому из-за элемента `Image` или `Audio` вызов завершится ошибкой. `list` или `tuple` без параметров типа исключается, только когда составляет всю аннотацию: `list | None` оборачивается, как любое другое объединение.

## Класс без аннотаций типов {#a-class-without-type-hints}

Есть один способ оказаться без структурированного вывода, не прося об этом: вернуть класс, в **теле которого нет аннотаций**.

```python title="server.py" hl_lines="6-9"
--8<-- "docs_src/structured_output/tutorial009.py"
```

`Station` задаёт `name` и `online` внутри `__init__`, но сам *класс* ничего не объявляет. SDK читает аннотации класса, не находит ни одной и сдаётся.

!!! warning
    Сдаётся он **молча**. `output_schema` равен `None`, `structured_content` равен `None`, а текст,
    который читает модель, — это `repr` объекта:

    ```text
    "<server.Station object at 0x7f539d75b230>"
    ```

    Ни ошибки, ни предупреждения — бесполезный инструмент. Перенесите аннотации в тело класса или передайте
    `structured_output=True`, что превратит это в жёсткую ошибку в момент импорта модуля:
    `Function get_station: return type <class 'server.Station'> is not serializable for structured output`.

!!! tip
    Нужен полный контроль (собирать `CallToolResult` самостоятельно или прикреплять `_meta`, которые
    видит приложение, но не модель)? Это **[Низкоуровневый Server](../advanced/low-level-server.md)**.

## Итоги {#recap}

* **Аннотация возвращаемого типа** — это выходная схема. Она публикуется в `tools/list` как `output_schema`.
* Скаляры, `list[...]`, `tuple[...]`, `set[...]` и объединения оборачиваются в `{"result": ...}`. Модели, `TypedDict`, dataclass, классы с аннотациями и `dict[str, ...]` — уже объекты и остаются как есть.
* Каждый результат несёт `content` (текст, для модели) **и** `structured_content` (данные, для приложения).
* Возвращаемое значение проверяется на соответствие схеме. Несоответствие — это ошибка инструмента, а не испорченный результат.
* `structured_output=False` отключает структурированный вывод для инструмента. Блоки контента, `Image`, `Audio`, а также `dict`, `list`, `tuple`, `set` и `frozenset` без параметров типа отключают его по умолчанию; класс без аннотаций типов отключает его молча — следите за этим.

Теперь вы владеете всем, что инструмент может сказать в ответ. Дальше — второй примитив: **[Ресурсы](resources.md)**.
