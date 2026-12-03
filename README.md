# Startup Radar

Startup Radar monitors startup hiring and funding, ranks opportunities against your candidate profile, and prepares outreach for individual review. It runs locally and retrieves live public data from careers boards and funding feeds.

## Run on macOS

Double-click **Start Startup Radar.command**. Keep its Terminal window open while you use the app. From any terminal you can also run `python3 app.py` from this directory and open [Startup Radar](http://127.0.0.1:8765/). The app requires Python 3.11 or newer and has no pip or npm dependencies.

The server listens on loopback. It checks sources on startup if the last check is over three hours old and refreshes every three hours while the app is running. You can close the browser tab and leave the launcher’s Terminal window open. If the Mac sleeps or the server stops, the app checks again once it is running and the refresh is due. **Refresh radar** checks immediately. The dashboard displays the last successful refresh and **Data sources** reports status per source. To refresh once without starting the web server, use `python3 app.py --sync`. Use `--interval 0` to disable timed refreshes and `--port 8766` if you need a different loopback port. By default, the app stores the editable profile, source history, watchlist, contacts, and outreach queue in `data/radar.sqlite3`. Use `RADAR_DB` to select an alternate database.

Dark mode is enabled by default. Use the sun or moon button in the header to change the theme. Your browser remembers your choice.

## Use the radar

- **Overview and Open roles** show startup- and role-level fit. Search across companies from the header or press Enter to search the full role index. Open a company for role evidence, funding and hiring posts, historical counts, and source links.
- **Watchlist** keeps companies you want to revisit. Use a company’s bookmark button to save or remove it.
- **Data sources** shows successes and errors by source. Add a public Ashby, Greenhouse, or Lever board using a company domain and the slug in its careers URL.
- **Settings** holds the editable candidate profile and country or remote preferences. On first launch, the example profile defaults to a maximum of three years. Every profile field can be edited.
- **Outreach** starts on a company or role. The app builds an editable introduction from your profile, the role, and public evidence. Use an attributed public contact or enter a recipient you verified. Details such as GPA or work authorization stay in the profile unless you add them to a message.

The public feeds are [Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api), [Greenhouse](https://docs.greenhouse.io/job-board), [Lever](https://github.com/lever/postings-api), and [Hacker News via Algolia](https://hn.algolia.com/api). The initial board list is curated and you can extend it. Hacker News provides attributable technical hiring posts and additional funding reports. A founder badge indicates a poster identified themselves as a founder. The funding scan also checks the [TechCrunch Startups feed](https://techcrunch.com/category/startups/feed/), [TechCrunch Venture feed](https://techcrunch.com/category/venture/feed/), and [PR Newswire Venture Capital feed](https://www.prnewswire.com/rss/financial-services-latest-news/venture-capital-list.rss). These feeds can surface new companies before a careers board is available. The Funded view sorts by announcement date and links to the evidence. It covers rounds captured in the last 180 days. Headlines about rumored deals and new investor funds are filtered out. Some rounds will appear outside these public feeds. You can add a dated source link for evidence missed by the feeds.

Role scores weight the target title, experience, skills, geography, and work authorization language. Company scores use the highest current role score and add points for recent evidence. Sponsorship labels come from the posting's language. Confirm eligibility and role requirements with the employer. Growth compares the latest successful technical-opening count with a successful snapshot at least seven days earlier. New installs need enough observations before the growth filter populates. “First seen” is when Startup Radar first observed the posting. A successfully retrieved board can close a posting, while a failed refresh retains the last observation and marks the source status.

## Gmail

You can use **Review for Gmail**, then **Open Gmail compose** and send directly in Gmail. Startup Radar retains the local item as a draft because Gmail compose does not report back when you send.

For native send and local delivery records, configure a Google Cloud **Web application** OAuth client with Gmail API enabled. Set the OAuth consent screen and add your Gmail account as a test user if the Google Cloud app is in testing. Register the exact redirect URI `http://127.0.0.1:8765/oauth/callback`. With a different port, register the corresponding URI. Set these environment variables in the shell that starts the application.

- `RADAR_GOOGLE_CLIENT_ID`
- `RADAR_GOOGLE_CLIENT_SECRET`

Use **Settings → Connect Gmail** to complete consent. The application requests Gmail’s send scope plus your verified sender address. Review a saved message and select **Approve and send** to send exactly that version, one message at a time. If Gmail delivery is unconfirmed, check Gmail Sent before making a fresh draft. Gmail tokens are stored in the owner-readable local database. Keep that database private if you connect Gmail. [Gmail authorization guide](https://developers.google.com/workspace/gmail/api/auth/web-server)

For backup or transfer, close the app and copy the SQLite database. Each install creates its own database. The public repository includes an editable example profile and source-linked public funding announcements. The local database, private profile override, and Gmail credentials are excluded from version control.
