import re

from pathlib import PurePosixPath
from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)



class Repo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None

    owner: str = Field(
        min_length=1,
        validation_alias=AliasChoices(
            "owner",
            "namespace",
        ),
    )

    name: str = Field(min_length=1)

    default_branch: str = ""

    private: bool = False

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    namespace: str
    name: str
    default_branch: str = ""
    private: bool = False

    @property
    def full_name(self) -> str:
        return f"{self.namespace}/{self.name}"


class Pipeline(BaseModel):
    model_config = ConfigDict(extra="ignore")

    number: int = 0
    branch: str = ""
    event: str
    commit: str = ""
    ref: str = ""


class ConfigFile(BaseModel):
    name: str = Field(min_length=1, max_length=512)

    data: str = Field(max_length=1048576)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        path = PurePosixPath(value)

        if not re.fullmatch(
            r"[A-Za-z0-9_./-]+",
            value,
        ):
            raise ValueError("Invalid configuration filename")

        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Invalid configuration path")

        if path.name in ("", ".", ".."):
            raise ValueError("Missing configuration filename")

        return value


class ConfigRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    repo: Repo
    pipeline: Pipeline
    restart: bool = False

    configuration: list[ConfigFile] | None = Field(
        default=None,
        max_length=32,
    )

    netrc: dict | None = None


class ConfigResponse(BaseModel):
    configs: list[ConfigFile]