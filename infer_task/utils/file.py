import json
import shutil
from pathlib import Path

def read_json_file(file_path):
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            config = json.load(file)
        return config
    except FileNotFoundError:
        print(f"config {file_path} not found")
        return None
    except json.JSONDecodeError:
        print(f"config {file_path} decode error")
        return None
    except Exception as e:
        print(f"read file {file_path} meet exception: {e}")
        return None