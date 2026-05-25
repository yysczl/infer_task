import requests
import socket
import os
import random

MAX_PORT = 14600
MIN_PORT = 14500
REQUEST_SUCC = 0
REQUEST_EXPCETION = -1

def is_port_available(port)->bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            # 尝试绑定到指定端口
            s.bind(("localhost", port))
            return True
        except OSError:
            # 端口已被占用，继续尝试下一个端口
            return False
    return True


def find_available_port(port=0)->int:
    if port and port > 0 and port < 65536:
        return port if is_port_available(port) else -1
    cur_port = random.randint(0, 100)+MIN_PORT
    for i in range(100):
        if is_port_available(cur_port):
            return cur_port
        cur_port = ((cur_port+1)-MIN_PORT)%(MAX_PORT-MIN_PORT)+MIN_PORT
    return -1


def check_request(url, timeout=5)->int:
    try:
        with requests.get(url, timeout=timeout) as response:
            # 检查 HTTP 状态码是否为 200
            if response.status_code == 200:
                print("请求成功，返回内容:")
                print(response.text[:200])  # 打印前 200 个字符的内容
                return REQUEST_SUCC
            else:
                print(f"请求失败，状态码: {response.status_code}")
                return REQUEST_EXPCETION
    except requests.exceptions.RequestException as e:
        print(f"请求异常: {e}")
        return REQUEST_EXPCETION

def get_pid_by_port(port)->int:
    pid_cmd = f"lsof -i tcp:{port} | grep LISTEN | awk '{{print $2}}'"
    pid = os.popen(pid_cmd).read().strip()
    if pid.isdigit():
        return int(pid)
    return -1