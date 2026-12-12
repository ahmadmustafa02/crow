"""Thresholds and weights for correlation and linking.

Comments name the business rule in the requirements specification each value is from.
"""

from datetime import timedelta, timezone
from decimal import Decimal

from app.domain.enums import Rail

# BR-13: how far from a timeline an event may fall and still count as the same period.
MATCH_WINDOW = {
    Rail.ONELINK_IBFT: timedelta(minutes=15),
    Rail.RAAST: timedelta(minutes=5),
    Rail.WALLET: timedelta(minutes=2),
}

# BR-14: how long after the switch leg a payment may go without an outcome.
STUCK_AFTER = {
    Rail.ONELINK_IBFT: timedelta(minutes=30),
    Rail.RAAST: timedelta(minutes=10),
    Rail.WALLET: timedelta(minutes=2),
}

# BR-15: debits closer together than this may be one transfer charged twice.
DUPLICATE_WINDOW = timedelta(minutes=10)

# BR-12 and BR-18: shared by event correlation and complaint linking.
AUTO_THRESHOLD = Decimal("0.85")
REVIEW_THRESHOLD = Decimal("0.50")

# BR-18: an automatic link must also beat the runner-up by this much.
LINK_MARGIN = Decimal("0.10")

# BR-55: a complaint is only matched to payments from this long before it was received.
LINK_LOOKBACK = timedelta(days=7)

# BR-55: how far off a time of day stated by the customer may be.
LINK_TIME_TOLERANCE = timedelta(hours=2)

# BR-18: how long a case without a payment keeps looking for its payment.
LINK_RETRY_PERIOD = timedelta(hours=24)

# BR-19: a repeat complaint about a payment this close to an open case's joins that case.
REPEAT_COMPLAINT_WINDOW = timedelta(days=7)

# Customers state days in local time. Pakistan has one zone and no daylight saving, so a
# fixed offset is exact and needs no time zone database.
PAKISTAN_TIME = timezone(timedelta(hours=5), "PKT")

# References are reused eventually, so an equal one only counts within these periods.
REFERENCE_LIFETIME = timedelta(days=30)
STAN_LIFETIME = timedelta(hours=24)
