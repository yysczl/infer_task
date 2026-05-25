import pytest
from FastChat.fastchat.reasoning.fsm_parser import split_string, parse_reasoning_content, stream_parse_reasoning_content

@pytest.mark.parametrize(
    "input_str,splitors,expected",
    [
        # 基础功能测试
        ("abc<sep>def", ["<sep>"], ['a', 'b', 'c', '<sep>', 'd', 'e', 'f']),
        ("a,b;c", [",", ";"], ['a', ',', 'b', ';', 'c']),
        ("hello", [], ['h', 'e', 'l', 'l', 'o']),
        ("", [","], []),
        ("<sep>", ["<sep>"], ['<sep>']),
        
        # 复杂分隔符测试
        ("start<tag>middle</tag>end", ["<tag>", "</tag>"], 
            ['s', 't', 'a', 'r', 't', '<tag>', 'm', 'i', 'd', 'd', 'l', 'e', '</tag>', 'e', 'n', 'd']),
        
        # Unicode字符测试
        ("🌍hello🚀", [], ['🌍', 'h', 'e', 'l', 'l', 'o', '🚀']),
        ("中文测试", [], ['中', '文', '测', '试']),
        
        # 边界情况测试
        ("a", ["<sep>"], ['a']),
        ("<sep>a<sep>", ["<sep>"], ['<sep>', 'a', '<sep>']),
        ("<sep><sep>", ["<sep>"], ['<sep>', '<sep>']),
        ("a<sep><sep>b", ["<sep>"], ['a', '<sep>', '<sep>', 'b']),
        
        # 特殊字符分隔符
        ("a.b.c", ["."], ['a', '.', 'b', '.', 'c']),
        ("a+b*c", ["+", "*"], ['a', '+', 'b', '*', 'c']),
        ("a(b)c", ["(", ")"], ['a', '(', 'b', ')', 'c']),
        
        # 重叠分隔符测试
        ("a<sep1><sep2>b", ["<sep1>", "<sep2>"], ['a', '<sep1>', '<sep2>', 'b']),
        ("a<sep1><sep1>b", ["<sep1>"], ['a', '<sep1>', '<sep1>', 'b']),
        
        # 长分隔符测试
        ("a<very_long_separator>b", ["<very_long_separator>"], ['a', '<very_long_separator>', 'b']),
        
        # 真实场景：cot_budget_reflect 标签
        (
            "思考<seed:cot_budget_reflect>已用174token</seed:cot_budget_reflect>内容",
            ["<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>"],
            ['思', '考', '<seed:cot_budget_reflect>', '已', '用', '1', '7', '4', 't', 'o', 'k', 'e', 'n', '</seed:cot_budget_reflect>', '内', '容']
        ),
        
        # 多个cot_budget_reflect标签
        (
            "开始<seed:cot_budget_reflect>反思1</seed:cot_budget_reflect>中间<seed:cot_budget_reflect>反思2</seed:cot_budget_reflect>结束",
            ["<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>"],
            ['开', '始', '<seed:cot_budget_reflect>', '反', '思', '1', '</seed:cot_budget_reflect>', '中', '间', '<seed:cot_budget_reflect>', '反', '思', '2', '</seed:cot_budget_reflect>', '结', '束']
        ),
        
        # 空内容的cot_budget_reflect标签
        (
            "思考<seed:cot_budget_reflect></seed:cot_budget_reflect>内容",
            ["<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>"],
            ['思', '考', '<seed:cot_budget_reflect>', '</seed:cot_budget_reflect>', '内', '容']
        ),
    ]
)
def test_split_string_basic(input_str, splitors, expected):
    """测试基本分割功能"""
    result = split_string(input_str, splitors)
    assert result == expected

@pytest.mark.parametrize(
        "start_token,end_token,raw_reasoning_content,expected_reasoning,expected_reflect",
        [
            # 基础功能测试
            (
                "<cot_start>", "<cot_end>", 
                "思考<cot_start>反思内容<cot_end>结论",
                "思考结论", "反思内容"
            ),
            (
                "<cot>", "</cot>", 
                "开始<cot>中间反思</cot>结束",
                "开始结束", "中间反思"
            ),
            
            # 空内容测试
            (
                "<cot_start>", "<cot_end>", 
                "思考<cot_start><cot_end>结论",
                "思考结论", None
            ),
            (
                "<cot_start>", "<cot_end>", 
                "<cot_start>反思<cot_end>",
                None, "反思"
            ),

            (
                "<cot_start>", "<cot_end>", 
                "<cot_start><cot_end>",
                None, None
            ),
            
            # 边界情况测试
            (
                "<cot_start>", "<cot_end>", 
                "思考内容",  # 没有cot标签
                "思考内容", None
            ),
            (
                "<cot_start>", "<cot_end>", 
                None,  # 空字符串
                None, None
            ),
            (
                "<cot_start>", "<cot_end>", 
                "<cot_start>反思",  # 缺少结束标签
                "<cot_start>反思", None
            ),
            (
                "<cot_start>", "<cot_end>", 
                "反思<cot_end>",  # 缺少开始标签
                "反思<cot_end>", None
            ),
            
            # 多个cot标签测试
            (
                "<cot>", "</cot>", 
                "开始<cot>反思1</cot>中间<cot>反思2</cot>结束",
                "开始中间结束", "反思1反思2"
            ),
            (
                "<cot>", "</cot>", 
                "<cot>反思1</cot><cot>反思2</cot>",
                None, "反思1反思2"
            ),
            
            # 嵌套标签（应该被拒绝）
            (
                "<cot>", "</cot>", 
                "<cot>外层<cot>内层</cot>外层结束</cot>",
                "<cot>外层<cot>内层</cot>外层结束</cot>", None
            ),

            # 多组标签但部分未闭合
            (
                "<cot>", "</cot>", 
                "<cot>反思1</cot>正常内容<cot>反思2未闭合",
                "<cot>反思1</cot>正常内容<cot>反思2未闭合", None
            ),

            # 只有开始标签没有结束标签
            (
                "<cot>", "</cot>", 
                "<cot>只有开始标签",
                "<cot>只有开始标签", None
            ),

            (
                "<cot>", "</cot>", 
                "前缀<cot>只有开始标签后缀",
                "前缀<cot>只有开始标签后缀", None
            ),

            # 只有结束标签没有开始标签
            (
                "<cot>", "</cot>", 
                "只有结束标签</cot>",
                "只有结束标签</cot>", None
            ),
            (
                "<cot>", "</cot>", 
                "前缀只有结束标签</cot>后缀",
                "前缀只有结束标签</cot>后缀", None
            ),

            # 开始标签和结束标签顺序错乱
            (
                "<cot>", "</cot>", 
                "</cot>结束在前<cot>开始在后",
                "</cot>结束在前<cot>开始在后", None
            ),
            (
                "<cot>", "</cot>", 
                "内容1</cot>中间<cot>内容2",
                "内容1</cot>中间<cot>内容2", None
            ),
            
            # 多个连续开始标签
            (
                "<cot>", "</cot>", 
                "<cot><cot>双重开始</cot>",
                "<cot><cot>双重开始</cot>", None
            ),
            (
                "<cot>", "</cot>", 
                "正常<cot><cot><cot>三重开始</cot>结尾",
                "正常<cot><cot><cot>三重开始</cot>结尾", None
            ),
            
            # 多个连续结束标签
            (
                "<cot>", "</cot>", 
                "<cot>内容</cot></cot>双重结束",
                "<cot>内容</cot></cot>双重结束", None
            ),
            (
                "<cot>", "</cot>", 
                "<cot>内容</cot></cot></cot>三重结束正常",
                "<cot>内容</cot></cot></cot>三重结束正常", None
            ),
            
            # 开始标签和结束标签数量不匹配（多开始）
            (
                "<cot>", "</cot>", 
                "<cot>反思1<cot>反思2</cot>",
                "<cot>反思1<cot>反思2</cot>", None
            ),
            (
                "<cot>", "</cot>", 
                "<cot><cot><cot>三重开始反思</cot>",
                "<cot><cot><cot>三重开始反思</cot>", None
            ),
            
            # 开始标签和结束标签数量不匹配（多结束）
            (
                "<cot>", "</cot>", 
                "<cot>反思</cot></cot>多一个结束",
                "<cot>反思</cot></cot>多一个结束", None
            ),
            (
                "<cot>", "</cot>", 
                "</cot></cot>直接两个结束<cot>反思</cot>",
                "</cot></cot>直接两个结束<cot>反思</cot>", None
            ),
            
            
            
            # 空标签但格式错误
            (
                "<cot>", "</cot>", 
                "<cot></cot></cot>",  # 多一个结束
                "<cot></cot></cot>", None
            ),
            (
                "<cot>", "</cot>", 
                "<cot><cot></cot>",  # 少一个结束
                "<cot><cot></cot>", None
            ),

            
            # 复杂混合错误
            (
                "<cot>", "</cot>", 
                "开始<cot>反思1</cot>中间<cot>反思2未闭合<cot>反思3</cot>结尾",
                "开始<cot>反思1</cot>中间<cot>反思2未闭合<cot>反思3</cot>结尾", None
            ),
            (
                "<cot>", "</cot>", 
                "</cot>结束在前<cot>反思1<cot>嵌套开始</cot>反思2未闭合正常结尾",
                "</cot>结束在前<cot>反思1<cot>嵌套开始</cot>反思2未闭合正常结尾", None
            ),
            
            # 真实场景的复杂错误
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>", 
                "思考<seed:cot_budget_reflect>已用174token<seed:cot_budget_reflect>剩余26token</seed:cot_budget_reflect>内容",
                "思考<seed:cot_budget_reflect>已用174token<seed:cot_budget_reflect>剩余26token</seed:cot_budget_reflect>内容", None
            ),
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>", 
                "<seed:cot_budget_reflect>反思1</seed:cot_budget_reflect></seed:cot_budget_reflect>多一个结束",
                "<seed:cot_budget_reflect>反思1</seed:cot_budget_reflect></seed:cot_budget_reflect>多一个结束", None
            ),
            
            # 标签包含特殊字符的错误情况
            (
                "[cot]", "[/cot]", 
                "[cot]内容[cot]嵌套[/cot]",
                "[cot]内容[cot]嵌套[/cot]", None
            ),
            (
                "{{cot}}", "{{/cot}}", 
                "{{cot}}反思内容{{cot}}嵌套{{/cot}}",
                "{{cot}}反思内容{{cot}}嵌套{{/cot}}", None
            ),
            
            # 超长标签的错误情况
            (
                "<very_long_start_tag>", "</very_long_end_tag>", 
                "<very_long_start_tag>内容<very_long_start_tag>嵌套</very_long_end_tag>",
                "<very_long_start_tag>内容<very_long_start_tag>嵌套</very_long_end_tag>", None
            ),
            
            # 复杂内容测试
            (
                "<think>", "</think>", 
                "问题分析<think>已用token: 174, 剩余: 26</think>生成答案",
                "问题分析生成答案", "已用token: 174, 剩余: 26"
            ),
            (
                "[REFLECT]", "[/REFLECT]", 
                "步骤1[REFLECT]资源使用情况[/REFLECT]步骤2",
                "步骤1步骤2", "资源使用情况"
            ),
            
            # 特殊字符测试
            (
                "{{", "}}", 
                "文本{{特殊:字符&符号}}结束",
                "文本结束", "特殊:字符&符号"
            ),
            
            # Unicode字符测试
            (
                "🌱", "🍂", 
                "开始🌱反思内容🍂结束",
                "开始结束", "反思内容"
            ),
            (
                "【思考】", "【结束】", 
                "分析【思考】已用令牌【结束】结论",
                "分析结论", "已用令牌"
            ),
            
            # 真实场景：cot_budget_reflect 标签
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>", 
                "思考<seed:cot_budget_reflect>已用174token</seed:cot_budget_reflect>内容",
                "思考内容", "已用174token"
            ),
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>", 
                "<seed:cot_budget_reflect>I have used 174 tokens</seed:cot_budget_reflect>",
                None, "I have used 174 tokens"
            ),
            
            # 多个cot_budget_reflect标签
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>", 
                "开始<seed:cot_budget_reflect>反思1</seed:cot_budget_reflect>中间<seed:cot_budget_reflect>反思2</seed:cot_budget_reflect>结束",
                "开始中间结束", "反思1反思2"
            ),
            
            
            # 空白字符处理
            (
                "<cot>", "</cot>", 
                "  思考  <cot>  反思内容  </cot>  结论  ",
                "  思考    结论  ", "  反思内容  "
            ),

            # 正常线上请求
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>",
                "嗯，用户发来“你好？”，这是一个常见的中文问候。首先，我需要确认用户的意图。可能他们只是想打个招呼，或者有具体的问题需要帮助。考虑到之前的对话历史为空，用户可能是第一次使用这个服务，或者在之前的交流中没有记录。\n接下来，我应该回应友好并开放，鼓励用户进一步说明他们的需求。比如，用“你好！有什么我可以帮助你的吗？”这样的回复，既亲切又能引导用户提供更多信息。同时，保持简洁，避免让用户感到繁琐。\n<seed:cot_budget_reflect>I have used 171 tokens, and there are 29 tokens remaining for use.</seed:cot_budget_reflect>\n另外，还要注意用户的语气。这里用了问号，可能表示他们在试探或者不确定接下来该怎么做。所以回复需要既友好又具有引导性，让用户感到轻松并愿意继续交流。不需要使用复杂的结构，保持自然。\n还要检查是否有拼写错误或语法问题，但在这个例子中，用户的输入很简单，没有明显的问题。最后，确保回复符合中文的表达习惯，避免直译或生硬的句子。",
                "嗯，用户发来“你好？”，这是一个常见的中文问候。首先，我需要确认用户的意图。可能他们只是想打个招呼，或者有具体的问题需要帮助。考虑到之前的对话历史为空，用户可能是第一次使用这个服务，或者在之前的交流中没有记录。\n接下来，我应该回应友好并开放，鼓励用户进一步说明他们的需求。比如，用“你好！有什么我可以帮助你的吗？”这样的回复，既亲切又能引导用户提供更多信息。同时，保持简洁，避免让用户感到繁琐。\n\n另外，还要注意用户的语气。这里用了问号，可能表示他们在试探或者不确定接下来该怎么做。所以回复需要既友好又具有引导性，让用户感到轻松并愿意继续交流。不需要使用复杂的结构，保持自然。\n还要检查是否有拼写错误或语法问题，但在这个例子中，用户的输入很简单，没有明显的问题。最后，确保回复符合中文的表达习惯，避免直译或生硬的句子。",
                "I have used 171 tokens, and there are 29 tokens remaining for use.",
            )
        ]
    )
def test_parse_reasoning_content(
    start_token, end_token, raw_reasoning_content, 
    expected_reasoning, expected_reflect
):
    """测试基本解析功能"""
    reasoning, reflect = parse_reasoning_content(
        start_token, end_token, raw_reasoning_content
    )
    
    assert reasoning == expected_reasoning
    assert reflect == expected_reflect


@pytest.mark.parametrize(
        "start_token,end_token,raw_reasoning_content,expected_reasoning,expected_reflect",
        [
            # 基础功能测试
            (
                "<cot_start>", "<cot_end>", 
                "思考<cot_start>反思内容<cot_end>结论",
                "思考结论", "反思内容"
            ),
            (
                "<cot>", "</cot>", 
                "开始<cot>中间反思</cot>结束",
                "开始结束", "中间反思"
            ),
            # 正常线上请求
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>",
                "嗯，用户发来“你好？”，这是一个常见的中文问候。首先，我需要确认用户的意图。可能他们只是想打个招呼，或者有具体的问题需要帮助。考虑到之前的对话历史为空，用户可能是第一次使用这个服务，或者在之前的交流中没有记录。\n接下来，我应该回应友好并开放，鼓励用户进一步说明他们的需求。比如，用“你好！有什么我可以帮助你的吗？”这样的回复，既亲切又能引导用户提供更多信息。同时，保持简洁，避免让用户感到繁琐。\n<seed:cot_budget_reflect>I have used 171 tokens, and there are 29 tokens remaining for use.</seed:cot_budget_reflect>\n另外，还要注意用户的语气。这里用了问号，可能表示他们在试探或者不确定接下来该怎么做。所以回复需要既友好又具有引导性，让用户感到轻松并愿意继续交流。不需要使用复杂的结构，保持自然。\n还要检查是否有拼写错误或语法问题，但在这个例子中，用户的输入很简单，没有明显的问题。最后，确保回复符合中文的表达习惯，避免直译或生硬的句子。",
                "嗯，用户发来“你好？”，这是一个常见的中文问候。首先，我需要确认用户的意图。可能他们只是想打个招呼，或者有具体的问题需要帮助。考虑到之前的对话历史为空，用户可能是第一次使用这个服务，或者在之前的交流中没有记录。\n接下来，我应该回应友好并开放，鼓励用户进一步说明他们的需求。比如，用“你好！有什么我可以帮助你的吗？”这样的回复，既亲切又能引导用户提供更多信息。同时，保持简洁，避免让用户感到繁琐。\n\n另外，还要注意用户的语气。这里用了问号，可能表示他们在试探或者不确定接下来该怎么做。所以回复需要既友好又具有引导性，让用户感到轻松并愿意继续交流。不需要使用复杂的结构，保持自然。\n还要检查是否有拼写错误或语法问题，但在这个例子中，用户的输入很简单，没有明显的问题。最后，确保回复符合中文的表达习惯，避免直译或生硬的句子。",
                "I have used 171 tokens, and there are 29 tokens remaining for use.",
            ),
            # 空白字符处理
            (
                "<cot>", "</cot>", 
                "  思考  <cot>  反思内容  </cot>  结论  ",
                "  思考    结论  ", "  反思内容  "
            ),
            # 多个cot_budget_reflect标签
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>", 
                "开始<seed:cot_budget_reflect>反思1</seed:cot_budget_reflect>中间<seed:cot_budget_reflect>反思2</seed:cot_budget_reflect>结束",
                "开始中间结束", "反思1反思2"
            ),
            # 真实场景：cot_budget_reflect 标签
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>", 
                "思考<seed:cot_budget_reflect>已用174token</seed:cot_budget_reflect>内容",
                "思考内容", "已用174token"
            ),
            (
                "<seed:cot_budget_reflect>", "</seed:cot_budget_reflect>", 
                "<seed:cot_budget_reflect>I have used 174 tokens</seed:cot_budget_reflect>",
                None, "I have used 174 tokens"
            ),
            # Unicode字符测试
            (
                "🌱", "🍂", 
                "开始🌱反思内容🍂结束",
                "开始结束", "反思内容"
            ),
            (
                "【思考】", "【结束】", 
                "分析【思考】已用令牌【结束】结论",
                "分析结论", "已用令牌"
            ),
            # 复杂内容测试
            (
                "<think>", "</think>", 
                "问题分析<think>已用token: 174, 剩余: 26</think>生成答案",
                "问题分析生成答案", "已用token: 174, 剩余: 26"
            ),
            (
                "[REFLECT]", "[/REFLECT]", 
                "步骤1[REFLECT]资源使用情况[/REFLECT]步骤2",
                "步骤1步骤2", "资源使用情况"
            ),
            # 特殊字符测试
            (
                "{{", "}}", 
                "文本{{特殊:字符&符号}}结束",
                "文本结束", "特殊:字符&符号"
            ),
            # 边界情况测试
            (
                "<cot_start>", "<cot_end>", 
                "思考内容",  # 没有cot标签
                "思考内容", None
            ),
            (
                "<cot_start>", "<cot_end>", 
                None,  # 空字符串
                None, None
            ),
            # 空内容测试
            (
                "<cot_start>", "<cot_end>", 
                "思考<cot_start><cot_end>结论",
                "思考结论", None
            ),
            (
                "<cot_start>", "<cot_end>", 
                "<cot_start>反思<cot_end>",
                None, "反思"
            ),

            (
                "<cot_start>", "<cot_end>", 
                "<cot_start><cot_end>",
                None, None
            ),
        ]
)
def test_stream_parse_reasoning_content(
    start_token, end_token, raw_reasoning_content, 
    expected_reasoning, expected_reflect
):
    """测试基本解析功能"""
    reasoning, reflect = stream_parse_reasoning_content(
        start_token, end_token, raw_reasoning_content
    )
    
    assert reasoning == expected_reasoning
    assert reflect == expected_reflect

if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v"])
