# Skills

A **skill** is a directory of instructions that teaches an agent how to do one job. The agent sees its name and description up front, and reads the rest only when it needs it.

The [Skills extension](https://modelcontextprotocol.io/extensions/skills/overview) lets your server ship skills next to the tools they describe.

!!! warning
    The Skills API is **provisional** and may change in a 2.x minor release. The extension is in
    [Beta](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle), so its
    specification can still make breaking changes.

Install the `skills` extra, which adds a YAML parser:

```bash
uv add "mcp[cli,skills]"
```

If a **[host launches your server](../get-started/real-host.md)**, the server runs outside your project's environment, so add `--with pyyaml` to the `uv run` or `mcp install` command.

## Serving a skill

Your bookshop server has tools to look up an order and request a refund. The agent also needs your returns policy and the steps to follow, which are too long for a tool description. Put them in a skill, in its own directory:

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` follows the [Agent Skills](https://agentskills.io/) format. Its YAML **frontmatter** has a `name`, which must match the directory name, and a `description`:

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

Write your returns policy in `references/policy.md`, then pass the `skills/` directory to `Skills`:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* Every directory with a `SKILL.md` is a skill, at any depth. To load skills from more than one path, write `Skills(first, second)`.
* Every file in a skill becomes a resource, such as `skill://refunds/references/policy.md`. Hidden files like `.env` are left out, and a symlink raises `ValueError` by default.
* The files are read once, at startup. Restart the server to pick up an edit.

An invalid skill stops the server from starting, and the error tells you what to fix:

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Writing a skill in Python

To build a skill from your code or data, create a `SkillDefinition` and pass it to `Skills`. The SDK writes the `SKILL.md`, with `instructions` as its body.

This skill tells the agent how to write your stock import file. Generating the file's JSON Schema from your `Book` class keeps the two in sync:

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files` maps each supporting file's path to its text or bytes.
* To set other frontmatter fields, pass `frontmatter={"license": "MIT"}` to `SkillDefinition`.
* To serve a directory and a list of definitions together, write `Skills(directory, *definitions)`.
* If you already have the text of a `SKILL.md`, pass a dictionary instead: `Skills({"refunds/SKILL.md": text})`.

## Using skills in your agent

If you're building the agent, you need to tell the model which skills exist, and give it a tool that reads them.

### Listing skills in the system prompt

Register the `SkillsClientExtension` extension, and put each skill's description in your system prompt:

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

Start the server from **[Serving a skill](#serving-a-skill)** with `uv run mcp run server.py --transport streamable-http`, then run `client.py`:

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)` has three methods for finding skills and their files:

* `list_skills()` fetches every page, leaving out invalid skills. Each `Skill` is an **entry**: the skill's frontmatter, plus the size and SHA-256 digest of each file. No file is downloaded.
* `get_skill(uri)` fetches one entry by the URI of its `SKILL.md`, even if the server doesn't list it.
* `read_directory(uri)` lists a directory, such as `skill://refunds/references`, on servers that support it.

All three raise `ValueError` if the response is malformed or the server doesn't support Skills. To check for Skills support, use `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})`.

### Letting the model read a skill

Write the `read_skill` tool with the extension's `read_file` method:

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

Inside the `async with` block in `client.py`, create `SkillReader(client)` and give its `read_skill` method to your model as a tool. When a customer asks for a refund, the model calls `read_skill` for the instructions, then again for `references/policy.md`.

`read_file` **verifies** each file before returning it. It checks that the entry lists the file, and compares the file's size and digest with the entry. For `SKILL.md`, it compares the frontmatter too. If a check fails, you get a `SkillVerificationError`.

A skill can change on the server, so `read_skill` fetches the current entry each time the model reads `SKILL.md`, and checks the other files against that entry. If your users approve skills, ask them again when `skill.resources` changes.

* `file.content` has the raw bytes, for files such as images.
* A skill whose `resources` is `"dynamic"` has no digests, so `read_file` raises `SkillVerificationError` unless you pass `allow_dynamic=True`.
* To check bytes you already have, such as a cached copy, call `verify_file(skill, path, content)` from `mcp.extensions.skills.client`.
* For files over about 1 MB, you may need to raise `max_sse_event_size` on the **[transport](../client/transports.md)**.

!!! warning "Skills are untrusted input"
    A matching digest shows that a file is the one the server described, not that it is safe. Tell
    the model which server a skill came from, and ask the user before you run its scripts or honour
    its `allowed-tools`. Read the extension's
    [security considerations](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)
    before you build a host.

## On the low-level Server

Register the same extension on a **[low-level Server](low-level-server.md)** with `apply_extensions`:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

If the server has its own resource handlers, they still serve the resources that aren't skill files.

## Different skills for different users

Customers and staff use the same server, but only staff should see the skill for applying discounts.

`Skills(directory)` is short for `Skills(SkillCatalog(directory))`. A **catalog** holds a set of skills and their files in memory.

To choose a catalog for each request, pass an async function as `get_catalog`. Once you add **[Authorization](../run/authorization.md)** to this server, callers with the `staff` scope get extra skills:

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

A caller can list and read only the skills in the catalog you return. To give a caller no skills, return an empty `SkillCatalog()`.

You can also use `get_catalog` to update skills without a restart: build a new catalog when the files change, and return the new one.

## Writing your own handlers

If your skills don't fit in memory, or their content is generated on each read, pass handlers with `Skills(list_skills=..., get_skill=...)`. Each is an async function that takes `(ctx, params)` and returns a `ListSkillsResult` or `GetSkillResult` from `mcp.extensions.skills.types`.

* Register the files as resources yourself. Check access in the resource handler too, because leaving a skill out of the listing doesn't stop anyone from reading it.
* Build each entry with `Skill(uri=..., frontmatter=..., resources=...)`. `resources` lists every file, or is `"dynamic"` when the content has no stable digest.
* `get_skill` must return an entry for every skill the caller can use, even one that `list_skills` leaves out.
* Pass `read_directory=` as well to let clients list directories. If it reads from disk, build the path with `mcp.shared.path_security.safe_join`.
* Set `ttl_ms` on a result to let clients cache it. Use `cache_scope="public"` only when it is the same for every user.

## Recap

* `Skills(directory)` serves a directory of skills, on `MCPServer` or a low-level `Server`.
* `Skills(SkillDefinition(...))` serves a skill written in Python.
* `Skills(get_catalog=...)` chooses the skills for each request.
* `Skills(list_skills=..., get_skill=...)` lets you answer each request yourself.
* `client.extension(SkillsClientExtension)` lists a server's skills, and its `read_file` downloads and verifies a file.
