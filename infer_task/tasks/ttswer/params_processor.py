def process_params2cmd(body_json) -> list[str]:
    evaluate_params = []
    input_dir = body_json.get("input_dir", None)
    langid = body_json.get("langid", "en")
    if input_dir is None:
        return {"message": f"unknown params, input_dir: {input_dir}"}
    evaluate_params.extend(["--input_dir", input_dir])
    evaluate_params.extend(["--langid", langid])
    cmd = ["bash", "tasks/ttswer/ttswer.sh"]
    for arg in evaluate_params:
        cmd.append(arg)
    return cmd