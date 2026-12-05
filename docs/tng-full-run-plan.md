# TNG: full run plan for a new build

Use this to capture every flow on a new, finalized build, end to end, with each shared page run once.
The steps for each flow are in its replay file (`paths/<flow>.yaml`). Replay with
`screen_capture.py serve --allow-xy`, then `screen_capture.py run <file>`. See `tng-pickup.md` for setup.

## Shared blocks: run once, fully, then the short path everywhere else

Many deck screens repeat in several decks. The copy report counts a deck screen as covered when a screen with the same copy was run in another flow (shown as "Reused"). So run each block below once with all its error cases. After that, other flows go straight through it.

| Block | Where it repeats | Full run (once) | Short path elsewhere |
|---|---|---|---|
| Unlock with passcode | Every signed-in flow, after camera permission, after app restart | Wrong passcode once, Reset passcode screen (do not reset) | Correct passcode |
| Phone number and SMS code | Personal and business onboarding, phone change | Empty, invalid, wrong code, expired code | Test phone with a new `#hhmmss` suffix, default code |
| Create passcode and password | Personal and business onboarding, forgot password | Weak, mismatch, the strong passcode help page | Values from `.env` |
| Name, date of birth | Personal and business onboarding | Empty, under 16 | Test ID row |
| Address lookup and manual address | Mailing, home, employer, business address, profile | No results, manual entry empty, bad postal code, Edit on confirm | Search, tap result, Continue, Confirm |
| Email and email code | Onboarding, profile | Invalid email, wrong code, Resend | Email from `.env`, the person gives the code |
| Tax and SIN, foreign tax | Personal and business onboarding, open another account | No, invalid SIN, add country with TIN errors, Edit and Delete | Yes, test SIN, No |
| ID check (scan, selfie, video) | Personal, business, Quebec | Every feedback and error message, camera denied, picker empty, "I don't have any of these". Run a background `snap` loop | The person scans once |
| Income and occupation | Personal and business onboarding, profile | No results, employer empty, invalid phone | Occupation, employer, address, phone |
| Legal documents | Personal, business, open another account, FlexiDraft | Open each document once, Submit unticked | Tick, Submit |
| Autodeposit email | Onboarding, Autodeposit settings | Invalid email, different email | The Tangerine email |
| Password sheet | Show PIN, unblock, cancel e-Transfer, bill payment | Wrong password once (never twice in a row) | Password from `.env` |

## Order for a full build

Phase A runs signed in on the test user's phone. Phase B needs a fresh app, which only the person resets. Phase C repeats in French.

### Phase A: signed in (no reset)

| # | Flow | Replay file (latest) | Leaves the account |
|---|---|---|---|
| 1 | Login and home | `tng-capture-420/paths/login.yaml` | unchanged |
| 2 | Accounts, transactions, categories, types | `tx`, `tx_categories`, `tx_types` | category restored |
| 3 | Statements and documents | `tng-capture-gaps/paths/gap_statements.yaml` | unchanged |
| 4 | Spending insights | `gap_insights` | unchanged |
| 5 | Send money, scheduled e-Transfer | `etransfer_sched` | scheduled then cancelled |
| 6 | Recipients | `payees2` | nothing saved |
| 7 | Autodeposit | `autodeposit2` | unchanged |
| 8 | Transfers between own accounts, checks, scheduled | QAlprit journeys in `specs/tng/` | $1 moves, cancelled |
| 9 | Bill payment and scheduled bill | `specs/tng/TNG-bill-pay.md`, `TNG-scheduled-bill-payment.md` | cancelled |
| 10 | External accounts (Plaid) and external transfer | `plaid`, `plaid_manage`, `ext_transfer` | linked, $1 in and out |
| 11 | Spaces, round up, automatic transfer, archive | `spaces2`, `spaces2b`, `gap_spaces` | test Space archived |
| 12 | Cards: details, PIN, controls, lock, lost or stolen | `cards`, `cards_pin`, `cards_more`, `cards_lock` | unlocked, controls on |
| 13 | Business FlexiDraft: apply, offer, activate, manage | `overdraft`, `overdraft_submit`, `overdraft_manage` | active (ask before cancelling) |
| 14 | Open another account (stop before Submit) | `gap_open_account` | nothing opened |
| 15 | Profile and settings, login and security | `settings2`, `pw_reset`, `gap_profile` | nothing saved |
| 16 | Help, support, chat, feedback | `help2`, `gap_help` | nothing sent |
| 17 | Notifications, theme, privacy | `gap_move_money` and the 418 catalog notes | unchanged |

### Phase B: onboarding (person resets the app before each)

| # | Flow | Replay file | Person needed for |
|---|---|---|---|
| 18 | Personal, selfie ID check, all errors | `tng-onboarding-420/paths/onboarding_en.yaml` | email code, ID scan, selfie |
| 19 | Personal, Quebec video ID check | `onboarding_qc_video2` | email code, ID scan, video |
| 20 | After approval: details confirmed, marketing consent, order card | open the app after the admin approves 19 | approval in the admin portal |
| 21 | Cancelled application and Apply Again | `onboarding_en_outcome` | cancel in the admin portal |
| 22 | Business, unregistered | `business_en` | email code, ID, selfie, document photo |
| 23 | Business, registered, then Business Savings Account | not recorded yet | the same, plus a business number |

### Phase C: French

Switch the phone to French (Settings > Languages, French on top), repeat Phase A flows 1 to 17 and Phase B flows 18 and 22, then move English back on top.

## Still to record

- Registered business onboarding, business screens after approval.
- Card states (cancelled, replaced, frozen) and mobile wallet.
- FlexiDraft in use (balance below $0) and Cancel FlexiDraft.
- Onboarding document upload and name, date of birth or address mismatch (needs a flagged application).
- The 418 path files with raw `adb` steps (see `tng-capture-420/FLOWS.md`) need those steps added before a full replay.
