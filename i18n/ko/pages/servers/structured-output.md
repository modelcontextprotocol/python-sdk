---
translation:
  sections: [a838d57f003aed44, 4cbb50dd093bab6d, 42d9efcb9f542867, 7dea0ab08c0bf6ec, 91be9b73602abcf1, 6cdbad079f7b47f0, 5655ce552c12f75d, a2acf69ee0a51f7b, 1e3200649d4d888b, 35e0c9af6f89c40f, c851964bb3301907, 67affcf4d4f33626, d715db6f8dccc9cc, bbe63f3b131c72ae]
  tool: 1
---
# 구조화된 출력 {#structured-output}

평범한 `str`을 반환하는 도구는 결과를 두 번 만들어 냅니다. `content`에는 텍스트로, `structured_content`에는 `{"result": "..."}` 형태로 담깁니다.

이 페이지는 그중 두 번째 채널을 다룹니다. 이 채널이 어디에서 나오는지, 어떤 형태를 가질 수 있는지, SDK가 어떻게 그 내용을 정확하게 유지하는지 살펴봅니다.

한마디로 **반환 타입 어노테이션이 곧 출력 스키마입니다**. 이미 작성해 둔 셈입니다.

## 출력 스키마 {#the-output-schema}

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial001.py"
```

중요한 줄은 `-> int`가 있는 시그니처입니다.

이 시그니처 덕분에 SDK가 `tools/list`에서 보내는 도구에는 매개변수로 만든 입력 스키마와 함께 `output_schema`도 담깁니다(입력 스키마는 **[도구](tools.md)**에서 다룹니다).

```json
{
  "properties": {
    "result": {"type": "integer"}
  },
  "required": ["result"],
  "type": "object"
}
```

`int` 자체는 JSON 객체가 아니므로 SDK가 `{"result": ...}` 형태로 **감쌉니다**. 도구를 호출하면 두 채널이 모두 채워집니다.

```python
result.content             # [TextContent(text="17")]
result.structured_content  # {"result": 17}
```

모든 스칼라(`str`, `int`, `float`, `bool`, `bytes`, `None`)에 같은 래퍼가 적용됩니다.

`bytes` 값은 base64가 아닌 텍스트로 전송되므로 유효한 UTF-8이어야 하며, 그렇지 않으면 호출이 실패합니다. 바이너리 데이터라면 대신 `Image`, `Audio` 또는 `EmbeddedResource`를 반환하세요(**[이미지, 오디오, 아이콘](media.md)** 참고).

## 두 채널 {#two-channels}

같은 값을 두 번 보내는 이유는 다음과 같습니다.

* `content`는 **모델**을 위한 것입니다. 언어 모델은 텍스트를 읽으며, 결과에서 이 부분만 봅니다.
* `structured_content`는 모델이 실행되는 **애플리케이션**을 위한 것입니다. 코드에 필요한 것은 "17"이 들어 있는 문장이 아니라 `17`입니다.
* `output_schema`는 둘 사이의 계약이며, 도구가 호출되기 전에 미리 공개됩니다.

Python 값 하나만 반환하면 됩니다. SDK가 세 가지를 모두 채웁니다.

## 모델 반환하기 {#return-a-model}

형태를 Pydantic `BaseModel`로 선언하고 인스턴스를 반환하세요.

```python title="server.py" hl_lines="8-11 15"
--8<-- "docs_src/structured_output/tutorial002.py"
```

이제 `WeatherData`가 **곧** 스키마입니다. 래퍼도 `result` 키도 없습니다.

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

`structured_content`에는 그 객체의 필드가 그대로 담깁니다.

```python
result.structured_content  # {"temperature": 16.2, "humidity": 0.83, "conditions": "Overcast"}
```

언어 모델도 빠짐없이 결과를 받습니다. SDK가 같은 객체를 JSON 텍스트로 직렬화해 `content`에 담습니다.

```json
{
  "temperature": 16.2,
  "humidity": 0.83,
  "conditions": "Overcast"
}
```

`temperature`와 `humidity`에 붙인 `Field(description=...)` 내용이 스키마에 반영된 점을 눈여겨보세요. **입력**을 설명하던 바로 그 `Field`가 출력도 설명합니다.

!!! info
    FastAPI의 `response_model`을 써 봤다면 이미 익숙한 방식입니다. Pydantic 모델을 응답으로 선언하면
    직렬화와 문서화가 자동으로 이루어집니다. 유일한 차이는 여기서는 반환 어노테이션만으로
    선언이 끝난다는 점입니다.

## `TypedDict` {#a-typeddict}

모든 형태에 클래스가 필요한 것은 아닙니다. `TypedDict`로도 같은 스키마를 만들 수 있습니다.

```python title="server.py" hl_lines="8"
--8<-- "docs_src/structured_output/tutorial003.py"
```

`TypedDict`는 런타임에는 평범한 `dict`이므로 딕셔너리를 만들어 반환하면 됩니다. 스키마, 검증, `structured_content`는 `BaseModel` 버전과 같은 규칙을 따릅니다. 클래스 독스트링이나 `Annotated[..., Field(description=...)]` 표기를 추가하면 그 내용이 설명이 되고, 딕셔너리에서 생략한 `NotRequired` 키는 `structured_content`에서도 빠집니다.

## 데이터클래스 {#a-dataclass}

데이터클래스도 쓸 수 있고, 속성에 타입 힌트가 있는 일반 클래스도 모두 쓸 수 있습니다. SDK가 내부적으로 어노테이션을 바탕으로 Pydantic 모델을 만듭니다.

```python title="server.py" hl_lines="8-9"
--8<-- "docs_src/structured_output/tutorial004.py"
```

작성 방식은 세 가지지만 스키마는 하나입니다. 코드베이스에서 이미 쓰고 있는 방식을 사용하세요.

## 리스트 {#lists}

`list[...]` 역시 JSON 객체가 아니므로 `{"result": ...}` 래퍼가 적용되며, 항목 타입은 그 안에 `$defs` 참조로 들어갑니다.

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

이틀 치 예보를 요청하면 `structured_content`는 `{"result": [{...}, {...}]}` 형태가 됩니다. `content`는 항목마다 하나씩, **두 개**의 `TextContent` 블록이 됩니다. 리스트는 문자열 하나로 뭉치지 않고 항목별로 펼쳐서 모델에 전달합니다. 빈 리스트는 `[]` 블록 하나가 되므로 이때도 모델은 답을 받습니다.

`tuple[...]`, `set[...]`, `frozenset[...]`, 유니언, `Optional[...]`도 같은 방식으로 감쌉니다. 타입 인자가 없는 `list`, `tuple`, `set`, `frozenset`은 `structured_output=True`를 전달하지 않는 한 구조화된 출력이 생성되지 않습니다. `list`나 `tuple`이라면 먼저 **[콘텐츠 블록과 미디어](#content-blocks-and-media)**를 읽어 보세요.

## 딕셔너리 {#dictionaries}

`dict[str, ...]`(또는 `typing.Dict[str, ...]`) 타입은 제네릭 중 유일하게 **그 자체로** JSON 객체이므로 감싸지 않습니다.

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

키는 `str`이어야 합니다. `dict[int, float]` 타입은 JSON 객체가 될 수 없으므로 대신 `{"result": ...}` 래퍼가 적용됩니다. 타입 인자가 없는 `dict`는 키와 값의 정보가 전혀 없으므로 구조화된 출력이 생성되지 않습니다. 스키마를 얻으려면 `dict[str, Any]`로 작성하거나 `structured_output=True`를 전달하세요. 이 옵션을 전달하면 `dict`를 `dict[str, Any]`로 취급합니다.

딕셔너리 결과는 Pydantic의 `TypeAdapter`로 검증하고 직렬화합니다. 도구의 `FuncMetadata.output_model`을 살펴보면 딕셔너리 타입 어노테이션 자체가 들어 있습니다.

## `RootModel` {#a-rootmodel}

Pydantic `RootModel`은 모델이므로 루트가 리스트, 스칼라, 유니언이더라도 감싸지 않습니다. `RootModel[list[str]]` 값을 반환하면 `structured_content`는 `["rain", "wind"]`처럼 리스트 자체가 됩니다.

**[레거시 클라이언트](../run/legacy-clients.md)**는 이 자리에 객체만 허용하므로, 이 경우에는 SDK가 스키마와 값을 `{"result": ["rain", "wind"]}`처럼 감쌉니다.

## 검증 {#validation}

`output_schema`는 설명용 문서가 아닙니다. 함수가 무엇을 반환하든 서버에서 나가기 전에 **이 스키마를 기준으로 검증됩니다**.

값을 직접 만드는 동안에는 이 검증이 눈에 띄지 않습니다. `WeatherData`가 올바른 `WeatherData`인지 Pydantic이 이미 확인했기 때문입니다. 통제할 수 없는 곳에서 데이터가 들어올 때 비로소 드러납니다.

```python title="server.py" hl_lines="9 21"
--8<-- "docs_src/structured_output/tutorial007.py"
```

어노테이션은 `WeatherData`를 반환한다고 약속합니다. 그런데 업스트림 응답에 더 이상 `humidity`가 들어오지 않습니다.

!!! check
    `get_weather`를 호출해도 반쯤 빈 객체가 클라이언트에 슬그머니 넘어가지 않습니다. 호출이 실패합니다.
    클라이언트가 `Error executing tool get_weather`와 함께 `is_error=True`를 받으므로, 모델은 있지도 않은
    날씨 정보를 사실인 양 읽는 대신 호출이 실패했음을 알게 됩니다. 필드 이름은 개발자가 확인할 수 있도록
    서버 로그에 `ERROR` 레벨로 남습니다.

    ```text
    Tool 'get_weather' raised an unexpected exception
    ...
    pydantic_core._pydantic_core.ValidationError: 1 validation error for WeatherData
    humidity
      Field required [type=missing, input_value={'temperature': 16.2, 'conditions': 'Overcast'}, input_type=dict]
    ```

참고로 `-> WeatherData` 도구에서 평범한 `dict`를 반환해도 괜찮습니다. `json.loads`가 만든 값도 바로 딕셔너리였습니다. 검증 대상은 Python 타입이 아니라 값입니다.

### NaN과 무한대 {#nan-and-infinity}

JSON에는 `nan`이나 `inf`를 표기할 방법이 없으므로 `structured_content`에서는 `null`로 전송됩니다.

둘 다 Python에서 유효한 부동 소수점 값이므로 서버는 이 문제를 잡아내지 못합니다. 하지만 일반 `float`의 스키마는 `null`을 허용하지 않으므로 결과를 검사하는 클라이언트는 이 결과를 거부합니다. 이 SDK의 `Client`는 `RuntimeError`를 발생시킵니다.

숫자 값이 정의되지 않을 수도 있다면 `float | None`으로 선언하세요.

```python title="server.py" hl_lines="11"
--8<-- "docs_src/structured_output/tutorial010.py"
```

Reykjavik의 값을 요청하면 호출이 성공합니다.

```python
result.structured_content  # {"result": None}
```

## 구조화된 출력에서 제외하기 {#opting-out}

반환 어노테이션을 프로토콜이 아니라 타입 검사기를 위해 쓸 때도 있습니다. `structured_output=False`를 전달하면 텍스트 전용 도구가 됩니다.

```python title="server.py" hl_lines="6"
--8<-- "docs_src/structured_output/tutorial008.py"
```

`output_schema`도, 래퍼도, 검증도 없습니다. `structured_content`는 `None`이고 `content`는 반환한 문자열입니다.

반대로 `structured_output=True`는 자동 감지를 필수 조건으로 바꿉니다. 반환 타입으로 스키마를 만들 수 없는 도구는 텍스트로 대체되지 않고 임포트 시점에 예외를 발생시킵니다.

## 콘텐츠 블록과 미디어 {#content-blocks-and-media}

콘텐츠 블록과 미디어(`TextContent`, `EmbeddedResource`, `Image`, `Audio` 등)는 단독으로 쓰든, `list`, `tuple`, `Sequence`의 항목으로 쓰든, 유니언의 구성 타입으로 쓰든 자동으로 제외됩니다. 모델이 읽는 용도이므로 자동 감지는 이런 타입에서 스키마를 만들지 않습니다(`Image`와 `Audio`는 **[이미지, 오디오, 아이콘](media.md)**에서 다룹니다). 그래도 `structured_output=True`를 전달하면 콘텐츠 블록 클래스의 스키마는 강제로 생성됩니다.

타입 인자가 없는 `list`나 `tuple`도 항목이 콘텐츠 블록일 수 있으므로 제외됩니다. 출력 스키마가 있다면 SDK는 각 이미지를 두 번 보내게 됩니다. 한 번은 모델이 읽을 블록으로, 또 한 번은 `structured_content` 안의 base64로 보내는 것입니다. 스키마를 얻으려면 항목 타입을 명시하고(`list[str]`, `tuple[int, ...]`), 모든 타입의 항목을 허용하려면 `structured_output=True`를 전달하세요. 그러면 SDK가 모든 항목을 JSON으로 직렬화해야 하므로 `Image`나 `Audio` 항목이 있으면 호출이 실패합니다. 타입 인자가 없는 `list`나 `tuple`이 어노테이션 전체일 때만 제외되며, `list | None`은 다른 유니언과 똑같이 감쌉니다.

## 타입 힌트가 없는 클래스 {#a-class-without-type-hints}

의도하지 않았는데 출력이 구조화되지 않는 경우가 하나 있습니다. **본문에 어노테이션이 없는** 클래스를 반환하는 경우입니다.

```python title="server.py" hl_lines="6-9"
--8<-- "docs_src/structured_output/tutorial009.py"
```

`Station`은 `__init__` 안에서 `name`과 `online`을 설정하지만 **클래스** 자체는 아무것도 선언하지 않습니다. SDK는 클래스 어노테이션을 읽어 보고, 아무것도 없으므로 포기합니다.

!!! warning
    그것도 **조용히** 포기합니다. `output_schema`는 `None`, `structured_content`도 `None`이고,
    모델이 읽는 텍스트는 객체의 `repr`입니다.

    ```text
    "<server.Station object at 0x7f539d75b230>"
    ```

    오류도 경고도 없이 쓸모없는 도구가 됩니다. 어노테이션을 클래스 본문으로 옮기거나
    `structured_output=True`를 전달하세요. 이 옵션을 전달하면 모듈을 임포트하는 즉시
    `Function get_station: return type <class 'server.Station'> is not serializable for structured output` 오류가 발생합니다.

!!! tip
    `CallToolResult`를 직접 만들거나, 애플리케이션에는 보이지만 모델에는 보이지 않는 `_meta`를 붙이는 등
    모든 것을 직접 제어해야 한다면 **[저수준 Server](../advanced/low-level-server.md)**를 참고하세요.

## 요약 {#recap}

* **반환 타입 어노테이션**이 곧 출력 스키마입니다. `tools/list`에서 `output_schema`로 공개됩니다.
* 스칼라, `list[...]`, `tuple[...]`, `set[...]`, 유니언은 `{"result": ...}` 형태로 감쌉니다. 모델, `TypedDict`, 데이터클래스, 어노테이션이 있는 클래스, `dict[str, ...]` 타입은 이미 객체이므로 그대로 둡니다.
* 모든 결과에는 `content`(모델용 텍스트)와 `structured_content`(애플리케이션용 데이터)가 **함께** 담깁니다.
* 반환한 값은 스키마를 기준으로 검증됩니다. 스키마와 맞지 않으면 손상된 결과가 나가는 대신 도구 오류가 발생합니다.
* `structured_output=False`는 도구를 구조화된 출력에서 제외합니다. 콘텐츠 블록, `Image`, `Audio`와 타입 인자가 없는 `dict`, `list`, `tuple`, `set`, `frozenset`은 기본적으로 제외됩니다. 타입 힌트가 없는 클래스는 조용히 제외되므로 주의하세요.

이제 도구가 돌려줄 수 있는 모든 것을 익혔습니다. 다음은 두 번째 프리미티브인 **[리소스](resources.md)**입니다.
