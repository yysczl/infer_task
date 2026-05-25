#!/bin/bash
set -ex

# 初始化变量
git_url=""
full_branch=""
target_dir=""
model_type=""
ssh_key="/home/homework/ssh-key/id_auto_infer"

# 解析命令行参数
while [[ $# -gt 0 ]]; do
    case "$1" in
        -s|--source-dir)
            git_url="$2"
            shift 2
            ;;
        -b|--branch)
            full_branch="$2"
            shift 2
            ;;
        -t|--target-dir)
            target_dir="$2"
            shift 2
            ;;
        -m|--model-type)
            model_type="$2"
            shift 2
            ;;
        *)
            echo "未知参数: $1"
            exit 1
            ;;
    esac
done

# 验证必要参数
check_required_param() {
    if [ -z "$2" ]; then
        echo "错误：必须提供 $1 参数"
        exit 1
    fi
}

check_required_param "-r/--repo-url" "$git_url"
check_required_param "-b/--branch" "$full_branch"
check_required_param "-t/--target-dir" "$target_dir"
check_required_param "-m/--model-type" "$model_type"

# 安全验证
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
# 配置SSH命令
export GIT_SSH_COMMAND="ssh -i \"$ssh_key\" -o StrictHostKeyChecking=no -o LogLevel=ERROR"

repo_path="${target_dir}"
mkdir -p "$repo_path"


# 智能仓库处理
if [ -d "$repo_path/.git" ]; then
    cd "$repo_path"
    git remote set-url origin "${git_url}"
    git fetch origin "$full_branch"
    git stash # 本地保存已有更改
    git checkout "$full_branch"
    echo "▸ 检出已有仓库分支 [$full_branch]"
else
    cd "$repo_path"
    echo "▸ 克隆新仓库到指定路径"
    git clone "$git_url" "$repo_path"
    git fetch origin "$full_branch"
    git checkout "$full_branch"
fi

cur_branch=$(git rev-parse --abbrev-ref HEAD)
if [ "${cur_branch}" != "$full_branch" ]; then
    git checkout "$full_branch"
    sleep 1
fi
cur_branch=$(git rev-parse --abbrev-ref HEAD)
if [ "${cur_branch}" != "$full_branch" ]; then
    echo "▸ 切换分支失败，请检查分支是否正常, 当前分支 ${cur_branch}，目标分支 ${full_branch}"
    exit 4
fi

# 子模块智能初始化
if [ -f .gitmodules ]; then
    echo "▸ 初始化子模块系统"
    cd "$repo_path"
    git submodule update --init
fi

echo "▸ md5校验"
cd "${repo_path}/${model_type}" && md5sum -c --status md5sums.txt
if [ $? -ne 0 ]; then
    echo "md5 check failed"
    exit 5
fi

echo "远端拉取成功"
