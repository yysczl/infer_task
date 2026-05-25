def process_params2cmd(body_json) -> list[str]:
    evaluate_params = []
    input_dir = body_json.get("input_dir", None)
    langid = body_json.get("langid", "en")
    server = body_json.get("server", None)
    stream = body_json.get("stream", None)
    max_workers = body_json.get("max_workers", None)
    voice = body_json.get("voice", None)
    output_dir = body_json.get("output_dir", None)
    if input_dir is None or server is None or output_dir is None:
        print(f"unknown params, input_dir or server or output_dir is None")
        return []

    evaluate_params.extend(["--input_dir", input_dir])
    evaluate_params.extend(["--langid", langid])
    evaluate_params.extend(["--server", server])
    evaluate_params.extend(["--output_dir", output_dir])
    if stream is not None:
        evaluate_params.extend(["--stream", stream])
    if max_workers is not None:
        evaluate_params.extend(["--max_workers", max_workers])
    if voice is not None:
        evaluate_params.extend(["--voice", voice])
    cmd = ["bash", "tasks/sendtts/sendtts.sh"]
    for arg in evaluate_params:
        cmd.append(arg)
    return cmd