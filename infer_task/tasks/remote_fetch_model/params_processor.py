'''
fetch model from remote url
--fetch-source git/oss
git:
    repo-dir: git@github.com:openai/gpt-2.git
    target-dir: /tmp/gpt-2
    repo-branch: main
    model-name: gpt2-medium
oss:
    source: oss://llm-model-hub/gpt2-medium
    target: /tmp/gpt-2
'''
def process_params2cmd(body_json) -> list[str]:
    fetch_source = body_json.get("fetch-source", None)
    if fetch_source is None:
        raise Exception("please specify fetch_source")
    if fetch_source == "git":
        return fetch_git_model(body_json)
    elif fetch_source == "oss":
        return fetch_oss_model(body_json)
    else:
        raise Exception(f"unknown fetch_source {fetch_source}")

def fetch_git_model(body_json):
    pull_params = []
    repo_dir = body_json.get("repo-dir", None)
    repo_branch = body_json.get("repo-branch", None)
    target_dir = body_json.get("target-dir", None)
    model_name = body_json.get("model-name", None)
    if repo_dir is None or repo_branch is None or target_dir is None or model_name is None \
        or not isinstance(repo_dir, str) or not isinstance(repo_branch, str) or not isinstance(target_dir, str) or not isinstance(model_name, str):
        return pull_params
    if not repo_dir.startswith("git@"):
        print(f"please use ssh git url, repo url is {repo_dir}")
        return pull_params

    pull_params.extend(["-s", repo_dir])
    pull_params.extend(["-t", target_dir])
    pull_params.extend(["-b", repo_branch])
    pull_params.extend(["-m", model_name])

    cmd = ['bash', f"tasks/remote_fetch_model/remote_fetch_model.sh", "--fetch-source", "git"]
    cmd.extend(pull_params)
    
    return cmd


def fetch_oss_model(body_json):
    source_dir = body_json.get("source", None)
    target_dir = body_json.get("target", None)
    return [
        'bash',
        f"tasks/remote_fetch_model/remote_fetch_model.sh",
        "--fetch-source", "oss",
        "-s", source_dir,
        "-t", target_dir
    ]