"""Delivery fees, dates and stops. Sections 10 and 13 of the policy say the same in words."""

from datetime import date, timedelta
from typing import Literal

FREE_ABOVE, STANDARD, EXPRESS = 499, 49, 99
WORKING_DAYS = {"standard": 4, "express": 2}
MOST_OF_ONE = 10
MOST_LINES = 20

Speed = Literal["standard", "express"]
Payment = Literal["UPI", "Credit card", "Debit card", "Net banking"]

# Where a parcel can be, and what the refund rules call each place.
STOPS = ("Ordered", "Packed", "Shipped", "Out for delivery", "Delivered")
STATUS = ("processing", "processing", "shipped", "shipped", "delivered")
HOME = len(STOPS) - 1


def delivery_fee(goods: int, speed: str) -> int:
    if speed == "express":
        return EXPRESS
    return 0 if goods > FREE_ABOVE else STANDARD


def arrives(ordered: date, speed: str) -> date:
    """Counts working days, so nothing is promised for a weekend."""
    day, left = ordered, WORKING_DAYS[speed]
    while left:
        day += timedelta(days=1)
        left -= day.weekday() < 5
    return day


def share(fee: int, lines: int) -> list[int]:
    """Split the delivery fee over the orders, so that refunding all of them returns every rupee."""
    return [fee // lines + (n < fee % lines) for n in range(lines)]
