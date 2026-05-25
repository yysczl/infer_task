from ray.util.state import get_log

def get_actor_log(params):
    log_infos = ""
    try:
        for k in get_log(actor_id=params.get("actor_id"), tail=params.get("length", 50), suffix=params.get("log_type")):
            log_infos += k
            log_infos += "\n"
    except Exception as e:
        print(e)
    return log_infos