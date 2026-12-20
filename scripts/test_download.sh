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
LOG_FILE="${TMP_ROOT}/requests.log"
RACE_SIGNAL="${TMP_ROOT}/slow_started"
SYMLINK_SIGNAL="${TMP_ROOT}/symlink_slow_started"
mkdir -p "${WORK_DIR}/nested" "${RACE_DIR}" "${SYMLINK_RACE_DIR}" "${SYMLINK_TARGET_DIR}"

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
        if self.path == "/paper.pdf":
            body = b"%PDF-1.4\n%valid\n"
        elif self.path == "/A%20B.pdf":
            body = b"%PDF-1.4\n%encoded-space\n"
        elif self.path == "/Sys%5B1980%5D.pdf":
            body = b"%PDF-1.4\n%encoded-brackets\n"
        elif self.path == "/file%00.pdf":
            body = b"%PDF-1.4\n%nul-byte\n"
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
- [Valid](http://127.0.0.1:${PORT}/paper.pdf)
- [Fake](http://127.0.0.1:${PORT}/not_a_pdf.pdf)
- [EncodedSpace](http://127.0.0.1:${PORT}/A%20B.pdf)
- [EncodedBrackets](http://127.0.0.1:${PORT}/Sys%5B1980%5D.pdf)
- [NulByte](http://127.0.0.1:${PORT}/file%00.pdf)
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

# 1. First run: valid PDFs, encoded names, %00 preservation, fragments, leading-dash, and query normalization
"${DOWNLOAD_SH}" "${WORK_DIR}" >/dev/null 2>&1
[[ -f "${WORK_DIR}/paper.pdf" ]]
[[ ! -e "${WORK_DIR}/not_a_pdf.pdf" ]]
[[ -f "${WORK_DIR}/A B.pdf" ]]
[[ -f "${WORK_DIR}/Sys[1980].pdf" ]]
[[ -f "${WORK_DIR}/file%00.pdf" ]]
[[ ! -e "${WORK_DIR}/file" ]]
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

# 5. Exit status propagation: nonexistent directory must fail and not print done.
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
