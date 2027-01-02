#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOWNLOAD_SH="${SCRIPT_DIR}/download.sh"

command -v python3 >/dev/null || { echo "Error: python3 required for test server"; exit 1; }

TMP_ROOT="$(mktemp -d)"
SERVER_PID=""
cleanup() {
    if [[ -n "${SERVER_PID}" ]]; then
        kill "${SERVER_PID}" 2>/dev/null || true
        wait "${SERVER_PID}" 2>/dev/null || true
    fi
    rm -rf "${TMP_ROOT}"
}
trap cleanup EXIT

WORK_DIR="${TMP_ROOT}/work"
RACE_DIR="${TMP_ROOT}/race"
SYMLINK_RACE_DIR="${TMP_ROOT}/symlink_race"
SYMLINK_TARGET_DIR="${TMP_ROOT}/symlink_target"
BOUNDARY_DIR="${TMP_ROOT}/publication_boundary"
BOUNDARY_TARGET="${TMP_ROOT}/publication_target"
SHIM_DIR="${TMP_ROOT}/bin"
LOG_FILE="${TMP_ROOT}/requests.log"
RACE_SIGNAL="${TMP_ROOT}/slow_started"
SYMLINK_SIGNAL="${TMP_ROOT}/symlink_slow_started"
mkdir -p "${WORK_DIR}/nested" "${RACE_DIR}" "${SYMLINK_RACE_DIR}" "${SYMLINK_TARGET_DIR}" \
    "${BOUNDARY_DIR}" "${BOUNDARY_TARGET}" "${SHIM_DIR}"

PORT=$(python3 -c '
import socket
s = socket.socket()
s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])
s.close()
')

python3 - "${PORT}" "${LOG_FILE}" "${RACE_SIGNAL}" "${SYMLINK_SIGNAL}" <<'PY' &
import http.server
import pathlib
import sys
import time

port = int(sys.argv[1])
log_file = sys.argv[2]
race_signal = pathlib.Path(sys.argv[3])
symlink_signal = pathlib.Path(sys.argv[4])

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(self.path + "\n")
        if self.path in ("/paper.pdf", "/P439.PDF", "/mixed.PdF"):
            body = b"%PDF-1.4\n%valid\n"
        elif self.path in ("/hotos03/candea/candea.pdf", "/osdi04/candea/candea.pdf"):
            body = f"%PDF-1.4\n%{self.path}\n".encode()
        elif self.path == "/A%20B.pdf":
            body = b"%PDF-1.4\n%encoded-space\n"
        elif self.path == "/Sys%5B1980%5D.pdf":
            body = b"%PDF-1.4\n%encoded-brackets\n"
        elif self.path == "/file%00.pdf":
            body = b"%PDF-1.4\n%nul-byte\n"
        elif self.path.lower() == "/escaped%2f.pdf":
            body = b"%PDF-1.4\n%encoded-slash\n"
        elif self.path.lower() == "/encoded%0a.pdf":
            body = b"%PDF-1.4\n%encoded-control\n"
        elif self.path == "/empty.pdf?":
            body = b"%PDF-1.4\n%empty-query\n"
        elif self.path == "/empty.pdf":
            body = b"%PDF-1.4\n%no-query\n"
        elif self.path.lower() == "/query.pdf?file=%2f":
            body = b"%PDF-1.4\n%encoded-query-slash\n"
        elif self.path == "/frag.pdf":
            body = b"%PDF-1.4\n%fragment\n"
        elif self.path == "/-dash.pdf":
            body = b"%PDF-1.4\n%dash\n"
        elif self.path == "/download.pdf?id=1":
            body = b"%PDF-1.4\n%paper-1\n"
        elif self.path == "/download.pdf?id=2":
            body = b"%PDF-1.4\n%paper-2\n"
        elif self.path == "/file.pdf?q=hello%20world":
            body = b"%PDF-1.4\n%query-space\n"
        elif self.path in ("/file.pdf?q=%41", "/file.pdf?q=A"):
            body = b"%PDF-1.4\n%query-A\n"
        elif self.path == "/download.pdf?file=/a/paper.pdf":
            body = b"%PDF-1.4\n%slash-a\n"
        elif self.path == "/download.pdf?file=/b/paper.pdf":
            body = b"%PDF-1.4\n%slash-b\n"
        elif self.path == "/slow.pdf":
            race_signal.write_text("started", encoding="utf-8")
            time.sleep(0.5)
            body = b"%PDF-1.4\n%NEW_DOWNLOAD\n"
        elif self.path == "/race_dir.pdf":
            symlink_signal.write_text("started", encoding="utf-8")
            time.sleep(0.5)
            body = b"%PDF-1.4\n%SYMLINK_RACE\n"
        elif self.path == "/boundary.pdf":
            body = b"%PDF-1.4\n%PUBLICATION_BOUNDARY\n"
        elif self.path == "/not_a_pdf.pdf":
            body = b"<html><body>Not a PDF</body></html>"
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass

http.server.HTTPServer(("127.0.0.1", port), Handler).serve_forever()
PY
SERVER_PID="$!"

# Wait for HTTP server to accept connections
for _ in $(seq 1 30); do
    if python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${PORT}/paper.pdf').read()" >/dev/null 2>&1; then
        break
    fi
    sleep 0.1
done
: > "${LOG_FILE}"

cat > "${WORK_DIR}/README.md" <<EOF
- [Uppercase](http://127.0.0.1:${PORT}/P439.PDF)
- [MixedCase](http://127.0.0.1:${PORT}/mixed.PdF)
- [Valid](http://127.0.0.1:${PORT}/paper.pdf)
- [Fake](http://127.0.0.1:${PORT}/not_a_pdf.pdf)
- [EncodedSpace](http://127.0.0.1:${PORT}/A%20B.pdf)
- [EncodedBrackets](http://127.0.0.1:${PORT}/Sys%5B1980%5D.pdf)
- [NulByte](http://127.0.0.1:${PORT}/file%00.pdf)
- [LowercaseSlash](http://127.0.0.1:${PORT}/escaped%2f.pdf)
- [UppercaseSlash](http://127.0.0.1:${PORT}/escaped%2F.pdf)
- [LowercaseControl](http://127.0.0.1:${PORT}/encoded%0a.pdf)
- [UppercaseControl](http://127.0.0.1:${PORT}/encoded%0A.pdf)
- [EmptyQuery](http://127.0.0.1:${PORT}/empty.pdf?)
- [NoQuery](http://127.0.0.1:${PORT}/empty.pdf)
- [LowercaseQuerySlash](http://127.0.0.1:${PORT}/query.pdf?file=%2f)
- [UppercaseQuerySlash](http://127.0.0.1:${PORT}/query.pdf?file=%2F)
- [Fragment](http://127.0.0.1:${PORT}/frag.pdf#page=2)
- [Dash](http://127.0.0.1:${PORT}/-dash.pdf)
- [Query1](http://127.0.0.1:${PORT}/download.pdf?id=1)
- [Query2](http://127.0.0.1:${PORT}/download.pdf?id=2)
- [QuerySpace](http://127.0.0.1:${PORT}/file.pdf?q=hello%20world)
- [QueryPctA](http://127.0.0.1:${PORT}/file.pdf?q=%41)
- [QueryLitA](http://127.0.0.1:${PORT}/file.pdf?q=A)
- [SlashQueryA](http://127.0.0.1:${PORT}/download.pdf?file=/a/paper.pdf)
- [SlashQueryB](http://127.0.0.1:${PORT}/download.pdf?file=/b/paper.pdf)
EOF

cat > "${WORK_DIR}/nested/README.md" <<EOF
- [Nested](http://127.0.0.1:${PORT}/paper.pdf)
EOF

# Both papers in crash_only/README.md have the same filename on USENIX.
mkdir "${WORK_DIR}/crash_only"
cat > "${WORK_DIR}/crash_only/README.md" <<EOF
- [Crash-Only Software](http://127.0.0.1:${PORT}/hotos03/candea/candea.pdf)
- [Microreboot](http://127.0.0.1:${PORT}/osdi04/candea/candea.pdf)
- [Microreboot page 2](http://127.0.0.1:${PORT}/osdi04/candea/candea.pdf#page=2)
EOF

# 1. First run: valid PDFs, encoded names, %00 preservation, fragments, leading-dash, and query normalization
"${DOWNLOAD_SH}" "${WORK_DIR}" >/dev/null 2>&1
[[ -f "${WORK_DIR}/paper.pdf" ]]
[[ ! -e "${WORK_DIR}/not_a_pdf.pdf" ]]
[[ -f "${WORK_DIR}/A B.pdf" ]]
[[ -f "${WORK_DIR}/Sys[1980].pdf" ]]
[[ -f "${WORK_DIR}/file%00.pdf" ]]
[[ ! -e "${WORK_DIR}/file" ]]
[[ -f "${WORK_DIR}/empty.pdf?" && -f "${WORK_DIR}/empty.pdf" ]]
grep -q '%empty-query' "${WORK_DIR}/empty.pdf?"
grep -q '%no-query' "${WORK_DIR}/empty.pdf"
# Inspect actual directory entry spellings, also on case-insensitive macOS volumes.
python3 - "${WORK_DIR}" <<'PY'
import pathlib
import sys

names = {p.name for p in pathlib.Path(sys.argv[1]).iterdir() if p.is_file()}
assert {"P439.PDF", "mixed.PdF"} <= names, names
assert {"escaped%2F.pdf", "encoded%0A.pdf", "query.pdf?file=%2F"} <= names, names
assert {"escaped%2f.pdf", "encoded%0a.pdf", "query.pdf?file=%2f"}.isdisjoint(names), names

topic = pathlib.Path(sys.argv[1]) / "crash_only"
papers = sorted(p.read_bytes() for p in topic.glob("*.pdf"))
assert papers == [
    b"%PDF-1.4\n%/hotos03/candea/candea.pdf\n",
    b"%PDF-1.4\n%/osdi04/candea/candea.pdf\n",
], papers
# Changing the order must not cause either paper to be downloaded again.
index = topic / "README.md"
index.write_text("".join(reversed(index.read_text().splitlines(keepends=True))))
PY
[[ "$(grep -c '/candea/candea\.pdf$' "${LOG_FILE}")" -eq 2 ]]
# Equivalent escape spellings must not cause a second download.
[[ "$(grep -ci '^/escaped%2f\.pdf$' "${LOG_FILE}")" -eq 1 ]]
[[ "$(grep -ci '^/encoded%0a\.pdf$' "${LOG_FILE}")" -eq 1 ]]
[[ "$(grep -ci '^/query\.pdf?file=%2f$' "${LOG_FILE}")" -eq 1 ]]
[[ -f "${WORK_DIR}/frag.pdf" ]]
[[ ! -e "${WORK_DIR}/frag.pdf#page=2" ]]
[[ -f "${WORK_DIR}/-dash.pdf" ]]
[[ -f "${WORK_DIR}/download.pdf?id=1" ]]
[[ -f "${WORK_DIR}/download.pdf?id=2" ]]
grep -q "%paper-1" "${WORK_DIR}/download.pdf?id=1"
grep -q "%paper-2" "${WORK_DIR}/download.pdf?id=2"
[[ -f "${WORK_DIR}/file.pdf?q=hello world" ]]
[[ -f "${WORK_DIR}/file.pdf?q=A" ]]
[[ ! -e "${WORK_DIR}/file.pdf?q=%41" ]]
[[ -f "${WORK_DIR}/download.pdf?file=%2Fa%2Fpaper.pdf" ]]
[[ -f "${WORK_DIR}/download.pdf?file=%2Fb%2Fpaper.pdf" ]]
grep -q "%slash-a" "${WORK_DIR}/download.pdf?file=%2Fa%2Fpaper.pdf"
grep -q "%slash-b" "${WORK_DIR}/download.pdf?file=%2Fb%2Fpaper.pdf"
[[ -f "${WORK_DIR}/nested/paper.pdf" ]]
[[ -z "$(find "${WORK_DIR}" -name '.pwl_download.*' -o -name '*.part')" ]]

# 2. Idempotency: second run must not re-request existing PDFs (including encoded/fragment/query variants)
: > "${LOG_FILE}"
"${DOWNLOAD_SH}" "${WORK_DIR}" >/dev/null 2>&1
if grep -qvE '^/not_a_pdf\.pdf$' "${LOG_FILE}"; then
    echo "FAIL: existing PDFs were re-downloaded on second run:"
    cat "${LOG_FILE}"
    exit 1
fi
[[ -z "$(find "${WORK_DIR}" -name '.pwl_download.*' -o -name '*.part')" ]]

# Exercise extensionless arXiv routes and the direct PDFs in pdf_link_targets.txt.
# Send the actual downloads to the local fixture and record the original targets.
arxiv="${TMP_ROOT}/arxiv"
mkdir "${arxiv}"
: > "${arxiv}/requests"
cat > "${arxiv}/README.md" <<'EOF'
- [MDCC](https://arxiv.org/pdf/1203.6049)
- [Happiness](https://arxiv.org/pdf/1904.08239)
- [Versioned](https://export.arxiv.org/pdf/cs/0001001v2/?ref=notes#page=3)
- [GN&C](https://dataverse.jpl.nasa.gov/api/access/datafile/3548#page=2)
- [Conditional Random Fields](https://repository.upenn.edu/server/api/core/bitstreams/4905e2c0-e9d5-4961-804b-973de8bdfc7c/content)
- [Different query](https://dataverse.jpl.nasa.gov/api/access/datafile/3548?format=metadata)
- [Abstract](https://arxiv.org/abs/1203.6049)
- [Not a paper](https://arxiv.org/pdf/notes)
- [Other host](https://example.org/pdf/1203.6049)
EOF
cat > "${arxiv}/wget" <<'SH'
#!/bin/bash
printf '%s\n' "$1" >> "${PWL_REQUESTS}"
shift
exec "${PWL_WGET}" "${PWL_PDF}" "$@"
SH
chmod +x "${arxiv}/wget"
for _ in 1 2; do
    PWL_REQUESTS="${arxiv}/requests" PWL_WGET="$(command -v wget)" PWL_PDF="http://127.0.0.1:${PORT}/paper.pdf" \
        PATH="${arxiv}:${PATH}" "${DOWNLOAD_SH}" "${arxiv}" >/dev/null
done
diff -u - "${arxiv}/requests" <<'EOF'
https://arxiv.org/pdf/1203.6049
https://arxiv.org/pdf/1904.08239
https://export.arxiv.org/pdf/cs/0001001v2/?ref=notes#page=3
https://dataverse.jpl.nasa.gov/api/access/datafile/3548#page=2
https://repository.upenn.edu/server/api/core/bitstreams/4905e2c0-e9d5-4961-804b-973de8bdfc7c/content
EOF
[[ -s "${arxiv}/3548.pdf" && -s "${arxiv}/content.pdf" ]]
[[ -s "${arxiv}/1203.6049.pdf" && -s "${arxiv}/1904.08239.pdf" && -s "${arxiv}/0001001v2.pdf?ref=notes" ]]

# A failed request should identify the missing paper without losing its namesake.
missing="${TMP_ROOT}/missing"
mkdir "${missing}"
cat > "${missing}/README.md" <<EOF
- [Missing](http://127.0.0.1:${PORT}/missing/candea.pdf)
- [HotOS](http://127.0.0.1:${PORT}/hotos03/candea/candea.pdf)
EOF
"${DOWNLOAD_SH}" "${missing}" >/dev/null 2>"${TMP_ROOT}/warnings"
grep -Fq "Warning: failed to download http://127.0.0.1:${PORT}/missing/candea.pdf" "${TMP_ROOT}/warnings"
grep -Fq '%/hotos03/candea/candea.pdf' "${missing}/"*-candea.pdf
[[ -z "$(find "${missing}" -name '.pwl_download.*')" ]]

# 3. Race / no-clobber (regular file): destination created mid-download must not be overwritten
cat > "${RACE_DIR}/README.md" <<EOF
- [Slow](http://127.0.0.1:${PORT}/slow.pdf)
EOF
"${DOWNLOAD_SH}" "${RACE_DIR}" >/dev/null 2>&1 &
DL_PID="$!"
for _ in $(seq 1 50); do
    if [[ -f "${RACE_SIGNAL}" ]]; then
        printf 'EXISTING_CONTENT\n' > "${RACE_DIR}/slow.pdf"
        break
    fi
    sleep 0.05
done
wait "${DL_PID}"
if ! grep -qx "EXISTING_CONTENT" "${RACE_DIR}/slow.pdf"; then
    echo "FAIL: mid-download regular file destination was overwritten"
    exit 1
fi
[[ -z "$(find "${RACE_DIR}" -name '.pwl_download.*' -o -name '*.part')" ]]

# 4. Race / no-clobber (symlink to directory): symlink created mid-download must not receive temp file
cat > "${SYMLINK_RACE_DIR}/README.md" <<EOF
- [SymlinkRace](http://127.0.0.1:${PORT}/race_dir.pdf)
EOF
"${DOWNLOAD_SH}" "${SYMLINK_RACE_DIR}" >/dev/null 2>&1 &
SYM_PID="$!"
for _ in $(seq 1 50); do
    if [[ -f "${SYMLINK_SIGNAL}" ]]; then
        ln -s "${SYMLINK_TARGET_DIR}" "${SYMLINK_RACE_DIR}/race_dir.pdf"
        break
    fi
    sleep 0.05
done
wait "${SYM_PID}"
[[ -L "${SYMLINK_RACE_DIR}/race_dir.pdf" ]]
[[ -z "$(find "${SYMLINK_TARGET_DIR}" -mindepth 1)" ]]
[[ -z "$(find "${SYMLINK_RACE_DIR}" -name '.pwl_download.*' -o -name '*.part')" ]]

# 5. Deterministic publication race: inject a symlink immediately before the
# hard-link operation, not merely during the download. Emulate BSD ln (no -T
# or --version) so the old check-then-ln fallback is exercised on Linux too.
cat > "${SHIM_DIR}/link" <<'SH'
#!/bin/bash
set -euo pipefail
if [[ "${0##*/}" == ln ]]; then
    case "$1" in
        -T|--version) exit 1 ;;
        --) shift ;;
    esac
fi
[[ "$#" -eq 2 && "${2##*/}" == boundary.pdf ]]
"${PWL_REAL_LN}" -s "${PWL_BOUNDARY_TARGET}" "$2"
if [[ "${0##*/}" == ln ]]; then
    exec "${PWL_REAL_LN}" "$@"
fi
exec "${PWL_REAL_LINK}" "$@"
SH
cp "${SHIM_DIR}/link" "${SHIM_DIR}/ln"
chmod +x "${SHIM_DIR}/link" "${SHIM_DIR}/ln"
cat > "${BOUNDARY_DIR}/README.md" <<EOF
- [Boundary](http://127.0.0.1:${PORT}/boundary.pdf)
EOF
PWL_REAL_LN="$(command -v ln)" PWL_REAL_LINK="$(command -v link)" \
    PWL_BOUNDARY_TARGET="${BOUNDARY_TARGET}" PATH="${SHIM_DIR}:${PATH}" \
    "${DOWNLOAD_SH}" "${BOUNDARY_DIR}" >/dev/null 2>&1
[[ -L "${BOUNDARY_DIR}/boundary.pdf" ]]
[[ -z "$(find "${BOUNDARY_TARGET}" -mindepth 1)" ]]
[[ -z "$(find "${BOUNDARY_DIR}" -name '.pwl_download.*' -o -name '*.part')" ]]

# 6. Exit status propagation: nonexistent directory must fail and not print done.
set +e
ERR_OUT="$("${DOWNLOAD_SH}" "${TMP_ROOT}/does_not_exist" 2>&1)"
ERR_RC=$?
set -e
if [[ "${ERR_RC}" -eq 0 ]]; then
    echo "FAIL: expected non-zero exit code for nonexistent directory"
    exit 1
fi
if echo "${ERR_OUT}" | grep -q "done\."; then
    echo "FAIL: printed 'done.' for nonexistent directory"
    exit 1
fi

echo "All download.sh regression tests passed."
