SELECT base_model, model_version, gpus, llm_framework, jsonb_agg(performance_info)
FROM poly_benchmark
WHERE business = 'poly' and gpus = 'xxx' and base_model = 'xxx' -- 依赖于用户自己选择的筛选，如果没有则不筛选
GROUP BY base_model, model_version, gpus, llm_framework
ORDER BY create_time desc