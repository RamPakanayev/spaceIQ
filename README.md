# SpaceIQ Auto-Booking Script

Automatically books your preferred desk in SpaceIQ for the next working day.

## Setup

### 1. Install Dependencies

```bash
pip install requests
```

### 2. Get Your Bearer Token

1. Go to https://main.spaceiq.com/login
2. Click "Login with SSO", enter your email
3. Approve MFA on Microsoft Authenticator
4. Open DevTools (F12) → Network tab
5. Find any request to `api.spaceiq.com`
6. Copy the `Authorization` header value (starts with `Bearer eyJ...`)

### 3. Configure

Edit `spaceiq_config.json`:

```json
{
  "users": {
    "ram": {
      "employee_id": "YOUR_EMPLOYEE_ID",
      "preferred_space_id": "YOUR_SPACE_ID",
      "space_name": "HQ-5N-125",
      "bearer_token": "Bearer eyJhbGciOiJIUzI1NiJ9...",
      "enabled": true
    }
  },
  "booking_settings": {
    "start_hour_utc": 7,
    "end_hour_utc": 18,
    "days_ahead": 1,
    "skip_weekends": true
  }
}
```

### 4. Test Run

```bash
python spaceiq_booker.py
```

## Scheduling

### Windows Task Scheduler

1. Open Task Scheduler (`taskschd.msc`)
2. Create Basic Task → Name: "SpaceIQ Auto-Book"
3. Trigger: Daily at 00:00
4. Action: Start a program
   - Program: `python` (or full path to python.exe)
   - Arguments: `spaceiq_booker.py`
   - Start in: `C:\Users\Rampa\OneDrive - Elad Software Systems\Desktop\testProject\spaceHQ`
5. Finish and enable

### Linux (cron)

```bash
# Edit crontab
crontab -e

# Add line (runs at midnight Israel time = 22:00 UTC in winter)
0 22 * * * cd /path/to/spaceHQ && python3 spaceiq_booker.py >> /var/log/spaceiq.log 2>&1
```

## Adding More Users

Add entries to the `users` object:

```json
{
  "users": {
    "ram": { ... },
    "john": {
      "employee_id": "JOHNS_EMPLOYEE_ID",
      "preferred_space_id": "JOHNS_PREFERRED_SPACE_ID",
      "space_name": "HQ-5N-126",
      "bearer_token": "Bearer eyJ...",
      "enabled": true
    }
  }
}
```

## Token Refresh

The Bearer token expires after ~7 days. When you see "Token expired" in the logs:
1. Login to SpaceIQ again via browser
2. Extract new token from DevTools
3. Update `bearer_token` in config file

## Logs

Booking results are logged to:
- Console output (stdout)
- `spaceiq_booking.log` file
