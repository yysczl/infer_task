from packaging import version
from vllm.version import __version__ as VLLM_VERSION

REASONING_PARSER = {
}

if version.parse(VLLM_VERSION) >= version.parse("v0.8.5"):
    if version.parse(VLLM_VERSION) >= version.parse("v0.14.0"):
        from vllm.reasoning.deepseek_r1_reasoning_parser import DeepSeekR1ReasoningParser
    else:
        from vllm.reasoning import DeepSeekR1ReasoningParser
    REASONING_PARSER['deepseek_r1'] = DeepSeekR1ReasoningParser
    from fastchat.reasoning import CustomQwen3ReasoningParser
    REASONING_PARSER['custom_qwen3'] = CustomQwen3ReasoningParser

if version.parse(VLLM_VERSION) >= version.parse("v0.9.0"):
    from vllm.reasoning.qwen3_reasoning_parser import Qwen3ReasoningParser
    REASONING_PARSER['qwen3'] = Qwen3ReasoningParser

if version.parse(VLLM_VERSION) >= version.parse("v0.11.0"):
    from fastchat.reasoning import CustomSeedOSSReasoningParser
    from vllm.reasoning.seedoss_reasoning_parser import SeedOSSReasoningParser
    REASONING_PARSER['seed_oss'] = SeedOSSReasoningParser
    REASONING_PARSER['custom_seed_oss'] = CustomSeedOSSReasoningParser

def get_reasoning_parser_factory(parser_name: str):
    return REASONING_PARSER.get(parser_name, None)

def use_custom_method(parser_instance)->bool:
    if version.parse(VLLM_VERSION) < version.parse("v0.8.5"):
        return False
    return isinstance(parser_instance, CustomQwen3ReasoningParser) or isinstance(parser_instance, CustomSeedOSSReasoningParser)

def is_seed_oss_reasoning_parser(parser_instance)->bool:
    if version.parse(VLLM_VERSION) < version.parse("v0.11.0"):
        return False
    return isinstance(parser_instance, CustomSeedOSSReasoningParser)