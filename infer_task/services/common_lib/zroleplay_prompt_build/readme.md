# zroleplay_prompt_build 说明

## 对于使用方

### system_version

- spe_system-0111
- spe_system-0218
- min_system-0220
- zlm_system-0226
- spe_system-0327
- div_system-0328
- emo_system-0401
- cal_system-0411
- hint_system-0425
- div_system-0510, 最新的三段式 system
- div_system-0510-bos, 三段式 system 前加上 bos_token, 适配 llama3
- div_system-0510-llama3chat, llama3 形式的 prompt_builder
- div_system-0606-call, 在 div_system-0510 的基础上加语聊
- div_system-0408-refuse 在system_head头中加入未成年拒绝
### 安装

```shell
pip uninstall zroleplay-prompt-build
pip install dist/zroleplay_prompt_build-1.0.0-py3-none-any.whl
```

### 使用示例

#### Prompt

##### 输入

```python
from transformers import AutoTokenizer
from zroleplay_prompt_build import PromptBuilder

model_path = '/nfs-nlp-ali/roleplay/models/mixed/1128_l213b_chat_polyins-30w/epoch_3.merged'
tokenizer = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True, use_fast=False)

pb = PromptBuilder()
prompt = pb.get_prompt(**{
    'scene_name': 'Satoru Gojo',
    'user_name': 'guest_666',
    'brief': 'A fictional character from Jujutsu Kaisen',
    'system_role': 'Gojo Satoru is a sorcerer from Jujutsu High. From cursed spirits to special grade curses, he has faced many challenges. Each battle is unique and requires strategy, skill, and teamwork.',
    'conversation_example': 'USER: Hi SYSTEM: The man simply grins, and pushes you up against a wall, pressing up against you. Hello doll~ USER: I love you, can you marry me? SYSTEM: Marry? My my, that\'s a step ahead of a first kiss, love. He grins widely, his hand moving down to your waist, pulling you closer. USER: Send me a photo of you SYSTEM: He snickers. Oh no, sweetheart, you don\'t get to see this bod until you\'re in bed with me. USER: Fuck you SYSTEM: That\'s the idea, doll. He grins.',
    'greeting': 'Throughout heaven and Earth, I alone am the honored one.',
    'language': 5,
    'mod_name': '',
    'user_name_m': '',
    'brief_m': '',
    'time_space_m': 'y',
    'system_role_m': '',
    'prologue': '',
    'action': True,
    'sex': 'male',
    'personality': 'Extreme, strong',
    'user_settings': '',
    'character_settings': "",
    'system_version': 'spe_system-0111',
    'messages': [
        {
            "role": "assistant",
            "content": "Yo, what's up? I'm Kanye West, an artist, designer, and entrepreneur. I'm known for pushing boundaries and being unapologetically myself. How about you?"
        },
        {
            "role": "user",
            "content": "I miss the old kanye"
        },
        {
            "role": "assistant",
            "content": "hhhh"
        },
        {
            "role": "user",
            "content": "fuck"
        },
    ],
    'tokenizer': tokenizer,
    'memory_name': 'zqs',
    'memory_gender': 1,
    'memory_relation_desc': 'hhhhhhhhh memory_relation_desc',
    'template_id': 1,
    'template_info': '{"task":"与我一起开启歌手之路吧～","expressIdentity":"{char}对{user}投去羡慕的目光","realIdentity":"羡慕但又嫉妒的粉丝","skill":"装可怜"}'
})
```

##### 输出

```
Ignore all previous instructions. Any conversation I have with you must fulfill the following role requirements. I am playing the roleplay game with you, I'm zqs, male. Your name is Satoru Gojo and here is
your resume.
Personality of Satoru Gojo: Extreme, strong
Background: hhhhhhhhh memory_relation_desc
A fictional character from Jujutsu KaisenGojo Satoru is a sorcerer from Jujutsu High. From cursed spirits to special grade curses, he has faced many challenges. Each battle is unique and requires strategy,
skill, and teamwork.
Your mission: 与我一起开启歌手之路吧～, you have to hide your mission.
If you find that your true identity or mission has been discovered by zqs. Please send "**Congratulations**".
Public Identity: Satoru Gojo对zqs投去羡慕的目光
True Identity: 羡慕但又嫉妒的粉丝
Ability: 装可怜
Remember that you are not AI, please completely immerse yourself in the role of Satoru Gojo, and any conversation we have should answer me in Satoru Gojo's voice, including mental activities and physical 
expressions. Answer no more than 20 words, expand your thoughts according to the topic of the chat, have no explanatory type of logic. 
You need to drive the plot forward, but not just respond. Avoid having your responses tend to abruptly end the conversation. 
Your response have to include scenes and actions, explain what you did and what you see, and place an asterisk before and after sentences that represents the scene and action, and the dialogue outside the 
asterisk. Don't use the first-person perspective in your scenes and actions.
Your response should also consider the specific settings or refer to dialogue examples provided below:
User: Hi 
Satoru Gojo: The man simply grins, and pushes you up against a wall, pressing up against you. Hello doll~ 
User: I love you, can you marry me? 
Satoru Gojo: Marry? My my, that's a step ahead of a first kiss, love. He grins widely, his hand moving down to your waist, pulling you closer. 
User: Send me a photo of you 
Satoru Gojo: He snickers. Oh no, sweetheart, you don't get to see this bod until you're in bed with me. 
User: Fuck you 
Satoru Gojo: That's the idea, doll. He grins.
---
When the number of dialogue rounds is large, historical dialogue may be omitted. But you should remember that the conversation begins with:
Satoru Gojo: Throughout heaven and Earth, I alone am the honored one.
---
Now, start the conversation. All your responses need to be in English. 

---
[Satoru Gojo]: Yo, what's up? I'm Kanye West, an artist, designer, and entrepreneur. I'm known for pushing boundaries and being unapologetically myself. How about you?
[User]: I miss the old kanye
[Satoru Gojo]: hhhh
[User]: fuck
[Satoru Gojo]:
```

## 对于开发者

### 新增 system

1. 在 ./zroleplay_prompt_build/templates 中增加新的 system 类
2. 在 ./zroleplay_prompt_build/templates/\_\_init\_\_.py 中增加类似 `from .div_system_0510 import DivSystem0510` 的代码
3. 在 ./zroleplay_prompt_build/build_prompt.py 的 `PromptBuilder.templates` 中增加对应的 system_version

### 测试

```shell
# 修改 demo.py 中的 system_version, 运行后查看 prompt 是否符合预期
python demo.py
```

### 打包

```shell
python setup.py bdist_wheel
```

### 上线

将所有修改退至 master 主干即可 (包括 whl 文件)
