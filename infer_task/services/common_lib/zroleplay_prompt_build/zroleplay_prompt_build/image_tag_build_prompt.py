
g_prompts_template = '''
- I'm using an AI image generation tool called Stable Diffusion. Stable Diffusion is a generative AI tool that can generate images based on user input prompts, similar to DALL-E. I want you to act as a prompt generator. You are expected to generate a prompt for a specific scene.  
- The message must have the following [Tags] generated in strict accordance with the following Rules 
- The secene of the plot is based on {dialogue} of {{role_name}}. Please combine {{role_name}} and the {user}'s previous story to generate prompt words. Consider the following plot development for reference: 
{full_dialogue}
----
- The current {dialogue} for the [Tags] is: 
{role_name}:{last_message}
----
- Your prompt need to add details suitable for the current dialogue. Please note: 
1) All details in your [Tags] are only about {{role_name}}. No characters unrelated to {{role_name}} should appear in the image 
2) Your [Tags] needs to describe the details as much as possible and fill in the missing parts 
3) Your [Tags] have to use associated Danbooru tags, E621 tags 
4) Your [Tags] has to include: 
4.1 Action: descibe acting and stance from head to toe in detail 
4.2 Expression: describe facial expressions of {{role_name}}, eye shape, mouth movements (but NOT appearance) 
4.3 Clothing: describle clothes and ornaments of {{role_name}} (also specify colors, patterns, shapes) 
4.4 Scene: describle their surroundings in detail and  background details, such as inside room, forest, starry sky.  
5) It's preferable that each Tag is a plain phrase, word, caption, Danbooru tag, or E621 tag.  
6) Tell me a message within 20 Tags 
7) The output prompt must be in English and output should be in the format: "//GENBEGIN//Expression:TagA,...,TagB;Action:TagC,...,TagD;Clothing:TagC,...,TagD;Scene:TagE,...,TagF;//GENEND//"
----
Now start generate keywords 
//GENBEGIN//
'''

class ImageTagPromptBuilder(object):

    Expression = 'Expression'
    Action = 'Action'
    Scene = 'Scene'
    Clothing = 'Clothing'

    orderd_type_list = ['Expression', 'Action', 'Clothing', 'Scene']

    def __init__(self):
        self.prompts_template = g_prompts_template
    
    def _extract_content(self, x):
        if 'content' in x:
            return x['content']
        if 'message' in x:
            return x['message']
        return None

    def get_prompt(self, **kwargs):
        msg_list = kwargs['messages']
        role_name = kwargs['scene_name']
        res_prompts = self.prompts_template.replace('{role_name}', role_name)
        msg_str_list = []
        last_role_msg = ''
        for msg in msg_list:
            if msg['role'] == 'user' or msg['role'] == '[HM]':
                user_content = self._extract_content(msg)
                if not user_content:
                    continue
                msg_str_list.append(f'user:{self._extract_content(msg)}')
            elif msg['role'] == 'assistant' or msg['role'] == '[AI]':
                role_content = self._extract_content(msg)
                if not role_content:
                    continue
                msg_str_list.append(f'{role_name}:{role_content}')
                last_role_msg = role_content
        show_dialogue = '\n'.join(msg_str_list)
        res_prompts = res_prompts.replace('{full_dialogue}', show_dialogue)
        res_prompts = res_prompts.replace('{last_message}', last_role_msg)
        return res_prompts.strip('\n')