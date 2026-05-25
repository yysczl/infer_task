from utils.globals import global_config_origin

def save_local_job_info(job):
    global_config_origin.job_process_dict[job.job_id] = job

def remove_local_job(job_id):
    global_config_origin.job_process_dict.pop(job_id, None)

def get_local_job_by_id(id):
    return global_config_origin.job_process_dict.get(id, None)

def get_local_jobs_by_user_tag(user_tag):
    jobs = []
    for job in global_config_origin.job_process_dict.values():
        if hasattr(job, 'user_tag') and job.user_tag == user_tag:
            jobs.append(job)
    return jobs