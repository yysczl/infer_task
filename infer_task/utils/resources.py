from utils.globals import global_config_origin

def get_task_basic_resources(task_type, extra_paths=[])->dict:
    resources = global_config_origin.resources["task"].get(task_type, {})
    for pa in extra_paths:
        resources = resources.get(pa, {})
    return resources

def get_service_basic_resources(service_type):
    resources = global_config_origin.resources["service"].get(service_type, None)
    if resources is None:
        return {}
    return resources