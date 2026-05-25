import os
import urllib
from utils.file import read_json_file
from jobs.v1.base_job import BaseJob
from jobs.v1.models.node import ParamsCtx, BaseParam
from utils.file import read_json_file
from utils.globals import global_config_origin
from utils.resources import get_task_basic_resources
from utils.param import extract_last_segment
from tasks.push_model.params_processor import process_params2cmd as push_process_params2cmd
from tasks.remote_fetch_model.params_processor import process_params2cmd as model_process_params2cmd
from tasks.evaluation.params_processor import process_params2cmd as eval_process_params2cmd
from tasks.quantization.params_processor import process_params2cmd as quant_process_params2cmd
from tasks.custom.params_processor import process_params2cmd as custom_process_params2cmd
from jobs.v1.base_job import JOB_STATUS_FAILED
from pathlib import Path

class ResultWriter:
    def __init__(self, pass_quant, base_result_file, quant_result_file):
        self.pass_quant = pass_quant
        self.base_result_file = base_result_file
        self.quant_result_file = quant_result_file
    
    def generate_result(self):
        base_data = read_json_file(self.base_result_file)
        quant_data = read_json_file(self.quant_result_file) if not self.pass_quant else None
        if base_data is None or (not self.pass_quant and quant_data is None):
            # 任务没有执行完，直接返回
            return None, None

        # write Markdown content to file
        result_dir = os.path.dirname(os.path.dirname(self.base_result_file))
        output_file_path = os.path.join(result_dir, 'evaluation_result.md')
        with open(output_file_path, 'w') as file:
            file.write("# Base Result\n")
            file.write(self.convert_json_to_markdown(base_data))
            if not self.pass_quant:
                file.write("# Quantization Result\n")
                file.write(self.convert_json_to_markdown(quant_data))
        # delete old file
        os.remove(self.base_result_file)
        if not self.pass_quant:
            os.remove(self.quant_result_file)
        
        return None, None
    
    def convert_json_to_markdown(self, data):
        base_table_rows = []
        for benchmark, metrics in data["results"].items():
            row = {
                "Benchmark": benchmark,
                "strict-match (mean)": None,
                "strict-match (stderr)": None,
                "flexible-extract (mean)": None,
                "flexible-extract (stderr)": None,
            }

            for key, value in metrics.items():
                base, category = key.split(",", 1)
                if base == "exact_match":
                    row[f"{category} (mean)"] = round(value, 6)
                elif base == "exact_match_stderr":
                    row[f"{category} (stderr)"] = round(value, 6)

            base_table_rows.append(row)

        headers = base_table_rows[0].keys()
        markdown_content = "| " + " | ".join(headers) + " |\n"
        markdown_content += "|---" * len(headers) + "|\n"
        for row in base_table_rows:
            markdown_content += "| " + " | ".join(str(val) for val in row.values()) + " |\n"
        return markdown_content

class QuantNodeResultWriter:
    def __init__(self, quant_config_file):
        self.quant_config_file = quant_config_file
    
    def generate_result(self):
        return None, read_json_file(self.quant_config_file)

class PreProductJob(BaseJob):
    def __init__(self, params_body):
        super().__init__()
        self.params_body = params_body
        self.user_tag = params_body.get("user-tag", "")
        self.notify_params = {}
        self.result_writer = None
        self.quant_node_result_writer = None
        self.current_pipeline = None

        # job internal fields
        self.cluster = None
        self.num_gpus = 0
        self.model_source = None
        self.base_result_file = None
        self.quant_result_file = None
        self.push_branch = None
        self.push_branch_recipe = None
        self.model_repo_name = None
        self.if_push_model = False
        self.push_repo_url = None
        self.recipe = None
    
    def _init_and_check_params(self):
        # init gpu num
        available_gpus = self.params_body.get("CUDA_VISIBLE_DEVICES", None)
        if available_gpus is not None and self.params_body.get('num-gpus', None) is None:
            self.params_body['num-gpus'] = len(available_gpus.split(","))
        if self.params_body.get('num-gpus', None) is None:
            self.params_body['num-gpus'] = 2
        
        # init params
        self.cluster = self.params_body.get("cluster", None)
        self.if_push_model = self.params_body.get("model", {}).get("push-model", False)
        self.push_repo_url = self.params_body.get("model", {}).get("git-push-repo-url", None)
        self.push_branch = self.params_body.get("model", {}).get("git-push-branch", None)
        self.pass_quant = self.params_body.get("pass-quant", False)
        self.model_source = self.params_body.get("model", {}).get("model-source", None)
        self.num_gpus = self.params_body.get("num-gpus", 0)
        if self.if_push_model and self.push_repo_url:
            self.model_repo_name = self.push_repo_url.rsplit('/', 1)[1]
            if self.model_repo_name.endswith(".git"):
                self.model_repo_name = self.model_repo_name.removesuffix(".git")
        self._prepare_notify_params()
        
        # check params 
        if not self.model_source:
            raise ValueError("model source is empty")
        if not self.cluster:
            raise ValueError("cluster is empty")

        # quant must provide recipe
        if not self.pass_quant:
            self.recipe = self.params_body.get("recipe", None)
            self.use_dynamic = self.params_body.get("use_dynamic", False)
            self.use_fp8kv = self.params_body.get("use_fp8kv", False)
            self.full_recipe = self.add_placeholders('recipe_name')
            self.quant_model_dir = self.add_placeholders('output_dir')
            if not self.recipe:
                raise ValueError("Quant must specify the recipe!")

        # oss requires pushing model
        if self.model_source == 'oss':
            if not self.if_push_model:
                raise ValueError("oss must push model, Otherwise, the model cannot be guaranteed to be stored")
            if not self.push_repo_url:
                raise ValueError("push model miss git repo url")

    def _prepare_resource_group(self):
        resources_path = []
        if self.cluster == 'online':
            resources_path.append(self.cluster)
        else:
            resources_path.extend(['local', self.cluster])

        if self.recipe == 'nvfp4':
            resources_path.append('gpu_5090') # nvfp4强制使用5090
        
        self.resource_params["gpu"] = ("gpu", resources_path, self.num_gpus)
        if self.model_source == 'oss':
            self.resource_params["p0_dir"] = ("repo_dirs", ["model", self.cluster, self.model_repo_name], 1)
            if self.cluster == "ks" and self.if_push_model and not self.pass_quant:
                self.resource_params["p1_dir"] = ("repo_dirs", ["model", "ali", self.model_repo_name], 1)

    def pre_process(self):
        self._init_and_check_params()
        self._prepare_resource_group()
    
    def update_params_based_allocated_resources(self):
        gpu_infos = self.get_gpu_infos_from_allocated_resource()
        if gpu_infos:
            self.pod_type, self.gpu_type, self.cluster, self.ip = gpu_infos

    def _get_task_resources(self, task_type: str, extra_paths: list = [], eval_vllm_version: str = None):
        resources = self.params_body.get("resources", {}).copy()
        if self.cluster is not None:
            resources[self.cluster] = 1
            resources[self.pod_type] = 1
            resources[self.gpu_type] = 1 # 不需要和num-gpus一样的数量，只负责调度
        
        task_resources = get_task_basic_resources(task_type, extra_paths=extra_paths) | resources
        
        # 如果是评估任务，添加vllm版本资源
        if task_type == "evaluation":
            task_resources = task_resources | {eval_vllm_version: 1}

        return task_resources

    def _prepare_model_node_params(self):
        remote_params= self._model_params()
        if not remote_params:
            return None, None

        cmds = []
        if remote_params.get('fetch-source', None) == "oss":
            pt = Path(self.current_pipeline.get_resources("model_dir"))
            parent_pt = pt.parent
            cmds.append(['find', f"{parent_pt}", '-maxdepth', '1', '-type', 'd', '-name', 'pytorch_model*', '-exec', 'rm', '-rf', '{}', '+'])
            cmds.append(['mkdir', '-p', f"{remote_params['target']}"])
        
        cmd = model_process_params2cmd(remote_params)
        cmds.append(cmd)
        
        ray_resources = self._get_task_resources("remote_fetch_model")
        
        params_ctx = ParamsCtx(cmds_ctx=BaseParam(params=cmds, extra_resources=ray_resources, num_gpus=self.num_gpus))

        return params_ctx, None
        
    def _prepare_quantization_node_params(self):
        if self.pass_quant:
            return None, None
        
        model_len = self.params_body.get("max-model-len", None)
        model_dir = self.current_pipeline.get_resources("model_dir")

        if self.recipe == 'full':
            self.full_recipe.place("fp8_full")
            self.quant_model_dir.place(model_dir+"_fp8_full")
        else:
            self.quant_node_result_writer = QuantNodeResultWriter(os.path.join(Path(model_dir).parent, "quant_config.json"))

        quant_params = {
            'model-dir': model_dir,
            'recipe': self.recipe,
            'max-model-len': model_len,
            'use-dynamic': self.use_dynamic,
            'use-fp8kv': self.use_fp8kv
        }
        cmd = quant_process_params2cmd(quant_params)
        cmds = [cmd]
        
        extra_paths = [f"{self.recipe}"]
        ray_resources = self._get_task_resources("quantization", extra_paths=extra_paths)

        params_ctx = ParamsCtx(cmds_ctx=BaseParam(params=cmds, extra_resources=ray_resources, num_gpus=self.num_gpus))

        return params_ctx, None

    def _eval_params(self, result_file: str):
        return {
            "eval-type": "vllm",
            "eval-params": {
                "model_args": f"pretrained={os.path.dirname(result_file)},add_bos_token=True,gpu_memory_utilization=0.9,tensor_parallel_size={self.num_gpus},max_model_len={self.params_body['max-model-len']},disable_custom_all_reduce=True,enforce_eager=True",
                "batch_size": "auto",
                "max_batch_size": "8",
                "limit": "200",
                "task": "gsm8k",
                "num_fewshot": "5",
                "custom_output_file": result_file
            }
        }
    
    def _prepare_evaluation_node_params(self):
        eval_vllm_version = self.params_body.get("vllm-version", None)
        if eval_vllm_version is None:
            raise Exception("Please specify the vllm version")
        
        model_dir = self.current_pipeline.get_resources("model_dir")
        self.base_result_file = os.path.join(model_dir, "eval_result.json")

        def fn():
            # 构建基础模型评估参数
            eval_base_params = self._eval_params(self.base_result_file)
            cmd = eval_process_params2cmd(eval_base_params)
            cmds = [cmd]
        
            if not self.pass_quant:
                self.quant_result_file = os.path.join(self.quant_model_dir.value(), "eval_result.json")

                # 构建量化模型评估参数
                eval_quant_params = self._eval_params(self.quant_result_file)
                cmd = eval_process_params2cmd(eval_quant_params)
                cmds.append(cmd)
        
            ray_resources = self._get_task_resources("evaluation", extra_paths=["vllm"], eval_vllm_version=eval_vllm_version)
            
            cmds_ctx=BaseParam(params=cmds, extra_resources=ray_resources, num_gpus=self.num_gpus)
            
            self.result_writer = ResultWriter(self.pass_quant, self.base_result_file, self.quant_result_file)

            return cmds_ctx

        gpu_resource = self.allocated_resource.get("gpu", None)
        release_resource = [gpu_resource] if gpu_resource else []
        params_ctx = ParamsCtx(resource_ctx=release_resource)

        return params_ctx, fn

    def _prepare_push_model_p0node_params(self):
        if not self.if_push_model:
            return None, None

        model_dir = os.path.dirname(self.current_pipeline.get_resources("model_dir"))
        
        def fn():
            self.push_branch_recipe = self.push_branch + "_" + self.full_recipe.value()
            push_params = {
                'push_repo_dir': self.push_repo_url,
                'push_branch': self.push_branch_recipe if self.push_branch_recipe else self.push_branch,
                'model_dir': model_dir
            }
            cmds = []
            if self.pass_quant:
                md5cmd = custom_process_params2cmd({"cmds": [f"cd {model_dir}", f"find pytorch_model -type f | sort | xargs md5sum > md5sums.txt"]})
                cmds.append(md5cmd)
            cmd = push_process_params2cmd(push_params)
            cmds.append(cmd)
        
            ray_resources = self._get_task_resources("push_model")
            
            cmds_ctx=BaseParam(params=cmds, extra_resources=ray_resources, num_gpus=0)
            return cmds_ctx

        params_ctx = ParamsCtx()

        return params_ctx, fn
    
    def _prepare_push_model_p1node_params(self):
        if not self.if_push_model:
            return None, None
        
        model_dir = os.path.dirname(self.current_pipeline.get_resources("model_dir"))
        push_params = {
            'push_repo_dir': self.push_repo_url,
            'push_branch': self.push_branch,
            'model_dir': model_dir,
        }
        rm_result_cmd = custom_process_params2cmd({"cmds": [f"rm -f {model_dir}/evaluation_result.md"]})
        md5cmd = custom_process_params2cmd({"cmds": [f"cd {model_dir}", f"find pytorch_model -type f | sort | xargs md5sum > md5sums.txt"]})
        cmd = push_process_params2cmd(push_params)
        cmds = [rm_result_cmd, md5cmd, cmd]
        
        ray_resources = self._get_task_resources("push_model")
        params_ctx = ParamsCtx(cmds_ctx=BaseParam(params=cmds, extra_resources=ray_resources, num_gpus=0))

        return params_ctx, None

    def _prepare_notify_params(self):
        self.notify_params = self.params_body.get("notify-env", {})
        notify_type = self.notify_params.get("notify-type", None)
        robot_name = self.notify_params.get("robot-name", "default")
        self.generate_notifier(notify_type, robot_name)
    
    def notify_result(self):
        path = os.path.dirname(os.path.dirname(self.base_result_file))
        if self.status == JOB_STATUS_FAILED:
            msg = f"失败!!!{self.user_tag}用户preproduct JOB失败了, 请前去查看日志 !!!，模型地址为「 {path} 」"
        else:
            msg = f"{self.user_tag}用户preproduct JOB完成，结果位于「 {path} 」"
            if self.if_push_model:
                git_branch = self.push_branch
                if self.push_branch_recipe is not None:
                    git_branch = self.push_branch_recipe
                encoded_branch = urllib.parse.quote(git_branch, safe='')
                https_url = self.push_repo_url.replace(":", "/").replace("git@", "https://")
                branch_link = f"{https_url}/-/tree/{encoded_branch}?ref_type=heads"
                msg += f"\n模型分支为「{git_branch}」,模型已上传至「 {branch_link} 」仓库"
        self.notify_params = self.notify_params | {"msg": msg}
        self.send_notify(self.notify_params)

    #model参数处理：获得model拉取参数以及模型存储位置
    def _model_params(self):
        remote_params = None
        model_dir = ""
        if self.model_source == 'local':
            model_dir = self.params_body["model"].get("local-model-path", None) # 直接使用本地地址则后续处理不变
        elif self.model_source == 'git':
            repo_dir = self.params_body["model"].get("git-repo-url", None) # 远程仓库地址
            repo_branch = self.params_body["model"].get("git-branch", None) # 分支名
            target_dir = self.params_body["model"].get("target-path", None) # 目标拉取地址
            repo_name = extract_last_segment(repo_dir)
            model_name = global_config_origin.worker_model_relation.get(repo_name, None)
            if model_name is None:
                raise ValueError("model_name is empty")
            
            remote_params = {
                "fetch-source": "git",
                "repo-branch": repo_branch,
                "repo-dir": repo_dir,
                "target-dir": target_dir,
                "model-name": model_name
            }

            model_dir = os.path.join(target_dir, model_name, "pytorch_model")
        elif self.model_source == 'oss':
            source = self.params_body["model"].get("oss-source", None)
            if source is None:
                raise ValueError("OSS source is empty")
            if not source.endswith("/"):
                source = source+"/"
            
            resources_target = self.current_pipeline.get_resources("file_resource")
            model_dir = os.path.join(resources_target, "pytorch_model")
            remote_params = {
                "fetch-source": "oss",
                "source": source,
                "target": model_dir
            }
        else:
            raise ValueError(f"unknown model_source: {self.model_source}")

        self.current_pipeline.set_resources("model_dir", model_dir)
        return remote_params

    def _set_file_resources(self, resource_name):
        # value是一个list
        file_target = self.allocated_resource[resource_name].value[0]
        self.current_pipeline.set_resources("file_resource", file_target)

    def build_pipeline0(self):
        if self.model_source == 'oss':
            self._set_file_resources("p0_dir")
            
        task_func = {
            "p0_model_node": self._prepare_model_node_params,
            "p0_quant_node": self._prepare_quantization_node_params,
            "p0_eval_node": self._prepare_evaluation_node_params,
            "p0_push_node": self._prepare_push_model_p0node_params
        }
        
        for node_name, build_fn in task_func.items():
            params_ctx, node_fn = build_fn()
            if params_ctx is not None:
                self.add_node_to_pipeline(self.current_pipeline, params_ctx, node_name, node_fn)

    def build_pipeline1(self):
        self._set_file_resources("p1_dir")
        
        task_func = {
            "p1_model_node": self._prepare_model_node_params,
            "p1_push_node": self._prepare_push_model_p1node_params
        }
        
        for node_name, build_fn in task_func.items():
            params_ctx, node_fn = build_fn()
            if params_ctx is not None:
                resource = params_ctx.cmds_ctx.extra_resources
                resource.pop("ks", None)
                resource["ali"] = 1 # 替换资源为ali集群
                params_ctx.cmds_ctx.num_gpus = 0
                self.add_node_to_pipeline(self.current_pipeline, params_ctx, node_name, node_fn)
    
    def build_pipelines(self):
        pipeline_funcs = [
            self.build_pipeline0
        ]

        # 判断是否需要构建pipeline1
        if self.cluster == "ks" and self.if_push_model and not self.pass_quant and self.model_source == 'oss':
            pipeline_funcs.append(self.build_pipeline1)
        
        for build_pp_fn in pipeline_funcs:
            self.current_pipeline = self.create_pipeline()
            build_pp_fn()
        
        self.build_dependencies()

    def build_dependencies(self):
        self.add_node_dependency("p0_push_node", "p1_push_node")


    def get_result_writer(self, node: "Node"):
        if node and node.alias_name == "p0_quant_node":
            return self.quant_node_result_writer
        return self.result_writer
