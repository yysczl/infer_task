def add_http_prefix(url: str) -> str:
    prefix = "htt" + "p://"
    if url and url.startswith(prefix):
        return url
    return prefix + url
