from copy import deepcopy
from io import StringIO
from pathlib import Path

from ruamel.yaml import YAML


def yaml_parser() -> YAML:
    parser = YAML(
        typ="safe",
        pure=True,
    )

    parser.allow_duplicate_keys = False

    parser.default_flow_style = False

    parser.sort_base_mapping_type_on_output = False

    parser.max_depth = 40

    return parser


def load_yaml(content: str):
    return yaml_parser().load(content)


def dump_yaml(data: dict) -> str:
    output = StringIO()

    yaml_parser().dump(data, output)

    return output.getvalue()


def load_defaults(path: Path) -> dict:
    defaults = load_yaml(
        path.read_text(encoding="utf-8")
    )

    if not isinstance(defaults, dict):
        raise ValueError("Defaults must be a YAML mapping")

    allowed_keys = {
        "step_defaults",
        "command_step_defaults",
    }

    if set(defaults) - allowed_keys:
        raise ValueError("Unknown defaults section")

    for section in allowed_keys:
        if not isinstance(defaults.get(section, {}), dict):
            raise ValueError(
                f"Invalid defaults section: {section}"
            )

    return defaults


def merge_missing(
    target: dict,
    defaults: dict,
) -> bool:
    changed = False

    for key, default_value in defaults.items():

        if key not in target:
            target[key] = deepcopy(default_value)
            changed = True

        elif (
            isinstance(target[key], dict)
            and isinstance(default_value, dict)
        ):
            nested_changed = merge_missing(
                target[key],
                default_value,
            )

            changed = changed or nested_changed

    return changed


def apply_defaults(
    workflow: dict,
    defaults: dict,
) -> bool:
    steps = workflow["steps"]

    if isinstance(steps, dict):
        steps = list(steps.values())

    changed = False

    for step in steps:

        step_changed = merge_missing(
            step,
            defaults.get("step_defaults", {}),
        )

        changed = changed or step_changed

        if "commands" in step:
            command_changed = merge_missing(
                step,
                defaults.get(
                    "command_step_defaults",
                    {},
                ),
            )

            changed = changed or command_changed

    return changed