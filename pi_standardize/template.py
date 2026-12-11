"""Load the master template and validate standardized chapters."""

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = ROOT / "template" / "master_template.yaml"
SCHEMA_PATH = ROOT / "template" / "chapter.schema.json"
REGISTER_PATH = ROOT / "template" / "authority_register.yaml"
GLOSSARY_PATH = ROOT / "template" / "glossary.yaml"
DOCUMENTS_PATH = ROOT / "template" / "document_register.yaml"


@dataclass
class Section:
    id: str
    heading: str
    required: bool
    guidance: str
    repeat: str | None = None
    generated: bool = False


@dataclass
class Template:
    part1: list[Section] = field(default_factory=list)
    division: list[Section] = field(default_factory=list)
    process_block: list[Section] = field(default_factory=list)


def load_template(path: Path = TEMPLATE_PATH) -> Template:
    """Read master_template.yaml into a Template."""
    data = yaml.safe_load(Path(path).read_text())
    return Template(**{key: [Section(**s) for s in data[key]] for key in ("part1", "division", "process_block")})


def load_register(path: Path = REGISTER_PATH) -> list[dict]:
    """Read the authority register."""
    return yaml.safe_load(Path(path).read_text())


def validate_chapter(chapter: dict, schema_path: Path = SCHEMA_PATH) -> list[str]:
    """Validate a chapter against the chapter JSON schema."""
    schema = json.loads(Path(schema_path).read_text())
    validator = Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in validator.iter_errors(chapter)]
