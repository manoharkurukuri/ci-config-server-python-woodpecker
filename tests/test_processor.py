from pathlib import Path

import pytest

from app.defaults import (
    load_defaults,
    load_yaml,
    merge_missing,
)

from app.models import ConfigRequest

from app.processor import (
    ConfigurationForbidden,
    process_configuration,
)

from app.settings import Settings


@pytest.fixture
def settings():
    return Settings(
        public_key_file=Path("unused.pem"),
        defaults_file=Path("config/defaults.yaml"),
        allowed_repos=frozenset(
            {"manoharkurukuri/woodpecker-demo"}
        ),
    )


@pytest.fixture
def defaults(settings):
    return load_defaults(settings.defaults_file)


def make_request(
    files,
    repo="woodpecker-demo",
    event="push",
):

    return ConfigRequest.model_validate(
        {
            "repo": {
                "namespace": "manoharkurukuri",
                "name": repo,
                "default_branch": "main",
            },
            "pipeline": {
                "event": event,
                "branch": "main",
                "ref": "refs/heads/main",
            },
            "configuration": files,
        }
    )


def test_merge_missing():

    target = {
        "pull": True,
        "environment": {
            "APP_ENV": "dev",
        },
    }

    defaults = {
        "pull": False,
        "environment": {
            "CI_CONFIG_SERVER": "enabled",
        },
    }

    changed = merge_missing(target, defaults)

    assert changed is True

    assert target["pull"] is True

    assert target["environment"] == {
        "APP_ENV": "dev",
        "CI_CONFIG_SERVER": "enabled",
    }


def test_yaml_defaults(settings, defaults):

    request = make_request(
        [
            {
                "name": "ci.yaml",
                "data": """
steps:
  - name: test
    image: alpine
    commands:
      - echo hello
""",
            }
        ]
    )

    result = process_configuration(
        request,
        settings,
        defaults,
    )

    assert result is not None

    workflow = load_yaml(
        result.configs[0].data
    )

    step = workflow["steps"][0]

    assert step["pull"] is False

    assert (
        step["environment"]["CI_CONFIG_SERVER"]
        == "enabled"
    )


def test_passthrough(settings, defaults):

    request = make_request(
        [
            {
                "name": "ci.yaml",
                "data": """
steps:
  - name: test
    image: alpine
    pull: true
    environment:
      CI_CONFIG_SERVER: custom
    commands:
      - echo hello
""",
            }
        ]
    )

    result = process_configuration(
        request,
        settings,
        defaults,
    )

    assert result is None


def test_jsonnet_conversion(settings, defaults):

    request = make_request(
        [
            {
                "name": ".drone.jsonnet",
                "data": """
local image = 'alpine:3.22';
{
  steps: [
    {
      name: 'test',
      image: image,
      commands: ['echo hello'],
    },
  ],
}
""",
            }
        ]
    )

    result = process_configuration(
        request,
        settings,
        defaults,
    )

    assert result is not None

    assert result.configs[0].name == "ci.yaml"

    workflow = load_yaml(
        result.configs[0].data
    )

    assert workflow["steps"][0]["image"] == "alpine:3.22"


def test_empty_configuration(settings, defaults):

    request = make_request([])

    assert process_configuration(
        request,
        settings,
        defaults,
    ) is None


def test_other_repository(settings, defaults):

    request = make_request(
        [
            {
                "name": "ci.yaml",
                "data": "invalid configuration",
            }
        ],
        repo="another-repository",
    )

    assert process_configuration(
        request,
        settings,
        defaults,
    ) is None


def test_jsonnet_pull_request_rejected(
    settings,
    defaults,
):

    request = make_request(
        [
            {
                "name": ".drone.jsonnet",
                "data": "{}",
            }
        ],
        event="pull_request",
    )

    with pytest.raises(ConfigurationForbidden):

        process_configuration(
            request,
            settings,
            defaults,
        )


def test_jsonnet_import_blocked(
    settings,
    defaults,
):

    request = make_request(
        [
            {
                "name": ".drone.jsonnet",
                "data": "importstr '/etc/passwd'",
            }
        ]
    )

    with pytest.raises(ValueError):

        process_configuration(
            request,
            settings,
            defaults,
        )