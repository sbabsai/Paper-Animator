import re
import yaml

from tests.helpers import PROJECT_ROOT


def test_skill_markdown_follows_agent_skills_spec():
    skill_dir = PROJECT_ROOT / "skills" / "paper-animator"
    skill_md = skill_dir / "SKILL.md"
    assert skill_md.is_file(), "skills/paper-animator/SKILL.md must exist"

    content = skill_md.read_text(encoding="utf-8")
    assert content.startswith("---\n"), "SKILL.md must begin with YAML frontmatter"

    parts = content.split("---\n", 2)
    assert len(parts) == 3, "SKILL.md frontmatter must be properly closed"

    frontmatter = yaml.safe_load(parts[1])
    body = parts[2].strip()

    assert isinstance(frontmatter, dict)
    assert frontmatter.get("name") == skill_dir.name
    assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", frontmatter["name"])
    assert 1 <= len(frontmatter["name"]) <= 64

    description = frontmatter.get("description", "")
    assert isinstance(description, str) and 1 <= len(description) <= 1024

    assert len(body) > 100
    for cmd in ("paper-animator search", "paper-animator preview", "paper-animator render"):
        assert cmd in body
