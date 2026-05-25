INIT = 0
RUNNING = 1
STOPPED = 2
ERROR = 3
FORCE_STOPPING = 4
UNENOUGH_RESOURCES = 5
SUCCESS = 6

DATA_TYPE_SERVICE = "service"
DATA_TYPE_CMD = "cmd"
DATA_TYPES = [DATA_TYPE_SERVICE, DATA_TYPE_CMD]

# resource type
RESOURCE_TYPE_RANDOM = 0 # 资源调度按ray方式进行调度
RESOURCE_TYPE_SAME_IP = 1 # 资源调度按首个资源调度的机器，后续任务自动调度该机器，主要用于同机资源依赖比如文件等
RESOURCE_TYPE_SAME_POD = 2 # TODO 暂时不支持

RESULT_FAILED = 0
RESULT_SUCC = 1


'''
运行结果阶段
0: 检查阶段，如果出错说明参数错误
1: 服务启动阶段，如果出错说明启动服务失败，检查service_result字段
2: 命令执行阶段，如果出错说明命令运行时报错，检测cmds_result字段
'''
RESULT_PHASE_CHECK = 0 
RESULT_PHASE_SERVICE = 1
RESULT_PHASE_CMDS = 2



'''
自定义 ERROR 错误相关
'''
class CustomError:
    def __init__(self, code, msg):
        self.code = code
        self.msg = msg
    
    def __str__(self):
        return f"{self.code}: {self.msg}"

NodeInvalidError = CustomError(1001, "Node Invalid")