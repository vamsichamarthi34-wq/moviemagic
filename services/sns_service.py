"""AWS SNS notification service for booking confirmations and cancellations."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from models.schemas import utc_now_iso

logger = logging.getLogger(__name__)


class SNSService:
    """Publishes booking confirmation and cancellation alerts to an Amazon SNS Topic."""

    def __init__(
        self,
        enabled: bool,
        topic_arn: str,
        region_name: str = "us-east-1",
        currency_symbol: str = "₹",
        local_outbox_path: str = "instance/sns_outbox.log",
    ) -> None:
        self.enabled = bool(enabled)
        self.topic_arn = (topic_arn or "").strip()
        self.region_name = region_name
        self.currency_symbol = currency_symbol
        self.local_outbox_path = Path(local_outbox_path)
        self._client = None

    def _get_client(self):
        if self._client is None:
            self._client = boto3.client("sns", region_name=self.region_name)
        return self._client

    def _format_booking_message(self, booking: Dict[str, Any], event_type: str = "CONFIRMED") -> Dict[str, str]:
        seats_str = ", ".join(booking.get("selected_seats") or [])
        amount_str = f"{self.currency_symbol}{float(booking.get('total_amount', 0)):.2f}"
        if event_type == "CANCELLED":
            subject = f"MOVIE MAGIC | Booking Cancelled ({booking['booking_id']})"
            header = "Your Movie Magic booking has been cancelled and seats released."
        else:
            subject = f"MOVIE MAGIC | Booking Confirmed ({booking['booking_id']})"
            header = "Thank you for booking with MOVIE MAGIC! Your tickets are confirmed."

        body = (
            f"{header}\n"
            f"------------------------------------------------------------\n"
            f"Booking ID     : {booking['booking_id']}\n"
            f"Passenger      : {booking.get('user_name', 'Valued Guest')} ({booking.get('user_email', '')})\n"
            f"Movie          : {booking.get('movie_title', '')}\n"
            f"Cinema         : {booking.get('cinema_name', '')} ({booking.get('city', '')})\n"
            f"Show Date      : {booking.get('show_date', '')}\n"
            f"Showtime       : {booking.get('show_time', '')}\n"
            f"Selected Seats : {seats_str}\n"
            f"Tickets        : {booking.get('ticket_count', len(booking.get('selected_seats') or []))}\n"
            f"Total Amount   : {amount_str} (Demo Academic Transaction)\n"
            f"Status         : {booking.get('booking_status', event_type)}\n"
            f"Timestamp      : {booking.get('created_at', utc_now_iso())}\n"
            f"------------------------------------------------------------\n"
            f"MOVIE MAGIC - Your Movie. Your Moment. Your Magic.\n"
        )
        return {"subject": subject[:100], "body": body}

    def _write_local_outbox(self, subject: str, body: str) -> None:
        self.local_outbox_path.parent.mkdir(parents=True, exist_ok=True)
        with self.local_outbox_path.open("a", encoding="utf-8") as fh:
            fh.write(f"[{utc_now_iso()}] SUBJECT: {subject}\n{body}\n")

    def send_booking_notification(
        self, booking: Dict[str, Any], event_type: str = "CONFIRMED"
    ) -> Dict[str, Any]:
        """Publish notification to AWS SNS or record honest status when unavailable/disabled."""
        payload = self._format_booking_message(booking, event_type=event_type)

        if not self.enabled:
            self._write_local_outbox(payload["subject"], payload["body"])
            return {
                "notified": False,
                "status": "local_simulation",
                "message_id": None,
                "detail": "AWS SNS is disabled in local mode; notification preview logged locally.",
            }

        if not self.topic_arn or "123456789012" in self.topic_arn:
            logger.warning("SNS_ENABLED is true but SNS_TOPIC_ARN is missing or placeholder.")
            return {
                "notified": False,
                "status": "misconfigured",
                "message_id": None,
                "detail": "SNS_TOPIC_ARN is not configured with a real topic ARN.",
            }

        try:
            client = self._get_client()
            resp = client.publish(
                TopicArn=self.topic_arn,
                Subject=payload["subject"],
                Message=payload["body"],
                MessageAttributes={
                    "booking_id": {
                        "DataType": "String",
                        "StringValue": str(booking["booking_id"]),
                    },
                    "event_type": {
                        "DataType": "String",
                        "StringValue": event_type,
                    },
                },
            )
            message_id: Optional[str] = resp.get("MessageId")
            logger.info("Published SNS notification for %s (MessageId=%s)", booking["booking_id"], message_id)
            return {
                "notified": True,
                "status": "sent",
                "message_id": message_id,
                "detail": "Booking confirmation sent via Amazon SNS.",
            }
        except (ClientError, BotoCoreError) as exc:
            logger.exception("Failed to publish SNS notification for %s", booking["booking_id"])
            return {
                "notified": False,
                "status": "failed",
                "message_id": None,
                "detail": f"AWS SNS publish failed: {exc}",
            }
