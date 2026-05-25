#!/bin/bash
if [ -n "${IS_PRODUCT}" ] && [ "${IS_PRODUCT}" = "1" ]; then
    source /home/homework/conf/env.sh
    bash /home/homework/ray_start_online_worker.sh
    python3 /home/homework/online.py
else
    bash -c "while sleep infinity; do :; done"
fi