
def process_params2cmd(body_json) -> list[str]:
    push_params = []
    repo_dir = body_json.get("push_repo_dir", None)
    repo_branch = body_json.get("push_branch", None)
    model_dir = body_json.get("model_dir", None)

    if repo_dir is None or repo_branch is None or model_dir is None \
        or not isinstance(repo_dir, str) or not isinstance(repo_branch, str) or not isinstance(model_dir, str):
        return push_params
    if not repo_dir.startswith("git@"):
        print(f"please use ssh git url, repo url is {repo_dir}")
        return push_params

    push_params.extend(["-r", repo_dir])
    push_params.extend(["-b", repo_branch])
    push_params.extend(["-m", model_dir])

    cmd = ['bash', f"tasks/push_model/push_model.sh"]
    cmd.extend(push_params)
    return cmd
