# Skills

A **skill** is a folder of instructions that teaches an agent how to do one job. The agent sees its name and description up front, and reads the rest only when it needs it.

The [Skills extension](https://modelcontextprotocol.io/extensions/skills/overview) lets your server ship skills next to the tools they describe.

!!! warning
    The Skills API is **provisional** and may change in a 2.x minor release. The extension is in
    [Beta](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle), so its
    specification can still make breaking changes.

Install the `skills` extra, which adds a YAML parser:

```bash
uv add "mcp[cli,skills]"
```

## Serving a skill

Give each skill a folder:

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` follows the [Agent Skills](https://agentskills.io/) format. It opens with a `name`, which must match the folder, and a `description`:

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

Then point `Skills` at the directory:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* Every folder with a `SKILL.md` is a skill, at any depth. For several directories, write `Skills(first, second)`.
* Every file in it becomes a resource, such as `skill://refunds/references/policy.md`. Hidden files like `.env` are left out, and symlinks are refused by default.
* The files are read once, at startup. Restart the server to pick up an edit.

An invalid skill stops the server from starting, and tells you what to fix:

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its folder
```

## Listing a server's skills

Start the server:

```console
uv run mcp run server.py --transport streamable-http
```

The client has a `Skills` extension of its own. Register it, and `client.extension(Skills)` gives you its methods:

```python title="client.py" hl_lines="8-10"
--8<-- "docs_src/skills/tutorial001_client.py"
```

```text
refunds: Decide whether a returned book gets a refund.
```

* `list_skills()` fetches every page. Each `Skill` is an **entry**: the skill's frontmatter, plus the size and SHA-256 digest of each file. No file is downloaded.
* `get_skill(uri)` fetches one entry by the URI of its `SKILL.md`, even if the server doesn't list it.
* `read_directory(uri)` lists a folder, such as `skill://refunds/references`, on servers that support it.

All three raise `ValueError` if the server's answer breaks the extension's rules.

## Reading a skill's files

Read a file with `client.read_resource(uri)`, like any other resource. That doesn't verify it. Before you use the file, check that the entry lists it, that its size and digest match, and that the frontmatter in `SKILL.md` is the same as the entry's.

!!! warning "Skills are untrusted input"
    A matching digest shows that a file is the one the server described, not that it is safe. Tell
    the model which server a skill came from, and ask the user before you run its scripts or honour
    its `allowed-tools`. Read the extension's
    [security considerations](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)
    before you build a host.

## Skills that aren't on disk

Pass a dictionary of paths and their contents, in place of a directory or next to one:

```python title="server.py" hl_lines="14-18"
--8<-- "docs_src/skills/tutorial002.py"
```

## On the low-level Server

`Skills(directory)` is short for `Skills(SkillCatalog(directory))`. The **catalog** does the loading, and you can wire it into the **[low-level Server](low-level-server.md)** yourself:

```python title="server.py" hl_lines="11-12 15-18"
--8<-- "docs_src/skills/tutorial003.py"
```

The two resource handlers serve the files. The last four lines advertise the extension and register its methods.

If you have other resources, keep your own handlers, and call `catalog.read_resource(ctx, params)` when `params.uri in catalog.resources`.

## Different skills for different users

To decide on each request, give `Skills` two handlers. Once you add **[Authorization](../run/authorization.md)** to this server, callers with the `staff` scope get extra skills:

```python title="server.py" hl_lines="14-16 27 30-35"
--8<-- "docs_src/skills/tutorial004.py"
```

With handlers, you serve the files too. Give them the same check, because leaving a skill out of the listing doesn't stop anyone from reading it.

Handlers don't have to use a catalog. If you write them from scratch:

* Build each entry with `Skill(uri=..., frontmatter=..., resources=...)`. `resources` lists every file, or is `"dynamic"` when the content has no stable digest.
* `get_skill` must answer for every skill the caller can use, even one that `list_skills` leaves out.
* Pass `read_directory=` as well to let clients list folders. If it reads from disk, build the path with `mcp.shared.path_security.safe_join`.
* Set `ttl_ms` on a result to let clients cache it. Use `cache_scope="public"` only when it is the same for every user.

## Recap

* `Skills(directory)` serves a folder of skills.
* `SkillCatalog` is the piece underneath. Use it on a low-level `Server`, or in your own handlers.
* `Skills(list_skills=..., get_skill=...)` lets you answer each request yourself.
* `client.extension(Skills)` lists a server's skills.
