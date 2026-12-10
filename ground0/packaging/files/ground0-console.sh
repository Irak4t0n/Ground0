# SPDX-License-Identifier: MIT
# Ground0: the login shell on the launcher's console must not act on the
# keyboard. /usr/lib/ground0/ground0-console decides and explains; this file is
# read by every login shell, so it only asks.
if [ -x /usr/lib/ground0/ground0-console ] && /usr/lib/ground0/ground0-console wanted; then
    exec /usr/lib/ground0/ground0-console hold
fi
