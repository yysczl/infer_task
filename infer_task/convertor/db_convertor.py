import time
from sqlalchemy import text
from db.rds.models.performance_model import PolyBenchmark, ZlmBenchmark, benchmark_column, evaluation_column

def convert_data_to_entry(body_json):
    business = body_json.get("business", None)
    task_type = body_json.get("task-type", None)
    performances = body_json.get("performances", None)
    if business is None:
        return None
    entries = []
    if (business.startswith("poly") or business.startswith("zlm")) and task_type == "benchmark":
        for performance in performances:
            if performance.get("model-version", None) is None or performance.get("performance-info", None) is None:
                continue
            entry = PolyBenchmark()
            if business.startswith("zlm"):
                entry = ZlmBenchmark()
            entry.base_model = performance.get("base-model", None)
            entry.business = business
            entry.gpu_type = performance.get("gpu-type", None)
            entry.num_gpus = performance.get("num-gpus", 1)
            entry.llm_framework = performance.get("llm-framework", None)
            entry.model_version = performance.get("model-version", None)
            entry.performance_info = performance.get("performance-info", None)
            entry.create_time = int(time.time()*1000)
            entry.update_time = int(time.time()*1000)
            entries.append(entry)
    elif (business.startswith("poly") or business.startswith("zlm")) and task_type == "evaluation":
        pass
    else:
        return None
    return entries

def convert_data_to_mysql_query_text(body_json: dict):
    business = body_json.get("business", None)
    task_type = body_json.get("task-type", None)
    body_json.pop("task-type")
    column = None
    table = None
    if business.startswith("poly") and task_type == "benchmark":
        table = 'poly_benchmark'
        column = benchmark_column
    elif business.startswith("poly") and task_type == "evaluation":
        table = 'poly_evaluation'
        column = evaluation_column
    elif business.startswith("zlm") and task_type == "benchmark":
        table = 'zlm_benchmark'
        column = benchmark_column
    elif business.startswith("zlm") and task_type == "evaluation":
        table = 'zlm_evaluation'
        column = evaluation_column
    else:
        print("unknown business or task-type")
        return
    select_clauses = ['business', 'base_model', 'model_version']
    subjson = []
    for selection in column:
        if selection not in select_clauses and selection != 'performance_info':
            subjson.append(f"'$.{selection}'")
            subjson.append(selection)
    if subjson:
        select_clauses.append("JSON_ARRAYAGG(JSON_SET(performance_info, " + ",".join(subjson) + "))")
    else:
        select_clauses.append("JSON_ARRAYAGG(performance_info)")
    base_sql = "SELECT "+ ",".join(select_clauses) + f" FROM {table}"
    where_clauses = []
    params = {}
    for selection, val in body_json.items():
        params[selection] = val
        if selection == 'create_time' or selection == 'update_time':
            where_clauses.append(f"{selection} >= :{selection}")
        elif selection in column:
            where_clauses.append(f"{selection} = :{selection}")
        else:
            where_clauses.append(f"JSON_CONTAINS(performance->>'$.{selection}', :{selection})")

    if where_clauses:
        base_sql += " WHERE " + " AND ".join(where_clauses)
    
    base_sql += " GROUP BY base_model, model_version, business"
    print(f"spl: {base_sql}")
    return text(base_sql), params