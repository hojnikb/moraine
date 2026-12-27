#!/bin/sh
# The web server runs as moraine-web, without rights. This hands the request
# to the real page, which doas starts as root with a clean environment (only
# the variables named in /etc/doas.d/moraine.conf). It checks the session.
exec /usr/bin/doas -n /usr/libexec/moraine/admin-page
