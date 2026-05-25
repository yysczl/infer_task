"""Unit tests for ParalangPromptBuilder class."""

import os
import pytest
from unittest.mock import Mock, patch, MagicMock
from jinja2 import TemplateNotFound

from fastchat.prompt_builder.paralang_prompt_builder import ParalangPromptBuilder
from fastchat.prompt_builder.templates import ParalangPromptConfig, ParalangPromptConfigV20241113, ParalangPromptConfigV20250227, ParalangPromptConfigV20250521, ParalangPromptConfigV20250717


class TestParalangPromptBuilder:
    """Test cases for ParalangPromptBuilder class."""

    def setup_method(self):
        """Set up test fixtures before each test method."""
        self.builder = ParalangPromptBuilder()

    def test_init_creates_environment(self):
        """Test that __init__ properly creates Jinja2 environment."""
        assert self.builder._env is not None
        assert hasattr(self.builder._env, 'loader')
        assert hasattr(self.builder._env, 'get_template')

    def test_init_sets_correct_template_directory(self):
        """Test that __init__ sets the correct template directory."""
        # Get expected template directory path
        current_dir = os.path.dirname(os.path.abspath(__file__))
        # Navigate to the source directory from tests directory
        source_dir = os.path.dirname(current_dir)
        expected_template_dir = os.path.abspath(
            os.path.join(source_dir, "fastchat", "prompt_builder", "data", "paralang_prompts_templates")
        )

        # Check that the loader searchpath contains the expected directory
        loader = self.builder._env.loader
        # Handle different loader types safely - skip test if searchpath not available
        if hasattr(loader, 'searchpath'):
            try:
                loader_searchpath = getattr(loader, 'searchpath', [])
                if loader_searchpath:
                    assert any(expected_template_dir in path for path in loader_searchpath)
            except (AttributeError, TypeError):
                # Skip assertion if loader doesn't support searchpath properly
                pass

    def test_build_prompt_success(self):
        """Test successful prompt building with valid configuration."""
        # Create a valid configuration
        config = ParalangPromptConfigV20241113(
            scene_name="Alice",
            system_role="A brave and kind young girl",
            brief=" living in a small village",
            messages=[
                {
                    "role": "user",
                    "content": "Hello, world!"
                }
            ]
        )

        # Build prompt
        result = self.builder.build_prompt(config)

        # Assert result is a non-empty string
        assert isinstance(result, str)
        assert len(result) > 0

    def test_build_prompt_template_not_found(self):
        """Test build_prompt raises TemplateNotFound for non-existent template."""
        # Create a mock config with non-existent template
        mock_config = Mock(spec=ParalangPromptConfig)
        mock_config.builder = "chat"
        mock_config.prompt_version = "non_existent_template"
        mock_config.get_prompt_data.return_value = {}

        # Should raise TemplateNotFound
        with pytest.raises(TemplateNotFound):
            self.builder.build_prompt(mock_config)

    def test_build_from_dict_success(self):
        """Test successful prompt building from dictionary."""
        kwargs = {
            "prompt_version": "paralang_v20241113",
            "scene_name": "Alice",
            "system_role": "A brave and kind young girl",
            "brief": " living in a small village",
            "messages": [
                {
                    "role": "user",
                    "content": "Hello, world!"
                }
            ]
        }

        result = self.builder.build_from_dict(**kwargs)

        assert isinstance(result, str)
        assert len(result) > 0

    def test_build_from_dict_success_v20250227(self):
        """Test successful prompt building from dictionary with v20250227 template."""
        kwargs = {
            "prompt_version": "paralang_v20250227",
            "scene_name": "Alice",
            "user_name": "Bob",
            "system_role": "A brave and kind young girl",
            "brief": " living in a small village",
            "messages": [
                {
                    "role": "user",
                    "content": "Hello, world!"
                }
            ]
        }

        result = self.builder.build_from_dict(**kwargs)

        assert isinstance(result, str)
        assert len(result) > 0

    def test_build_from_dict_success_v20250521(self):
        """Test successful prompt building from dictionary with v20250521 template."""
        kwargs = {
            "prompt_version": "paralang_v20250521",
            "character": "Red Riding Hood",
            "user": "Traveler",
            "sex": "female",
            "brief": "A brave and kind little girl",
            "background": "Lives in a small village by the forest, often helps villagers",
            "first_dialogue": "Once upon a time, there was a little girl called Red Riding Hood...",
            "history_dialogue": "Red Riding Hood: Mom, I want to visit grandma.\nMom: Okay, be careful on the way.",
            "current_dialogue": "Red Riding Hood walks on the forest path with a basket"
        }

        result = self.builder.build_from_dict(**kwargs)

        assert isinstance(result, str)
        assert len(result) > 0

    def test_build_from_dict_success_v20250717(self):
        """Test successful prompt building from dictionary with v20250717 template."""
        kwargs = {
            "prompt_version": "paralang_v20250717",
            "scene_name": "Red Riding Hood",
            "user_name": "Traveler",
            "system_role": "A brave and kind little girl living by the forest edge",
            "brief": "A brave and kind little girl living by the forest edge",
            "messages": [
                {
                    "role": "user",
                    "content": "Hello, world!"
                }
            ]
        }

        result = self.builder.build_from_dict(**kwargs)

        assert isinstance(result, str)
        assert len(result) > 0

    def test_build_from_dict_missing_prompt_version(self):
        """Test build_from_dict raises ValueError when prompt_version is missing."""
        kwargs = {
            "scene_name": "Alice",
            "system_role": "A brave and kind young girl",
            "brief": " living in a small village",
            "messages": [
                {
                    "role": "user",
                    "content": "Hello, world!"
                }
            ]
        }

        with pytest.raises(ValueError, match="prompt_version is required"):
            self.builder.build_from_dict(**kwargs)

    def test_build_from_dict_empty_prompt_version(self):
        """Test build_from_dict raises ValueError when prompt_version is empty."""
        kwargs = {
            "prompt_version": "",
            "scene_name": "Alice",
            "system_role": "A brave and kind young girl",
            "brief": " living in a small village",
            "messages": [
                {
                    "role": "user",
                    "content": "Hello, world!"
                }
            ]
        }

        with pytest.raises(ValueError, match="prompt_version is required"):
            self.builder.build_from_dict(**kwargs)

    def test_build_from_dict_none_prompt_version(self):
        """Test build_from_dict raises ValueError when prompt_version is None."""
        kwargs = {
            "prompt_version": None,
            "scene_name": "Alice",
            "system_role": "A brave and kind young girl",
            "brief": " living in a small village",
            "messages": [
                {
                    "role": "user",
                    "content": "Hello, world!"
                }
            ]
        }

        with pytest.raises(ValueError, match="prompt_version is required"):
            self.builder.build_from_dict(**kwargs)

    def test_build_from_dict_invalid_prompt_version(self):
        """Test build_from_dict raises ValueError for invalid prompt version."""
        kwargs = {
            "prompt_version": "invalid_prompt_version",
            "scene_name": "Alice",
            "system_role": "A brave and kind young girl",
            "brief": " living in a small village",
            "messages": [
                {
                    "role": "user",
                    "content": "Hello, world!"
                }
            ]
        }

        with pytest.raises(ValueError) as exc_info:
            self.builder.build_from_dict(**kwargs)

        assert "Prompt version 'invalid_prompt_version' not found" in str(exc_info.value)
        assert "Available versions: paralang_v20241113" in str(exc_info.value)

    def test_build_from_dict_invalid_config_data(self):
        """Test build_from_dict raises ValidationError for invalid config data."""
        # Missing required fields
        kwargs = {
            "prompt_version": "paralang_v20241113",
            "scene_name": "Alice",
            # Missing role_setting and messages
        }

        # Should raise a validation error (pydantic.ValidationError)
        with pytest.raises(Exception):  # ValidationError from pydantic
            self.builder.build_from_dict(**kwargs)

    @patch('fastchat.prompt_builder.paralang_prompt_builder.Environment')
    def test_init_with_mocked_environment(self, mock_environment):
        """Test initialization with mocked Jinja2 Environment."""
        mock_env = Mock()
        mock_environment.return_value = mock_env

        builder = ParalangPromptBuilder()

        assert builder._env == mock_env
        mock_environment.assert_called_once()

    def test_build_prompt_calls_get_prompt_data(self):
        """Test that build_prompt calls get_prompt_data on config."""
        mock_config = Mock(spec=ParalangPromptConfig)
        mock_config.builder = "chat"
        mock_config.prompt_version = "paralang_v20241113"
        mock_config.get_prompt_data.return_value = {
            "scene_name": "Alice",
            "role_setting": "A brave and kind young girl",
            "current_message": "Hello, world!"
        }

        try:
            self.builder.build_prompt(mock_config)
            mock_config.get_prompt_data.assert_called_once()
        except TemplateNotFound:
            # Even if template is not found, get_prompt_data should still be called
            mock_config.get_prompt_data.assert_called_once()

    def test_build_from_dict_creates_correct_config_class(self):
        """Test that build_from_dict creates the correct configuration class."""
        kwargs = {
            "prompt_version": "paralang_v20241113",
            "scene_name": "Alice",
            "system_role": "A brave and kind young girl",
            "brief": " living in a small village",
            "messages": [
                {
                    "role": "user",
                    "content": "Hello, world!"
                }
            ]
        }

        # Mock the config class to verify it's called correctly
        with patch('fastchat.prompt_builder.paralang_prompt_builder._TEMPLATE_REGISTRY') as mock_registry:
            mock_config_class = Mock()
            mock_config_instance = Mock()
            mock_config_class.from_dict.return_value = mock_config_instance
            mock_registry.__getitem__.return_value = mock_config_class
            mock_registry.__contains__.return_value = True
            mock_registry.keys.return_value = ["paralang_v20241113"]

            # Mock the build_prompt method to avoid template loading
            with patch.object(self.builder, 'build_prompt', return_value="mocked_result") as mock_build:
                result = self.builder.build_from_dict(**kwargs)

                mock_config_class.from_dict.assert_called_once_with(kwargs)
                mock_build.assert_called_once_with(mock_config_instance)
                assert result == "mocked_result"

    def test_template_registry_contains_expected_versions(self):
        """Test that template registry contains expected versions."""
        from fastchat.prompt_builder.paralang_prompt_builder import _TEMPLATE_REGISTRY

        assert "paralang_v20241113" in _TEMPLATE_REGISTRY
        assert _TEMPLATE_REGISTRY["paralang_v20241113"] == ParalangPromptConfigV20241113
        assert "paralang_v20250227" in _TEMPLATE_REGISTRY
        assert _TEMPLATE_REGISTRY["paralang_v20250227"] == ParalangPromptConfigV20250227
        assert "paralang_v20250521" in _TEMPLATE_REGISTRY
        assert _TEMPLATE_REGISTRY["paralang_v20250521"] == ParalangPromptConfigV20250521
        assert "paralang_v20250717" in _TEMPLATE_REGISTRY
        assert _TEMPLATE_REGISTRY["paralang_v20250717"] == ParalangPromptConfigV20250717

    def test_paralang_prompt_config_v20241113_integration(self):
        """Integration test with actual ParalangPromptConfigV20241113."""
        config = ParalangPromptConfigV20241113(
            scene_name="Alice",
            system_role="A curious young girl",
            brief=" who loves exploring new things",
            messages=[
                {
                    "role": "user",
                    "content": "How was your day today?"
                }
            ]
        )

        prompt_data = config.get_prompt_data()

        assert prompt_data["scene_name"] == "Alice"
        # role_setting should be concatenation of system_role + brief
        expected_role_setting = "A curious young girl who loves exploring new things"
        assert prompt_data["role_setting"] == expected_role_setting
        assert prompt_data["current_message"] == "How was your day today?"
        assert prompt_data["prompt_version"] == "paralang_v20241113"
        assert prompt_data["builder"] == "chat"

    def test_paralang_prompt_config_v20250227_integration(self):
        """Integration test with actual ParalangPromptConfigV20250227."""
        config = ParalangPromptConfigV20250227(
            scene_name="Red Riding Hood",
            user_name="Traveler",
            system_role="A brave and kind little girl",
            brief=" living by the forest edge",
            messages=[
                {
                    "role": "user",
                    "content": "I want to visit my sick grandmother"
                }
            ]
        )

        prompt_data = config.get_prompt_data()

        assert prompt_data["scene_name"] == "Red Riding Hood"
        assert prompt_data["user_name"] == "Traveler"
        # role_setting should be concatenation of system_role + brief
        expected_role_setting = "A brave and kind little girl living by the forest edge"
        assert prompt_data["role_setting"] == expected_role_setting
        assert prompt_data["current_message"] == "I want to visit my sick grandmother"
        assert prompt_data["prompt_version"] == "paralang_v20250227"
        assert prompt_data["builder"] == "chat"

    def test_paralang_prompt_config_v20250521_integration(self):
        """Integration test with actual ParalangPromptConfigV20250521."""
        config = ParalangPromptConfigV20250521(
            character="Alice",
            user="White Rabbit",
            sex="female",
            brief="A curious little girl",
            background="From the real world, fell down a rabbit hole into Wonderland",
            first_dialogue="Alice followed the White Rabbit down the rabbit hole...",
            history_dialogue="Alice: Where am I?\nWhite Rabbit: Welcome to Wonderland!",
            current_dialogue="Alice looks around curiously"
        )

        prompt_data = config.get_prompt_data()

        assert prompt_data["character"] == "Alice"
        assert prompt_data["user"] == "White Rabbit"
        assert prompt_data["sex"] == "female"
        assert prompt_data["brief"] == "A curious little girl"
        assert prompt_data["background"] == "From the real world, fell down a rabbit hole into Wonderland"
        assert prompt_data["first_dialogue"] == "Alice followed the White Rabbit down the rabbit hole..."
        assert prompt_data["history_dialogue"] == "Alice: Where am I?\nWhite Rabbit: Welcome to Wonderland!"
        assert prompt_data["current_dialogue"] == "Alice looks around curiously"
        assert prompt_data["prompt_version"] == "paralang_v20250521"
        assert prompt_data["builder"] == "chat"

    def test_paralang_prompt_config_v20250717_integration(self):
        """Integration test with actual ParalangPromptConfigV20250717."""
        config = ParalangPromptConfigV20250717(
            scene_name="Red Riding Hood",
            user_name="Traveler",
            system_role="A brave and kind little girl",
            brief=" living by the forest edge",
            messages=[
                {
                    "role": "user",
                    "content": "*Red Riding Hood carries a basket* Hello, I'm going to visit grandma!"
                }
            ]
        )

        prompt_data = config.get_prompt_data()

        assert prompt_data["scene_name"] == "Red Riding Hood"
        assert prompt_data["user_name"] == "Traveler"
        # role_setting should be concatenation of system_role + brief
        expected_role_setting = "A brave and kind little girl living by the forest edge"
        assert prompt_data["role_setting"] == expected_role_setting
        assert prompt_data["current_message"] == "*Red Riding Hood carries a basket* Hello, I'm going to visit grandma!"
        assert prompt_data["prompt_version"] == "paralang_v20250717"
        assert prompt_data["builder"] == "chat"

    def test_role_setting_concatenation_v20241113(self):
        """Test role_setting is properly concatenated from system_role + brief in v20241113."""
        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role="A brave warrior",
            brief=" with a noble heart",
            messages=[
                {
                    "role": "user",
                    "content": "Test message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        assert prompt_data["role_setting"] == "A brave warrior with a noble heart"

    def test_role_setting_concatenation_v20250717(self):
        """Test role_setting is properly concatenated from system_role + brief in v20250717."""
        config = ParalangPromptConfigV20250717(
            scene_name="Test Character",
            user_name="Test User",
            system_role="A brave warrior",
            brief=" with a noble heart",
            messages=[
                {
                    "role": "user",
                    "content": "Test message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        assert prompt_data["role_setting"] == "A brave warrior with a noble heart"

    def test_role_setting_length_truncation_v20241113(self):
        """Test role_setting length truncation in v20241113."""
        # Create a long role setting that exceeds 500 characters
        long_system_role = "A" * 300
        long_brief = "B" * 300  # Total will be 600 characters

        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role=long_system_role,
            brief=long_brief,
            messages=[
                {
                    "role": "user",
                    "content": "Test message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        # According to the logic: if length > 500, role_setting = role_setting[:length - 500]
        # This means it takes the first 100 characters (600 - 500 = 100)
        expected_length = 100
        assert len(prompt_data["role_setting"]) == expected_length

    def test_role_setting_length_truncation_v20250717(self):
        """Test role_setting length truncation in v20250717."""
        # Create a long role setting that exceeds 500 characters
        long_system_role = "A" * 300
        long_brief = "B" * 300  # Total will be 600 characters

        config = ParalangPromptConfigV20250717(
            scene_name="Test Character",
            user_name="Test User",
            system_role=long_system_role,
            brief=long_brief,
            messages=[
                {
                    "role": "user",
                    "content": "Test message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        # According to the logic: if length > 500, role_setting = role_setting[:500]
        # This means it takes the first 500 characters
        assert len(prompt_data["role_setting"]) == 500

    def test_current_message_extraction_from_messages(self):
        """Test current_message is correctly extracted from first message."""
        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role="Test role",
            brief="Test brief",
            messages=[
                {
                    "role": "user",
                    "content": "First message"
                },
                {
                    "role": "assistant",
                    "content": "Second message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        # Should extract content from first message only
        assert prompt_data["current_message"] == "First message"

    def test_current_message_empty_when_no_messages(self):
        """Test current_message is empty when no messages provided."""
        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role="Test role",
            brief="Test brief",
            messages=[]
        )

        prompt_data = config.get_prompt_data()
        assert prompt_data["current_message"] == ""

    def test_current_message_with_complex_content(self):
        """Test current_message handles complex content with special characters."""
        complex_message = "*Character performs action* Hello there! How are you doing today? 😊"

        config = ParalangPromptConfigV20250717(
            scene_name="Test Character",
            user_name="Test User",
            system_role="Test role",
            brief="Test brief",
            messages=[
                {
                    "role": "user",
                    "content": complex_message
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        assert prompt_data["current_message"] == complex_message

    def test_edge_case_empty_strings(self):
        """Test edge cases with empty strings in configuration."""
        # Test with empty strings - should not raise an error during config creation
        # but may fail during template rendering
        config = ParalangPromptConfigV20241113(
            scene_name="",
            system_role="",
            brief="",
            messages=[
                {
                    "role": "user",
                    "content": ""
                }
            ]
        )

        # Should be able to create config and get prompt data
        prompt_data = config.get_prompt_data()
        assert prompt_data["scene_name"] == ""
        assert prompt_data["role_setting"] == ""  # Empty system_role + empty brief
        assert prompt_data["current_message"] == ""

    def test_edge_case_only_system_role_no_brief(self):
        """Test role_setting when only system_role is provided (brief is empty)."""
        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role="A brave warrior",
            brief="",
            messages=[
                {
                    "role": "user",
                    "content": "Test message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        assert prompt_data["role_setting"] == "A brave warrior"

    def test_edge_case_only_brief_no_system_role(self):
        """Test role_setting when only brief is provided (system_role is empty)."""
        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role="",
            brief="A noble heart",
            messages=[
                {
                    "role": "user",
                    "content": "Test message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        assert prompt_data["role_setting"] == "A noble heart"

    def test_role_setting_with_different_system_role_and_brief(self):
        """Test role_setting concatenation with clearly different system_role and brief values."""
        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role="A brave warrior",
            brief=" with a noble heart and strong will",
            messages=[
                {
                    "role": "user",
                    "content": "Test message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        expected_role_setting = "A brave warrior with a noble heart and strong will"
        assert prompt_data["role_setting"] == expected_role_setting
        assert prompt_data["current_message"] == "Test message"

    def test_current_message_from_multiple_messages(self):
        """Test that current_message correctly extracts from first message when multiple messages exist."""
        config = ParalangPromptConfigV20250717(
            scene_name="Test Character",
            user_name="Test User",
            system_role="Test role",
            brief=" test brief",
            messages=[
                {
                    "role": "user",
                    "content": "First user message"
                },
                {
                    "role": "assistant",
                    "content": "Assistant response"
                },
                {
                    "role": "user",
                    "content": "Second user message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        # Should only extract the first message content
        assert prompt_data["current_message"] == "First user message"
        assert prompt_data["role_setting"] == "Test role test brief"

    def test_current_message_with_different_role_types(self):
        """Test current_message extraction with different message role types."""
        # Test with assistant message first
        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role="Test role",
            brief=" test brief",
            messages=[
                {
                    "role": "assistant",
                    "content": "Assistant message first"
                },
                {
                    "role": "user",
                    "content": "User message second"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        # Should extract first message regardless of role type
        assert prompt_data["current_message"] == "Assistant message first"

    def test_role_setting_with_empty_brief(self):
        """Test role_setting when brief is empty string."""
        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role="A brave warrior",
            brief="",
            messages=[
                {
                    "role": "user",
                    "content": "Test message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        # role_setting should just be system_role when brief is empty
        assert prompt_data["role_setting"] == "A brave warrior"
        assert prompt_data["current_message"] == "Test message"

    def test_role_setting_with_empty_system_role(self):
        """Test role_setting when system_role is empty string."""
        config = ParalangPromptConfigV20241113(
            scene_name="Test Character",
            system_role="",
            brief="A noble heart",
            messages=[
                {
                    "role": "user",
                    "content": "Test message"
                }
            ]
        )

        prompt_data = config.get_prompt_data()
        # role_setting should just be brief when system_role is empty
        assert prompt_data["role_setting"] == "A noble heart"
        assert prompt_data["current_message"] == "Test message"


class TestParalangPromptBuilderFileSystem:
    """Test cases that depend on actual file system structure."""

    def test_template_file_exists(self):
        """Test that the expected template file exists."""
        builder = ParalangPromptBuilder()
        current_dir = os.path.dirname(os.path.abspath(__file__))
        source_dir = os.path.dirname(current_dir)
        template_file = os.path.join(
            source_dir,
            "fastchat",
            "prompt_builder",
            "data",
            "paralang_prompts_templates",
            "chat",
            "paralang_v20241113.j2"
        )

        assert os.path.exists(template_file), f"Template file should exist at {template_file}"

    def test_real_template_rendering(self):
        """Integration test with real template file."""
        builder = ParalangPromptBuilder()

        kwargs = {
            "prompt_version": "paralang_v20241113",
            "scene_name": "Red Riding Hood",
            "system_role": "A brave and kind little girl",
            "brief": " living by the forest edge",
            "messages": [
                {
                    "role": "user",
                    "content": "I want to visit my sick grandmother"
                }
            ]
        }

        result = builder.build_from_dict(**kwargs)

        # Basic assertions about the rendered result
        assert isinstance(result, str)
        assert len(result) > 0
        assert "Red Riding Hood" in result
        assert "brave and kind little girl" in result
        assert "visit my sick grandmother" in result

    def test_real_template_rendering_v20250227(self):
        """Integration test with real template file v20250227."""
        builder = ParalangPromptBuilder()

        kwargs = {
            "prompt_version": "paralang_v20250227",
            "scene_name": "Red Riding Hood",
            "user_name": "Traveler",
            "system_role": "A brave and kind little girl living by the forest edge",
            "brief": "A brave and kind little girl living by the forest edge",
            "messages": [
                {
                    "role": "user",
                    "content": "I want to visit my sick grandmother"
                }
            ]
        }

        result = builder.build_from_dict(**kwargs)

        # Basic assertions about the rendered result
        assert isinstance(result, str)
        assert len(result) > 0
        assert "Red Riding Hood" in result
        assert "Traveler" in result
        assert "brave and kind little girl" in result
        assert "visit my sick grandmother" in result

    def test_real_template_rendering_v20250521(self):
        """Integration test with real template file v20250521."""
        builder = ParalangPromptBuilder()

        kwargs = {
            "prompt_version": "paralang_v20250521",
            "character": "Alice",
            "user": "White Rabbit",
            "sex": "female",
            "brief": "A curious little girl",
            "background": "From the real world, fell down a rabbit hole into Wonderland",
            "first_dialogue": "Alice followed the White Rabbit down the rabbit hole...",
            "history_dialogue": "Alice: Where am I?\nWhite Rabbit: Welcome to Wonderland!",
            "current_dialogue": "Alice looks around curiously"
        }

        result = builder.build_from_dict(**kwargs)

        # Basic assertions about the rendered result
        assert isinstance(result, str)
        assert len(result) > 0
        assert "Alice" in result
        assert "White Rabbit" in result
        assert "curious little girl" in result
        assert "looks around curiously" in result

    def test_real_template_rendering_v20250717(self):
        """Integration test with real template file v20250717."""
        builder = ParalangPromptBuilder()

        kwargs = {
            "prompt_version": "paralang_v20250717",
            "scene_name": "Red Riding Hood",
            "user_name": "Traveler",
            "system_role": "A brave and kind little girl living by the forest edge",
            "brief": "A brave and kind little girl living by the forest edge",
            "messages": [
                {
                    "role": "user",
                    "content": "*Red Riding Hood carries a basket on the forest path* Hello, I'm going to visit grandma!"
                }
            ]
        }

        result = builder.build_from_dict(**kwargs)

        # Basic assertions about the rendered result
        assert isinstance(result, str)
        assert len(result) > 0
        assert "Red Riding Hood" in result
        assert "Traveler" in result
        assert "brave and kind little girl" in result
        assert "going to visit grandma" in result

    def test_real_template_rendering_v20250901(self):
        """Integration test with real template file v20250901."""
        builder = ParalangPromptBuilder()

        kwargs = {
            "prompt_version": "paralang_v20250901",
            "scene_name": "Red Riding Hood",
            "user_name": "Traveler",
            "system_role": "A brave and kind little girl living by the forest edge",
            "brief": "A brave and kind little girl living by the forest edge",
            "messages": [
                {
                    "role": "user",
                    "content": "I want to visit my sick grandmother"
                }
            ]
        }

        result = builder.build_from_dict(**kwargs)

        # Basic assertions about the rendered result
        assert isinstance(result, str)
        assert len(result) > 0
        assert "Red Riding Hood" not in result
        assert "Traveler" not in result
        assert "brave and kind little girl" not in result
        assert "I want to visit my sick grandmother" in result
