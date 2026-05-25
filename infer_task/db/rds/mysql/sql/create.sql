CREATE TABLE poly_benchmark (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    business VARCHAR(30), -- e.g., 'poly'
    base_model VARCHAR(200),
    model_version VARCHAR(100),
    gpu_type VARCHAR(50),
    num_gpus INT,
    llm_framework VARCHAR(50),
    create_time BIGINT,
    update_time BIGINT,
    performance_info JSON
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 创建索引
CREATE INDEX idx_base_model_version_create_time ON poly_benchmark (base_model, model_version, create_time, num_gpus);
CREATE INDEX idx_model_version_create_time ON poly_benchmark (model_version, create_time, num_gpus);
CREATE INDEX idx_create_time ON poly_benchmark (create_time);



CREATE TABLE zlm_benchmark (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    business VARCHAR(30), -- e.g., 'zlm', 'zlmchat'
    base_model VARCHAR(200),
    model_version VARCHAR(100),
    gpu_type VARCHAR(50),
    num_gpus INT,
    llm_framework VARCHAR(50),
    create_time BIGINT,
    update_time BIGINT,
    performance_info JSON
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 创建索引
CREATE INDEX idx_base_model_version_create_time ON zlm_benchmark (base_model, model_version, create_time, num_gpus);
CREATE INDEX idx_model_version_create_time ON zlm_benchmark (model_version, create_time, num_gpus);
CREATE INDEX idx_create_time ON zlm_benchmark (create_time);

CREATE TABLE job_service_status (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_tag VARCHAR(64),
    busi_id VARCHAR(64) NOT NULL,
    busi_status INT NOT NULL,
    busi_type TINYINT NOT NULL COMMENT '1=job,2=service',
    busi_instance TEXT,
    create_time BIGINT,
    update_time BIGINT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 创建索引
CREATE UNIQUE INDEX idx_busi_id_type ON job_service_status (busi_id, busi_type);
CREATE INDEX idx_create_time ON job_service_status (create_time);


CREATE TABLE zrole_daily_stats (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    app_id VARCHAR(50),
    user_scenario VARCHAR(10),
    serv_model VARCHAR(50),
    serv_worker VARCHAR(50),
    prompt_tokens_len FLOAT,
    output_tokens_len FLOAT,
    dt INT,
    extra JSON
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX idx_app_worker ON zrole_daily_stats (app_id, serv_worker);
CREATE UNIQUE INDEX idx_app_dt_worker_user_model ON zrole_daily_stats (app_id, dt, serv_worker, user_scenario, serv_model);


CREATE TABLE zlm_daily_stats (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    app_id VARCHAR(50),
    user_scenario VARCHAR(50),
    serv_model VARCHAR(50),
    serv_worker VARCHAR(50),
    prompt_tokens_len FLOAT,
    output_tokens_len FLOAT,
    dt INT,
    extra JSON
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX idx_app_worker ON zlm_daily_stats (app_id, serv_worker);
CREATE UNIQUE INDEX idx_app_dt_worker_user_model ON zlm_daily_stats (app_id, dt, serv_worker, user_scenario, serv_model);

CREATE TABLE api_busi (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    business VARCHAR(50),
    header TEXT,
    body TEXT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
