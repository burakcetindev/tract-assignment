#!/usr/bin/env bash
set -euo pipefail

# Run each review workflow from the project directory.
invocation_dir=$PWD
cd "$(dirname "${BASH_SOURCE[0]}")/.."

usage() {
    cat <<'HELP'
./scripts/demo.sh [up|pipeline|test|show|validate|custom DIR|integration|architecture|coverage|stop]
HELP
}

dispatch() {
    local action=$1
    shift
    case "$action" in
        up)
            docker compose up -d --build || return
            docker compose run --rm pipeline || return
            printf '\nOpen http://localhost:%s\n' "${WEB_PORT:-8080}"
            ;;
        pipeline) docker compose run --rm pipeline ;;
        test) docker compose run --rm --build test ;;
        show)
            docker compose exec -T api python -c '
import json
from urllib.request import urlopen
with urlopen("http://127.0.0.1:8000/api/reports", timeout=5) as response:
    report = json.load(response)
print(json.dumps({"batch": report["batch"], "top_suppliers": report["suppliers"][:3],
                  "top_toys": report["toys"][:3]}, indent=2))
'
            ;;
        validate)
            docker compose run --rm --build test -v \
                tests.test_integration.TestFairToy.test_inspection_delivery_and_quarantine \
                tests.test_integration.TestFairToy.test_failed_output_check_keeps_last_snapshot
            ;;
        custom)
            local path=${1:-}
            if [[ -n "$path" && "$path" != /* ]]; then
                path="$invocation_dir/$path"
            fi
            if [[ ! -d "$path" ]]; then
                printf 'Provide an existing directory containing inspection CSV files.\n' >&2
                return 2
            fi
            DROPS_DIR="$(cd "$path" && pwd)" docker compose run --rm pipeline
            ;;
        integration)
            docker compose run --rm --build test -v \
                tests.test_integration.TestFairToy.test_product_flag_round_trip
            ;;
        architecture) cat docs/architecture.md ;;
        coverage)
            docker compose run --rm --build --entrypoint sh test -c \
                'coverage run --source=src -m unittest discover && coverage report --show-missing'
            ;;
        stop) docker compose down ;;
        -h|--help) usage ;;
        *) usage >&2; return 2 ;;
    esac
}

if (( $# > 0 )); then
    dispatch "$@"
    exit
fi

if [[ ! -t 0 ]]; then
    usage
    exit 2
fi

while true; do
    cat <<'MENU'

FairToy review menu
1. Start FairToy and run the pipeline
2. Run all tests
3. Show sample report output
4. Run the validation demo
5. Process a custom inspection directory
6. Test the product integration
7. Read the architecture
8. Check Python test coverage
9. Quit
MENU
    read -r -p 'Choose an option [1-9] ' option || break
    case "$option" in
        1) action=up ;;
        2) action=test ;;
        3) action=show ;;
        4) action=validate ;;
        5)
            read -r -p 'Inspection directory path ' directory || break
            dispatch custom "$directory" || printf 'Custom ingestion failed.\n' >&2
            continue
            ;;
        6) action=integration ;;
        7) action=architecture ;;
        8) action=coverage ;;
        9) break ;;
        *) printf 'Choose a number from 1 to 9.\n'; continue ;;
    esac
    dispatch "$action" || printf 'Command failed.\n' >&2
done
