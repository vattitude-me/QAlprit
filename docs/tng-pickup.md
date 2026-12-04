# TNG: pick up on a new computer

This branch holds the scripts and the instructions. The screenshots, catalogs, copy deck, report and secrets are private, so they never go in git. Move them by hand from the old computer.

## 1. What is in this branch

| Path | What it is |
|---|---|
| `docs/tng-nonprod-catalog-agent.md` | The full run book for an AI agent: rules, setup, every flow, French, business onboarding, the copy report |
| `docs/tng-pickup.md` | This file |
| `scripts/screen_capture.py` | Drives the phone and saves each screen |
| `scripts/tng_mask_screen.sh` | Hides personal details in what the capture script prints |
| `scripts/tng_device_input.py` | Types a dataset value or the newest SMS code on the phone, without printing it |
| `scripts/build_tng_screen_catalog.py`, `_fr.py` | Build the English and French catalogs |
| `scripts/tng_copy_compare/` | Build the copy and coverage report (`rebuild.sh`) and the quick build compare (`compare.py`) |
| `flows/tng-nonprod/`, `specs/tng/`, `datasets/flows/tng-nonprod/` | The recorded QAlprit journeys for the signed-in app |

## 2. What to move by hand

The old computer made one private zip, `tng-private-<date>.zip`. Move it with a USB drive, AirDrop or a private cloud folder. Never put it in git or a public place. It holds:

| In the zip | Put it in | Why |
|---|---|---|
| `results/CopyDeck/` | `results/` in the repo folder | The copy deck the report checks against |
| `results/tng-copy-compare/` (baseline, README, checksums) | `results/` | The frozen build 418, for the quick compare |
| `results/tng-screen-catalog*/`, `results/tng-exploration*/` | `results/` | The current catalogs and screen text. The report reads them |
| `results/tng-capture-gaps*/`, `results/tng-business-onboarding/` | `results/` | Raw captures and their notes |
| `results/tng-copy-and-coverage-report.html` | `results/` | The last report, to compare totals with |
| `claude-memory/` | See step 3 below | Rules Claude learned in past sessions |

You make these yourself on the new computer. Do not copy them from old files:

- `.env` in the repo folder, with your new login. Names only, values from you: `TNG_PIN`, `TNG_PASSWORD`, `TNG_ALIAS_EMAIL`, and for onboarding `TNG_NEW_PHONE`, `TNG_NEW_FIRST_NAME`, `TNG_NEW_LAST_NAME`, `TNG_NEW_DOB`, `TNG_NEW_EMAIL`, `TNG_NEW_ADDRESS`.
- Your new datasets, in `~/Documents/QAlpritWorkspace/datasets/flows/tng-nonprod/` (for example `onboarding.csv`). Or set `TNG_DATASET` to where they are.

## 3. Set up the new computer

```bash
git clone https://github.com/vattitude-me/QAlprit.git && cd QAlprit
git checkout feat/tng-onboarding-catalog
python3 -m venv .venv && .venv/bin/pip install -e . pillow
.venv/bin/qalprit doctor
unzip ~/Downloads/tng-private-<date>.zip -d .
```

Then:

1. Create `.env` (see above). Run `chmod 600 .env`.
2. Plug in the phone, turn on USB debugging and Do Not Disturb, and check it with `adb devices`. Set `TNG_SERIAL` to that serial when you use `tng_device_input.py`.
3. Claude memory (Claude Code only): copy the files in `claude-memory/` to `~/.claude/projects/<repo path with / as ->/memory/`. Example: a repo at `/Users/me/Coding/QAlprit` uses `~/.claude/projects/-Users-me-Coding-QAlprit/memory/`. The same rules are written in the run book, so another agent can skip this.
4. Check the kit: `cd results/tng-copy-compare && shasum -a 256 -c --quiet CHECKSUMS.txt`.
5. Check the report rebuilds: `sh scripts/tng_copy_compare/rebuild.sh`. It should give 256 of 1,095 deck screens run.

## 4. Where we left off (2026-12-04, build 418)

Done:

- English and French catalogs: 20 signed-in flows, personal onboarding up to the failed ID check, and the second pass (8 `gap_` flows).
- English business onboarding up to the ID match.
- Copy report: 256 of 1,095 deck screens run. 139 pass, 21 minor, 96 fail, 212 blocked, 627 not run.

Next, in this order:

1. French business onboarding. Same steps as English, phone in French. Needs the person to reset the app first.
2. Business onboarding after the ID match, then Business Savings Account and TNG Business Debit.
3. Personal onboarding past the ID check, if the new login and details match a real ID.
4. The 180 "No known blocker" screens in the report. Start with the 44 near matches, which may only need a check by eye, then Transactions categories, profile updates and Spaces.
5. Rebuild the report and the team zip. Update `scripts/tng_copy_compare/core.py` and `build.py` for the new flows first (see the run book).

## 5. What runs on its own and what needs you

The agent follows the run book and drives the phone by itself. It stops and asks you to:

- reset the app, log out, or switch the phone language (unless you allow it to use Settings > Languages),
- scan an ID, take a selfie, or photograph a cheque,
- type an SMS or email code (unless you allow it to read SMS codes with `tng_device_input.py`),
- give it new login details or a new phone number when the server has used one before.

Tell the agent at the start: "Read docs/tng-pickup.md and docs/tng-nonprod-catalog-agent.md, then continue with the next step."
