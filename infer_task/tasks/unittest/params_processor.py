import os

def process_params2cmd(body_json) -> list[str]:
    business = body_json.get("business", None)
    server = body_json.get("server", None)
    server_type = body_json.get("server-type", None)
    result_file = body_json.get("result-file", None)
    params = []

    if server is None or server_type is None or result_file is None:
        print(f"unknown params, server: {server}, server_type: {server_type}, result_file: {result_file}")
        return []
    if business is not None:
        params.extend(['--business', business])
    parent_dir = os.path.dirname(result_file)
    if not os.path.exists(parent_dir):
        os.makedirs(parent_dir)
    params.extend(['--server', server, '--server-type', server_type, '--result-file', result_file])
    cmd = ["bash", "tasks/unittest/unittest.sh"]
    for arg in params:
        cmd.append(arg)
    return cmd