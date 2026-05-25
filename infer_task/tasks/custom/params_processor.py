def process_params2cmd(body_json) -> list[str]:
    cmds = body_json.get("cmds", None)
    if not cmds:
        raise Exception("cmd is empty")
    final_cmd_params = []
    for cmd in cmds:
        if isinstance(cmd, str):
            final_cmd_params.append(cmd)
        elif isinstance(cmd, list):
            for i in range(len(cmd)):
                cmd[i] = f"{cmd[i]}"
            final_cmd_params.append(cmd.join(" "))
        else:
            raise Exception("cmd params is not str or list")
    cmd = ["bash", "tasks/custom/custom.sh"]
    cmd.extend(final_cmd_params)
    return cmd