---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# Навички {#skills}

**Навичка** — це директорія з інструкціями, яка вчить агента виконувати одне завдання. Її назву й опис агент бачить одразу, а решту читає лише за потреби.

[Розширення Skills](https://modelcontextprotocol.io/extensions/skills/overview) дає серверу змогу надавати навички разом з інструментами, які вони описують.

!!! warning
    API Skills **попередній** і може змінитися в мінорному випуску 2.x. Розширення перебуває на стадії
    [бета-версії](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle), тож у його
    специфікації ще можливі несумісні зміни.

Встановіть необов'язковий набір залежностей `skills`, який додає парсер YAML:

```bash
uv add "mcp[cli,skills]"
```

Якщо **[хост запускає ваш сервер](../get-started/real-host.md)**, сервер працює поза середовищем проєкту, тож додайте `--with pyyaml` до команди `uv run` або `mcp install`.

## Надання навички {#serving-a-skill}

Сервер вашої книгарні має інструменти, щоб знайти замовлення й подати запит на повернення коштів. Агенту також потрібні правила повернення й порядок дій, а для опису інструмента вони задовгі. Оформіть їх як навичку в окремій директорії:

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

Файл `SKILL.md` відповідає формату [Agent Skills](https://agentskills.io/). Його YAML-блок **frontmatter** містить поле `name`, яке має збігатися з назвою директорії, і поле `description`:

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

Запишіть правила повернення у файл `references/policy.md`, а потім передайте директорію `skills/` у `Skills`:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* Кожна директорія з файлом `SKILL.md` є навичкою, незалежно від глибини вкладеності. Щоб завантажити навички з кількох шляхів, напишіть `Skills(first, second)`.
* Кожен файл навички стає ресурсом, наприклад `skill://refunds/references/policy.md`. Приховані файли на зразок `.env` пропускаються, а символьне посилання за замовчуванням спричиняє `ValueError`.
* Файли зчитуються один раз, під час запуску. Щоб застосувати зміни, перезапустіть сервер.

З некоректною навичкою сервер не запуститься, а помилка підкаже, що виправити:

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Написання навички на Python {#writing-a-skill-in-python}

Щоб побудувати навичку з коду чи даних, створіть об'єкт `SkillDefinition` і передайте його в `Skills`. SDK сформує файл `SKILL.md`, тілом якого стане `instructions`.

Ця навичка пояснює агенту, як скласти файл для імпорту складських запасів. JSON Schema цього файлу генерується з класу `Book`, тож схема й клас залишаються узгодженими:

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files` зіставляє шлях кожного допоміжного файлу з його текстом або байтами.
* Щоб задати інші поля блоку frontmatter, передайте `frontmatter={"license": "MIT"}` у `SkillDefinition`.
* Щоб надавати разом директорію і список визначень, напишіть `Skills(directory, *definitions)`.
* Якщо текст файлу `SKILL.md` уже є, передайте натомість словник: `Skills({"refunds/SKILL.md": text})`.

## Використання навичок в агенті {#using-skills-in-your-agent}

Якщо ви створюєте агента, потрібно повідомити моделі, які є навички, і дати їй інструмент, що їх читає.

### Список навичок у системному промпті {#listing-skills-in-the-system-prompt}

Зареєструйте розширення `SkillsClientExtension` і додайте опис кожної навички до системного промпту:

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

Запустіть сервер із розділу **[Надання навички](#serving-a-skill)** командою `uv run mcp run server.py --transport streamable-http`, а потім виконайте `client.py`:

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)` має три методи для пошуку навичок та їхніх файлів:

* `list_skills()` отримує всі сторінки, пропускаючи некоректні навички. Кожен об'єкт `Skill` — це **запис**: блок frontmatter навички, а також розмір і хеш SHA-256 кожного файлу. Самі файли не завантажуються.
* `get_skill(uri)` отримує один запис за URI його файлу `SKILL.md`, навіть якщо сервер не показує його в списку.
* `read_directory(uri)` повертає вміст директорії, наприклад `skill://refunds/references`, якщо сервер це підтримує.

Усі три викидають `ValueError`, якщо відповідь має неправильний формат або сервер не підтримує Skills. Щоб перевірити підтримку Skills, скористайтеся виразом `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})`.

### Як дати моделі прочитати навичку {#letting-the-model-read-a-skill}

Напишіть інструмент `read_skill` на основі методу `read_file` цього розширення:

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

Усередині блоку `async with` у `client.py` створіть `SkillReader(client)` і передайте його метод `read_skill` моделі як інструмент. Коли покупець просить повернути кошти, модель викликає `read_skill`, щоб отримати інструкції, а потім ще раз — щоб отримати `references/policy.md`.

`read_file` **перевіряє** кожен файл, перш ніж повернути його. Метод переконується, що файл зазначено в записі, і звіряє із записом його розмір та хеш. Для `SKILL.md` він звіряє ще й блок frontmatter. Якщо якусь перевірку не пройдено, виникає `SkillVerificationError`.

Навичка на сервері може змінитися, тому щоразу, коли модель читає `SKILL.md`, `read_skill` отримує актуальний запис і звіряє з ним решту файлів. Якщо ваші користувачі схвалюють навички, запитуйте їх повторно, коли змінюється `skill.resources`.

* `file.content` містить необроблені байти — для таких файлів, як зображення.
* Навичка, у якої `resources` дорівнює `"dynamic"`, не має хешів, тож `read_file` викидає `SkillVerificationError`, якщо не передати `allow_dynamic=True`.
* Щоб перевірити вже наявні байти, наприклад кешовану копію, викличте `verify_file(skill, path, content)` з `mcp.extensions.skills.client`.
* Для файлів, більших за приблизно 1 МБ, може знадобитися збільшити `max_sse_event_size` у **[транспорті](../client/transports.md)**.

!!! warning "Навички — це недовірені вхідні дані"
    Збіг хешу свідчить про те, що це саме той файл, який описав сервер, а не про те, що він безпечний. Повідомляйте
    моделі, з якого сервера надійшла навичка, і запитуйте користувача, перш ніж запускати її скрипти або враховувати
    її `allowed-tools`. Прочитайте
    [зауваження щодо безпеки](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)
    цього розширення, перш ніж створювати хост.

## У низькорівневому класі Server {#on-the-low-level-server}

Зареєструйте те саме розширення на екземплярі **[низькорівневого класу Server](low-level-server.md)** за допомогою `apply_extensions`:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Якщо сервер має власні обробники ресурсів, вони й далі надають ресурси, що не є файлами навичок.

## Різні навички для різних користувачів {#different-skills-for-different-users}

Покупці й персонал користуються тим самим сервером, але навичку для застосування знижок має бачити лише персонал.

`Skills(directory)` — це скорочена форма `Skills(SkillCatalog(directory))`. **Каталог** зберігає в пам'яті набір навичок та їхні файли.

Щоб вибирати каталог для кожного запиту, передайте асинхронну функцію в параметрі `get_catalog`. Коли ви додасте до цього сервера **[авторизацію](../run/authorization.md)**, клієнти з областю доступу `staff` отримають додаткові навички:

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

Клієнт може бачити в списку й читати лише навички з каталогу, який ви повертаєте. Щоб не давати клієнту жодних навичок, поверніть порожній `SkillCatalog()`.

За допомогою `get_catalog` можна також оновлювати навички без перезапуску: коли файли змінюються, створюйте новий каталог і повертайте вже його.

## Написання власних обробників {#writing-your-own-handlers}

Якщо навички не вміщуються в пам'яті або їхній вміст генерується під час кожного читання, передайте обробники через `Skills(list_skills=..., get_skill=...)`. Кожен із них — асинхронна функція, яка приймає `(ctx, params)` і повертає `ListSkillsResult` або `GetSkillResult` з `mcp.extensions.skills.types`.

* Зареєструйте файли як ресурси самостійно. Перевіряйте доступ і в обробнику ресурсу, адже відсутність навички в списку нікому не заважає її прочитати.
* Створюйте кожен запис через `Skill(uri=..., frontmatter=..., resources=...)`. Поле `resources` перелічує всі файли або дорівнює `"dynamic"`, якщо вміст не має сталого хешу.
* `get_skill` мусить повертати запис для кожної навички, доступної клієнту, навіть для тієї, яку пропускає `list_skills`.
* Передайте також `read_directory=`, щоб клієнти могли переглядати вміст директорій. Якщо цей обробник читає з диска, будуйте шлях за допомогою `mcp.shared.path_security.safe_join`.
* Задайте в результаті `ttl_ms`, щоб клієнти могли його кешувати. Використовуйте `cache_scope="public"`, лише коли результат однаковий для всіх користувачів.

## Підсумки {#recap}

* `Skills(directory)` надає директорію навичок — на `MCPServer` або низькорівневому `Server`.
* `Skills(SkillDefinition(...))` надає навичку, написану на Python.
* `Skills(get_catalog=...)` вибирає навички для кожного запиту.
* `Skills(list_skills=..., get_skill=...)` дає змогу відповідати на кожен запит самостійно.
* `client.extension(SkillsClientExtension)` отримує список навичок сервера, а його метод `read_file` завантажує й перевіряє файл.
