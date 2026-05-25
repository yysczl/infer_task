import importlib
import os
from pathlib import Path
task_processer = {}
function_name = "process_params2cmd"

def get_task_processor(task_type):
    global task_processer
    current_file_path = os.path.abspath(__file__)
    current_dir = os.path.dirname(current_file_path)
    task_dir = os.path.join(current_dir, task_type)
    param_func_file = os.path.join(task_dir, "params_processor.py")
    if not os.path.isdir(task_dir) or not os.path.exists(param_func_file):
        return None
    if task_processer.get(task_type, None) is None:
        module = importlib.import_module(f"tasks.{task_type}.params_processor")
        func = getattr(module, function_name)
        task_processer[task_type] = func
    return task_processer.get(task_type, None)