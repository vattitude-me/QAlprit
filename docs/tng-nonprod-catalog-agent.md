# TNG non-prod screen catalog: instructions for an AI agent

Give this file to a coding agent (Claude Code, Antigravity, Copilot CLI or similar) that runs on a computer with an Android phone attached. The agent captures every screen of the Tangerine non-prod Android app, checks the copy against the last catalog, and builds a catalog a person can review in a browser.

A person stays nearby. The agent drives the phone through `screen_capture.py`. The person takes over for anything the agent must not do: logging out, holding a cheque or an ID to the camera, taking a selfie, reading an SMS code.

## What you produce

- `results/tng-screen-catalog/index.html` with `img/`: one screenshot per screen, grouped by flow, each marked happy path or failure path, with a note on any copy problem.
- `results/tng-screen-catalog/concerns.md`: every copy, text and button-label problem, sorted by severity, with the screen ids.
- A zip of that folder named with the app build, for example `tng-screen-catalog-en-build418.zip`.

## Rules you must follow

The phone holds a real non-prod customer session. Breaking these rules can lock the account or lose the session that other tests need.

1. Only touch the app `ca.tangerine.mobile.banking.app.nonProd`. Do not open other apps, the notification shade or the quick settings.
2. Never uninstall, reinstall, clear data, reset the app or log out. Only the person logs out, and only when they say so.
3. Never tap Close Account. Never save a changed email address or phone number, and never submit a valid phone number (it starts a verification code).
4. Never type a wrong passcode or password in settings, and never guess one. Wrong attempts lock the account. You may type the correct current passcode or password from `.env` to reach the next screen (new passcode, new password), then back out without saving.
5. Keep money small: $1.00 or less for any transfer, bill payment or Space transfer that is really sent. Cancel any scheduled payment you create. Archive any Space you create. Put every setting you change back the way it was.
6. Never print, log or write secrets or personal details: passcode, password, codes, email addresses, phone numbers, street addresses, SIN, account holder names. Pass secrets as `${TNG_PIN}`, `${TNG_PASSWORD}` and `${TNG_ALIAS_EMAIL}`, which the script reads from `.env`. Pipe every screen the script prints through `scripts/tng_mask_screen.sh` so emails, long numbers, phone numbers, addresses and password fields never reach your output.
   The password bottom sheet is not marked as a password field, so its UI dump holds the typed password in plain text. Type the password with `--no-snap`, and if a snap was taken with the password in the field, rename its PNG and XML with a `PII_` prefix and leave it out of the catalog.
7. If Android's autofill dialog appears over a password field, it shows the saved email. Dismiss it (`tap --id autofill_dialog_no --no-snap`) before you take any screenshot. If a screenshot already shows personal data, rename it with a `PII_` prefix and leave it out of the catalog. Never delete screenshots.
8. Never guess an element. Read the screen the script prints, and use the text, resource id or content description it shows.
9. Report what you see. A wrong or odd text is a finding, not something to work around. `MP-t-xxxxxxxx` prefixes are intentional dev labels in non-prod and are not findings.
10. If a step needs a person (camera, SMS, logout), stop and ask. If a safety check in your own tool refuses an action, skip that screen, note it as not captured, and do not try again.
11. Do not commit anything under `results/`, `.env` or any screenshot to a public repository. The catalog shows the test customer's details. Keep it private.

## Setup

1. Python 3.10 or newer, then:

   ```bash
   python -m venv .venv
   .venv/bin/pip install qalprit
   .venv/bin/qalprit doctor
   ```

   `qalprit doctor` checks Java, Node, Appium 2 and the Android tools. Fix anything it reports before you start. On a Mac, `adb` lives at `~/Library/Application Support/QAlprit/android-sdk/platform-tools/adb` and is often not on `PATH`. Quote that path in shell commands.

2. The capture script and the catalog builders are not in the PyPI package. Download them from the public repo into a `scripts/` folder. Keep this layout, because the builders read `results/` next to `scripts/`.

   ```bash
   mkdir -p scripts
   for f in screen_capture.py build_tng_screen_catalog.py build_tng_screen_catalog_fr.py tng_mask_screen.sh; do
     curl -fsSL -o scripts/$f https://raw.githubusercontent.com/vattitude-me/QAlprit/main/scripts/$f
   done
   chmod +x scripts/tng_mask_screen.sh
   mkdir -p results/tng-capture results/tng-capture-fr
   ```

3. Create `.env` in the same folder (owner-only, never shared or committed):

   ```
   TNG_PIN=...
   TNG_PASSWORD=...
   TNG_ALIAS_EMAIL=...
   ```

   The person fills in the values. Do not read them back.

4. Connect the phone by USB with USB debugging on, unlock it, and turn on Do Not Disturb so notifications do not cover the app. Check it with `adb devices`. Note the build: `adb shell dumpsys package ca.tangerine.mobile.banking.app.nonProd | grep versionCode`.

5. Move the previous run out of the way first. Never delete it:

   ```bash
   mkdir -p results/archive/<date>_before-build-<N>
   mv results/tng-exploration results/tng-screen-catalog results/tng-capture results/archive/<date>_before-build-<N>/ 2>/dev/null
   ```

## Start the capture session

Run this once, in the background, and leave it running for the whole session:

```bash
.venv/bin/python scripts/screen_capture.py serve --serial <adb serial> \
  --out results/tng-capture --paths-dir results/tng-capture/paths --env-file .env \
  > results/tng-capture/serve.log 2>&1 &
```

Every other command is a client call to that session (`S` below means `.venv/bin/python scripts/screen_capture.py`). Pipe what it prints through the mask, for example `S screen | scripts/tng_mask_screen.sh`:

| Command | What it does |
|---|---|
| `S path <flow>` | Starts the flow folder `results/tng-capture/<flow>/`. Call it before each flow. |
| `S screen` | Prints the current screen, one element per line: `text [resource id] @x,y`. |
| `S tap "Text"`, `S tap --id ID`, `S tap --desc D` | Taps, waits for the screen to settle, saves a screenshot and prints the new screen. |
| `S type --id ID --value 'text'` | Types into a field. Use `'${TNG_PASSWORD}'` style values for secrets. |
| `S keypad --id-template 'ca.tangerine.mobile.banking.app.nonProd:id/keyboard_key_{}' --value '${TNG_PIN}'` | Enters the passcode on the in-app keypad. |
| `S back`, `S swipe up` | Back, or scroll. |
| `S snap 123_name` | Saves the current screen as `123_name.png` and `.xml`. |
| `S do '[{tap: {text: Pay bill}}, {wait: 2}, {snap: 049_paybill}]'` | Several steps in one call. |
| `S stop` | Ends the session. |

Add `--no-snap` to any step whose screen you do not want saved.

### Name every screenshot after its catalog id

The builder looks screens up by name. Name each snap with a three-digit number and a short name that matches the catalog id, for example `S snap 049_paybill` or `S snap 117_bill_over`. Names that are not three digits and an underscore (for example `314a_feedback_form`) get a counter added (`015_314a_feedback_form`), which you then have to rename. Leftover `NNN_tap_MISSING` and `NNN_type_MISSING` files come from failed taps and are not used. A snap of the wrong screen gets a `z_wrong_` name. Never delete either. The current ids are the first item of each entry in `FLOWS` in `scripts/build_tng_screen_catalog.py`. Old ids with two digits (`23_send_retry`) take a leading zero when you snap them (`023_send_retry`).

For a screen that is new in this build, pick an id next to its neighbours with a letter (`312a_feedback_banner`) and add it to `FLOWS` later.

### Tips that save time

- Quote YAML text that holds `?`, `:` or a trailing space: `{tap: {text: "TNG Retail Debit "}}`. Tap by `--id` where you can.
- For text with an apostrophe, use `S tap "I can't find my address"`, not the YAML form.
- `back` with no keyboard open leaves the screen. Check first: `adb shell dumpsys input_method | grep mInputShown`.
- Some fields add to existing text instead of replacing it. Tap the field, send `KEYCODE_MOVE_END` and enough `KEYCODE_DEL` key events, then type.
- When typing by label fails, type by the field's resource id from the printed screen. Ids seen so far: `currency_edit_text`, `goalEdit`, `targetEdit`, `editText`, `phoneNumberEdit`, `editEmailEditText`, `passwordBottomSheetEditText`.
- The address search only reacts to real key events: `adb shell input text <query>`.
- Validation errors on some forms appear only when the field loses focus. Tap the next field before you snap.
- Never swipe down from the top edge. That opens the notification shade with personal notifications. To pull to refresh, swipe from mid-screen: `adb shell input swipe 480 700 480 1800 400`.
- A password prompt opens as a bottom sheet. Dismiss autofill first, then `S type --id passwordBottomSheetEditText --value '${TNG_PASSWORD}'` and `S tap --id passwordBottomSheetSubmitButton`.
- Loading screens ("0.0", "Success", a spinner) are worth keeping under their own name. Then wait and snap the final screen again.
- If the app ends up on the phone's launcher, cold start it: `adb shell am start -n ca.tangerine.mobile.banking.app.nonProd/ca.tangerine.mobile.banking.app.splash.SplashActivity`. That opens the non-prod Debug menu. Change nothing and tap "Apply and continue". It lands on the passcode, still signed in.
- The keyboard can cover a button, and then a tap on it fails. Close the keyboard first (`adb shell input keyevent KEYCODE_BACK` while it is open).
- In Open an account, Back while the search field has focus closes the whole product list. Clear the search with `KEYCODE_DEL` instead.
- Your tool may refuse long `sleep` calls. To wait, poll the screen in an `until` loop with a time limit.
- Before changing the app theme or a notification switch, note its value and put it back. The theme was Système (System), not Light.
- Help and support screens hold a live countdown. If the screen never settles, use `--no-snap`, wait, and `S snap` on its own.

## The flows, in order

Capture each flow in its own `S path <flow>` folder. Within a flow, capture the happy path, then each failure you can trigger safely: empty fields, zero, too long, too many decimals, over the balance, back on a filled form. Stop where the table says.

| # | Flow (`path` name) | Where | Stop before |
|---|---|---|---|
| 1 | Login and home (`login`) | Passcode, one wrong passcode on the login screen only, Home, profile menu, Debug menu after a cold start | Changing anything in the Debug menu |
| 2 | Accounts (`accounts`) | Debit account, a transaction, search with and without results, balances, insights, Savings Account, both account menus, account details, Business FlexiDraft, Edit display name | Saving a new display name, Close Account |
| 3 | Statements (`statements`) | Statements and Documents and each row under it | |
| 4 | Send money (`send_money`) | Move Money, Send money, a saved contact, empty form, filled form, security question, Review, Transfer sent | Sending more than $1.00 |
| 5 | Recipients (`recipients`) | Manage recipients, contact detail, contact menu, Edit payee | Saving or deleting a contact |
| 6 | Autodeposit (`autodeposit`) | Manage Autodeposit, add an email with `${TNG_ALIAS_EMAIL}`, empty and invalid email, Review | Leave the registration as it was |
| 7 | External accounts (`external`) | External accounts | Linking a bank (needs a sign-in at another bank) |
| 8 | Transfer (`transfer`) | Transfer money, debit to savings, $1.00, sent now | |
| 9 | Transfer checks (`transfer_checks`) | $0, over the balance (now and scheduled), 150-character description, three decimals, swap, back on a filled form, frequency, custom frequency, 0 payments | Confirming an over-balance transfer |
| 10 | Scheduled transfer (`sched_transfer`) | Monthly $1.00 transfer, Review, scheduled, View scheduled payments, detail, cancel | Leave it cancelled |
| 11 | Bill payment (`bill_payment`) | Pay bill, add payee search, payee form, empty account number, scam warning, password, $1.00 bill, Review, sent, payee list | |
| 12 | Scheduled bill (`sched_bill`) | Schedule a monthly $1.00 bill, $0, over balance, Review, scheduled list, detail, edit up (refused) and down to $0.50, cancel with password | Leave it cancelled |
| 13 | Cheque deposit (`cheque`) | Deposit cheque, Action required, Edit and Resubmit, details, empty, over $1,000,000, photo tips, camera | Taking photos. That needs the person and a real cheque |
| 14 | Spaces (`spaces`) | Savings Account > Spaces: create "QA Space", errors, automatic transfer, Transfer In $1.00, Transfer Out errors, rename, goal, archive, archived list | Leave the Space archived |
| 15 | Profile settings (`profile`) | User Settings, mobile number errors, email screen, mailing address search and manual form, personal income, login and security, change passcode and password screens, manage devices | Saving anything, or typing a valid phone number |
| 16 | Notifications, theme, privacy (`notifications`) | Notifications and each switch's dialog, low balance errors, app theme, privacy settings, Notification History | Leaving any switch, amount or theme changed |
| 17 | Open an account (`open_account`) | Open Account, product list, search, each product intro | Opening anything |
| 18 | Help (`help`) | How can we help, all topics, a topic, an article, search with and without results, call status | Starting a call |
| 19 | Live chat (`live_chat`) | Support, new conversation, contact options, Send us a message (empty and typed, then back), an archived conversation, start a live chat, attach menu, end chat, Call us chooser, Feedback | Sending a message, making a call, submitting feedback |
| 20 | Cards (`cards`) | Cards tab, then again after about 45 seconds. In non-prod it never loads. | |

An agent's safety check may refuse to type and send a chat message. Then ask the person to send one test message themselves, or mark the sent-chat screens as not captured.

Live chat and phone support are open Monday to Friday, 8 am to 8 pm ET. Outside those hours the chat starts but nobody answers. Note the time if that happens.

### Onboarding, after the person logs out

Onboarding needs a logged-out app, and only the person logs out. When they tell you it is done, capture `path onboarding` with `ob_` names: start, Become a client, the product, phone number (the person types the SMS code on the phone), passcode and password, name, date of birth, addresses, email and email code, tax, ID verification (the person holds the ID and takes the selfie), occupation, income, purpose, legal pages and submit. The ids are the `ob_` entries in `FLOWS`. The phone number must be one the person gives you, and the details must match their ID.

- A privacy consent screen ("Take control of your privacy") comes before Start. The person chooses Accept All or Manage Preferences. Do not tap it for them.
- The server keeps an application per phone number. A number used before skips the name, date of birth, address and email screens. Add an unused `#N` suffix to the number.
- Cancel the Google number picker, Android's saved-password prompt and any account chooser, and give those screenshots a `PII_` name. They show the phone's own number or the person's accounts.
- The person may read the email code in Gmail or the notification shade while the watcher runs. Every screenshot that is not from the TNG app gets a `PII_` name. Check the `package` in each XML.
- Clear a field before typing a value from `.env`. A field that already holds "abc" ends up with "abc" in front of the email, and the code goes nowhere.
- Every ID camera screen shows the licence. Black out the ID frame in the copies that go into the catalog, and give the raw files a `PII_` name. The selfie screens show only a drawn head.
- The ID check compares the scan with the name, date of birth and address typed earlier. With test details it fails ("We couldn't verify you"), and the screens after it can't be reached.

### French

After English, switch the app to French with `adb shell cmd locale set-app-locales ca.tangerine.mobile.banking.app.nonProd --locales fr-CA` (or the person picks Français in `adb shell am start -a android.settings.APP_LOCALE_SETTINGS -d package:ca.tangerine.mobile.banking.app.nonProd`). The app stays signed in. Use `--locales en-CA` to switch back. Capture the same flows into `results/tng-capture-fr/` with the same ids, gather them into `results/tng-exploration-fr/`, and build with `scripts/build_tng_screen_catalog_fr.py`. Check French copy for English text left in, untranslated codes, wrong accents and truncation. Switch the app back to English when done.

When you re-capture for a new build, move the old logged-in files in `results/tng-exploration-fr/` into a `_prev_build/` folder first (keep the `ob_` files and `notes.md`). If a screen cannot be captured again, copy its old file back and say in its note that it comes from the build before.

## Build the catalog

1. Copy the screenshots flat into the builder's source folder, named exactly like the catalog ids (drop the leading zero on old two-digit ids, `023_send_retry` becomes `23_send_retry`). Copy the `.xml` next to each `.png`. Leave out every `PII_*` file and every `*_MISSING` file.

   ```bash
   mkdir -p results/tng-exploration
   ```

2. Check every note in `FLOWS` against the new screens. For each quoted text in a note, search that screen's `.xml`. Update the note when the text changed, say "fixed" when a problem is gone, and add an entry for every new screen. Remove entries you could not capture this run and list them in `NOT_CAPTURED` with the reason. Set `captured=` in `main()` to the date and the app build.

3. Build:

   ```bash
   .venv/bin/python scripts/build_tng_screen_catalog.py
   ```

   It stops and lists any id with no screenshot. A flow with no screenshots at all (onboarding before the logout run) is left out and listed under "Not captured".

4. Write `results/tng-screen-catalog/concerns.md`: new in this build, fixed in this build, still present (High, Medium, Low), not checked in this run. Severity: High for wrong meaning, raw or placeholder text and internal codes. Medium for wrong words and the same thing named differently. Low for capitals, punctuation, spacing and screen reader labels. Put screen ids in brackets after each item.

5. Zip it, without macOS metadata:

   ```bash
   cd results && zip -q -r -X ~/Documents/tng-screen-catalog-en-build<N>.zip tng-screen-catalog
   ```

## When you finish

Tell the person:

- the app build and the number of screens and flows captured;
- what is new, what is fixed and what is still there;
- every screen you could not capture and why;
- every real action you took (amounts sent, payments scheduled and cancelled, Spaces created and archived) and that every setting is back as it was;
- where the zip is.

Then stop the session with `S stop`.
