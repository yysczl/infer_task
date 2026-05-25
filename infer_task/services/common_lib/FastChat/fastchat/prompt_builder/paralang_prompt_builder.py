"""Paralang prompt builder for generating prompts from templates."""

import os
from typing import Dict, Type

from jinja2 import Environment, FileSystemLoader

from .templates import (ParalangPromptConfig, ParalangPromptConfigV20241113,
                        ParalangPromptConfigV20250227,
                        ParalangPromptConfigV20250521,
                        ParalangPromptConfigV20250717,
                        ParalangPromptConfigV20250901)

# Template registry - maps prompt_version to PromptConfig class
_TEMPLATE_REGISTRY: Dict[str, Type[ParalangPromptConfig]] = {
    "paralang_v20241113": ParalangPromptConfigV20241113,
    "paralang_v20250227": ParalangPromptConfigV20250227,
    "paralang_v20250521": ParalangPromptConfigV20250521,
    "paralang_v20250717": ParalangPromptConfigV20250717,
    "paralang_v20250901": ParalangPromptConfigV20250901,
}

class ParalangPromptBuilder:
    """Builder class for generating prompts using Jinja2 templates."""

    def __init__(self) -> None:
        """Initialize the prompt builder with template environment."""
        # Get the template directory relative to the current file's location
        current_dir = os.path.dirname(os.path.abspath(__file__))
        template_dir = os.path.abspath(
            os.path.join(current_dir, "data", "paralang_prompts_templates")
        )
        self._env = Environment(loader=FileSystemLoader(template_dir))

    def build_prompt(self, cfg: ParalangPromptConfig) -> str:
        """Build prompt from configuration using appropriate template.

        Args:
            cfg: Prompt configuration containing prompt version and data

        Returns:
            Rendered prompt string

        Raises:
            jinja2.TemplateNotFound: If template file doesn't exist
        """
        template_path = f"{cfg.builder}/{cfg.prompt_version}.j2"
        template = self._env.get_template(template_path)
        return template.render(cfg.get_prompt_data())

    def build_from_dict(self, **kwargs) -> str:
        """Build prompt from dictionary parameters.

        Args:
            **kwargs: Dictionary containing prompt_version and other config data

        Returns:
            Rendered prompt string

        Raises:
            ValueError: If prompt_version is not found in registry
            ValidationError: If config data is invalid
        """
        prompt_version = kwargs.get("prompt_version")
        if not prompt_version:
            raise ValueError("prompt_version is required")

        if prompt_version not in _TEMPLATE_REGISTRY:
            available_versions = ", ".join(_TEMPLATE_REGISTRY.keys())
            raise ValueError(
                f"Prompt version '{prompt_version}' not found. "
                f"Available versions: {available_versions}"
            )

        config_class = _TEMPLATE_REGISTRY[prompt_version]
        config = config_class.from_dict(kwargs)
        return self.build_prompt(config)
