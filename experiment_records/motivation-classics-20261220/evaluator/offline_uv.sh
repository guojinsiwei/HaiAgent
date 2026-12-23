uv() {
    if [ "$#" -eq 2 ] && [ "$1" = run ] && [ "$2" = parser.py ]; then
        "$OFFICIAL_PARSER_PYTHON" -I /opt/offline_resource.py "$2"
    else
        command uv "$@"
    fi
}
