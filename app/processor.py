import logging

from pathlib import PurePosixPath

from ruamel.yaml.error import YAMLError

from app import settings
from app.defaults import (
    apply_defaults,
    dump_yaml,
    load_yaml,
)

from app.jsonnet_converter import convert_jsonnet

from app.models import (
    ConfigFile,
    ConfigRequest,
    ConfigResponse,
)

from app.settings import Settings


logger = logging.getLogger(__name__)


class ConfigurationError(ValueError):
    pass


class ConfigurationForbidden(ConfigurationError):
    pass


def validate_workflow(workflow: dict) -> None:
    if not isinstance(workflow, dict):
        raise ConfigurationError(
            "Workflow must be a YAML mapping"
        )

    drone_fields = {
        "kind",
        "type",
        "trigger",
        "pipeline",
    }

    if drone_fields.intersection(workflow):
        raise ConfigurationError(
            "Unsupported Drone pipeline fields; "
            "use Woodpecker workflow syntax"
        )

    steps = workflow.get("steps")

    if not isinstance(steps, (list, dict)) or not steps:
        raise ConfigurationError(
            "Workflow requires non-empty steps"
        )

    if isinstance(steps, dict):
        entries = steps.items()

    else:
        entries = [
            (
                step.get("name")
                if isinstance(step, dict)
                else None,
                step,
            )
            for step in steps
        ]

    names = set()

    for name, step in entries:

        if not isinstance(step, dict):
            raise ConfigurationError(
                "Each step must be a mapping"
            )

        if not isinstance(name, str) or not name.strip():
            raise ConfigurationError(
                "Each step requires a name"
            )

        if name in names:
            raise ConfigurationError(
                "Duplicate step name"
            )

        names.add(name)

        image = step.get("image")

        if not isinstance(image, str) or not image.strip():
            raise ConfigurationError(
                "Each step requires an image"
            )

        if "commands" in step and "settings" in step:
            raise ConfigurationError(
                "Commands and plugin settings "
                "cannot coexist in a step"
            )


def jsonnet_allowed(request: ConfigRequest) -> bool:
    default_branch = request.repo.default_branch

    if not default_branch:
        return False

    return (
        request.pipeline.event in {"push", "manual"}
        and request.pipeline.branch == default_branch
        and request.pipeline.ref == f"refs/heads/{default_branch}"
    )


def output_filename(name: str) -> str:
    path = PurePosixPath(name)

    if path.name == ".drone.jsonnet":
        return str(
            path.with_name("ci.yaml")
        )

    return str(
        path.with_suffix(".yaml")
    )


def process_configuration(
    request: ConfigRequest,
    settings: Settings,
    defaults: dict,
) -> ConfigResponse | None:

    repo_name = request.repo.full_name

    files = request.configuration or []

    if repo_name not in settings.allowed_repos:

        if any(
            file.name.endswith(".jsonnet")
            for file in files
        ):
            logger.warning(
                "Jsonnet repository not allowlisted: %r",
                repo_name,
            )

            raise ConfigurationForbidden(
                "Repository is not authorized for Jsonnet conversion"
            )

        logger.info(
            "Passthrough: repository=%r not allowlisted",
            repo_name,
        )

        return None

    jsonnet_count = sum(
        file.name.endswith(".jsonnet")
        for file in files
    )

    if jsonnet_count > 2:
        raise ConfigurationError(
            "Too many Jsonnet files in one request"
        )

    if jsonnet_count and not jsonnet_allowed(request):
        raise ConfigurationForbidden(
            "Jsonnet requires a trusted default-branch event"
        )

    output_files = []

    output_names = set()

    workflow_names = set()

    any_changed = False

    for file in files:

        filename = file.name

        is_jsonnet = filename.endswith(".jsonnet")

        if is_jsonnet:
            workflow = convert_jsonnet(
                filename,
                file.data,
                settings.jsonnet_timeout_seconds,
            )

            filename = output_filename(filename)

        elif filename.endswith((".yaml", ".yml")):

            try:
                workflow = load_yaml(file.data)

            except YAMLError:
                raise ConfigurationError(
                    "Invalid YAML configuration"
                ) from None

        else:
            raise ConfigurationError(
                "Unsupported configuration file extension"
            )

        validate_workflow(workflow)

        defaults_changed = apply_defaults(
            workflow,
            defaults,
        )

        changed = is_jsonnet or defaults_changed

        workflow_name = PurePosixPath(filename).stem

        if (
            filename in output_names
            or workflow_name in workflow_names
        ):
            raise ConfigurationError(
                "Duplicate output workflow name"
            )

        output_names.add(filename)

        workflow_names.add(workflow_name)

        if changed:

            yaml_content = dump_yaml(workflow)

            output_files.append(
                ConfigFile(
                    name=filename,
                    data=yaml_content,
                )
            )

            any_changed = True

            logger.info(
                "Modified repository=%r file=%r "
                "converted=%s defaults_changed=%s",
                repo_name,
                filename,
                is_jsonnet,
                defaults_changed,
            )

        else:
            output_files.append(file)

    if not any_changed:
        logger.info(
            "Passthrough: repository=%r unchanged",
            repo_name,
        )

        return None

    return ConfigResponse(
        configs=output_files,
    )