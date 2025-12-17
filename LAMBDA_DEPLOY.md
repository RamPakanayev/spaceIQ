# AWS Lambda Deployment Guide

## Schedule Logic
- Runs: **Sunday, Tuesday, Wednesday** at 00:00 Israel time
- Books: 7 days ahead (same day next week)
- Example: Sunday 00:00 → Books next Sunday

## Step 1: Create Deployment Package

Open PowerShell in the project directory:
```powershell
cd "C:\Users\Rampa\OneDrive - Elad Software Systems\Desktop\testProject\spaceHQ"
```

Create the package:
```powershell
# Create package directory
New-Item -ItemType Directory -Force -Path "package"
Set-Location "package"

# Install requests library
pip install requests -t .

# Copy lambda function AND users.json
Copy-Item "..\lambda_function.py" -Destination "."
Copy-Item "..\users.json" -Destination "."

# Create ZIP
Compress-Archive -Path "*" -DestinationPath "..\spaceiq_lambda.zip" -Force

# Go back
Set-Location ".."
```

**Important:** Include `users.json` in the ZIP - the Lambda reads users from this file.

## Step 2: Create Lambda Function

1. Go to AWS Console → Lambda → Create Function
2. Settings:
   - Name: `spaceiq-auto-booking`
   - Runtime: **Python 3.11**
   - Architecture: x86_64
3. Upload the `spaceiq_lambda.zip` file
4. Set timeout: **30 seconds** (Settings → General configuration)

## Step 3: Create EventBridge Schedule

### Option A: EventBridge Scheduler (Recommended - supports timezone)
1. Go to AWS Console → EventBridge → **Scheduler** → Create Schedule
2. Settings:
   - Name: `spaceiq-booking-schedule`
   - Schedule type: **Recurring schedule**
   - Cron expression: `cron(0 0 ? * SUN,TUE,WED *)`
   - **Timezone: Asia/Jerusalem** ← handles DST automatically
3. Target: Lambda function `spaceiq-auto-booking`

### Option B: EventBridge Rules (Classic - UTC only)
1. Go to AWS Console → EventBridge → Rules → Create Rule
2. Settings:
   - Name: `spaceiq-booking-schedule`
   - Schedule type: **Cron-based schedule**
   - Cron expression: `cron(0 22 ? * SAT,MON,TUE *)`

   > **Important:** Triggers day BEFORE at 22:00 UTC = 00:00 Israel time
   > - SAT 22:00 UTC = SUN 00:00 Israel
   > - MON 22:00 UTC = TUE 00:00 Israel
   > - TUE 22:00 UTC = WED 00:00 Israel

3. Target: Select your Lambda function `spaceiq-auto-booking`

⚠️ **DST Warning for Option B:** During Israel summer time (UTC+3), 22:00 UTC = 01:00 Israel (1 hour late). Use Option A for automatic DST handling.

## Step 4: Test

**Local test (before deploying):**
```powershell
python lambda_function.py
```

**Lambda test:**
1. In Lambda console, create test event (empty JSON `{}`)
2. Click Test
3. Check CloudWatch Logs for results

## Schedule Explained

| Israel Day @ 00:00 | UTC Trigger (Winter) | UTC Trigger (Summer) |
|--------------------|---------------------|---------------------|
| Sunday 00:00 | Saturday 22:00 UTC | Saturday 21:00 UTC |
| Tuesday 00:00 | Monday 22:00 UTC | Monday 21:00 UTC |
| Wednesday 00:00 | Tuesday 22:00 UTC | Tuesday 21:00 UTC |

**Recommendation:** Use EventBridge Scheduler with `Asia/Jerusalem` timezone to avoid DST issues.

## Updating Tokens

Tokens expire after ~7 days. To update:

1. Edit `users.json` locally
2. Update the `bearer_token` for each user
3. Re-create the ZIP:
```powershell
Remove-Item "spaceiq_lambda.zip" -ErrorAction SilentlyContinue
Set-Location "package"
Copy-Item "..\users.json" -Destination "." -Force
Compress-Archive -Path "*" -DestinationPath "..\spaceiq_lambda.zip" -Force
Set-Location ".."
```
4. Upload new ZIP to Lambda

## Quick Cron Reference

```
# EventBridge Scheduler (with Asia/Jerusalem timezone):
cron(0 0 ? * SUN,TUE,WED *)

# EventBridge Rules (UTC - Winter):
cron(0 22 ? * SAT,MON,TUE *)

# EventBridge Rules (UTC - Summer):
cron(0 21 ? * SAT,MON,TUE *)

# Full work week Sun-Thu (Scheduler with timezone):
cron(0 0 ? * SUN,MON,TUE,WED,THU *)

# Full work week Sun-Thu (Rules UTC - Winter):
cron(0 22 ? * SAT,SUN,MON,TUE,WED *)
```

## CloudWatch Logs

View logs at: CloudWatch → Log groups → `/aws/lambda/spaceiq-auto-booking`

## Files Summary

| File | Purpose |
|------|---------|
| `lambda_function.py` | Main Lambda code |
| `users.json` | User data (tokens, IDs, seats) |
| `spaceiq_booker.py` | Local testing script |
| `spaceiq_lambda.zip` | Deployment package |
