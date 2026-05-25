#!/bin/bash

LOG_DIR="logs"

mkdir -p "$LOG_DIR"
current_date=""
log_file=""

reopen_log_file() {
  new_date=$(date +"%Y-%m-%d")

  if [[ "$new_date" != "$current_date" ]]; then
    current_date="$new_date"

    log_file="$LOG_DIR/script_log_$current_date.log"

    exec > "$log_file" 2>&1

    echo "Log file updated to: $log_file"
  fi
}

reopen_log_file
python main.py &
while true; do
  sleep 60
  reopen_log_file
done