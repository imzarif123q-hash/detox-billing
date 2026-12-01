from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.dateparse import parse_date

from invoices.services import mark_overdue
from reports.reminders import (
    SEND_ERRORS,
    ReminderSkipped,
    pending_reminders,
    reminder_recipient,
    reminder_thresholds,
    send_reminder,
)


class Command(BaseCommand):
    help = (
        "Email payment reminders for overdue invoices. Reminder stages come from "
        "OVERDUE_REMINDER_DAYS and each stage is sent once per invoice. "
        "Schedule it daily, for example: "
        "0 10 * * * cd /app && python manage.py send_overdue_reminders"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="List the reminders that would be sent without sending them.",
        )
        parser.add_argument(
            "--today",
            help="Run as if today were this date (YYYY-MM-DD). Useful for testing.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=100,
            help="Maximum reminders to send in one run (default 100).",
        )
        parser.add_argument(
            "--no-pdf",
            action="store_true",
            help="Send the reminder without attaching the invoice PDF.",
        )

    def handle(self, *args, **options):
        if options["today"]:
            today = parse_date(options["today"])
            if today is None:
                raise CommandError("--today must be a valid date in YYYY-MM-DD format.")
        else:
            today = timezone.localdate()

        thresholds = reminder_thresholds()
        if not thresholds:
            raise CommandError("OVERDUE_REMINDER_DAYS has no positive day values.")

        marked = mark_overdue(today)
        pending = pending_reminders(today, thresholds)
        self.stdout.write(
            f"Run date {today:%d/%m/%Y}. Stages: {', '.join(map(str, thresholds))} days. "
            f"Newly overdue: {marked}. Reminders due: {len(pending)}."
        )

        sent = skipped = failed = 0
        for item in pending:
            invoice = item.invoice
            label = (
                f"{invoice.number} ({invoice.bill_name}, {item.days_overdue} days, "
                f"stage {item.threshold})"
            )
            if options["dry_run"]:
                target = reminder_recipient(invoice) or "NO EMAIL"
                self.stdout.write(f"  would send {label} -> {target}")
                continue
            if sent >= options["limit"]:
                self.stdout.write(
                    self.style.WARNING("Limit reached. Remaining reminders go out next run.")
                )
                break
            try:
                send_reminder(item, attach_pdf=not options["no_pdf"])
            except ReminderSkipped as exc:
                skipped += 1
                self.stdout.write(self.style.WARNING(f"  skipped {label}: {exc}"))
            except SEND_ERRORS as exc:
                failed += 1
                self.stderr.write(self.style.ERROR(f"  failed {label}: {exc}"))
            else:
                sent += 1
                self.stdout.write(f"  sent {label}")

        if options["dry_run"]:
            self.stdout.write(self.style.SUCCESS("Dry run complete. Nothing was sent."))
            return
        self.stdout.write(
            self.style.SUCCESS(f"Sent {sent}, skipped {skipped}, failed {failed}.")
        )
        if failed:
            raise CommandError(f"{failed} reminder(s) failed to send.")
