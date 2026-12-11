# Deploying to Google Cloud (extra credit)

**Setup:**
- One small **Compute Engine VM** runs everything.
- **gunicorn** serves the Flask API *and* the built Angular app (`backend/static/`) on port 80.
- **SQLite** (`backend/court.db`) lives on the VM's persistent disk.

The database is never exposed to the internet: only the web app on port 80 is.

## 1. Get the coupon and a project
1. Request the course GCP coupon (Ed post #58) with your Purdue email, then redeem it from the email you receive.
2. At https://console.cloud.google.com, create a project (e.g. `cs348-court-trials`) that uses the coupon's billing account.
3. Open **Compute Engine → VM instances** and click **Enable** if it asks. This takes about a minute.

## 2. Create the VM
In **Compute Engine → VM instances**, click **Create instance**, then set:
- **Name:** `cs348-court-trials`
- **Region:** `us-central1` (any US region is fine)
- **Machine type:** `e2-micro`, or `e2-small` for a little more speed
- **Boot disk:** leave the default (Debian 12, 10 GB)
- **Firewall:** check **Allow HTTP traffic**. Leave HTTPS unchecked.

Click **Create**, and wait for the green check.

## 3. Install the app (one command)
Click **SSH** next to the VM. A browser terminal opens. Paste:

```bash
curl -sSL https://raw.githubusercontent.com/yatharthjain06/cs348-court-trials/main/deploy/setup.sh | bash
```

It ends by printing `Health check: {"status":"ok"}` and `Your app: http://<IP>/`. Open that URL in your browser.

## 4. Keep the IP address stable (recommended)
Go to **VPC network → IP addresses**, find the VM's external IP, and click **Promote to static IP address**. The URL then won't change if the VM restarts, which matters because the TA tests it later.

## Useful commands on the VM
```bash
sudo systemctl status cs348          # is the app running?
sudo journalctl -u cs348 -n 50       # app logs
cd ~/cs348-court-trials/backend
sqlite3 court.db "SELECT trial_id, description, outcome FROM Trial;"   # look at live data
```

**To update after pushing new code to GitHub,** run the same `curl … | bash` command again. Existing data in `court.db` is kept.
**To reset to the sample data:** `cd ~/cs348-court-trials/backend && sqlite3 court.db < schema.sql`

## Security choices
- Only port 80 (HTTP) is open. SSH goes through Google's console login, with no passwords.
- SQLite is a file on the VM, not a network database server, so there is no database port or database password to attack. (The FAQ warns about hacked MySQL instances; this avoids that.)
- The app runs as a normal user, not root. It only gets permission to use port 80.
- Every query is parameterized (see the main README).

## After grading (12/23/2026)
Delete the VM (VM instances → ⋮ → Delete) and release the static IP (VPC network → IP addresses → Release), so nothing keeps using the coupon.
