import time

class ActiveIPCounter:
    def __init__(self, timeout_seconds=6):
        self.active_ips = {}
        self.timeout = timeout_seconds
    
    def _ping(self, ip: str):
        #TODO: 过滤local ip
        self.active_ips[ip] = time.time()
    
    def _cleanup(self):
        current_time = time.time()
        inactive_ips = [ip for ip, last_time in self.active_ips.items() 
                        if current_time - last_time > self.timeout]
        for ip in inactive_ips:
            del self.active_ips[ip]
    
    def _get_active_ips(self):
        return list(self.active_ips.keys())

active_ip_counter = ActiveIPCounter()

def cleanup_inactive_ips():
    active_ip_counter._cleanup()

def ping(ip: str):
    active_ip_counter._ping(ip)

def get_active_ips():
    return active_ip_counter._get_active_ips()
