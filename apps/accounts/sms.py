"""SMS provider interface and development implementations for OTP delivery."""

import logging
from abc import ABC, abstractmethod

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)


class SMSProvider(ABC):
    """Abstract interface for sending transactional SMS messages such as OTPs."""

    @abstractmethod
    def send_otp(self, phone: str, code: str) -> None:
        """Send an OTP code to the given E.164 phone number."""


class ConsoleSMSProvider(SMSProvider):
    """Development SMS provider that logs and prints OTPs to the console."""

    def send_otp(self, phone: str, code: str) -> None:
        message = f"[SecondRide SMS] OTP for {phone}: {code} (valid for 10 minutes)"
        logger.info(message)
        print(message)


# Plug in a production provider (e.g. MSG91, Twilio, AWS SNS) by subclassing
# SMSProvider and setting SMS_PROVIDER_CLASS in config/settings/prod.py.


def get_sms_provider() -> SMSProvider:
    """Instantiate the configured SMS provider backend."""
    dotted_path = getattr(
        settings,
        "SMS_PROVIDER_CLASS",
        "apps.accounts.sms.ConsoleSMSProvider",
    )
    provider_cls = import_string(dotted_path)
    return provider_cls()
