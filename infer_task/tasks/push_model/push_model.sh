#!/bin/bash
set -ex

git_url=""
full_branch=""
model_dir=""
ssh_key="/home/homework/ssh-key/id_auto_infer"

while [[ $# -gt 0 ]]; do
    case "$1" in
        -r|--repo-url)
            git_url="$2"
            shift 2
            ;;
        -b|--branch)
            full_branch="$2"
            shift 2
            ;;
        -m|--model-dir)
            model_dir="$2"
            shift 2
            ;;
        *)
            echo "未知参数: $1"
            exit 1
            ;;
    esac
done

check_required_param() {
    if [ -z "$2" ]; then
        echo "错误：必须提供 $1 参数"
        exit 1
    fi
}

check_required_param "-r/--repo-url" "$git_url"
check_required_param "-b/--branch" "$full_branch"
check_required_param "-m/--model-dir" "$model_dir"

validate_ssh_key() {
    if [ ! -f "$1" ]; then
        echo "错误：SSH密钥文件不存在: $1" >&2
        exit 2
    fi
    
    if [ "$(stat -c %a "$1")" != "600" ]; then
        echo "警告：密钥权限异常，尝试自动修复..."
        chmod 600 "$1" || (echo "修复失败，请手动执行: chmod 600 $1" >&2; exit 3)
    fi

    if ! grep -q "PRIVATE KEY" "$1"; then
        echo "错误：非标准SSH私钥文件: $1" >&2
        exit 3
    fi
}

validate_git_url() {
    if [[ "$1" != "git@"* ]]; then
        echo "错误：错误的仓库地址: $1，请使用ssh地址"
        exit 3
    fi
}

validate_ssh_key "${ssh_key}"
validate_git_url "${git_url}"

cd "$model_dir"

export GIT_SSH_COMMAND="ssh -i \"$ssh_key\" -o StrictHostKeyChecking=no -o LogLevel=ERROR"

local_remote_url=$(git remote get-url origin 2>/dev/null || echo "")

# remove suffix .git
if [[ "$local_remote_url" == *.git ]]; then
    # 去掉结尾的 .git
    local_remote_url="${local_remote_url%.git}"
fi

if [ -z "$local_remote_url" ]; then
    echo "错误：本地仓库没有配置origin远程仓库"
    exit 6
elif [ "$local_remote_url" != "$git_url" ]; then
    echo "错误：本地仓库的远程URL ($local_remote_url) 与指定的git_url ($git_url) 不匹配"
    exit 7
fi

if git show-ref --verify --quiet "refs/heads/$full_branch"; then
    git stash
    git checkout "$full_branch"
    git stash pop
    echo "▸ 切换到现有分支 [$full_branch]"
else
    git checkout -b "$full_branch"
    echo "▸ 创建并切换到新分支 [$full_branch]"
fi

git add .
git commit -m "[update] new model $full_branch" || echo "没有需要提交的更改"
git push --set-upstream  origin "$full_branch"

echo "▸ 模型推送成功"

echo "▸ 开始清理LFS数据..."
git lfs prune --force
echo "▸ LFS数据清理完成"