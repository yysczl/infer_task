from typing import List, Dict
from pydantic import Field

from .paralang import ParalangPromptConfig


class ParalangPromptConfigV20250227(ParalangPromptConfig):
    """Concrete implementation for Paralang prompt configuration v20250227."""

    prompt_version: str = "paralang_v20250227"
    scene_name: str = Field(description="Name of the character in the conversation")
    user_name: str = Field(description="Name of the user in the conversation", default="User")
    system_role: str = Field(description="Character's role setting and brief")
    brief: str = Field(description="Character's role setting and brief")
    messages: List[Dict] = Field(description="Messages list")

    def get_prompt_data(self) -> dict:
        """Return data for template rendering."""

        role_setting = self.system_role + self.brief
        length = len(role_setting)
        # 此处截取有问题，线上维持原样
        if length > 500:
            role_setting = role_setting[length - 500:]
        current_message = self.messages[0]['content'] if self.messages else ""

        return {
            "builder": self.builder,
            "prompt_version": self.prompt_version,
            "scene_name": self.scene_name,
            "user_name": self.user_name,
            "role_setting": role_setting,
            "current_message": current_message,
        }