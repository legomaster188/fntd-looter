#!/bin/sh
# Starts FNTD Looter 2 on a Mac. The first time it also downloads it, with everything it needs (Python too), into
# the folder "FNTD Looter 2" in your home folder. Nothing goes anywhere else: delete that folder and it is gone.
# Run it again to get the newest version and start it.
set -eu

main() {
    dir="$HOME/FNTD Looter 2"
    mkdir -p "$dir"
    cd "$dir"
    echo "Getting the newest version..."
    curl -fsSL https://github.com/legomaster188/fntd-looter/archive/refs/heads/main.tar.gz | tar -xz --strip-components 1
    export UV_CACHE_DIR="$dir/.mac/cache" UV_PYTHON_INSTALL_DIR="$dir/.mac/python"
    if [ ! -x .mac/uv ]; then
        curl -fsSL https://astral.sh/uv/0.14.0/install.sh | UV_UNMANAGED_INSTALL="$dir/.mac" sh
    fi
    echo "Starting. The first time takes a few minutes."
    exec .mac/uv run --no-project --managed-python --python 3.13 --no-build --with-requirements requirements.txt python app.py "$@"
}

main "$@"
