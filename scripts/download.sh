#!/bin/bash

# Guard clause check if required binaries are installed
command -v wget > /dev/null || { echo "Error: wget not installed." ; exit 1 ; }
command -v grep > /dev/null || { echo "Error: grep not installed." ; exit 1 ; }

# Recursively traverse directories in repo scraping markdown file for URLs
# containing pdfs. Downloads pdfs into respective directories.
download_for_directory() {
    local dir="$1"
    (
        cd "$dir" || { echo "Error: directory '$dir' not found." ; exit 1 ; }

        for f in *; do
            if [[ -d "${f}" ]]; then
                download_for_directory "./${f}" &
            fi
        done

        # Scrape URLs from markdown files
        local urls
        urls=$(cat ./*.md 2> /dev/null | grep -Eo 'https?://[^ )>]+' | grep '\.pdf')

        while IFS= read -r url; do
            # Ignore empty URLs
            if [[ -n "${url}" ]]; then
                local out_file
                out_file=$(basename "${url%%\?*}")
                if wget "${url}" --no-clobber --quiet --timeout=5 --tries=2 -O "${out_file}.part" 2>/dev/null; then
                    if head -c 4 "${out_file}.part" | grep -q '%PDF'; then
                        mv -n "${out_file}.part" "${out_file}" 2>/dev/null || rm -f "${out_file}.part"
                    else
                        echo "Warning: ${url} did not return a valid PDF, skipping." >&2
                        rm -f "${out_file}.part"
                    fi
                else
                    rm -f "${out_file}.part"
                fi
            fi
        done <<< "${urls}"

        wait
    )
    echo "$dir done."
}

# If no directories are supplied, iterate over the entire repo.
if [[ "$#" -eq 0 ]]; then
    REPO_ROOT_DIR="$(dirname "$0")/.."
    download_for_directory "${REPO_ROOT_DIR}"
else
# Iterate over the specified directories
    for dir in "$@"
    do
        download_for_directory "${dir}"
    done
fi

# Wait for child processes to terminate
wait
