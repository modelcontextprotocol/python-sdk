---
translation:
  sections: [496394d24d221bf1, 4ceb4591180dc6c3, 0fd63e4682d02e0c, d8598ca141203432, 864137b5e9c61e91, 043f526230dd243d, db1ef91db7d6b3f3]
  tool: 1
---
# 미디어 {#media}

도구가 반환할 수 있는 것은 텍스트만이 아닙니다.

SDK는 바이너리 결과를 위한 헬퍼 두 가지(**`Image`**, **`Audio`**)를 제공합니다. 클라이언트 UI에서 서버, 도구, 리소스, 프롬프트에 아이콘을 붙이는 **`Icon`** 타입도 있습니다.

## 이미지 반환하기 {#returning-an-image}

반환 타입 어노테이션을 `Image`로 달고, 파일을 지정해서 반환하세요.

```python title="server.py" hl_lines="8 12 14"
--8<-- "docs_src/media/tutorial001.py"
```

* `Image`는 `path`(읽을 파일)와 `data`(원시 바이트) 중 정확히 하나만 받습니다.
* 클라이언트가 보는 MIME 타입은 확장자로 추정합니다. `logo.png`는 `image/png`로 알립니다.
* 로고라서 특별한 점은 없습니다. 코드로 렌더링한 차트, 다이어그램, 사진 등 `server.py` 옆에 있는 PNG라면 무엇이든 됩니다.

`Image`는 프로토콜 타입이 아니라 SDK의 편의 기능입니다. 실제로 주고받는 메시지에서 반환값은 **`ImageContent`** 블록(base64로 인코딩한 파일의 바이트와 MIME 타입)이 됩니다.

```python
result.content             # [ImageContent(type="image", data="iVBORw0KGgoAAAANSUhEUg...", mime_type="image/png")]
result.structured_content  # None
```

눈여겨볼 점이 두 가지 있습니다.

* `data`는 base64입니다. 바이트를 직접 다루지 않아도 SDK가 파일을 읽고 인코딩했습니다.
* `structured_content`는 `None`입니다. `Image`는 애플리케이션이 파싱할 데이터가 아니라 모델이 볼 콘텐츠이므로 출력 스키마가 없습니다. (반환 어노테이션이 **곧** 스키마인 **[구조화된 출력](structured-output.md)**과 비교해 보세요.)

!!! info
    `ImageContent`와 `AudioContent`는 `mcp.types`에 있으며, 일반 `str` 결과가 변환되는 `TextContent`도
    같은 곳에 있습니다(**[도구](tools.md)**). 도구 결과는 콘텐츠 블록의 목록이고, `Image`와 `Audio`는
    두 종류의 바이너리 블록을 만드는 가장 간단한 방법입니다.

### 직접 해 보기 {#try-it}

아무 PNG나 `server.py` 옆에 두고 이름을 `logo.png`로 바꾼 뒤 다음을 실행하세요.

```console
uv run mcp dev server.py
```

**Tools** 탭을 열고 `logo`를 호출하세요. 결과는 문자열이 아니라 `image` 콘텐츠 블록이며, Inspector가 그림을 렌더링합니다. 디스크의 파일이 화면의 픽셀이 되기까지 모든 과정을 SDK가 처리했습니다.

## 오디오 반환하기 {#returning-audio}

`Audio`도 형태가 같습니다. `logo.png`는 그대로 두고, 그 옆에 아무 WAV나 `chime.wav`라는 이름으로 두세요.

```python title="server.py" hl_lines="18-21"
--8<-- "docs_src/media/tutorial002.py"
```

결과는 **`AudioContent`** 블록입니다.

```python
result.content             # [AudioContent(type="audio", data="UklGR...", mime_type="audio/wav")]
result.structured_content  # None
```

동작도 같습니다. 디스크의 파일을 넣으면 base64와 MIME 타입이 나오고, 출력 스키마는 없습니다.

## 바이트 또는 파일 {#bytes-or-a-file}

두 헬퍼 모두 `path=` 대신 `data=`(원시 바이트)도 받습니다. 데이터베이스 컬럼, HTTP 응답, Pillow로 방금 그린 그림처럼 애초에 별도의 파일이 없는 바이트에 쓰는 방식입니다.

```python title="server.py" hl_lines="14 15"
--8<-- "docs_src/media/tutorial003.py"
```

`path=`를 쓰면 따로 선언할 것이 없습니다. 결과를 만들 때 파일을 읽고, MIME 타입은 확장자로 추정합니다.

* `Image`: `.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`.
* `Audio`: `.wav`, `.mp3`, `.ogg`, `.flac`, `.aac`, `.m4a`.

인식하지 못하는 확장자는 `application/octet-stream`으로 처리합니다.

`format=` 매개변수는 같은 확장자를 점 없이 받습니다. `format="jpg"`는 `image/jpeg`이고 `format="mp3"`는 `audio/mpeg`입니다. 인식하지 못하는 형식은 `image/<format>` 또는 `audio/<format>`이 됩니다.

!!! check
    `data=`를 쓰면 파일 이름이 없으므로 추정할 근거도 없습니다. `format=`을 빠뜨리면
    SDK는 기본값을 사용합니다. 이미지는 `image/png`, 오디오는 `audio/wav`입니다. 이런 식으로
    MP3 바이트에서 `Audio`를 만들면 클라이언트는 `mime_type="audio/wav"` 값을 전달받고,
    그대로 믿고 디코딩하다가 실패합니다. `data=`를 전달할 때는 `format=`도 함께 전달하세요.

## 리소스 임베드하기 {#embedding-a-resource}

도구는 문서도 반환할 수 있습니다. 문서는 텍스트나 바이트에 그 위치를 나타내는 URI와 MIME 타입을 함께 묶은 것입니다. 이것이 콘텐츠 블록의 또 다른 종류인 **`EmbeddedResource`**입니다. 일반 `str` 값과 달리 콘텐츠가 무엇인지 클라이언트에 알려 주므로, 클라이언트가 첨부 파일로 표시하거나 이미 아는 리소스임을 알아볼 수 있습니다.

```python title="server.py" hl_lines="7 14 16-18"
--8<-- "docs_src/media/tutorial005.py"
```

* `brand://guidelines`는 평범한 리소스입니다(**[리소스](resources.md)**에서 다룹니다). 도구는 요청이 오면 같은 문서를 모델에 건네며, `guidelines()`를 직접 호출하므로 원본이 하나로 유지됩니다.
* `EmbeddedResource`와 `TextResourceContents`는 `mcp.types`에서 가져옵니다. 이미지와 달리 헬퍼는 없습니다. 직접 만든 블록이 그대로 결과에 들어가며, `structured_content`는 없습니다.
* 첨부 파일과 `brand://guidelines`가 같은 문서임을 클라이언트가 알 수 있도록 리소스를 등록할 때 쓴 URI를 사용하세요. 등록 여부와 관계없이 어떤 URI든 허용되기는 합니다.

```python
result.content  # [EmbeddedResource(type="resource", resource=TextResourceContents(uri="brand://guidelines", mime_type="text/markdown", text="# Brand guidelines\n\n..."))]
```

바이너리 콘텐츠에는 `TextResourceContents` 대신 `BlobResourceContents(uri=..., mime_type=..., blob=...)`를 사용하고, 바이트를 base64로 인코딩해 `blob`에 넣으세요. 클라이언트가 나중에 `resources/read`로 읽을 수 있는 포인터만 보내려면 대신 `ResourceLink(name=..., uri=...)`를 반환하세요. 이 역시 콘텐츠 블록입니다.

## 아이콘 {#icons}

`Icon`은 콘텐츠가 아니라 메타데이터입니다. 이미지를 직접 담지 않고 URI로 가리키며, 클라이언트는 그 이미지를 가져와 서버 이름, 도구, 리소스, 프롬프트 옆에 표시할 수 있습니다.

```python title="server.py" hl_lines="4-5 7 10 16"
--8<-- "docs_src/media/tutorial004.py"
```

* `src`는 클라이언트가 해석할 수 있는 URI입니다. `https:`를 쓰거나, 따로 가져올 필요 없이 아이콘을 임베드하려면 `data:` URI를 씁니다.
* 아이콘을 여러 개 제공하면 클라이언트는 `mime_type`과 `sizes`(`"48x48"`, 크기 조절이 가능한 형식이면 `"any"`)를 보고 알맞은 것을 고를 수 있습니다.
* `theme="light"` 또는 `theme="dark"`는 아이콘을 특정 색상 테마용으로 지정합니다.

`MCPServer(...)`, `@mcp.tool()`, `@mcp.resource()`, `@mcp.prompt()` 모두 같은 `icons=[...]` 키워드를 받습니다.

### 클라이언트가 아이콘을 보는 위치 {#where-a-client-sees-them}

아이콘은 붙어 있는 대상과 함께 전달됩니다. 서버의 아이콘은 클라이언트가 연결할 때 `client.server_info`에 담겨 옵니다(2026-07-28 버전 연결에서는 선택 사항이므로 먼저 타입을 좁히세요).

```python
assert client.server_info is not None  # python-sdk servers identify themselves by default
client.server_info.icons  # [Icon(src="https://example.com/brand-kit.png", mime_type="image/png", sizes=["48x48"])]
```

도구의 아이콘은 `tools/list`의 `Tool` 객체에, 리소스의 아이콘은 `resources/list`의 `Resource`에, 프롬프트의 아이콘은 `prompts/list`의 `Prompt`에 있습니다. 필드 이름은 항상 `icons`입니다.

## 요약 {#recap}

* 도구에서 `Image`나 `Audio`를 반환하면 클라이언트는 `ImageContent` / `AudioContent` 블록을 받습니다. 블록에는 base64로 인코딩한 바이트와 MIME 타입이 담깁니다.
* `path=`로 만들어 확장자에 따라 MIME 타입이 정해지게 하거나, 메모리에 있는 `data=`에 `format=`을 명시해서 만드세요.
* 문서(텍스트나 base64 blob, 그리고 URI와 MIME 타입)를 결과에 넣으려면 `EmbeddedResource`를, 포인터만 보내려면 `ResourceLink`를 반환하세요.
* 미디어 결과에는 `structured_content`도 출력 스키마도 없습니다.
* `Icon`은 포인터입니다. `src` URI와 선택 사항인 `mime_type`, `sizes`, `theme` 값으로 이루어집니다.
* `icons=[...]`는 서버, 도구, 리소스, 프롬프트에 모두 쓸 수 있으며, 클라이언트는 각각에 해당하는 객체에서 아이콘을 찾습니다.

도구가 결과 **안에** 담을 수 있는 것은 이것이 전부입니다. 도구가 **실패**하면 어떻게 되는지(그리고 누구에게 알리는 것이 좋은지)는 **[오류 처리](handling-errors.md)**에서 확인하세요.
