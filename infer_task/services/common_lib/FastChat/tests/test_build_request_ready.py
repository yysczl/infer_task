import argparse
import logging
import time

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    # parser.add_argument("--server", type=str, default="http://zlminferapi.zuoyebang.cc")
    parser.add_argument("--server", type=str, default="http://10.106.240.11:8180")
    parser.add_argument("--id", type=str, default=None)
    args = parser.parse_args()

    server = args.server
    id = args.id

    logging.info(f"(id: {id}, ready check")
    start_ts = time.time()

    try:
        url = f"{server}/ready"

        headers = {"Content-Type": "application/json"}

        response = requests.request("GET", url, headers=headers, timeout=3)
        content = response.text

        logging.info(
            f"(id: {id}) Ready, Request success. time cost: {round(time.time() - start_ts, 4)} sec, status: {response.status_code}, result: {content}\n"
        )

    except Exception as exc:
        logging.error(f"(id: {id}) Request failed. error: {str(exc)}")
