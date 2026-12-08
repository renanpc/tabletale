from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

Name = Annotated[str, Field(min_length=1, max_length=120)]
Version = Annotated[int, Field(ge=1)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("name", check_fields=False)
    @classmethod
    def meaningful_name(cls, value):
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError("A name is required.")
        return value


class ResponseDefaults(Input):
    language: Literal['en', 'pt-BR'] = 'en'
    max_words: Annotated[int, Field(ge=10, le=500)] = 55
    max_sentences: Annotated[int, Field(ge=1, le=12)] = 3
    temperature: Annotated[float, Field(ge=0, le=2)] = 0.65


class ResponseOverrides(Input):
    language: Literal['en', 'pt-BR'] | None = None
    max_words: Annotated[int, Field(ge=10, le=500)] | None = None
    max_sentences: Annotated[int, Field(ge=1, le=12)] | None = None
    temperature: Annotated[float, Field(ge=0, le=2)] | None = None


class CampaignCreate(Input):
    name: Name
    description: Annotated[str, Field(max_length=2000)] = ""
    language: Literal['en', 'pt-BR'] | None = None


class CampaignUpdate(CampaignCreate):
    expected_version: Version
    archived: bool = False


class CampaignDelete(Input):
    expected_version: Version
    confirm_name: Annotated[str, Field(min_length=1, max_length=120)]
    expected_etag: Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]


class CharacterFields(Input):
    name: Name
    description: Annotated[str, Field(max_length=2000)] = ""
    tags: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=20)] = []
    favorite: bool = False
    draft_profile: Annotated[str, Field(max_length=16000)] = ""
    response_overrides: ResponseOverrides = Field(default_factory=ResponseOverrides)

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, tags):
        return list(dict.fromkeys(tag.strip().casefold() for tag in tags if tag.strip()))


class CharacterCreate(Input):
    name: Name
    template_id: Annotated[str, Field(max_length=80)] = "blank"


class CharacterSave(CharacterFields):
    expected_version: Version


class ExpectedVersion(Input):
    expected_version: Version


class ArchiveChange(ExpectedVersion):
    archived: bool


class DuplicateCharacter(ExpectedVersion):
    name: Name


class PortraitUpload(ExpectedVersion):
    data_base64: Annotated[str, Field(min_length=1, max_length=2800000)]


class DefaultsSave(Input):
    expected_version: Version
    preferences: ResponseDefaults

