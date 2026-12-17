# Skill lifecycle and trust

IMOS supports local skill installation, explicit trust, updates, removal, and dynamic registration in the gateway tool loop.

## Install and inspect

```powershell
imos skill install .\my_skill
imos skill list
```

An installed skill is **not trusted** and its Python handler is not imported or executed. A valid skill directory contains:

- `SKILL.md` — human-readable description
- `handler.py` — Python handler with a callable `run(inputs)` function and a JSON Schema object named `TOOL_SCHEMA`
- Optional `skill.json` — `name` and `version` metadata

## Trust and run

Review the complete handler and any modules it imports before trusting it:

```powershell
imos skill trust my_skill
```

The command asks for explicit confirmation. Trusted skill handlers execute as Python code inside the IMOS process and therefore have the process user's permissions. They are **not sandboxed**. Do not trust code you have not reviewed.

Trusted managed skills are content-hash checked before import. If the files change after trust, the skill is not loaded. Updating a skill revokes its previous trust and requires another review.

```powershell
imos skill update .\my_skill
imos skill untrust my_skill
imos skill remove my_skill
```

## Enable skills for the gateway agent

Skill tools are registered with the `skills` tool group and named `skill_<name>`. They are not enabled by the default coding profile. Add an explicit allow rule to your gateway configuration:

```json
{
  "tools": {
    "allow": ["group:skills"]
  }
}
```

The managed skill directory defaults to `~/.connectai/skills`. Set `IMOS_SKILLS_DIR` to use another directory.

## Installation limits

The local installer rejects symlinks, credential-like files, invalid Python syntax, more than 200 files, and skill folders larger than 10 MiB. It ignores `.git`, `__pycache__`, and `.pyc` files during installation. The installer does not fetch arbitrary remote repositories.

## Remaining limitations

This is a local skill lifecycle, not a hosted marketplace. A signed remote registry, version resolution, dependency isolation, static security scanning, and an OS-level sandbox remain future work.
