# requirements: promptify, jinja2, pydantic, (optional) instructor
import os
from abc import ABC, abstractmethod
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class ParalangPromptConfig(BaseModel, ABC):
    """Abstract base class for prompt configurations."""

    builder: Literal["chat"] = Field(
        description="Builder type, currently only 'chat' is supported",
        default="chat"
    )
    prompt_version: str = Field(
        description="Prompt version, e.g. 'paralang_v20241113'"
    )

    @field_validator("prompt_version")
    @classmethod
    def validate_prompt_version(cls, v: str) -> str:
        """Validate prompt version format."""
        if not v or not v.strip():
            raise ValueError("Prompt version cannot be empty")
        return v.strip()

    @classmethod
    def from_dict(cls, data: dict) -> "ParalangPromptConfig":
        """Create instance from dictionary. Must be implemented by subclasses."""
        return cls.model_validate(data)

    @abstractmethod
    def get_prompt_data(self) -> dict:
        """Return data for template rendering."""
        pass

