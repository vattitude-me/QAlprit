#!/bin/sh
# Mask personal details in screen_capture.py output before it is shown or logged.
# Hides password fields, emails, numbers of 5+ digits, phone numbers and any line
# with a Canadian postal code. Usage: scripts/screen_capture.py screen | scripts/tng_mask_screen.sh [lines]
grep -E "saved|\] @" \
  | sed -E 's/^.*\[(password[A-Za-z]*EditText|[^]]*)\](.*\[password\].*)$/<hidden> [\1]\2/; s/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}/<email>/g; s/[0-9]{5,}/<num>/g; s/\(?[0-9]{3}\)?[ -][0-9]{3}-[0-9]{4}/<phone>/g' \
  | sed -E "s/^.*[A-Z][0-9][A-Z] ?[0-9][A-Z][0-9].*$/<address line hidden>/" \
  | head -"${1:-30}"
