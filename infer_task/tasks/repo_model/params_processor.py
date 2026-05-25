
def process_params2cmd(body_json) -> list[str]:
    pull_params = []
    # worker的远程仓库地址
    repo_dir = body_json.get("repo_dir", None)
    # worker分支名
    repo_branch = body_json.get("repo_branch", None)
    # 目标拉取地址
    target_dir = body_json.get("target_dir", None)
    # 模型名称
    model_name = body_json.get("model_name", None)
    if repo_dir is None or repo_branch is None or target_dir is None or model_name is None \
        or not isinstance(repo_dir, str) or not isinstance(repo_branch, str) or not isinstance(target_dir, str) or not isinstance(model_name, str):
        return pull_params
    if not repo_dir.startswith("git@"):
        print(f"please use ssh git url, repo url is {repo_dir}")
        return pull_params

    pull_params.extend(["-r", repo_dir])
    pull_params.extend(["-b", repo_branch])
    pull_params.extend(["-t", target_dir])
    pull_params.extend(["-m", model_name])

    cmd = ['bash', f"tasks/repo_model/repo_model.sh"]
    cmd.extend(pull_params)
    
    return cmd
