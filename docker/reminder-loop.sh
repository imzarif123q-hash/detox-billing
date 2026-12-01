#!/bin/sh
set -eu

RUN_HOUR="${REMINDER_HOUR:-10}"

while true; do
  now=$(date +%s)
  target=$(date -d "today ${RUN_HOUR}:00" +%s)
  if [ "$target" -le "$now" ]; then
    target=$(date -d "tomorrow ${RUN_HOUR}:00" +%s)
  fi
  echo "Next overdue reminder run at $(date -d "@${target}" '+%d/%m/%Y %H:%M %Z')"
  sleep $((target - now))
  python manage.py send_overdue_reminders || echo "Reminder run reported failures (see above)."
done
