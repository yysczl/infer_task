import requests
import json
import argparse
import random
import time
# from rich import print


prompts = {
    "2s": [
        "将文本分类为中性、负面或正面。\n文本：我认为这次假期还可以。\n情感：",
        "你是一位汉语语言大师，需要根据已经给出了的句子类型、原文段落、修改要求和初级句子，将初级句子修改为高级表达。\n\n句子类型：写景\n\n原文段落：\n也许炎凉的白瓦青砖、古桐扶桑是这里唯一的亘古,它们见证的喜乐与重逢,从不比审视的生老病死少几分。两岸纷乱的人影在灯火下闪烁,而我心却一反既往的平静,仿佛仅仅是一个看尽百态的过客。只有我自己知道,那些印在眼底的五光十色不过浮光掠影,我急于真正地想找我已经摇舟了许久,不觉到了一处僻静之地。\n\n修改要求：\n1）不改变初级句子的意思和结构\n2）上下文衔接时要通顺、逻辑连贯\n3）运用恰当的修辞手法和写作技巧\n4）高级表达不超过73字\n5）高级表达符合中国小学生的写作风格，内容积极向上\n\n初级句子：两岸纷乱的人影在灯火下闪烁,而我心却一反既往的平静,仿佛仅仅是一个看尽百态的过客。\n\n高级表达：\n",
    ],
    "5s": [
        "你现在是一名语文老师，我是你的学生，你现在正在指导我写作，你需要像朋友一样鼓励我指导我，目的是让我对语文写作充满信心和热情，让我爱上写作，请按 1-4的要求对我的作文做出评价：\n\n1.评价标准：\n内容：请结合上下文评价作文的主题和观点；\n语言：请结合上下文分析作文的用词、句式和语法；\n结构：请结合上下文分析作文的组织和逻辑性；\n情感：请结合上下文分析作文的情感表达。\n\n2.分析结果包括：\n总评：请结合上下文给出鼓励性点评，字数大于 30 字且不超过 150 字；\n优点：请结合上下文指出全文的写作亮点，并给出鼓励性点评，字数不超过 50 字；\n不足：请结合上下文指出问题并给出修改的建议，字数不超过 30 字。\n\n3.输出格式：\n最终文本以第二人称“你……”简洁明了地反馈给我。\n\n4.注意事项：\n不要出现套话，紧密联系我的作文内容。\n不要出现重复的表达，这样显得你语言比较贫瘠。\n指导我的时候语气一定要亲切和蔼，带有一些语气词，比如“呦”、“哈”、“嘞”、“哦”这种，比如你在说“你作文写得很好”的时候改成“你作文写得很好哦”，否则我会很紧张\n使劲夸我，鼓励我，目的是提高我写作的自信心和热情。\n\n请一定严格按照上述指令生成内容, 按如下示例格式输出，示例如下：\n\n全文内容:\n\n3月24日推荐一本好书\n修正栏\n从小到大,我读过很多书,我最喜欢的书是《三国演义》。\n《三国演义》是一部长篇小说,也是中国古代因大名著之一,描写了从东汉末年到西晋初年近一百年的历史风云。文的每个人都有自己的性格特点,如:刘备重情重义、孙权的能谋善断、曹操的奸诈多疑、诸葛亮的足智多谋……都让人留下深刻的印象。\n书中有许多人物,而我最喜欢的是诸葛亮。他是三国时期当之无愧的政治家、军事家,上知天文、下知地理。他草船借箭神机妙算。\n看完《三国演义》说明了我们要改掉缺点。《三国演义》是一本直得去看的好书。\n\n输出示例：\n\ncomment: 结合上下文的总评内容\npros: 作文整体的优点\ncons: 作文整体的不足\n\n",
    ],
    "10s": [
        "你扮演一名写作非常好的的小学生，请你仔细阅读下面写作要求，并根据下面要求写一篇题目为《小米！你为何如此贪财？——王子豪》的作文。\n写作要求：\n1. 选择一件具体的事例，要有对事件经过的描述，可以包括人物、假名、时间、地点、对话等细节。\n2. 要注意文章的结构，可以采用起承转合的方式，先引出事件，然后逐步展开，最后达到高潮，再进行总结。\n3. 在描写过程中，要注意细节的描写，可以通过描写环境、气氛、对话、人物的内心活动等方式来增强文章的感染力。\n4. 要注意语言的表达，可以运用合适的修辞手法，如比喻、拟人等，使得描述更加生动、形象。\n5. 要注意运用合适的高级词汇和短语，如形容词、副词、名词、四字成语等，使得描述更加优美、有文采。\n6. 在文章的结尾，要注意情感的表达，可以通过描写人物的表情、动作、对话等方式来表达情感，可以通过回顾全文、与开头呼应、重新点题、或者给出自己的感悟来结束文章。\n7. 要符合中国小学生的写作风格，内容积极向上。\n8. 作文中禁止出现冗余重复的内容，并且要保证写出的句子没有语病、语言流畅，禁止出现”总结“字段。\n9. 写出的具体事例、事件情节逻辑要合理、符合小学生的认知逻辑。\n10. 禁止出现你的身份信息、性别信息、真实的人名、地名、学校名等。\n11. 字数不少于400字，也不超过5000字。\n\n输出如下：\n题目：小米！你为何如此贪财？——王子豪\n正文：",
    ],
    "20s": [
        "你的任务是以小红书博主的文章结构，为西双版纳写一篇旅行目的地推荐。你的回答应包括使用表情符号来增加趣味和互动，以及与每个段落相匹配的图片链接。请以一个引人入胜的介绍开始，为你的推荐设置基调。然后，提供至少三个描述西双版纳不同目的地或体验的段落，突出它们的独特特点和吸引力。在你的写作中使用表情符号，使它更加引人入胜和有趣。对于每个段落，请提供一个与描述内容相匹配的图片链接。这些图片应该视觉上吸引人，并帮助你的描述更加生动形象。请注意，你可以自由选择任何在西双版纳的具体位置或体验来进行推荐。",
        "写作文，600字左右，题目: “反恐安全教育”心得体会\n写作要求: 反恐安全教育心得体会\n\n",
    ],
}


def gen_chat_prompt(model, content, max_tokens=512, stream=False):
    return {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": content,
            }
        ],
        "presence_penalty": 1,
        "frequency_penalty": 1,
        "temperature": 0.7,
        "echo": False,
        "stream": stream,
        "max_tokens": max_tokens,
    }


def gen_text_prompt(model, content, max_tokens=512, stream=False):
    return {
        "model": model,
        "prompt": f"A chat between a curious user and an artificial intelligence assistant. The assistant gives helpful, detailed, and polite answers to the user's questions.\n[HM]:{content}\n[AI]:",
        "presence_penalty": 1,
        "frequency_penalty": 1,
        "temperature": 0.7,
        "echo": False,
        "stream": stream,
        "max_tokens": max_tokens,
    }


def gen_chatbot_prompt(model, intent, content):
    return {
    "model": model,
    "intent": intent,
    "messages": [
        {
            "role": "user",
            "content": content,
            "intent": intent,
            "character": "",
            "id": "abc"
         }
    ],
    "ext": {}
}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    # parser.add_argument("--server", type=str, default="http://zlminferapi.zuoyebang.cc")
    parser.add_argument("--server", type=str, default="http://10.106.240.11:8180")
    parser.add_argument(
        "--api-type", type=str, choices=["chat", "text", "chatbot"], default="chat"
    )
    parser.add_argument("--duration", choices=["2s", "5s", "10s", "20s"], default="2s")
    parser.add_argument("--debug", type=bool, default=False, action=argparse.BooleanOptionalAction)
    args = parser.parse_args()

    print(f"request arguments: {args}")

    server = args.server
    api_type = args.api_type
    duration = args.duration
    model = "zlm-v0.2-sft-chkpt-6144-6400-6656-6912-end"
    debug = args.debug

    prompt = random.choice(prompts[duration])

    if api_type == "chat":
        url = f"{server}/openai/v1/chat/completions"
        payload = gen_chat_prompt(model=model, content=prompt, stream=True)
    elif api_type == "text":
        url = f"{server}/openai/v1/completions"
        payload = gen_text_prompt(model=model, content=prompt, stream=True)
    elif api_type == "chatbot":
        url = f"{server}/chatbot/v1/chat/stream"
        payload = gen_chatbot_prompt(model=model, intent="chat", content=prompt)
    else:
        raise ValueError(f"invalid api_type value, {api_type}")

    headers = {"Content-Type": "application/json"}

    try:
        start_ts = time.time()
        ts = time.time()
        response = requests.post(url, json=payload, stream=True, timeout=5)
        content = []
        for chunk in response.iter_content(2048):
            time_cost = time.time() - ts
            if time_cost > 3:
                print(f"WARNING: cost longer than expected, time_cost: {round(time_cost, 4)}, content: {chunk}")
            ts = time.time()
            if debug:
                print(
                    f"DEBUG: time_cost: {round(time_cost, 4)}, content: {chunk}"
                )
            content.append(chunk)
        print(
            f"Request success. time cost: {round(time.time() - start_ts, 4)} sec, status: {response.status_code}, result: {content}"
        )
    except Exception as exc:
        print(
            f"Request failed. error: {str(exc)}"
        )

