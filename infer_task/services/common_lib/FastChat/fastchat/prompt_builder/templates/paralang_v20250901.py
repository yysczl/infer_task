from typing import List, Dict
from pydantic import Field

from .paralang import ParalangPromptConfig


class ParalangPromptConfigV20250901(ParalangPromptConfig):
    """Concrete implementation for Paralang prompt configuration v20250901."""

    prompt_version: str = "paralang_v20250901"
    messages: List[Dict] = Field(description="Messages list")

    def get_prompt_data(self) -> dict:
        """Return data for template rendering."""
        current_message = self.messages[0]['content'] if self.messages else ""

        return {
            "builder": self.builder,
            "prompt_version": self.prompt_version,
            "current_message": current_message,
        }