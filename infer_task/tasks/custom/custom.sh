run_cmd() {
    eval "$@"
    # Check the exit status of the last command
    if [ $? -ne 0 ]; then
        echo "Error: Command failed with exit code $?"
        echo "Failed command: $*"
        exit 1
    fi
}

for arg in "$@"; do
    echo "running: $arg"
    run_cmd "$arg"
done