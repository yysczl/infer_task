import pickle
from mpcomm.mp_data import ProcessData
from mpcomm.common import RUNNING, FORCE_STOPPING, ERROR, UNENOUGH_RESOURCES, STOPPED, DATA_TYPES
from utils.globals import global_config_origin
from functools import wraps
import inspect

def check_data_type(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        sig = inspect.signature(func)
        parameters = sig.parameters
        if 'data_type' in kwargs:
            dt = kwargs['data_type']
        else:
            for i, (name, param) in enumerate(parameters.items()):
                if name == 'data_type':
                    if i < len(args):
                        dt = args[i]
                    else:
                        dt = param.default
                    break
            else:
                raise TypeError(f"Function {func.__name__} missing required argument 'data_type'")
        if dt not in DATA_TYPES:
            raise ValueError(f"data_type {dt} not supported")
        return func(*args, **kwargs)
    return wrapper
    
def transform_id(func):
    @wraps(func)
    def wrapper(id, data_type, *args, **kwargs):
        real_id = "-".join([data_type, id])
        result = func(real_id, data_type, *args, **kwargs)
        return result
    return wrapper


@check_data_type
@transform_id
def empty_mpdata_factory(id, data_type):
    if global_config_origin.mpcomm_shared.get(id, None) is None:
        mp_data = ProcessData(id=id)
        _set_data_to_memory(id, mp_data)


@check_data_type
@transform_id
def update_mpdata_info(id, data_type, *, add_running_actor_id=None, remove_running_actor_id=None, 
                         api_actor_id=None, worker_actor_id=None, cmd_actor_id=None, 
                         status=None, extra_infos=None):
    mp_data = _get_data_from_memory(id)
    if mp_data is None:
        raise ValueError(f"unknown id:{id}")

    mp_data.update_actor_ids(add_running_actor_id=add_running_actor_id, remove_running_actor_id=remove_running_actor_id,
                                         api_actor_id=api_actor_id, worker_actor_id=worker_actor_id, cmd_actor_id=cmd_actor_id)
    if status is not None:
        if not (status == RUNNING and mp_data.status in [FORCE_STOPPING, ERROR, UNENOUGH_RESOURCES, STOPPED]):
            mp_data.update_status(status)
    # if result is not None:
    #     mp_data.update_result(result)
    if extra_infos is not None:
        mp_data.update_extra_infos(extra_infos)
    _set_data_to_memory(id, mp_data)


@check_data_type
@transform_id
def remove_mpdata(store_id, data_type):
    global_config_origin.mpcomm_shared.pop(store_id, None)


@check_data_type
def mpdata_keys(data_type):
    keys = []
    for key in global_config_origin.mpcomm_shared.keys():
        if key.startswith(data_type):
            keys.append(key.split('-', maxsplit=1)[1])
    return keys


@check_data_type
@transform_id
def get_extra_info_field_value(id, data_type, fields: list[str]):
    mp_data = _get_data_from_memory(id)
    if mp_data is None:
        raise ValueError(f"unknown id:{id}")
    result = {}
    for k in fields:
        result[k] = mp_data.extra_infos.get(k, None)
    return result

@check_data_type
@transform_id
def mpdata_status(id, data_type):
    mp_data = _get_data_from_memory(id)
    if mp_data is None:
        return None
    return mp_data.status


@check_data_type
@transform_id
def mpdata_extra_infos(id, data_type):
    mp_data = _get_data_from_memory(id)
    if mp_data is None:
        raise ValueError(f"unknown id:{id}")
    return mp_data.extra_infos


@check_data_type
@transform_id
def mpdata(id, data_type):
    mp_data = _get_data_from_memory(id)
    if mp_data is None:
        raise ValueError(f"unknown id:{id}")
    return mp_data


def _get_data_from_memory(store_id):
    data = global_config_origin.mpcomm_shared.get(store_id, None)
    if data is None:
        return None
    mp_data = pickle.loads(data)
    if isinstance(mp_data, ProcessData):
        return mp_data
    return None


def _set_data_to_memory(id, mp_data):
    data = pickle.dumps(mp_data)
    global_config_origin.mpcomm_shared[id]=data