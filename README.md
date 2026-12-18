# MOVIE MAGIC — Smart Movie Ticket Booking System

> **"Your Movie. Your Moment. Your Magic."**

A full-stack, cloud-ready movie ticket booking web application built for an academic Cloud Computing Capstone Project using **Python Flask**, **AWS EC2**, **Amazon DynamoDB**, **Amazon SNS**, **AWS IAM**, **Boto3**, **Gunicorn**, and **Nginx**.

---

## 1. Project Introduction & Problem Statement

Traditional cinema ticket counters suffer from long queues, lack of real-time seat visibility, and concurrency conflicts when multiple customers attempt to reserve the same seats simultaneously. **MOVIE MAGIC** solves this with a responsive, dark-themed cinematic web application backed by an atomic reservation engine, role-based administration, and cloud-native notification delivery.

### Objectives
- Provide a modern dark cinematic UI for browsing movies, filtering by city/genre/language, and selecting cinemas and showtimes.
- Prevent double-booking using **DynamoDB `TransactWriteItems`** and optimistic locking (`seat_version`) — mirrored with thread-safe locking in local development mode.
- Enforce strong authentication, CSRF protection, rate limiting, and least-privilege AWS IAM roles.
- Deliver automated booking confirmations via **Amazon SNS** with honest error handling.
- Support seamless offline local development without AWS credentials as well as one-script Ubuntu EC2 deployment.

---

## 2. Technologies Used

- **Frontend:** HTML5, CSS3, JavaScript (ES6), Bootstrap 5.3, Font Awesome 6.5, custom SVG theatrical posters
- **Backend:** Python 3, Flask 3, Flask-Login, Flask-WTF (CSRFProtect), Werkzeug password hashing, Boto3
- **Cloud & Deployment:** Amazon EC2 (Ubuntu Linux), Amazon DynamoDB (5 tables + GSIs), Amazon SNS, AWS IAM Instance Profiles, Amazon CloudWatch Logs, Gunicorn, Nginx, systemd

---

## 3. System & AWS Cloud Architecture

```text
User Browser (HTTPS / HTTP)
        │
        ▼
  Nginx Reverse Proxy (:80 / :443)  ──► Serves /static/ & enforces security headers
        │
        ▼  (Unix Socket)
  Gunicorn WSGI Workers (Python Flask App)
        │
        ├──► IAM Instance Profile Role (Zero hardcoded AWS keys)
        │       ├──► Amazon DynamoDB (Users, Movies, Cinemas, Shows, Bookings)
        │       │      • All reads via GetItem & GSI Query (no Scan on normal pages)
        │       │      • Seat reservations via TransactWriteItems + seat_version lock
        │       ├──► Amazon SNS (Booking & Cancellation Email Notifications)
        │       └──► Amazon CloudWatch Logs (/aws/ec2/movie-magic)
```

### Application Workflow
1. Visitor browses featured banners, Now Showing, Trending, Recommended, and Coming Soon sections on `/`.
2. Visitor searches/filters movies by title, city, genre, or language on `/movies`, or browses `/cinemas`.
3. Visitor picks a showtime and selects **Silver / Gold / Platinum** seats on the interactive seat map (`/shows/<id>/seats`).
4. Authenticated user reviews the server-verified breakdown on `/bookings/checkout` (**Academic Demo Payment Flow**).
5. On confirmation (`/bookings/confirm`), the backend atomically locks seats in DynamoDB/local DB, generates a unique `MM-YYYYMMDD-XXXXXX` Booking ID, and dispatches an SNS notification.
6. User manages upcoming/previous/cancelled tickets on `/my-bookings`; Admins manage movies, cinemas, showtimes, seat blocks, and revenue stats on `/admin`.

---

## 4. Database Schema (DynamoDB Tables & GSIs)

| Table | Partition Key | Global Secondary Indexes | Purpose |
|---|---|---|---|
| `MovieMagic_Users` | `user_id` | `EmailIndex (email)`, `EntityIndex (entity_type, created_at)` | User profiles, Werkzeug password hashes, atomic `EMAIL#` lock |
| `MovieMagic_Movies` | `movie_id` | `StatusIndex (status, release_date)` | Movie metadata, trailers, ratings, trending/recommended flags |
| `MovieMagic_Cinemas` | `cinema_id` | `CityIndex (city)`, `EntityIndex (entity_type)` | Multi-city partner cinemas and amenities |
| `MovieMagic_Shows` | `show_id` | `MovieShowsIndex (movie_id, show_date)`, `CinemaShowsIndex (cinema_id, show_date)`, `EntityIndex (entity_type, show_date)` | Show schedules, `booked_seats`, `blocked_seats`, `seat_version`, tier pricing |
| `MovieMagic_Bookings` | `booking_id` | `UserBookingsIndex (user_id, created_at)`, `ShowBookingsIndex (show_id, created_at)`, `EntityIndex (entity_type, created_at)` | Confirmed/cancelled bookings, demo payment label, SNS tracking |

---

## 5. Project Structure

```text
movie_magic/
├── app.py                     # Flask app factory & error handlers
├── config.py                  # Environment-driven configuration
├── requirements.txt
├── .env.example
├── TESTING.md
├── models/schemas.py          # Validation, seat layout, pricing, AuthUser
├── utils/security.py          # Rate limiter, @admin_required, security headers
├── routes/                    # main, auth, movies, bookings, admin blueprints
├── services/
│   ├── dynamodb_service.py    # DynamoDBAdapter + LocalDatabaseAdapter
│   ├── sns_service.py         # Amazon SNS publisher + local outbox simulation
│   └── booking_service.py     # Atomic booking & cancellation orchestration
├── templates/                 # Base, user pages, errors, and admin/
├── static/                    # CSS, JS, logo, 12 SVG posters
├── scripts/
│   ├── create_tables.py       # Provisions DynamoDB tables & GSIs
│   └── seed_data.py           # Seeds 12 movies, 6 cinemas, shows, demo accounts
├── deployment/                # IAM policy, Nginx, Gunicorn systemd, CloudWatch, deploy.sh
└── tests/test_movie_magic.py  # Automated pytest suite
```

---

## 6. Local Execution Instructions (No AWS Required)

1. **Create and activate a virtual environment:**
   ```bash
   cd movie_magic
   python -m venv venv
   # Windows PowerShell:
   .\venv\Scripts\Activate.ps1
   # Linux / macOS:
   source venv/bin/activate
   ```
2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Keep `DB_BACKEND=local` and `SNS_ENABLED=false` for local testing.
4. **Seed sample movies, cinemas, shows, and demo accounts:**
   ```bash
   python scripts/seed_data.py
   ```
   - **Demo Customer:** `alex@moviemagic.demo` / `MovieUser@2026`
   - **Demo Admin:** `admin@moviemagic.demo` / `AdminMagic@2026`
5. **Run the application:**
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.
6. **Run automated tests:**
   ```bash
   pytest -v
   ```

---

## 7. AWS Configuration & EC2 Deployment Instructions

### Step A: Create Amazon SNS Topic & Email Subscription
1. Open **AWS Console → Amazon SNS → Topics → Create topic**.
2. Choose **Standard**, name it `MovieMagicBookingNotifications`, and copy the **Topic ARN**.
3. Open the topic → **Create subscription** → Protocol: **Email** → Endpoint: your email address.
4. Open your inbox and click **Confirm subscription**.

### Step B: Create Least-Privilege IAM Role for EC2
1. Open **AWS Console → IAM → Policies → Create policy → JSON**.
2. Paste the contents of [`deployment/iam_policy.json`](deployment/iam_policy.json), replacing `YOUR_AWS_REGION` and `YOUR_ACCOUNT_ID` with your actual values.
3. Name the policy `MovieMagicEC2Policy`.
4. Go to **IAM → Roles → Create role → AWS Service → EC2**, attach `MovieMagicEC2Policy` (and optionally `CloudWatchAgentServerPolicy`), and name the role `MovieMagicEC2Role`.

### Step C: Launch & Secure Ubuntu EC2 Instance
1. Launch an **Ubuntu 22.04 / 24.04 LTS** EC2 instance (`t3.micro` or `t3.small`).
2. Attach **IAM Instance Profile**: `MovieMagicEC2Role`.
3. Configure **Security Group** inbound rules:
   - `HTTP (80)`: `0.0.0.0/0`
   - `HTTPS (443)`: `0.0.0.0/0`
   - `SSH (22)`: **Your administrator IP only** (`x.x.x.x/32`)

### Step D: Deploy Application on EC2
SSH into the instance, upload/clone `movie_magic/`, and run:
```bash
cd movie_magic
chmod +x deployment/deploy.sh
./deployment/deploy.sh
```
Then edit `/opt/movie_magic/.env` to set:
- `DB_BACKEND=dynamodb`
- `AWS_REGION=us-east-1` (your region)
- `SNS_ENABLED=true`
- `SNS_TOPIC_ARN=arn:aws:sns:YOUR_REGION:YOUR_ACCOUNT_ID:MovieMagicBookingNotifications`

Restart the app after editing `.env`:
```bash
sudo systemctl restart movie_magic
```

### Step E: CloudWatch Logging Setup
Install the Amazon CloudWatch Agent on Ubuntu and start it with [`deployment/cloudwatch-agent.json`](deployment/cloudwatch-agent.json):
```bash
sudo /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl \
  -a fetch-config -m ec2 -s -c file:/opt/movie_magic/deployment/cloudwatch-agent.json
```

---

## 8. Screenshots Section

*(Insert screenshots from your deployed application here for capstone submission:)*
- Home Page Hero Banner & Movie Sections
- Movie Details & Showtime Filter
- Interactive Silver / Gold / Platinum Seat Map
- Academic Demo Checkout & Confirmation Ticket
- Admin Dashboard & Revenue Metrics

---

## 9. Future Enhancements

- QR code generation on digital tickets for cinema gate scanning
- Real payment gateway integration (Stripe / Razorpay) with webhook verification
- Per-user personalized email notifications via Amazon SES in addition to SNS topic broadcasts
- Multi-region DynamoDB Global Tables and Application Load Balancer Auto Scaling
