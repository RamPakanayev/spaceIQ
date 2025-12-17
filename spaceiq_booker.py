#!/usr/bin/env python3
"""
SpaceIQ Auto-Booking Script
Automatically books desks for the next working day.
Designed to run daily at midnight (Israel time).
"""

import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

import requests

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("spaceiq_booking.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)

# Constants
USERS_FILE = "users.json"
API_ENDPOINT = "https://api.spaceiq.com/queries"

# GraphQL mutation for booking
BOOKING_MUTATION = """
mutation _ ($input: CreateBookingInput!) {
  createBooking(input: $input) {
    booking {
      id
      date
      startDate
      endDate
      checkedIn
      note
      bookingSchedule {
        id
      }
      employee {
        id
        name
        email
        dept {
          color
          name
        }
      }
      healthCheck {
        disabled
        locationHeathCheckGroup { id }
      }
      space {
        id
        externalId
        floor {
          id
          name
          code
          enforceQrCode
          building {
            code
            timezone
            id
            name
            city
            timezone
            address
          }
          printableQrCodeUsageTypes
        }
        usageType {
          name
          displayName
        }
      }
    }
  }
}
"""

REQUIRED_USER_FIELDS = ["employee_id", "space_id", "bearer_token"]


def load_users() -> dict:
    """Load users from JSON file. Exits if file missing or invalid."""
    users_path = Path(USERS_FILE)

    if not users_path.exists():
        logger.error(f"Users file not found: {USERS_FILE}")
        logger.error("Please create users.json with your user data.")
        sys.exit(1)

    try:
        with open(users_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        logger.info(f"Loaded {len(data.get('users', []))} user(s) from {USERS_FILE}")
        return data
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in users file: {e}")
        sys.exit(1)


def validate_user(user: dict) -> tuple[bool, str]:
    """Validate user has all required fields. Returns (is_valid, error_message)."""
    user_name = user.get("name", user.get("email", "Unknown"))

    for field in REQUIRED_USER_FIELDS:
        if not user.get(field):
            return False, f"Missing required field: {field}"

    token = user.get("bearer_token", "")
    if token in ("PASTE_YOUR_TOKEN_HERE", ""):
        return False, "Bearer token not configured"

    return True, ""


def get_next_working_day(days_ahead: int = 1, skip_weekends: bool = True) -> datetime:
    """
    Calculate the next working day.
    Israeli weekends: Friday (4) and Saturday (5)
    """
    target_date = datetime.utcnow() + timedelta(days=days_ahead)

    if skip_weekends:
        # Skip Friday (4) and Saturday (5) - Israeli weekend
        while target_date.weekday() in (4, 5):
            target_date += timedelta(days=1)
            logger.debug(f"Skipping weekend day, moving to {target_date.date()}")

    return target_date


def format_booking_datetime(date: datetime, hour: int) -> str:
    """Format datetime for SpaceIQ API (UTC)."""
    return date.replace(hour=hour, minute=0, second=0, microsecond=0).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )


def make_booking_request(
    employee_id: str,
    space_id: str,
    bearer_token: str,
    start_datetime: str,
    end_datetime: str,
    note: str = "",
) -> dict:
    """Make the GraphQL booking request to SpaceIQ API."""
    headers = {
        "Content-Type": "application/json",
        "Authorization": bearer_token if bearer_token.startswith("Bearer ") else f"Bearer {bearer_token}",
        "Origin": "https://main.spaceiq.com",
        "Referer": "https://main.spaceiq.com/",
    }

    payload = {
        "query": BOOKING_MUTATION,
        "variables": {
            "input": {
                "employeeId": employee_id,
                "spaceId": space_id,
                "startDate": start_datetime,
                "endDate": end_datetime,
                "note": note,
            }
        },
    }

    try:
        response = requests.post(
            API_ENDPOINT,
            headers=headers,
            json=payload,
            timeout=30,
        )
        return {
            "status_code": response.status_code,
            "data": response.json() if response.text else {},
        }
    except requests.exceptions.Timeout:
        return {"status_code": 0, "error": "Request timed out"}
    except requests.exceptions.ConnectionError as e:
        return {"status_code": 0, "error": f"Connection error: {e}"}
    except requests.exceptions.RequestException as e:
        return {"status_code": 0, "error": f"Request failed: {e}"}
    except json.JSONDecodeError:
        return {
            "status_code": response.status_code,
            "error": f"Invalid JSON response: {response.text[:200]}",
        }


def parse_booking_response(response: dict, user_name: str, space_name: str) -> bool:
    """Parse API response and log results. Returns True if successful."""
    status_code = response.get("status_code", 0)

    # Handle network/connection errors
    if "error" in response:
        logger.error(f"[{user_name}] Network error: {response['error']}")
        return False

    # Handle HTTP errors
    if status_code == 401:
        logger.error(
            f"[{user_name}] Token expired or invalid (401). Please refresh your Bearer token."
        )
        return False

    if status_code == 403:
        logger.error(f"[{user_name}] Access denied (403). Check permissions.")
        return False

    if status_code != 200:
        logger.error(f"[{user_name}] HTTP error {status_code}: {response.get('data', {})}")
        return False

    # Parse GraphQL response
    data = response.get("data", {})

    # Check for GraphQL errors
    if "errors" in data:
        errors = data["errors"]
        for error in errors:
            error_msg = error.get("message", "Unknown error")

            # Common error patterns
            if "already booked" in error_msg.lower():
                logger.warning(f"[{user_name}] Space {space_name} is already booked: {error_msg}")
            elif "not available" in error_msg.lower():
                logger.warning(f"[{user_name}] Space {space_name} is not available: {error_msg}")
            elif "unauthorized" in error_msg.lower() or "token" in error_msg.lower():
                logger.error(f"[{user_name}] Authentication error: {error_msg}")
            else:
                logger.error(f"[{user_name}] API error: {error_msg}")
        return False

    # Check for successful booking
    booking_data = data.get("data", {}).get("createBooking", {}).get("booking")
    if booking_data:
        booking_id = booking_data.get("id", "N/A")
        booking_date = booking_data.get("date", "N/A")
        space_info = booking_data.get("space", {})
        desk_name = space_info.get("externalId", space_name)
        floor_name = space_info.get("floor", {}).get("name", "N/A")

        logger.info(
            f"[{user_name}] SUCCESS! Booked {desk_name} on {booking_date} "
            f"(Floor: {floor_name}, Booking ID: {booking_id})"
        )
        return True

    logger.warning(f"[{user_name}] Unexpected response format: {data}")
    return False


def book_for_user(user: dict, settings: dict) -> str:
    """
    Process booking for a single user.
    Returns: 'success', 'failed', 'skipped', or 'invalid'
    """
    user_name = user.get("name", user.get("email", "Unknown"))

    if not user.get("enabled", True):
        logger.info(f"[{user_name}] Skipped (disabled)")
        return "skipped"

    # Validate before making any request
    is_valid, error_msg = validate_user(user)
    if not is_valid:
        logger.error(f"[{user_name}] Invalid configuration: {error_msg}")
        return "invalid"

    employee_id = user.get("employee_id")
    space_id = user.get("space_id")
    bearer_token = user.get("bearer_token", "")
    space_name = user.get("space_name", "Unknown")

    # Calculate booking date
    days_ahead = settings.get("days_ahead", 1)
    skip_weekends = settings.get("skip_weekends", True)
    target_date = get_next_working_day(days_ahead, skip_weekends)

    # Use per-user time settings
    start_hour = user.get("start_hour_utc", 7)
    end_hour = user.get("end_hour_utc", 18)

    start_datetime = format_booking_datetime(target_date, start_hour)
    end_datetime = format_booking_datetime(target_date, end_hour)

    logger.info(
        f"[{user_name}] Attempting to book {space_name} for {target_date.date()} "
        f"({start_hour}:00-{end_hour}:00 UTC)"
    )

    # Make the booking request
    response = make_booking_request(
        employee_id=employee_id,
        space_id=space_id,
        bearer_token=bearer_token,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
    )

    success = parse_booking_response(response, user_name, space_name)
    return "success" if success else "failed"


def main():
    """Main entry point for the booking script."""
    logger.info("=" * 60)
    logger.info("SpaceIQ Auto-Booking Script Started")
    logger.info("=" * 60)

    # Load users
    data = load_users()
    users = data.get("users", [])
    settings = data.get("settings", {})

    if not users:
        logger.error("No users configured. Please add users to users.json")
        sys.exit(1)

    # Process each user
    results = {"success": 0, "failed": 0, "skipped": 0, "invalid": 0}

    for user in users:
        result = book_for_user(user, settings)
        results[result] += 1

    # Summary
    logger.info("-" * 60)
    logger.info(
        f"Booking complete: {results['success']} successful, "
        f"{results['failed']} failed, {results['invalid']} invalid, "
        f"{results['skipped']} skipped"
    )
    logger.info("=" * 60)

    # Exit with error code if any bookings failed or were invalid
    if results["failed"] > 0 or results["invalid"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
