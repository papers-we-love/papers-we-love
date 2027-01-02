#!/bin/bash

# Guard clause check if required binaries are installed
command -v wget > /dev/null 2>&1 || { echo "Error: wget not installed." ; exit 1 ; }
command -v grep > /dev/null 2>&1 || { echo "Error: grep not installed." ; exit 1 ; }
command -v mktemp > /dev/null 2>&1 || { echo "Error: mktemp not installed." ; exit 1 ; }
command -v link > /dev/null 2>&1 || { echo "Error: link not installed." ; exit 1 ; }
command -v cksum > /dev/null 2>&1 || { echo "Error: cksum not installed." ; exit 1 ; }

# Load known extensionless PDFs before descending into topic directories.
targets_file="$(dirname "$0")/pdf_link_targets.txt"
pdf_targets=()
if [[ -f "${targets_file}" ]]; then
    while read -r target || [[ -n "${target}" ]]; do
        [[ "${target}" == http://* || "${target}" == https://* ]] || continue
        pdf_targets+=("${target%%#*}")
    done < "${targets_file}"
fi

_is_listed_pdf() {
    local target
    for target in "${pdf_targets[@]}"; do
        [[ "${1%%#*}" == "${target}" ]] && return 0
    done
    return 1
}

# Percent-decode a URL component like Wget:
# - %XX (hex) is decoded to its byte, except NUL/control bytes (0x00-0x1F, 0x7F)
#   and '/' (%2F/%2f) which remain percent-encoded with uppercase hex digits.
# - literal '/' in query strings (escape_slash=1) is escaped as %2F.
_decode_url_component() {
    local input="$1"
    local escape_slash="${2:-0}"
    local out=""
    local i=0
    local len=${#input}
    while (( i < len )); do
        local ch="${input:i:1}"
        if [[ "${ch}" == "%" && $((i + 2)) -lt len ]]; then
            local hex="${input:i+1:2}"
            if [[ "${hex}" =~ ^[0-9A-Fa-f]{2}$ ]]; then
                local val=$((16#${hex}))
                if (( val <= 0x1f || val == 0x7f || val == 0x2f )); then
                    local escaped
                    printf -v escaped '%%%02X' "${val}"
                    out+="${escaped}"
                else
                    local decoded_char
                    printf -v decoded_char "\\x${hex}"
                    out+="${decoded_char}"
                fi
                (( i += 3 ))
                continue
            fi
        fi
        if [[ "${escape_slash}" -eq 1 && "${ch}" == "/" ]]; then
            out+="%2F"
        else
            out+="${ch}"
        fi
        (( i += 1 ))
    done
    printf '%s' "${out}"
}

# Derive a Wget-compatible local filename from a URL.
_url_to_filename() {
    local url="$1"
    local no_frag="${url%%#*}"
    local path_part="${no_frag%%\?*}"
    local query_part=""
    if [[ "${no_frag}" == *"?"* ]]; then
        query_part="${no_frag#*\?}"
    fi

    local file_part="${path_part##*/}"
    local decoded_path
    decoded_path=$(_decode_url_component "${file_part}" 0)

    # Wget preserves an explicitly present '?' even when the query is empty.
    if [[ "${no_frag}" == *"?"* ]]; then
        local decoded_query
        decoded_query=$(_decode_url_component "${query_part}" 1)
        printf '%s?%s' "${decoded_path}" "${decoded_query}"
    else
        printf '%s' "${decoded_path}"
    fi
}

# Atomically publish to the exact destination. Unlike ln, the link utility
# calls link(2) without treating an existing directory as a destination folder.
# Both paths are local basenames; prefix ./ to protect leading-dash filenames.
_publish_file() {
    local tmp_file="$1"
    local out_file="$2"
    link "./${tmp_file}" "./${out_file}" 2>/dev/null
}

# Recursively traverse directories in repo scraping markdown file for URLs
# containing pdfs. Downloads pdfs into respective directories.
download_for_directory() {
    local dir="$1"
    local rc=0
    (
        cd "$dir" || { echo "Error: directory '$dir' not found." >&2 ; exit 1 ; }

        local subshell_status=0
        local pids=()
        local f
        for f in *; do
            if [[ -d "${f}" ]]; then
                download_for_directory "./${f}" &
                pids+=("$!")
            fi
        done

        # Scrape URLs from markdown files
        if compgen -G "*.md" > /dev/null; then
            local matches
            matches=$(grep -hEo 'https?://[^[:space:])>]+' ./*.md 2>/dev/null)
            # Match the direct arXiv routes recognized by check_pdf_links.py.
            local arxiv_id='([0-9]{4}\.[0-9]{4,5}|[a-zA-Z][a-zA-Z0-9.-]*/[0-9]{7})(v[0-9]+)?'
            local arxiv_pdf="^https?://((www|export)\.)?arxiv\.org/pdf/${arxiv_id}/?$"

            # Plan names across all Markdown files before checking for existing
            # downloads. The two USENIX papers in crash_only both use candea.pdf.
            local urls=() names=() source_dirs=()
            local url path file_url i j checksum
            while IFS= read -r url; do
                [[ -n "${url}" ]] || continue
                path="${url%%[?#]*}"
                file_url="${url}"
                if [[ "${path}" =~ ${arxiv_pdf} ]] ||
                   { [[ "${path}" != *.[pP][dD][fF] ]] && _is_listed_pdf "${url}"; }; then
                    # Add the suffix only to the local name, not the requested URL.
                    file_url="${path%/}.pdf${url#"${path}"}"
                    path="${path%/}"
                elif [[ "${url}" != *.[pP][dD][fF]* ]]; then
                    continue
                fi
                urls+=("${url}")
                names+=("$(_url_to_filename "${file_url}")")
                source_dirs+=("${path%/*}")
            done <<< "${matches}"

            for i in "${!urls[@]}"; do
                url="${urls[i]}"
                local out_file="${names[i]}"
                if [[ -n "${out_file}" && "${out_file}" != "." && "${out_file}" != ".." ]]; then
                    for j in "${!names[@]}"; do
                        if [[ "${names[j]}" == "${out_file}" && "${source_dirs[j]}" != "${source_dirs[i]}" ]]; then
                            # Name both papers independently of their order in the index.
                            checksum=$(printf '%s' "${source_dirs[i]}" | cksum) || continue 2
                            out_file="${checksum%% *}-${out_file}"
                            break
                        fi
                    done
                    # Preserve idempotency: skip if destination already exists
                    if [[ -e "${out_file}" || -L "${out_file}" ]]; then
                        continue
                    fi
                    local tmp_file
                    tmp_file=$(mktemp ".pwl_download.XXXXXX") || continue
                    if wget "${url}" --quiet --timeout=5 --tries=2 -O "${tmp_file}" 2>/dev/null; then
                        if head -c 4 "${tmp_file}" | grep -q '%PDF'; then
                            if ! _publish_file "${tmp_file}" "${out_file}"; then
                                echo "Warning: failed to save ${out_file}, skipping." >&2
                            fi
                        else
                            echo "Warning: ${url} did not return a valid PDF, skipping." >&2
                        fi
                    else
                        echo "Warning: failed to download ${url%%[?#]*}, skipping." >&2
                    fi
                    rm -f -- "${tmp_file}"
                fi
            done
        fi

        local pid
        for pid in "${pids[@]}"; do
            wait "${pid}" || subshell_status=1
        done
        exit "${subshell_status}"
    ) || rc=$?

    if [[ "${rc}" -ne 0 ]]; then
        return "${rc}"
    fi
    echo "$dir done."
}

exit_code=0

# If no directories are supplied, iterate over the entire repo.
if [[ "$#" -eq 0 ]]; then
    REPO_ROOT_DIR="$(dirname "$0")/.."
    download_for_directory "${REPO_ROOT_DIR}" || exit_code=1
else
    # Iterate over the specified directories
    for dir in "$@"; do
        download_for_directory "${dir}" || exit_code=1
    done
fi

exit "${exit_code}"
