import time
import hmac
import hashlib
import base64
import urllib.parse
import requests

ROBOT_CONFIGS = {
    "default": {
        "access_token": "4aeb23f11c0feae2e8726dc3f1f1efa4b65525a00f2d7a5dc44e80faa9cc9788",
        "secret": "SECa80f09c3a5b566c0f9f2410a0f986b06d1a0b9e857b04cd7b861bd915f0d98f3"
    },
    "poly": {
        "access_token": "0ff16ab8ccf0da8f4300407672919bc232bd89ca73dc368b3e05bf91f8ef4411",
        "secret": "SECe96d3bc80c7d83812f9f2e2c237d468ef7f1d47a4ed8565550c8f73094009852"
    },
    "zlm": {
        "access_token": "3cd34c290b6f0272b3cea0063288868533ba7c5ac2150aa7f7425f4844ce1241",
        "secret": "SECfce478a89da1e3a55211f2be5544cf4fc7a4558560367702afd14a92c8a1015d"
    }
}

class DingDingWebHookNotifier(object):

    def __init__(self, robot_name = "default"):
        self.params = {}
        robot_config = ROBOT_CONFIGS.get(robot_name, ROBOT_CONFIGS["default"])
        self.access_token = robot_config["access_token"]
        self.secret = robot_config["secret"]
    
    def prepare(self, msg_params):
        for k, v in msg_params.items():
            if k == 'user-mobile' and len(v.strip()) != 0:
                self.params['at_mobiles'] = [v]
        self.params['msg'] = msg_params.get('msg')

    def send(self):
        send_custom_robot_group_message(msg=self.params.get('msg'),
                                        access_token=self.access_token,
                                        secret=self.secret,
                                        at_user_ids=self.params.get('at_user_ids', None),
                                        at_mobiles=self.params.get('at_mobiles', None),
                                        is_at_all=self.params.get('is_at_all', False))
        
def send_custom_robot_group_message(msg, access_token, secret, at_user_ids=None, at_mobiles=None, is_at_all=False):
    """
    发送钉钉自定义机器人群消息
    :param access_token: 机器人webhook的access_token
    :param secret: 机器人安全设置的加签secret
    :param msg: 消息内容
    :param at_user_ids: @的用户ID列表
    :param at_mobiles: @的手机号列表
    :param is_at_all: 是否@所有人
    :return: 钉钉API响应
    """
    timestamp = str(round(time.time() * 1000))
    string_to_sign = f'{timestamp}\n{secret}'
    hmac_code = hmac.new(secret.encode('utf-8'), string_to_sign.encode('utf-8'), digestmod=hashlib.sha256).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))

    url = f'https://oapi.dingtalk.com/robot/send?access_token={access_token}&timestamp={timestamp}&sign={sign}'

    body = {
        "at": {
            "isAtAll": str(is_at_all).lower(),
            "atUserIds": at_user_ids or [],
            "atMobiles": at_mobiles or []
        },
        "text": {
            "content": msg
        },
        "msgtype": "text"
    }
    headers = {'Content-Type': 'application/json'}
    resp = requests.post(url, json=body, headers=headers)
    return resp.json()