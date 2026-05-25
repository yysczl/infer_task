
'''
model-dir: 模型地址
recipe: 模型量化方式
max-model-len: 模型最大上下文，recipe为full不生效
advanced-config
    use-dynamic: 是否使用动态量化，默认为false
    use-fp8kv: 是否使用fp8kv，默认为true
'''
# note：潜在会被替换的值需要设置为str()
def process_params2cmd(body_json) -> list[str]:
    quant_params = []
    model_dir = body_json.get("model-dir", None)
    recipe = body_json.get("recipe", None)
    model_len = body_json.get("max-model-len", None)
    use_dynamic = body_json.get("use-dynamic", False)
    use_fp8kv = body_json.get("use-fp8kv", True)

    if model_dir is None:
        return {"message": f"unknown params, model-dir: {model_dir}, receipe: {recipe}"}
    quant_params.extend(["-m", str(model_dir)])
    if model_len and recipe != 'full':
        quant_params.extend(['-l', str(model_len)])

    if recipe == 'full':
        quant_params.extend(["-q", "fp8_full"])
    else:
        quant_params.extend(["-q", str(recipe)])
        if use_dynamic:
            quant_params.append("--dynamic")
        if use_fp8kv:
            quant_params.append("--fp8kv")

    cmd = ["bash", "tasks/quantization/quantization.sh"]
    for arg in quant_params:
        cmd.append(arg)
    return cmd
