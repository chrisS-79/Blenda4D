#!/usr/bin/env bash
# Run a Blender UI test script with an automatic timeout.
#
# A test script's own watchdog can only fire once the script has loaded. When the
# script fails to load (syntax error, failed import) Blender sits at the plain
# start screen forever until someone closes it by hand. This wrapper puts a hard
# wall-clock limit around the whole Blender process instead, so a stuck start
# kills itself.
#
#   tools/run_ui_test.sh <test-script.py> [extra Blender arguments...]
#
# Environment:
#   B4D_TIMEOUT   seconds before Blender is killed (default 300)
#   B4D_BLENDER   Blender executable (default: Blender 5.3 in Program Files)
#   B4D_OUT       folder for the log (default: /tmp); BLENDER_USER_CONFIG and
#                 other variables are passed through to Blender unchanged
#
# The full output is teed to $B4D_OUT/<script-name>.log. The exit code is
# Blender's, or 124/137 when the timeout killed it.

set -u

if [ $# -lt 1 ]; then
    sed -n '2,20p' "$0" >&2
    exit 2
fi

SCRIPT=$1; shift
SECS=${B4D_TIMEOUT:-300}
BLENDER=${B4D_BLENDER:-"/c/Program Files/Blender Foundation/Blender 5.3/blender.exe"}
OUT=${B4D_OUT:-/tmp}
LOG="$OUT/$(basename "$SCRIPT" .py).log"

echo "RUN $SCRIPT (timeout ${SECS}s, log $LOG)"
timeout --kill-after=10 "$SECS" \
    "$BLENDER" --factory-startup --enable-event-simulate --no-window-focus \
    "$@" --python "$SCRIPT" 2>&1 | tee "$LOG"
rc=${PIPESTATUS[0]}

if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then
    echo "TIMEOUT: Blender ran longer than ${SECS}s and was killed. It probably never got past the start screen - check $LOG"
    exit 124
fi
if grep -q "Traceback" "$LOG"; then
    echo "NOTE: the log contains a Traceback - the script may have failed to load (see $LOG)"
fi
exit "$rc"
