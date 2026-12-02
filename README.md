# FoodBridge — Food Waste & Donation Platform

**Vintage Edition · A VTU Community Project**

FoodBridge is a responsive community food-rescue web app that connects food donors, NGOs and volunteers. Surplus food can be listed, requested, reserved, collected and tracked so that good food reaches a shared table instead of being wasted. The interface can be read in **English, Telugu, Kannada, Tamil or Hindi**, and every collected donation unlocks a printable **Certificate of Rescue**.

The application uses only **HTML, CSS and vanilla JavaScript**. It has **no backend, framework, database or external API**. All records are stored in the browser's `localStorage`, and all five language dictionaries are built into `script.js`.

---

## 1. Project Details

| Item | Details |
|---|---|
| Project title | FoodBridge — Food Waste & Donation Platform |
| Application name | FoodBridge |
| Edition | Vintage Edition |
| Project type | VTU Community Project / front-end web application |
| Front end | HTML5, CSS3, vanilla JavaScript (ES6+) |
| Storage | Browser `localStorage` |
| Backend / database | None |
| External APIs | None |
| Login | Not required (local prototype) |

---

## 2. Description

FoodBridge is a local coordination platform for surplus food. Households, restaurants, bakeries, market vendors and event organisers can list food that is safe to share. Nearby NGOs can request a listing, and volunteers can support the pickup and delivery. A dashboard, catalogue, nearby map, NGO request board, volunteer register and donation tracker give the community steward a complete view of the journey from surplus to a shared table.

The interface uses a vintage editorial style: aged cream paper, sage and olive accents, coffee-brown ink, muted gold details, serif headings, letterpress labels, double-rule frames and a circular community-pantry stamp.

---

## 3. Problem Statement

Large quantities of safe, edible food are thrown away every day by households, restaurants, markets and events, while nearby shelters and community kitchens continue to face food insecurity. The gap is usually not a lack of food — it is the lack of a simple bridge between people with surplus and organisations that can distribute it quickly. FoodBridge provides that bridge with one place to list, request, approve, collect and track surplus food.

---

## 4. Objectives

1. Let donors list surplus food with quantity, category, pickup details and freshness timing.
2. Help NGOs discover available food and submit requests.
3. Give the community steward a clear approve / reject / collect workflow.
4. Connect volunteers with pickup and delivery support.
5. Show nearby available food using GPS, with a Bengaluru city-centre demo fallback.
6. Track every donation through Available, Reserved and Collected.
7. Persist data locally so the prototype works between page refreshes.
8. Make the interface accessible in five languages: English, Telugu, Kannada, Tamil and Hindi.
9. Measure the rescue impact in meals, kilograms and avoided CO₂e.
10. Reward completed rescues with a printable Certificate of Rescue.
11. Encourage food rescue, community sharing and reduced food waste.

---

## 5. Features

### Dashboard
- Live totals for donations, available food, completed donations and active volunteers.
- Vintage masthead, community-pantry stamp and recent donation cards.
- **Rescue ledger** showing estimated meals shared, kilograms rescued, kilograms of CO₂e avoided and completed pickups.
- Quick actions and a pickup impact counter.
- Notification centre for pending requests, expiring food, active volunteers and partner NGOs.

### Food Donations
- Donation catalogue with category artwork and mounted-print card frames.
- **Rubber-stamp status badges** (Available / Reserved / Collected) tilted over each card's artwork.
- Add, edit and delete donations with confirmation.
- Search by food, donor, category, pickup location, description, ID or contact number.
- Filter by category and status (`Available`, `Reserved`, `Collected`).
- Result counts, clear filters and a friendly empty state.
- Freshness indicator based on preparation and expiry time.
- **Certificate of Rescue** action on every collected donation.

### Donate Food
- Validated form for food name, donor, category, quantity, preparation date/time, expiry time, pickup location, contact number and description.
- Edit mode that preserves the existing ID and status.
- Success panel and toast confirmation.
- Food-safety guidance and a three-step explainer.

### Find Nearby Food
- Browser GPS with a Bengaluru city-centre fallback.
- Haversine distance calculation, nearest-first list and radius filter.
- Category filter and a hand-drawn local map with food pins.
- “Use demo centre” reset.

### NGO Connections
- Six sample NGO partners with focus areas, needs, response times and distance.
- Connect/disconnect partners.
- Request an available donation.
- Request board with Approve, Reject and Mark collected actions.
- Approving reserves the donation and declines competing pending requests.

### Volunteer Management
- Volunteer register with active/paused status.
- Register a volunteer with name, phone, neighbourhood, role and availability.
- Pause or reactivate volunteers.
- Active volunteers, total crew and pickups-supported metrics.

### Donation Tracking
- Available / Reserved / Collected counts and a completion-rate meter.
- Full donation ledger with status filters.
- Request or collect shortcuts.
- Certificate shortcut for collected records.

### Language Switcher
- Five built-in languages: **English, తెలుగు (Telugu), ಕನ್ನಡ (Kannada), தமிழ் (Tamil) and हिंदी (Hindi)**.
- Globe selector in the top bar, next to the search field.
- Translates navigation, headings, forms, buttons, filters, validation messages, toasts, statuses, the rescue ledger and the certificate.
- Remembers the chosen language in `localStorage` (`foodbridge_lang_v1`) and updates the page `<html lang>` attribute.
- Proper Indic script typography: uppercase/letter-spacing effects are relaxed so Telugu, Kannada, Tamil and Hindi labels remain readable.

### Certificate of Rescue
- Opens from a collected donation card or a collected tracking row.
- Vintage certificate sheet with double-rule frame, circular seal, donation details and Sharon Rose's signature.
- Unique serial in the form `CERT-2026-FD-1048`.
- **Print certificate** uses a dedicated print stylesheet that prints only the certificate on an A4 landscape page.
- Fully translated along with the rest of the interface.

### General
- Toast notifications for success, information and errors.
- Accessible labels and visible focus styles.
- Keyboard support: `/` focuses search; `Esc` closes overlays.
- Hash navigation (`#dashboard`, `#donations`, etc.).
- Responsive layout for desktop, tablet and mobile.
- No console errors on first load.
- All names, food, NGO and volunteer sample data remain in English; UI chrome is translated.

---

## 6. Technologies Used

- **HTML5** — semantic structure, forms and dialogs.
- **CSS3** — custom properties, grid, flexbox, media queries, animations, paper texture and vintage ornaments.
- **JavaScript (ES6+)** — state, rendering, validation, filters, Geolocation API and event handling.
- **Web Storage API (`localStorage`)** — persistent local data.
- **Browser Geolocation API** — optional nearby search.
- **SVG** — icons, logo and the illustrated local map.
- **No libraries, frameworks, build tools or external services.**

---

## 7. Project Structure

```
FoodBridge/
├── index.html          # Screens, forms, modals and shared markup
├── style.css           # Vintage theme, components and responsive rules
├── script.js           # Data, storage, rendering and interactions
├── index.html.txt      # Same index.html code, ready to copy/paste
├── style.css.txt       # Same style.css code, ready to copy/paste
├── script.js.txt       # Same script.js code, ready to copy/paste
├── README.md           # This documentation
└── HOW-TO-COPY.txt     # Copy/paste and run instructions
```

The application itself needs only `index.html`, `style.css` and `script.js`.

---

## 8. How to Run in VS Code

### Fast way
1. Open VS Code.
2. Choose **File → Open Folder…** and open the `FoodBridge` folder.
3. Right-click `index.html` → **Reveal in File Explorer**.
4. Double-click `index.html` to open it in a browser.

### Recommended way (GPS works better)
1. Open the Extensions view (`Ctrl+Shift+X`).
2. Install **Live Server** by Ritwick Dey.
3. Open the `FoodBridge` folder.
4. Right-click `index.html` → **Open with Live Server**.
5. Allow the location permission when testing **Find Nearby Food**.

### Updating from the text files
1. Open `index.html.txt` in VS Code.
2. Select all (`Ctrl+A`) and copy (`Ctrl+C`).
3. Open `index.html`, select all, paste, and save (`Ctrl+S`).
4. Repeat for `style.css.txt` → `style.css` and `script.js.txt` → `script.js`.
5. Keep all three files in the same folder. Do not add `.txt` to the actual filenames.

---

## 9. How to Use

1. **Dashboard** — review statistics, the rescue ledger, recent donations and quick actions.
2. **Donate Food** — submit a listing. It receives an `FD-####` ID and `Available` status.
3. **Food Donations** — search, filter, edit or delete listings; request food for an NGO. Collected cards carry a certificate button.
4. **NGO Connections** — connect partners, submit requests, approve/reject them, then mark approved pickups collected.
5. **Find Nearby Food** — use GPS or the demo centre, choose radius/category and request the nearest pickup.
6. **Volunteer Management** — register a volunteer or pause/reactivate the crew.
7. **Donation Tracking** — filter the ledger, complete reserved pickups, or open a certificate for a collected record.
8. **Language** — choose English, Telugu, Kannada, Tamil or Hindi from the globe selector in the top bar. The choice is remembered.
9. **Certificate of Rescue** — open a collected donation and choose **Certificate**, then **Print certificate**. Use the browser print dialog to print or save as PDF.

```
Donation: Available → Reserved → Collected
Request:  Pending   → Approved → Collected
                    ↘ Rejected
```

Approving a request reserves the donation. Marking it collected completes both the request and the donation.

---

## 10. localStorage Details

| Key | Contents |
|---|---|
| `foodbridge_donations_v1` | Donations, quantities, timings, pickup details, status and coordinates |
| `foodbridge_requests_v1` | NGO requests and their statuses |
| `foodbridge_volunteers_v1` | Volunteer profiles, roles and active status |
| `foodbridge_connections_v1` | IDs of connected NGO partners |
| `foodbridge_lang_v1` | Chosen interface language (`en`, `te`, `kn`, `ta` or `hi`) |

- Data saves automatically after every add, edit, delete, request, approval, collection, volunteer change or connection change.
- Data survives refreshes and browser restarts on the same browser and device.
- First visit seeds **12 donations, 6 NGOs, 6 volunteers and 5 requests**.
- Data is not shared between browsers, devices or users.
- The interface opens in English unless a language was chosen earlier. Changing the language does not change any stored donation data.

### Reset the demo data
Open DevTools (`F12`) → **Console**:

```js
localStorage.clear();
location.reload();
```

Or delete the five `foodbridge_*` keys in **Application → Local Storage** and refresh. This also returns the interface to English.

---

## 11. Limitations

- **Local only** — no backend or synchronisation between users/devices.
- **No accounts** — the “Sharon Rose” profile is illustrative; there is no authentication.
- **Sample NGOs** — the six partners are demo data, not a live directory.
- **Built-in translations** — the five languages are maintained by hand inside `script.js`; sample names, food names and NGO names intentionally stay in English.
- **Estimated impact** — meals, kilograms and CO₂e are approximate conversions from the stored quantity and unit, intended for demonstration rather than audit.
- **Printing depends on the browser** — use the print dialog's preview; choose landscape orientation if your browser does not apply the page size automatically.
- **Demo geocoding** — donation locations use a built-in Bengaluru lookup with small offsets; the map is a stylised local illustration.
- **GPS depends on the browser** — permission may be denied or inaccurate; the app falls back to the city centre.
- **No image uploads** — category artwork is used instead of photos.
- **No push/email/SMS notifications** — alerts appear only inside the app.
- **No payments, tax receipts or audit workflow.**
- **Clearing browser storage deletes all records permanently.**
- **Food safety remains a human responsibility.**

---

## 12. Community Benefits

- **Less food waste** — surplus food is rescued instead of discarded.
- **Faster coordination** — one shared request-and-pickup flow for donors, NGOs and volunteers.
- **More meals shared** — community kitchens and shelters can find nearby food quickly.
- **Stronger local networks** — NGO connections and volunteer roles build neighbourhood relationships.
- **Dignity and inclusion** — food reaches shared tables through a respectful community process.
- **Awareness** — freshness indicators and food-safety guidance encourage responsible donation.
- **Low barrier to entry** — only a browser is needed; no infrastructure or accounts.

---

## 13. Browser Support

- Microsoft Edge (tested)
- Google Chrome
- Mozilla Firefox
- Safari (modern versions)

Use `http://localhost` (Live Server) or HTTPS for geolocation. Opening `index.html` directly as a `file://` URL may block location access in some browsers.

---

## 14. Acknowledgements

FoodBridge was built as a VTU community project to show how accessible web technology can support local food-rescue efforts. All names, donations, NGOs and volunteers are fictional sample data.
