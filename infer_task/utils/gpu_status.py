from pynvml import nvmlInit, nvmlDeviceGetHandleByIndex, nvmlDeviceGetUtilizationRates, nvmlDeviceGetMemoryInfo, nvmlShutdown

def get_gpu_idles(gpu_ids: list[str]):
    """
    获取指定 GPU 的使用率和内存使用情况，并计算空载分数
    """
    nvmlInit()
    result = {}
    for gpu_id in gpu_ids:
        handle = nvmlDeviceGetHandleByIndex(int(gpu_id))

        util = nvmlDeviceGetUtilizationRates(handle)
        gpu_util = util.gpu / 100

        # 获取显存使用情况
        mem_info = nvmlDeviceGetMemoryInfo(handle)
        memory_used = mem_info.used / (1024 ** 2)  # MB
        memory_total = mem_info.total / (1024 ** 2)  # MB
        memory_util = (memory_used / memory_total)  # 显存占用百分比
        # 计算负载评分（可以根据需要调整权重）
        idle = 1 - max(gpu_util, memory_util if memory_util < 0.05 else 1) # gpu显存超过5%使用时认为有人用卡，不可用
        result[gpu_id] = idle
    nvmlShutdown()
    return result