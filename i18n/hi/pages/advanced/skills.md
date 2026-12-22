---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# Skills {#skills}

**skill** निर्देशों की ऐसी directory है जो agent को कोई एक काम करना सिखाती है। agent को इसका नाम और description शुरू में ही दिख जाता है, और बाकी हिस्सा वह ज़रूरत पड़ने पर ही पढ़ता है।

[Skills extension](https://modelcontextprotocol.io/extensions/skills/overview) की मदद से आपका server tools के साथ ही उनके बारे में बताने वाले skills भी दे सकता है।

!!! warning
    Skills API अभी **अस्थायी** है और किसी 2.x minor release में बदल सकती है। यह extension
    [Beta](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle) में है, इसलिए इसके
    specification में अब भी breaking changes हो सकते हैं।

`skills` extra install करें, जो YAML parser जोड़ता है:

```bash
uv add "mcp[cli,skills]"
```

अगर कोई **[host आपका server launch करता है](../get-started/real-host.md)**, तो server आपके project के environment के बाहर चलता है, इसलिए `uv run` या `mcp install` command में `--with pyyaml` जोड़ें।

## skill serve करना {#serving-a-skill}

आपके bookshop server में order खोजने और refund माँगने के tools हैं। agent को returns policy और अपनाए जाने वाले चरणों की भी ज़रूरत है, जो tool description के लिए बहुत लंबे हैं। इन्हें एक skill में रखें, जिसकी अपनी अलग directory हो:

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` [Agent Skills](https://agentskills.io/) format में लिखी जाती है। इसके YAML **frontmatter** में `name` होता है, जिसका directory के नाम से मेल खाना ज़रूरी है, और साथ में `description` होता है:

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

`references/policy.md` में returns policy लिखें, फिर `Skills` को `skills/` directory pass करें:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* `SKILL.md` वाली हर directory एक skill है, चाहे वह कितनी भी गहराई में हो। एक से ज़्यादा paths से skills load करने के लिए `Skills(first, second)` लिखें।
* skill की हर file resource बन जाती है, जैसे `skill://refunds/references/policy.md`। `.env` जैसी hidden files छोड़ दी जाती हैं, और symlink होने पर default रूप से `ValueError` raise होता है।
* files एक ही बार, startup पर पढ़ी जाती हैं। कोई बदलाव लागू करने के लिए server restart करें।

कोई skill invalid हो तो server शुरू नहीं होता, और error बताता है कि क्या ठीक करना है:

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Python में skill लिखना {#writing-a-skill-in-python}

अपने code या data से skill तैयार करने के लिए `SkillDefinition` बनाएँ और उसे `Skills` को pass करें। SDK खुद `SKILL.md` लिखता है और `instructions` को उसकी body बनाता है।

यह skill agent को बताता है कि आपकी stock import file कैसे लिखनी है। file का JSON Schema आपकी `Book` class से generate करने पर दोनों sync में रहते हैं:

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files` हर सहायक file के path को उसके text या bytes से map करता है।
* frontmatter के दूसरे fields set करने के लिए `SkillDefinition` को `frontmatter={"license": "MIT"}` pass करें।
* directory और definitions की list को एक साथ serve करने के लिए `Skills(directory, *definitions)` लिखें।
* अगर आपके पास `SKILL.md` का text पहले से है, तो इसकी जगह dictionary pass करें: `Skills({"refunds/SKILL.md": text})`।

## अपने agent में skills इस्तेमाल करना {#using-skills-in-your-agent}

अगर agent आप बना रहे हैं, तो आपको model को बताना होगा कि कौन-से skills मौजूद हैं, और उन्हें पढ़ने के लिए उसे tool देना होगा।

### system prompt में skills की सूची देना {#listing-skills-in-the-system-prompt}

`SkillsClientExtension` extension register करें, और हर skill का description अपने system prompt में डालें:

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

**[skill serve करना](#serving-a-skill)** वाला server `uv run mcp run server.py --transport streamable-http` से शुरू करें, फिर `client.py` चलाएँ:

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

skills और उनकी files खोजने के लिए `client.extension(SkillsClientExtension)` में तीन methods हैं:

* `list_skills()` हर page लाता है और invalid skills को छोड़ देता है। हर `Skill` एक **entry** है: skill का frontmatter, और साथ में हर file का size और SHA-256 digest। कोई file download नहीं होती।
* `get_skill(uri)` किसी एक entry को उसकी `SKILL.md` के URI से लाता है, भले ही server उसे सूची में न दिखाता हो।
* `read_directory(uri)` किसी directory, जैसे `skill://refunds/references`, की सूची देता है, बशर्ते server इसे support करता हो।

अगर response का format गलत हो या server Skills को support न करता हो, तो तीनों `ValueError` raise करते हैं। Skills का support जाँचने के लिए `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})` इस्तेमाल करें।

### model को skill पढ़ने देना {#letting-the-model-read-a-skill}

extension के `read_file` method की मदद से `read_skill` tool लिखें:

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

`client.py` के `async with` block के अंदर `SkillReader(client)` बनाएँ और उसका `read_skill` method अपने model को tool के रूप में दें। जब कोई ग्राहक refund माँगता है, तो model पहले निर्देशों के लिए `read_skill` को call करता है, फिर दोबारा `references/policy.md` के लिए।

`read_file` हर file को लौटाने से पहले **verify करता है**। यह जाँचता है कि file entry में दर्ज है, और file के size और digest को entry से मिलाता है। `SKILL.md` के लिए यह frontmatter भी मिलाता है। कोई जाँच fail होने पर आपको `SkillVerificationError` मिलता है।

server पर skill बदल सकता है, इसलिए जब भी model `SKILL.md` पढ़ता है, `read_skill` मौजूदा entry लाता है और बाकी files को उसी entry से मिलाकर जाँचता है। अगर आपके users skills को मंज़ूरी देते हैं, तो `skill.resources` बदलने पर उनसे दोबारा पूछें।

* images जैसी files के लिए raw bytes `file.content` में मिलते हैं।
* जिस skill का `resources` `"dynamic"` हो, उसमें digests नहीं होते, इसलिए जब तक आप `allow_dynamic=True` pass न करें, `read_file` `SkillVerificationError` raise करता है।
* जो bytes आपके पास पहले से हैं, जैसे कोई cached copy, उन्हें जाँचने के लिए `mcp.extensions.skills.client` का `verify_file(skill, path, content)` call करें।
* लगभग 1 MB से बड़ी files के लिए आपको **[transport](../client/transports.md)** पर `max_sse_event_size` बढ़ाना पड़ सकता है।

!!! warning "skills भरोसेमंद input नहीं हैं"
    digest मेल खाने से यह पता चलता है कि file वही है जो server ने बताई थी, यह नहीं कि वह सुरक्षित है।
    model को बताएँ कि skill किस server से आया है, और उसके scripts चलाने या उसके
    `allowed-tools` को मानने से पहले user से पूछें। host बनाने से पहले extension की
    [सुरक्षा से जुड़ी बातें](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)
    पढ़ लें।

## low-level Server पर {#on-the-low-level-server}

इसी extension को `apply_extensions` से **[low-level Server](low-level-server.md)** पर register करें:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

अगर server के अपने resource handlers हैं, तो वे उन resources को serve करते रहते हैं जो skill की files नहीं हैं।

## अलग-अलग users के लिए अलग-अलग skills {#different-skills-for-different-users}

ग्राहक और staff एक ही server इस्तेमाल करते हैं, लेकिन discount लगाने वाला skill सिर्फ़ staff को दिखना चाहिए।

`Skills(directory)` असल में `Skills(SkillCatalog(directory))` का छोटा रूप है। **catalog** skills के एक समूह और उनकी files को memory में रखता है।

हर request के लिए catalog चुनना हो, तो `get_catalog` के रूप में async function pass करें। इस server में **[Authorization](../run/authorization.md)** जोड़ने के बाद `staff` scope वाले callers को अतिरिक्त skills मिलते हैं:

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

caller सिर्फ़ उन्हीं skills को सूची में देख और पढ़ सकता है जो आपके लौटाए गए catalog में हैं। किसी caller को कोई भी skill न देना हो, तो खाली `SkillCatalog()` लौटाएँ।

`get_catalog` से आप बिना restart किए skills update भी कर सकते हैं: files बदलने पर नया catalog बनाएँ और वही लौटाएँ।

## अपने handlers लिखना {#writing-your-own-handlers}

अगर आपके skills memory में नहीं समाते, या उनका content हर बार पढ़ने पर generate होता है, तो `Skills(list_skills=..., get_skill=...)` से handlers pass करें। हर handler async function होता है, जो `(ctx, params)` लेता है और `mcp.extensions.skills.types` का `ListSkillsResult` या `GetSkillResult` लौटाता है।

* files को resources के रूप में खुद register करें। resource handler में भी access जाँचें, क्योंकि skill को सूची से बाहर रखना किसी को उसे पढ़ने से नहीं रोकता।
* हर entry `Skill(uri=..., frontmatter=..., resources=...)` से बनाएँ। `resources` में हर file दर्ज होती है, या content का कोई स्थिर digest न होने पर यह `"dynamic"` होता है।
* ज़रूरी है कि `get_skill` हर उस skill की entry लौटाए जिसे caller इस्तेमाल कर सकता है, भले ही `list_skills` उसे छोड़ देता हो।
* clients directories की सूची देख सकें, इसके लिए `read_directory=` भी pass करें। अगर यह disk से पढ़ता है, तो path `mcp.shared.path_security.safe_join` से बनाएँ।
* result पर `ttl_ms` set करें, ताकि clients उसे cache कर सकें। `cache_scope="public"` तभी इस्तेमाल करें जब result हर user के लिए एक जैसा हो।

## सारांश {#recap}

* `Skills(directory)` skills की directory को `MCPServer` या low-level `Server` पर serve करता है।
* `Skills(SkillDefinition(...))` Python में लिखा गया skill serve करता है।
* `Skills(get_catalog=...)` हर request के लिए skills चुनता है।
* `Skills(list_skills=..., get_skill=...)` से आप हर request का जवाब खुद दे सकते हैं।
* `client.extension(SkillsClientExtension)` server के skills की सूची देता है, और इसका `read_file` file को download और verify करता है।
