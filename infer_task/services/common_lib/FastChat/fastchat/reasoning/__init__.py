from packaging import version
from vllm.version import __version__ as VLLM_VERSION

if version.parse(VLLM_VERSION) >= version.parse("v0.8.5"):
    from .custom_qwen3_parser import CustomQwen3ReasoningParser

    __all__ = [
        "CustomQwen3ReasoningParser",
    ]

if version.parse(VLLM_VERSION) >= version.parse("v0.11.0"):
    from .custom_seedoss_parser import CustomSeedOSSReasoningParser

    if __all__ :
        __all__.append("CustomSeedOSSReasoningParser")
    else:
        __all__ = [
            "CustomSeedOSSReasoningParser",
        ]