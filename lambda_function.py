"""
SpaceIQ Auto-Booking Lambda Function
Runs on Sunday, Tuesday, Wednesday at 00:00 Israel time
Books desks 7 days in advance for all enabled users

Users are loaded from users.json (include in Lambda deployment package)
"""

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

import requests

# Configure logging for CloudWatch
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Constants
API_ENDPOINT = "https://api.spaceiq.com/queries"
USERS_FILE = "users.json"

# Booking settings
DAYS_AHEAD = 7  # Book 7 days in advance
START_HOUR_UTC = 7
END_HOUR_UTC = 18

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


def load_users() -> list:
    """Load users from users.json file."""
    # Lambda extracts files to /var/task
    lambda_path = Path("/var/task") / USERS_FILE
    local_path = Path(__file__).parent / USERS_FILE

    # Try Lambda path first, then local
    users_path = lambda_path if lambda_path.exists() else local_path

    if not users_path.exists():
        logger.error(f"Users file not found: {USERS_FILE}")
        return []

    try:
        with open(users_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        users = data.get("users", [])
        logger.info(f"Loaded {len(users)} user(s) from {USERS_FILE}")
        return users
    except (json.JSONDecodeError, IOError) as e:
        logger.error(f"Failed to load users: {e}")
        return []


def get_target_date() -> datetime:
    """Get the booking target date (7 days from now)."""
    return datetime.utcnow() + timedelta(days=DAYS_AHEAD)


def format_booking_datetime(date: datetime, hour: int) -> str:
    """Format datetime for SpaceIQ API (UTC)."""
    return date.replace(hour=hour, minute=0, second=0, microsecond=0).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )


def validate_user(user: dict) -> tuple:
    """Validate user has all required fields."""
    required = ["employee_id", "space_id", "bearer_token"]
    for field in required:
        if not user.get(field):
            return False, f"Missing: {field}"

    token = user.get("bearer_token", "")
    if not token or "PASTE" in token:
        return False, "Token not configured"

    return True, ""


def make_booking_request(
    employee_id: str,
    space_id: str,
    bearer_token: str,
    start_datetime: str,
    end_datetime: str,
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
                "note": "",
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
    except requests.exceptions.RequestException as e:
        return {"status_code": 0, "error": str(e)}
    except json.JSONDecodeError:
        return {"status_code": response.status_code, "error": "Invalid JSON response"}


def parse_response(response: dict, user_name: str, space_name: str) -> dict:
    """Parse API response. Returns result dict with status and message."""
    status_code = response.get("status_code", 0)

    if "error" in response:
        return {"status": "error", "message": f"Network error: {response['error']}"}

    if status_code == 401:
        return {"status": "error", "message": "Token expired - please refresh"}

    if status_code == 403:
        return {"status": "error", "message": "Access denied"}

    if status_code != 200:
        return {"status": "error", "message": f"HTTP {status_code}"}

    data = response.get("data", {})

    if "errors" in data:
        error_msg = data["errors"][0].get("message", "Unknown error")
        if "already booked" in error_msg.lower():
            return {"status": "already_booked", "message": error_msg}
        return {"status": "error", "message": error_msg}

    booking = data.get("data", {}).get("createBooking", {}).get("booking")
    if booking:
        return {
            "status": "success",
            "message": f"Booked {booking.get('space', {}).get('externalId', space_name)} for {booking.get('date')}",
            "booking_id": booking.get("id"),
        }

    return {"status": "error", "message": "Unexpected response format"}


def book_for_user(user: dict, target_date: datetime) -> dict:
    """Book for a single user. Returns result dict."""
    user_name = user.get("name", user.get("email", "Unknown"))
    space_name = user.get("space_name", "Unknown")

    if not user.get("enabled", True):
        return {"user": user_name, "status": "skipped", "message": "Disabled"}

    is_valid, error_msg = validate_user(user)
    if not is_valid:
        return {"user": user_name, "status": "invalid", "message": error_msg}

    start_datetime = format_booking_datetime(target_date, START_HOUR_UTC)
    end_datetime = format_booking_datetime(target_date, END_HOUR_UTC)

    logger.info(f"[{user_name}] Booking {space_name} for {target_date.date()}")

    response = make_booking_request(
        employee_id=user["employee_id"],
        space_id=user["space_id"],
        bearer_token=user["bearer_token"],
        start_datetime=start_datetime,
        end_datetime=end_datetime,
    )

    result = parse_response(response, user_name, space_name)
    result["user"] = user_name
    result["space"] = space_name
    result["date"] = str(target_date.date())

    return result


def lambda_handler(event, context):
    """
    AWS Lambda handler function.
    Triggered by EventBridge on Sunday, Tuesday, Wednesday at 00:00 Israel time.
    """
    logger.info("=" * 60)
    logger.info("SpaceIQ Auto-Booking Lambda Started")
    logger.info(f"Event: {json.dumps(event)}")
    logger.info("=" * 60)

    # Load users from users.json
    users = load_users()
    if not users:
        logger.error("No users found. Check users.json file.")
        return {
            "statusCode": 500,
            "body": json.dumps({"error": "No users configured"}),
        }

    target_date = get_target_date()
    logger.info(f"Booking for date: {target_date.date()} (7 days from now)")

    results = []
    summary = {"success": 0, "error": 0, "skipped": 0, "invalid": 0, "already_booked": 0}

    for user in users:
        result = book_for_user(user, target_date)
        results.append(result)

        status = result.get("status", "error")
        if status in summary:
            summary[status] += 1
        else:
            summary["error"] += 1

        log_level = logging.INFO if status == "success" else logging.WARNING
        logger.log(log_level, f"[{result['user']}] {status}: {result.get('message', '')}")

    logger.info("-" * 60)
    logger.info(f"Summary: {summary}")
    logger.info("=" * 60)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "target_date": str(target_date.date()),
            "summary": summary,
            "results": results,
        }),
    }


# For local testing
if __name__ == "__main__":
    result = lambda_handler({}, None)
    print(json.dumps(json.loads(result["body"]), indent=2))
