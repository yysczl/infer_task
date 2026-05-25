from pydantic import Field, field_validator

from .paralang import ParalangPromptConfig


class ParalangPromptConfigV20250521(ParalangPromptConfig):
    """Concrete implementation for Paralang prompt configuration v20250521."""

    prompt_version: str = "paralang_v20250521"
    character: str = Field(description="Character name")
    user: str = Field(description="User name")
    sex: str = Field(description="Character gender")
    brief: str = Field(description="Character brief description")
    background: str = Field(description="Character background")
    first_dialogue: str = Field(description="Story opening/first dialogue")
    history_dialogue: str = Field(description="Historical dialogue content")
    current_dialogue: str = Field(description="Current dialogue to process")

    @field_validator("sex")
    @classmethod
    def validate_sex(cls, v: str) -> str:
        """Validate sex field."""
        if not v or not v.strip():
            raise ValueError("Sex cannot be empty")
        return v.strip()

    def get_prompt_data(self) -> dict:
        """Return data for template rendering."""
        return {
            "builder": self.builder,
            "prompt_version": self.prompt_version,
            "character": self.character,
            "user": self.user,
            "sex": self.sex,
            "brief": self.brief,
            "background": self.background,
            "first_dialogue": self.first_dialogue,
            "history_dialogue": self.history_dialogue,
            "current_dialogue": self.current_dialogue,
        }