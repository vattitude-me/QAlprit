"""Build the Tangerine non-prod screen catalog: one screenshot of every screen,
grouped by flow, marked happy path or failure path.

Usage:
    .venv/bin/python scripts/build_tng_screen_catalog.py [DEST]

Reads screenshots from results/tng-exploration/ and writes DEST (default
results/tng-screen-catalog/) with index.html and img/. The originals are copied,
never moved. Open index.html in any browser. It needs no server or network.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "results" / "tng-exploration"

H, F = "happy", "failure"

# (flow title, intro, [(screenshot stem, kind, screen name, note)])
FLOWS: list[tuple[str, str, list[tuple[str, str, str, str]]]] = [
    ("Login and home", "Unlock with the 4-digit passcode and land on Home.", [
        ("01_launch", H, "Passcode", ""),
        ("02_after_pin", F, "Wrong passcode", "Shows \"Incorrect passcode. Try again.\""),
        ("302_home", H, "Home", "Account name \"TNG Retail Debit \" has a trailing space."),
        ("324_profile_menu", H, "Profile menu", ""),
        ("11_debugmenu", H, "Debug menu (non-prod only)", ""),
    ]),
    ("Accounts and transactions", "Account detail, balances, insights, transactions and search.", [
        ("335_debit", H, "TNG Retail Debit transactions", "Category \"Payments \" has a trailing space. The MP-t- prefix is gone."),
        ("04_debit_details", H, "Declined transaction in the feed", ""),
        ("336_txn_detail", H, "Transaction detail", "Time reads \"Friday, November 27. 10:36\" with a full stop."),
        ("337_txn_search", H, "Transaction search", ""),
        ("339_txn_search_match", H, "Search with results", ""),
        ("338_txn_search_nomatch", F, "Search with no results", "\"No results found.\" then \"Transactions loaded since Nov 24\" and Load more."),
        ("06_balance", H, "Balances", ""),
        ("08_insights", H, "Spending insights", ""),
        ("140_savings_detail", H, "Savings Account detail", ""),
        ("05_overflow", H, "Account menu (debit)", "\"Business FlexiDraft\" offered on a personal account. Title case items."),
        ("175_account_menu", H, "Account menu (savings)", "Close Account is never tapped."),
        ("09_ov_441", H, "Account details", "Menu says \"Account Details and Direct Deposit\", screen says \"Account details\"."),
        ("09_ov_549", F, "Business FlexiDraft not eligible", "Title has no full stop."),
        ("09_ov_657", H, "Edit display name", ""),
    ]),
    ("Statements and documents", "Account menu > Statements & Documents.", [
        ("340_statements", H, "Statements and Documents", "Menu reads \"Statements & Documents\"."),
        ("341_statement_history", H, "Statement history", ""),
        ("342_legal_docs", H, "Legal documents", ""),
        ("343_interest_rates", H, "Interest rates", ""),
        ("344_app_licences", H, "Licences", "Row reads \"App licences\", screen title \"Licences\". Several notices read \"Copyright © 20xx\"."),
    ]),
    ("Send money (Interac e-Transfer)", "Move Money > Send money to a saved contact.", [
        ("312_move_money", H, "Move money", "Tab \"Move Money\" vs title \"Move money\". No Request money option."),
        ("312a_feedback_banner", F, "Survey banner", "\"Got 2 minutes? We'd love your feedback.\" covers the Move money title. Screen readers do not see it."),
        ("21_send", H, "Choose a contact", ""),
        ("26_send_amount", H, "Send form", ""),
        ("27_send_empty", F, "Empty send form", "\"Please enter amount\" and \"Enter a valid Description.\""),
        ("28_send_filled", H, "Send form filled", ""),
        ("29_send_review", H, "Security question", ""),
        ("30_send_confirm", H, "Review", "Label \"Personal message\" vs form \"Description\". \"Send Transfer\" in title case."),
        ("31_send_done", H, "Transfer sent", "\"SHARE\" in capitals. The \"COPY_PENDING\" placeholder is fixed."),
    ]),
    ("Recipients", "Move Money > Manage recipients.", [
        ("65_recipients", H, "Manage recipients", "Screen titled \"Send Money\"."),
        ("66_recipient_detail", H, "Contact detail", "Back button is announced as \"Got It\"."),
        ("67_recipient_menu", H, "Contact menu", "\"Edit Payee\" vs \"Delete payee\"."),
        ("68_edit_payee", H, "Edit payee", "Helper text repeats on the name fields."),
    ]),
    ("Autodeposit", "Move Money > Manage Autodeposit, register an email.", [
        ("71_autodeposit", H, "Manage Autodeposit", ""),
        ("72_alias_add", H, "Choose a method", ""),
        ("73_alias_email", H, "Email address", ""),
        ("74_alias_empty", F, "Empty email", "\"Please provide a valid email address.\""),
        ("75_alias_invalid", F, "Invalid email", "\"Please provide a valid email address.\""),
        ("76_alias_filled", H, "Valid email", ""),
        ("77_alias_next", H, "Review", ""),
        ("79_alias_list", H, "Registration listed", ""),
        ("80_alias_menu", H, "Remove option", ""),
    ]),
    ("External accounts", "Move Money > External accounts. Linking needs a third-party bank login, so it stops here.", [
        ("81_external", F, "No linked accounts", "Empty state title has no full stop. \"Link Account\" in title case."),
    ]),
    ("Transfer between own accounts", "Move Money > Transfer money, debit to savings, sent now.", [
        ("41_transfer_empty", F, "Review with no account", "Nothing happens and no message shows."),
        ("42_transfer_pick", H, "Choose the account", ""),
        ("43_transfer_form", H, "Transfer form", ""),
        ("44_transfer_noamt", F, "Empty amount and description", "\"Please enter amount\", \"Please enter payment reference\"."),
        ("45_transfer_filled", H, "Form filled", ""),
        ("46_transfer_review", H, "Review", "\"To\" shows the holder name, not \"Savings Account\"."),
        ("47_transfer_sent", H, "Transfer sent", ""),
    ]),
    ("Transfer checks and limits", "Errors and limits on the transfer form, without sending.", [
        ("92_amount_zero", F, "Amount $0", "Says \"Please enter amount\" though 0 was entered."),
        ("96_over_review_now", F, "Over the available balance", "\"Amount is higher than your available balance.\""),
        ("95_over_review", F, "Scheduled over balance reaches Review", "$10,004 from a $44 account, no warning."),
        ("97_desc_150", F, "Description over 140 characters", "Capped at 140."),
        ("98_decimals", F, "Three decimals", "Capped at 2 decimals."),
        ("99_swapped", H, "Swap accounts", ""),
        ("100_back_filled", F, "Back on a filled form", "Form is discarded with no confirmation."),
        ("85_schedule_on", H, "Schedule on", ""),
        ("86_frequency", H, "Frequency options", "No title and no Cancel."),
        ("87_monthly", H, "Monthly chosen", ""),
        ("88_ending", H, "Custom frequency", "Screen opened from \"Ending\" is titled \"Frequency\"."),
        ("89_custom_plural", F, "After 3 payments", "Still reads \"After 1 payment\" next to the 3 payments field."),
        ("90_zero_payments", F, "0 payments", "Done does nothing, no message."),
        ("91_custom_set", H, "Custom frequency set", ""),
    ]),
    ("Scheduled transfer", "Set up a monthly transfer, find it, cancel it.", [
        ("101_sched_form", H, "Scheduled form", ""),
        ("103_sched_review", H, "Review", "Button \"Confirm transfer\" vs \"Send transfer\" when sent now."),
        ("104_sched_done", H, "Processing", ""),
        ("105_sched_done", H, "Transfer scheduled", ""),
        ("106_sched_list", H, "Choose the account", "\"Select an account\" shows twice."),
        ("107_sched_debit", H, "Scheduled payments list", "Date \"December 2, 2026\" vs \"02 December 2026\" on the form."),
        ("108_sched_detail", H, "Scheduled transfer detail", "\"Reference\" vs \"Description\". \"Past payments\" vs \"Past transfers\"."),
        ("109_cancel_dialog", H, "Things to know before you cancel", "\"Cancel Transfer\" in title case."),
        ("110_cancelled", H, "Cancelled", "\"Got It\" in title case."),
        ("111_sched_after", F, "Empty scheduled list", "Heading and body text are swapped."),
    ]),
    ("Bill payment", "Move Money > Pay bill, add Questrade as a payee, pay $1.", [
        ("49_paybill", H, "Pay bill", "The old \"Something went wrong\" screen did not appear this time."),
        ("51_add_payee", H, "Add payee search", ""),
        ("52_payee_search", H, "Search \"Rogers\"", ""),
        ("53_payee_questrade", H, "Search \"Questrade\"", ""),
        ("54_payee_form", H, "Payee form", "Title \"Add payee\" vs button \"Add bill payee\"."),
        ("55_payee_empty", F, "Empty account number", "Shows \"Invalid display name.\" under Account number."),
        ("56_payee_continue", F, "Scam warning", "Phone number shows as \"1?866?580?6249\". Title is cut off."),
        ("57_payee_loading", F, "Loading", "Shows \"0.0\" while it loads."),
        ("58_payee_auth", H, "Enter your password", ""),
        ("59_payee_added", H, "Bill payment form", "Titled \"Send money\" instead of \"Pay bill\"."),
        ("60_bill_noamt", F, "Empty amount", "\"Please enter amount\"."),
        ("61_bill_review", H, "Review", "Button \"Send Transfer\" on a bill payment."),
        ("62_bill_sent", H, "Success", ""),
        ("63_bill_done", H, "Payment sent", ""),
        ("64_paybill_list", H, "Payee list", ""),
    ]),
    ("Scheduled bill payment", "Schedule a monthly bill, edit it, cancel it.", [
        ("115_bill_sched", H, "Schedule payment on", ""),
        ("116_bill_zero", F, "Amount $0", "\"Please enter amount\"."),
        ("117_bill_over", F, "Scheduled over balance reaches Review", "$100 from a $41 account goes straight to Review with no warning. The old build stopped on the form."),
        ("118_bill_sched_form", H, "Scheduled form", ""),
        ("119_bill_sched_review", H, "Review", "Button \"Schedule\"."),
        ("120_bill_sched_success", H, "Success", "Interim screen before the confirmation."),
        ("120_bill_sched_done", H, "Payment scheduled", "No MP-t- prefix now. An edit still ends on a generic \"Success\" (131)."),
        ("121_sched_pick_account", H, "Choose the account", "New in this build. Scheduled payments now opens with \"Select an account\"."),
        ("122_sched_bill_list", F, "Scheduled list A-Z", "Header \"Account transfer\" above a bill payment."),
        ("123_sched_by_type", H, "Scheduled list by type", ""),
        ("124_bill_sched_detail", H, "Scheduled payment detail", "\"EDIT\" in capitals. \"Next transfer\" on a bill."),
        ("125_bill_sched_edit", H, "Edit", "Titled \"Send money\"."),
        ("126_bill_edit_review", H, "Edit review at $2", ""),
        ("127_bill_edit_done", F, "Increase refused", "Fails after Review, not on the form."),
        ("128_after_gotit", F, "Stays on Review", ""),
        ("129_bill_edit_half", H, "Decrease to $0.50", ""),
        ("130_bill_edit_half_review", H, "Review at $0.50", ""),
        ("131_bill_edit_success", H, "Success", "Generic \"Success\" heading."),
        ("132_after_edit_done", H, "Detail after edit", ""),
        ("133_bill_cancel_things", H, "Cancel scheduled payment", "Different wording from the transfer cancel screen."),
        ("136_after_autofill", H, "Password needed to cancel", "Cancelling a transfer does not ask for it."),
        ("137_bill_cancelled", H, "Payment cancelled", ""),
        ("138_bill_list_after_cancel", H, "List empty again", ""),
    ]),
    ("Cheque deposit", "Move Money > Deposit cheque. No real cheque was used and no photos were taken this run.", [
        ("313_cheque_hub", H, "Deposit cheque", "Button \"Deposit Cheque\" vs title \"Deposit cheque\"."),
        ("314_cheque_action_required", F, "Deposit needs action", "\"Your cheque photos were invalid. \" has a trailing space. The MP-t- prefix is gone."),
        ("315_cheque_form", H, "Before depositing", ""),
        ("316_cheque_step2", H, "Cheque details", ""),
        ("317_cheque_empty", F, "Empty details", "\"Amount must be higher than zero.\" and \"This information is required.\""),
        ("319_cheque_large_form", F, "$1,000,001 typed", ""),
        ("318_cheque_large", F, "Over $1,000,000", "\"You need to mail this cheque to us\". \"Mailing Instructions\" in title case."),
        ("320_cheque_filled", H, "Details filled", ""),
        ("321_cheque_take_photos", H, "Photo tips", ""),
        ("322_cheque_camera", F, "Camera, front of cheque", "The angle indicator exposes \"100.0\" as text."),
        ("422_cheque_resubmit", F, "Resubmit rejected", "\"There's an unknown problem with the image.\" Try Again or Cancel."),
        ("423_cheque_retry", H, "Photo tips on retry", ""),
        ("430_cheque_after_cancel", H, "After Cancel", "Deposit still shows Action required."),
    ]),
    ("Spaces", "Savings Account > Spaces: create, move money, rename, goal, archive.", [
        ("141_spaces", H, "Spaces empty state", ""),
        ("142_create_space", H, "New Space", ""),
        ("143_space_empty", F, "Empty name", "\"Shouldn't be empty\"."),
        ("144_space_long", F, "Long name", "Capped at 30 characters with no counter. Old error stays."),
        ("145_space_goal0", F, "Goal $0 accepted", "No message, Space has no goal."),
        ("146_space_auto_on", H, "Automatic transfer", ""),
        ("147_space_auto_empty", F, "Empty automatic amount", "\"Please enter an amount to transfer\"."),
        ("148_space_repeats", H, "Repeats picker", "Confirm button \"Got It\"."),
        ("149_space_until", H, "Until options", ""),
        ("151_space_loading", F, "Loading", "Shows \"0.0\" while the new Space loads."),
        ("151_space_next", H, "New Space", "No review or confirmation."),
        ("152_space_out_empty", H, "Transfer Out", ""),
        ("153_space_out_noamt", F, "Transfer Out empty", "\"Shouldn't be empty\"."),
        ("154_space_out_over", F, "Transfer Out over balance", "\"Not enough funds\"."),
        ("156_space_in", H, "Transfer In", ""),
        ("157_space_in_zero", F, "Transfer In $0", "Says \"Shouldn't be empty\" though 0 is entered."),
        ("158_space_in_done", H, "After Transfer In", "Source shows \"Current (CAD)\", not \"Savings Account\"."),
        ("159_manage_space", H, "Manage Space", ""),
        ("160_rename", H, "Rename Space", ""),
        ("161_rename_empty", F, "Empty rename", "\"Please enter a name for your Space\"."),
        ("162_renamed", F, "Rename saved", "A dialog with only \"Got It\" and no message."),
        ("163_renamed", H, "Renamed", ""),
        ("164_goal", H, "Savings goal", ""),
        ("165_goal_on", H, "Goal on", ""),
        ("166_goal_empty", F, "Empty goal", "\"Please enter a target amount\"."),
        ("167_goal_saved", H, "Goal saved", ""),
        ("168_space_with_goal", F, "Space with goal", "The header's screen reader label still has the old name. Goal progress shows \"1.0\" as text."),
        ("169_archive", H, "Archive Space", ""),
        ("171_archived", H, "After archive", ""),
        ("172_archived_list", H, "Archived Spaces", ""),
        ("173_archived_detail", H, "Archived Space", "An older archived Space from November 26. Money out shows \"$1.00\" with no minus sign."),
    ]),
    ("Profile settings", "Profile menu > User Settings. No change is saved.", [
        ("179_user_settings", H, "User Settings", ""),
        ("180_user_settings2", H, "User Settings, middle", ""),
        ("181_user_settings3", H, "User Settings, bottom", ""),
        ("182_mobile", H, "Mobile number", "Country code \"+ 1\" has a stray space."),
        ("183_mobile_empty", F, "Empty mobile number", "\"This information is required.\""),
        ("184_mobile_invalid", F, "Invalid mobile number", "\"Invalid phone number.\""),
        ("186_email", H, "Email address", ""),
        ("196_mailing_address", H, "Mailing address search", ""),
        ("197_mailing_continue_empty", F, "Empty Continue", "Does nothing."),
        ("198_mailing_search_nomatch", F, "Search \"zqz\"", ""),
        ("200_manual_address", H, "Manual address form", "\"Unit number\" not marked optional."),
        ("201_manual_empty", F, "Empty manual form", "Continue disabled with no hint."),
        ("202_postal_invalid", F, "Invalid postal code", "\"Please enter a valid postal code (e.g. A1A 1A1).\" The old \"Required field\" on Province is gone."),
        ("203_income_error", F, "Something went wrong", "\"We couldn't complete that step.\" Personal income loaded on the third try."),
        ("204_income", F, "Personal income", "Four rows show only \"MP-t-...\" codes with no label. \"NOT REQUIRED\" is gone."),
        ("205_login_security", H, "Login and security", "\"Biometric Authentication\" in title case."),
        ("206_change_passcode", H, "Change passcode", "No attempts were typed."),
        ("208_change_password", H, "Change password", ""),
        ("211_manage_devices", H, "Manage devices", "Titled \"Security check\"."),
        ("212_what_devices", H, "What are connected devices", ""),
    ]),
    ("Notifications, theme and privacy", "Profile menu > User Settings and Notifications. Every setting was put back.", [
        ("214_notifications", H, "Notifications", "Low balance description repeats the Mobile wallet text."),
        ("215_low_balance", H, "Low balance warning", "Label \"max. $100,000\"."),
        ("216_low_over", F, "Over $100,000", ""),
        ("217_low_over_save", F, "Save over the maximum", ""),
        ("219_low_empty_save", F, "Empty amount", "\"Set an amount above $0\"."),
        ("221_low_verify", H, "Restored to 10.00", ""),
        ("222_sched_off", F, "Turn off Scheduled payments", "Dialog uses the FlexiDraft text. \"Turn Off\" in title case."),
        ("224_flexi_dialog", H, "Turn off FlexiDraft", "Same text as the Scheduled payments dialog."),
        ("225_wallet_tap", F, "Mobile wallet off", "Turns off without asking."),
        ("227_notif_restored", H, "All switches on again", ""),
        ("228_app_theme", H, "App theme", ""),
        ("229_theme_dark", H, "Dark theme", ""),
        ("230_theme_light", H, "Light theme", ""),
        ("231_privacy", H, "Privacy settings", "\"Confirm Choices\", \"Reject Optional Items\" in title case."),
        ("232_privacy_bottom", H, "Privacy settings, bottom", ""),
        ("235_inbox", H, "Notification History", "Amounts show as both \"CA$1.00\" and \"$1.00\"."),
    ]),
    ("Open an account", "Home > Open Account. Stops before opening anything.", [
        ("306_open_account", H, "New Account", ""),
        ("307_open_personal", H, "Personal products", ""),
        ("309_open_search_sav", H, "Search \"Sav\"", ""),
        ("308_open_search_nomatch", F, "Search with no results", "\"No results found\" with no full stop."),
        ("310_open_savings_intro", F, "Savings Account greyed out", "Cannot be tapped and no reason is shown."),
        ("311_open_spending", H, "Spending Account intro", ""),
    ]),
    ("Help and support", "Profile menu > Help and Support.", [
        ("325_help", F, "How can we help?", "A progress bar exposes a number such as \"1331.0\" as text. Same on 401, 402, 404 and 413."),
        ("326_help_topics", H, "All help topics", "Topics cover Spaces only."),
        ("327_help_topic", H, "Help topic", ""),
        ("328_help_article", H, "Help article", ""),
        ("331_help_search_results", H, "Search \"transfer\"", ""),
        ("330_help_search_nomatch", F, "Search with no results", ""),
        ("334_call_status", H, "Call status", ""),
    ]),
    ("Live chat and contact", "Support > + > Contact us. One test chat was started and ended. No message was sent, no call was made and no feedback was submitted.", [
        ("400_support", H, "Support", ""),
        ("401_chat_new", H, "New conversation", ""),
        ("402_contact_options", H, "Contact options", ""),
        ("403_send_message", H, "New message", "Subject is empty now. The old subject no longer carries over."),
        ("403b_message_draft", H, "Draft typed", "Send stays disabled with no message until the body is filled."),
        ("404_message_left_no_warning", F, "Leave a draft", "Back goes straight to Support with no warning."),
        ("405_conversation_detail", F, "Archived conversation", "Bot messages in reverse order. The top timestamp is clipped under the header."),
        ("406_chat_started", F, "Live chat started", "Consent message shows raw <a href> HTML, and the link points to a business PDF."),
        ("409_chat_wait", F, "Waiting for an agent", "Nobody joined. The chat was started after 8 pm ET, outside the posted hours, with no notice."),
        ("410_chat_attach", H, "Attach a file", "\"Take Photo\", \"Choose Photo\", \"Choose File\" in title case."),
        ("411_chat_close", H, "End the chat?", ""),
        ("412_chat_ended", H, "Chat ended", ""),
        ("413_support_after_chat", H, "Back on Support", ""),
        ("414_call_us", H, "Call us", "System chooser. No call was made."),
        ("415_feedback", F, "Feedback", "\"We're listening\" with no full stop."),
    ]),
    ("Cards", "Cards tab.", [
        ("305_cards_wait", F, "Cards never loads", "Spinner still showing after 40 seconds."),
    ]),
    ("Onboarding (new customer)", "A logged-out app, then Become a client > Savings Account as a new applicant, up to the ID check. The tester typed the SMS and email codes, held the ID and took the selfie. The ID check failed twice, so the screens after it were not reached. The ID itself is blacked out in the camera screens.", [
        ("ob_002_debug_security", H, "Debug menu", "Dev only. Business Waitlist switched on, then off."),
        ("ob_003a_privacy_consent", F, "Privacy consent", "New in build 418. Says the app \"does not use third-party tracking technologies for advertising\", but the Targeting option on the next screen describes advertising partners that track. \"Accept All\" and \"Manage Preferences\" in title case."),
        ("ob_004_manage_preferences", F, "Manage your preferences", "Titled \"Privacy settings\" here and \"Privacy Settings\" on the consent screen. \"Confirm Choices\" and \"Reject Optional Items\" in title case."),
        ("ob_006_confirm_choices", F, "Targeting option", "Uses \"do not\" where the rest of the app uses \"don't\". \"web-traffic\" is hyphenated."),
        ("ob_007_start_screen", F, "Start", "The only text is \"Our Bank\", not Tangerine."),
        ("ob_008_start", F, "Welcome", "\"Welcome to Forward Banking\", not Tangerine."),
        ("ob_009_become_a_client", F, "Loading", "A blank screen with only a Back button while the account list loads."),
        ("ob_010_choose_account", F, "Choose an account", "Business products are offered to a new personal applicant. \"TNG Retail Debit \" has a trailing space."),
        ("ob_012_swipe_up", F, "Savings Account", "Raw code \"EN_ERR_EA_2547\" shows on the page. The rate reads \"3% \" with a trailing space. \"Add Account\" in title case."),
        ("ob_013_see_info", F, "Interest rates", "\"3% \" and \"0% \" have trailing spaces."),
        ("ob_014_add_account", F, "Sign up", "\"By tapping 'Sign Up'\" uses straight single quotes. Other screens use curly quotes."),
        ("ob_015_sign_up", H, "Mobile number", ""),
        ("ob_016_continue", F, "Empty number", "\"This information is required.\""),
        ("ob_018_type_phone_number", F, "Number typed", "The required error stays after a number is typed. The country code reads \"+ 1\" with a space."),
        ("ob_021_continue", F, "Empty code", "\"You need to enter 6 digits\" with no full stop. The #N suffix shows as \"ext.\" in the number."),
        ("ob_022_after_code", H, "Notifications", "Not Now was chosen."),
        ("ob_028_not_now", F, "Log in choice", "Says \"the Tangerine app\". The welcome screen said Forward Banking."),
        ("ob_029_passcode_only", H, "Create passcode", ""),
        ("ob_030_how_to_choose_a_strong_passcode", F, "Passcode tips", "Titled for \"PIN, passcode and password\". \"3-4 words\" uses a hyphen for the range."),
        ("ob_034_after_keypad", F, "Weak passcode", "\"Choose a more secure passcode.\""),
        ("ob_035_after_keypad", H, "Re-enter passcode", ""),
        ("ob_037_cancel", F, "Create password", "The link on a password screen says \"How to choose a strong passcode\"."),
        ("ob_039_weak_password_enter", F, "Weak password", "The rule text turns into the error. No separate message."),
        ("ob_041_reenter_password", H, "Re-enter password", ""),
        ("ob_043_continue", F, "Password mismatch", "\"Your password doesn't match. Try again.\""),
        ("ob_045_continue", F, "Legal name", "The top bar says \"Check your details\", the same title as the summary screen later."),
        ("ob_046_continue", F, "Empty name", "No message on the empty fields."),
        ("ob_052_name_typed", H, "Name typed", ""),
        ("ob_053_continue", H, "Date of birth", ""),
        ("ob_054_continue", F, "Empty date", "\"Invalid day\" only. Nothing on month or year."),
        ("ob_055_continue", F, "31 February", "\"Please check the date you've entered\" with no full stop."),
        ("ob_057_continue", F, "Empty month", "\"Invalid month\", no full stop."),
        ("ob_059_continue", H, "Mailing address", ""),
        ("ob_060_continue", F, "No address", "Continue does nothing and shows no message."),
        ("ob_061_add_address", H, "Address search", ""),
        ("ob_063_address_results", F, "Search results", "\"- 264 Addresses\" with a hyphen and a capital A."),
        ("ob_065_continue", F, "Confirm mailing address", "Button says \"Confirm\"."),
        ("ob_066_confirm", H, "Home address", ""),
        ("ob_068_continue", H, "Confirm home address", ""),
        ("ob_069_confirm", H, "Email", ""),
        ("ob_070_continue", F, "No email", "No message. Continue looks disabled."),
        ("ob_071_continue", F, "Invalid email", "\"abc\" gets no message."),
        ("ob_072_continue", F, "Check your details", "Date of birth shows as YYYY-MM-DD, not the way it was typed. The email here has a test typo, fixed on the verify screen."),
        ("ob_075_after_confirm", F, "Details not saved", "New in build 418: \"We couldn't save your details.\" after Confirm. \"Call Us\" and \"Try Again\" in title case. Try Again worked."),
        ("ob_078_continue", F, "Empty email code", "Continue with no code shows no message."),
        ("ob_107_edit_email_address", H, "Update email", ""),
        ("ob_109_save", F, "Saving email", "\"0.0\" is the only text while it saves."),
        ("ob_110_after_save", H, "Verify email", "\"Open Email App\" in title case."),
        ("ob_120_continue", H, "Tax in Canada", ""),
        ("ob_121_continue", F, "No tax answer", "Continue shows no message."),
        ("ob_123_continue", H, "SIN now?", ""),
        ("ob_125_continue", H, "Enter SIN", ""),
        ("ob_126_continue", F, "Empty SIN", "Continue shows no message. No SIN was entered. Back, then No."),
        ("ob_129_continue", H, "Tax in another country", ""),
        ("ob_131_continue", H, "Processing", ""),
        ("ob_132_after_tax", F, "ID verification", "Screen readers read each step twice."),
        ("ob_133_continue", H, "Select your ID", ""),
        ("ob_134_id_picker", F, "ID types", "The picker opens only when tapped near its right edge."),
        ("ob_135_driver_s_licence", H, "Driver's licence chosen", ""),
        ("ob_136_continue", F, "Camera permission", "Android names the app \"Tangerine Business\" in a personal application."),
        ("ob_137_while_using_the_app", H, "Get ready: ID photo", ""),
        ("ob_138_continue", H, "ID camera", ""),
        ("ob_139_action_bar_root", H, "Not aligned", ""),
        ("ob_140_action_bar_root", H, "Review your photo", ""),
        ("ob_141_continue", F, "Analyzing", "US spelling \"Analyzing\". The app uses Canadian spelling elsewhere (licence, Centre)."),
        ("ob_142_action_bar_root", F, "Manual capture", "\"1. Place ID in frame\" and \"2. Press button\" have no full stops."),
        ("ob_145_action_bar_root", H, "Back of ID", ""),
        ("ob_149_action_bar_root", F, "Common issues", "\"Take Photo Manually\" and \"Try Again\" in title case."),
        ("ob_152_take_photo_manually", H, "Manual capture, back", ""),
        ("ob_167_action_bar_root", F, "Get ready: selfie", "Screen readers read each tip twice. \"Remove your glasses and hat\" here, \"remove any glasses and hats\" on the next screen."),
        ("ob_168_action_bar_root", F, "Take a selfie", "\"...remove any glasses and hats\" has no full stop."),
        ("ob_169_take_selfie", H, "Processing", ""),
        ("ob_171_could_not_verify", F, "Not verified", "\"We couldn't verify you\" gives no reason or next step besides Select ID."),
        ("ob_185_action_bar_root", F, "Blur present", "Third try. \"Blur present\" reads like a system label. The hint has no full stop. \"4 attempts remaining\"."),
    ]),
    ("Gap run: statements", "Screens the first catalog missed. Captured 2026-12-03.", [
        ("500_monthly_statements", H, "Monthly statements", ""),
        ("501_statement_custom_range", H, "Statement custom range", ""),
        ("502_statement_from_date", H, "Statement from date", ""),
        ("503_statement_export_csv", H, "Statement export csv", ""),
        ("504_statement_export_pdf", H, "Statement export pdf", ""),
    ]),
    ("Gap run: transactions", "Category, note, attachment, help and special transaction screens.", [
        ("510_txn_transfer", H, "Txn transfer", ""),
        ("511_txn_categories", H, "Txn categories", ""),
        ("512_txn_categories_2", H, "Txn categories 2", ""),
        ("513_txn_category_search", H, "Txn category search", ""),
        ("514_txn_category_no_match", F, "Txn category no match", ""),
        ("515_txn_note", H, "Txn note", ""),
        ("516_txn_attachment_options", H, "Txn attachment options", ""),
        ("517_txn_help", H, "Txn help", ""),
        ("518_txn_dispute", H, "Txn dispute", ""),
        ("519_txn_fraud", H, "Txn fraud", ""),
        ("520_txn_contact_us", H, "Txn contact us", ""),
        ("521_txn_bill_payment", H, "Txn bill payment", ""),
        ("522_txn_payee_details", H, "Txn payee details", ""),
        ("523_txn_declined", F, "Txn declined", "Transaction type, status and message are in French in the English app."),
        ("524_txn_interest", H, "Txn interest", "The interest reference is in French."),
    ]),
    ("Gap run: spending insights", "Sources, date range, categories and merchants.", [
        ("530_insights", H, "Insights", ""),
        ("531_insights_sources", H, "Insights sources", ""),
        ("532_insights_source_categories", H, "Insights source categories", ""),
        ("533_insights_too_many", F, "Insights too many", ""),
        ("534_insights_date_range", H, "Insights date range", ""),
        ("535_insights_day_picker", H, "Insights day picker", ""),
        ("536_insights_month_start", H, "Insights month start", ""),
        ("537_insights_custom_range", H, "Insights custom range", ""),
        ("538_insights_category_details", H, "Insights category details", ""),
        ("539_insights_merchants", H, "Insights merchants", ""),
        ("540_insights_merchant_details", H, "Insights merchant details", ""),
    ]),
    ("Gap run: profile and settings", "Nothing was submitted. Changes were discarded.", [
        ("550_profile_menu", H, "Profile menu", ""),
        ("551_home_address", H, "Home address", ""),
        ("552_tax_residency", H, "Tax residency", ""),
        ("553_income", H, "Income", ""),
        ("554_income_annual", H, "Income annual", ""),
        ("559_tax_more_menu", H, "Tax more menu", ""),
        ("560_tax_country_picker", H, "Tax country picker", ""),
        ("561_income_sources", H, "Income sources", ""),
        ("562_wealth_sources", H, "Wealth sources", ""),
        ("563_total_wealth", H, "Total wealth", "The options show only dev labels, with no text."),
        ("565_occupation_search", H, "Occupation search", ""),
        ("566_occupation_loaded", H, "Occupation loaded", ""),
        ("567_occupation_no_results", F, "Occupation no results", ""),
        ("568_occupation_results", H, "Occupation results", ""),
        ("570_privacy_settings", H, "Privacy settings", ""),
        ("571_privacy_scrolled", H, "Privacy scrolled", ""),
        ("572_privacy_switch_changed", H, "Privacy switch changed", ""),
        ("573_privacy_after_back", F, "Privacy after back", ""),
        ("575_manage_devices", H, "Manage devices", ""),
        ("576_connected_devices_help", H, "Connected devices help", ""),
        ("577_profile_top", H, "Profile top", ""),
        ("580_home_address_manual", H, "Home address manual", ""),
        ("581_phone_country_picker", F, "Phone country picker", "Still shows only \"Select country\" after 16 seconds. No countries load. French shows an error message instead."),
    ]),
    ("Gap run: Spaces", "A test Space was created, used for $1 in and out, then archived.", [
        ("600_home_spaces_widget", H, "Home spaces widget", ""),
        ("601_savings_home", H, "Savings home", ""),
        ("602_spaces_hub", H, "Spaces hub", ""),
        ("603_archived_spaces", H, "Archived spaces", ""),
        ("604_new_space", H, "New space", ""),
        ("605_space_choose_image", H, "Space choose image", ""),
        ("606_space_options", H, "Space options", ""),
        ("607_space_auto_transfer_on", H, "Space auto transfer on", ""),
        ("608_space_auto_date_picker", H, "Space auto date picker", ""),
        ("609_space_auto_type_picker", H, "Space auto type picker", "The button reads \"Got It\" on a picker."),
        ("610_space_auto_until", H, "Space auto until", "The first choice is \"Cancelled\" for a transfer that has not been set up."),
        ("612_space_home", H, "Space home", ""),
        ("613_manage_space", H, "Manage space", ""),
        ("614_space_savings_goal", H, "Space savings goal", ""),
        ("615_space_updated", H, "Space updated", "The success message reads \"Got It\"."),
        ("616_space_transfer_in", H, "Space transfer in", ""),
        ("617_space_transfer_in_progress", H, "Space transfer in progress", ""),
        ("619_space_after_transfer_in", H, "Space after transfer in", "The counterparty is \"Current (CAD)\"."),
        ("620_space_transfer_out", H, "Space transfer out", ""),
        ("621_space_transfer_out_progress", H, "Space transfer out progress", ""),
        ("622_space_after_transfer_out", H, "Space after transfer out", ""),
        ("625_space_search", H, "Space search", ""),
        ("626_space_search_input", H, "Space search input", ""),
        ("627_spaces_hub_with_space", H, "Spaces hub with space", ""),
        ("628_all_spaces", H, "All spaces", ""),
        ("629_space_archive_confirm", H, "Space archive confirm", ""),
        ("630_space_archiving", H, "Space archiving", ""),
    ]),
    ("Gap run: move money", "No payment or transfer was sent. No contact, payee or registration was changed.", [
        ("640_move_money", H, "Move money", ""),
        ("641_scheduled_payments", H, "Scheduled payments", ""),
        ("642_autodeposit", H, "Autodeposit", ""),
        ("643_scheduled_payments_savings", H, "Scheduled payments savings", ""),
        ("644_autodeposit_menu", H, "Autodeposit menu", ""),
        ("645_autodeposit_setup", H, "Autodeposit setup", ""),
        ("646_autodeposit_mobile", H, "Autodeposit mobile", ""),
        ("647_autodeposit_remove_prompt", H, "Autodeposit remove prompt", ""),
        ("650_transfer_start", H, "Transfer start", ""),
        ("651_transfer_from", H, "Transfer from", ""),
        ("652_transfer_to", H, "Transfer to", ""),
        ("654_transfer_form_filled", H, "Transfer form filled", ""),
        ("655_recipients", H, "Recipients", "Titled \"Send Money\" but opened from Manage recipients."),
        ("656_transfer_calendar", H, "Transfer calendar", ""),
        ("660_pay_bill", H, "Pay bill", ""),
        ("661_bill_form", H, "Bill form", ""),
        ("662_bill_select_account", H, "Bill select account", ""),
        ("663_bill_schedule_on", H, "Bill schedule on", ""),
        ("670_add_contact", H, "Add contact", ""),
        ("671_contact_method", H, "Contact method", ""),
        ("672_contact_method_list", H, "Contact method list", ""),
        ("674_contact_email_form", H, "Contact email form", ""),
        ("675_contact_email_invalid", F, "Contact email invalid", ""),
        ("676_contact_after_email", H, "Contact after email", ""),
        ("678_contact_phone_form", H, "Contact phone form", ""),
        ("680_payee_open", H, "Payee open", "The back arrow is read aloud as \"Got It\"."),
        ("681_payee_menu", H, "Payee menu", ""),
        ("682_payee_delete_prompt", H, "Payee delete prompt", ""),
        ("683_payee_edit", H, "Payee edit", "The back arrow is read aloud as \"Got It\". The same help text shows twice."),
    ]),
    ("Gap run: help and support", "No chat, call or message was started.", [
        ("700_home_menu", H, "Home menu", ""),
        ("701_help_home", H, "Help home", ""),
        ("702_help_topics", H, "Help topics", ""),
        ("703_help_stay_protected", H, "Help stay protected", ""),
        ("704_help_suspected", H, "Help suspected", ""),
        ("705_support", H, "Support", ""),
        ("706_support_options", H, "Support options", ""),
        ("708_contact_options", H, "Contact options", ""),
        ("709_send_message", H, "Send message", ""),
        ("710_message_attach_options", H, "Message attach options", ""),
        ("711_notifications", H, "Notifications", ""),
    ]),
    ("Gap run: open an account", "Stopped before Submit. No account was opened.", [
        ("720_open_account", H, "Open account", ""),
        ("721_open_personal_list", H, "Open personal list", "A test product, \"TestDec3\", is in the list."),
        ("722_open_spending_intro", H, "Open spending intro", ""),
        ("723_open_spending_step2", H, "Open spending step2", ""),
        ("724_open_spending_step3", H, "Open spending step3", ""),
        ("725_open_spending_step4", H, "Open spending step4", ""),
        ("726_open_tax_countries", H, "Open tax countries", ""),
        ("728_open_tax_country_list", H, "Open tax country list", ""),
        ("730_open_after_tax", H, "Open after tax", ""),
        ("731_open_after_purpose", H, "Open after purpose", "Asks for a Board Resolution on a personal account."),
        ("732_open_legal_bottom", H, "Open legal bottom", ""),
        ("733_open_country_chosen", H, "Open country chosen", ""),
        ("734_open_tax_number_page", H, "Open tax number page", ""),
    ]),
    ("Business onboarding (new customer)", "A reset app, then Become a client > Business Spending Account as a new applicant, using the TNG_NEW_* test details. Captured 2026-12-03. The tester scanned the ID and took the selfie, and the ID matched. The screens after the match were not captured.", [
        ("801_biz_debug_general", H, "Debug menu, General", "Show Business Waitlist switched on, then off, so Become a client shows the account list."),
        ("802_biz_debug_security", H, "Debug menu, Security", "Root, tamper and runtime detection were already off."),
        ("803_biz_after_debug", H, "Privacy settings", ""),
        ("804_biz_welcome", H, "Welcome", ""),
        ("805_biz_after_start", H, "Become a client or log in", ""),
        ("806_biz_become_client", H, "Choose an account", "Test products \"TNG Retail Debit\" and \"TestDec3\" are in the list. Business Savings and Business Spending have no subtitle line under TNG Business Debit's \"Business\"."),
        ("807_biz_choose_account_lower", H, "Choose an account, lower part", ""),
        ("808_biz_business_spending", H, "Business Spending Account", "States an annual interest rate of 1.25%."),
        ("809_biz_after_product", H, "Business eligibility", ""),
        ("810_biz_eligibility_checked", H, "Business eligibility, box ticked", ""),
        ("811_biz_after_eligibility", H, "Restricted business activities, top", ""),
        ("811_biz_restricted_mid", H, "Restricted business activities, middle", ""),
        ("811_biz_restricted_2", H, "Restricted business activities, bottom", ""),
        ("812_biz_restricted_checked", H, "Restricted business activities, box ticked", ""),
        ("813_biz_after_restricted", H, "Business structure and standing", ""),
        ("814_biz_structure_checked", H, "Business structure, box ticked", ""),
        ("815_biz_after_structure", H, "Sign up now on the app", ""),
        ("816_biz_after_signup", H, "Enter your mobile number", "The first number tried was refused with \"Invalid phone number.\" (not kept in the catalog because it shows the number)."),
        ("819_biz_sms_code", H, "Enter the security code", ""),
        ("820_biz_after_sms", H, "Notifications", ""),
        ("821_biz_after_notifications", H, "Choose how to log in", ""),
        ("822_biz_create_passcode", H, "Create passcode", ""),
        ("823_biz_reenter_passcode", H, "Re-enter passcode", ""),
        ("824_biz_id_intro", H, "ID verification intro", "Comes straight after the passcode. Personal onboarding asks for a password, name, birth date, address and email first."),
        ("825_biz_after_id_intro", H, "Select your Canadian ID", ""),
        ("826_biz_id_picker", H, "ID picker", ""),
        ("827_biz_licence_chosen", H, "Driver's licence chosen", ""),
        ("828_biz_after_id_type", H, "Camera permission", "The Android prompt names the app \"Tangerine Business\"."),
        ("829_biz_scan_start", H, "Get ready to take a photo of your ID", ""),
    ]),
]

NOT_CAPTURED = [
    "Request money: the app has no Request money option.",
    "A successful cheque deposit: needs a real cheque. Blank photos were rejected.",
    "A live chat answered by an agent: nobody joined the test chat.",
    "Linking an external account: needs a sign-in at another bank.",
    "Saving a new email or phone number: starts verification and changes the profile.",
    "Close Account, wrong passcode attempts in settings, logging out: never done.",
    "Onboarding legal documents other than Consent to Electronic Delivery, and the two CDIC links: not opened before Submit.",
    "Build 418 run: the cheque photo steps (they need a person to hold a cheque), sending a chat message, the email address checks on Save (the agent's safety check blocked tapping Save on the profile email), an empty password submit, a low balance of exactly $100,000.",
    "Build 418 run: \"Something went wrong\" on Send money and Pay bill, and the autodeposit \"Check your notification\" screen did not show this time.",
    "Onboarding paths not taken: biometric login, Get Notified, entering a SIN, tax residency outside Canada, \"I can't find my address\", a passport or other ID.",
    "Business onboarding: the ID scan and selfie camera screens, everything after the ID matched, the Business Savings Account and TNG Business Debit paths, and French. The capture was stopped on purpose.",
    "Build 418 onboarding: the ID check failed twice, so identity verified, occupation, income and employer, account purpose, legal information, the consent document, Submit and the pending review were not reached. The verification email itself was not captured (it was opened in Gmail).",
]

CSS = """
:root{--bg:#f3f6f9;--card:#fff;--ink:#0f172a;--muted:#475569;--line:#e2e8f0;--accent:#0f766e;
--ok:#15803d;--okbg:#dcfce7;--bad:#b91c1c;--badbg:#fee2e2}
@media (prefers-color-scheme:dark){:root{--bg:#090e1a;--card:#111827;--ink:#e2e8f0;--muted:#94a3b8;
--line:#1f2937;--accent:#2dd4bf;--ok:#4ade80;--okbg:#052e16;--bad:#f87171;--badbg:#450a0a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
header{padding:28px 20px 8px;max-width:1280px;margin:auto}h1{margin:0 0 4px;font-size:26px}
.sub{color:var(--muted);margin:0}
.bar{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 20px}
.bar .in{max-width:1280px;margin:auto;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
button,select{font:inherit;padding:6px 12px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}
button.on{background:var(--accent);color:var(--bg);border-color:var(--accent)}
main{max-width:1280px;margin:auto;padding:0 20px 40px}
.stats{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 16px}
.stat b{display:block;font-size:22px}
section{margin-top:28px}h2{font-size:20px;margin:0}section>p{color:var(--muted);margin:2px 0 12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;display:flex;flex-direction:column}
.card img{width:100%;aspect-ratio:960/2142;object-fit:cover;object-position:top;display:block;cursor:zoom-in;background:var(--line)}
.card .t{padding:8px 10px 10px}.card .n{font-weight:600;font-size:14px}
.card .note{color:var(--muted);font-size:13px;margin-top:4px}
.tag{display:inline-block;font-size:11px;font-weight:600;padding:1px 8px;border-radius:99px;margin-bottom:4px}
.happy .tag{color:var(--ok);background:var(--okbg)}.failure .tag{color:var(--bad);background:var(--badbg)}
.num{color:var(--muted);font-size:12px;float:right}
ul.nc{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 28px}
#lb{position:fixed;inset:0;background:rgba(0,0,0,.85);display:none;align-items:center;justify-content:center;z-index:9;padding:16px}
#lb img{max-height:100%;max-width:100%}#lb.open{display:flex}
footer{color:var(--muted);text-align:center;padding:20px;font-size:13px}
@media (max-width:520px){.grid{grid-template-columns:repeat(2,1fr)}}
"""

JS = """
const cards=[...document.querySelectorAll('.card')];let kind='all';
function apply(){const f=document.getElementById('flow').value;
 document.querySelectorAll('section[data-flow]').forEach(s=>{
  const showSec=f==='all'||s.dataset.flow===f;let any=false;
  s.querySelectorAll('.card').forEach(c=>{const ok=kind==='all'||c.classList.contains(kind);c.style.display=ok?'':'none';any=any||ok});
  s.style.display=showSec&&any?'':'none'})}
document.querySelectorAll('[data-kind]').forEach(b=>b.onclick=()=>{kind=b.dataset.kind;
 document.querySelectorAll('[data-kind]').forEach(x=>x.classList.toggle('on',x===b));apply()});
document.getElementById('flow').onchange=apply;
const lb=document.getElementById('lb'),li=lb.querySelector('img');
cards.forEach(c=>c.querySelector('img').onclick=()=>{li.src=c.querySelector('img').src;lb.classList.add('open')});
lb.onclick=()=>lb.classList.remove('open');
document.addEventListener('keydown',e=>{if(e.key==='Escape')lb.classList.remove('open')});
"""


def to_jpeg(src: Path, dst: Path) -> None:
    """Copy a screenshot as JPEG to keep the folder small. Falls back to PNG."""
    if sys.platform == "darwin" and shutil.which("sips"):
        result = subprocess.run(
            ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "75", str(src), "--out", str(dst)],
            capture_output=True,
        )
        if result.returncode == 0:
            return
    try:  # Windows and Linux: Pillow
        from PIL import Image
        Image.open(src).convert("RGB").save(dst, "JPEG", quality=75)
        return
    except Exception:
        pass
    shutil.copy2(src, dst.with_suffix(".png"))


def build(
    dest: Path,
    src: Path,
    flows: list[tuple[str, str, list[tuple[str, str, str, str]]]],
    not_captured: list[str],
    *,
    lang: str = "en",
    title: str = "TNG screen catalog",
    heading: str = "Tangerine non-prod: every screen",
    captured: str = "2026-11-26",
    notes_file: str = "results/tng-exploration/notes.md",
) -> int:
    """Write dest/index.html and dest/img/ from the screenshots in src."""
    img = dest / "img"
    img.mkdir(parents=True, exist_ok=True)

    def have(stem: str) -> bool:
        return (src / f"{stem}.png").is_file()

    # A flow with none of its screens (for example onboarding before it is captured)
    # is left out and listed as not captured. A flow with only some is an error.
    skipped = [t for t, _, shots in flows if not any(have(st) for st, *_ in shots)]
    flows = [f for f in flows if f[0] not in skipped]
    not_captured = not_captured + [f"{t}: not captured in this run." for t in skipped]
    missing = [s for _, _, shots in flows for s, *_ in shots if not have(s)]
    if missing:
        print("Missing screenshots:", ", ".join(missing))
        return 1

    total = happy = 0
    sections = []
    options = ['<option value="all">All flows</option>']
    for i, (flow_title, intro, shots) in enumerate(flows, 1):
        fid = f"f{i}"
        options.append(f'<option value="{fid}">{i}. {html.escape(flow_title)}</option>')
        cards = []
        for j, (stem, kind, name, note) in enumerate(shots, 1):
            target = img / f"{stem}.jpg"
            if not target.exists() and not target.with_suffix(".png").exists():
                to_jpeg(src / f"{stem}.png", target)
            rel = f"img/{target.name}" if target.exists() else f"img/{stem}.png"
            total += 1
            happy += kind == H
            label = "Happy path" if kind == H else "Failure path"
            note_html = f'<div class="note">{html.escape(note)}</div>' if note else ""
            cards.append(
                f'<div class="card {kind}"><img loading="lazy" src="{rel}" alt="{html.escape(name)}">'
                f'<div class="t"><span class="num">{i}.{j}</span><span class="tag">{label}</span>'
                f'<div class="n">{html.escape(name)}</div>{note_html}</div></div>'
            )
        sections.append(
            f'<section id="{fid}" data-flow="{fid}"><h2>{i}. {html.escape(flow_title)}</h2>'
            f'<p>{html.escape(intro)} {len(shots)} screens.</p><div class="grid">{"".join(cards)}</div></section>'
        )

    nc = "".join(f"<li>{html.escape(x)}</li>" for x in not_captured)
    page = f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>
<style>{CSS}</style></head><body>
<header><h1>{html.escape(heading)}</h1>
<p class="sub">ca.tangerine.mobile.banking.app.nonProd on a Pixel 9 Pro (Android). One screenshot per screen, grouped by flow.
Captured on {captured}. Built {date.today().isoformat()}. Tap a screenshot to enlarge it.</p></header>
<div class="bar"><div class="in">
<button data-kind="all" class="on">All</button><button data-kind="happy">Happy path</button>
<button data-kind="failure">Failure path</button><select id="flow">{"".join(options)}</select></div></div>
<main><div class="stats"><div class="stat"><b>{total}</b>screens</div><div class="stat"><b>{len(flows)}</b>flows</div>
<div class="stat"><b>{happy}</b>happy path</div><div class="stat"><b>{total - happy}</b>failure path</div></div>
{"".join(sections)}
<section><h2>Not captured, and why</h2><ul class="nc">{nc}</ul></section></main>
<footer>The notes repeat findings from {html.escape(notes_file)}. "MP-t-" prefixes are dev copy labels and are not findings.
This report contains the test customer's details. Keep it private.</footer>
<div id="lb"><img alt=""></div><script>{JS}</script></body></html>"""
    (dest / "index.html").write_text(page, encoding="utf-8")
    print(f"{dest / 'index.html'}: {total} screens in {len(flows)} flows ({happy} happy, {total - happy} failure)")
    return 0


# Build 420 gap run (2026-12-04). Each capture folder becomes a catalog flow. The flow
# titles must fit the deck patterns in scripts/tng_copy_compare/cov.py (AL).
CAPTURE_420 = REPO / "results" / "tng-capture-420"
FLOWS_420: list[tuple[str, str, list[str]]] = [
    ("Build 420: Cards", "Card details, PIN, controls, limits, lock, lost or stolen, replace. Card left unlocked, all controls on.",
     ["cards", "cards_pin", "cards_more", "cards_lock"]),
    ("Build 420: Accounts and transactions", "Transaction detail, share, categories, attachment, help.", ["tx", "tx_categories"]),
    ("Build 420: Accounts, Business FlexiDraft", "Apply with empty and out-of-range values, offer, decline warning, agreement, activate, manage and cap. FlexiDraft left active at $10,000.",
     ["overdraft", "overdraft_submit", "overdraft_manage"]),
    ("Build 420: External accounts (Plaid)", "Link a Tartan-Dominion test bank, terms, errors, manage, remove (cancelled).", ["plaid", "plaid_manage"]),
    ("Build 420: External transfer", "Transfers to and from the linked account, with empty, 0, 3-decimal and large amounts. $1 in and $1 out.", ["ext_transfer"]),
    ("Build 420: Spaces", "Manage Space, round up, automatic transfer (not saved), reorder, archived Spaces, restore and archive.", ["spaces2", "spaces2b"]),
    ("Build 420: Send money, scheduled e-Transfer", "Scheduled, edited, then cancelled. Nothing was sent.", ["etransfer_sched"]),
    ("Build 420: Help and support", "Search, FAQ, conversation, contact options, message form, feedback. Nothing was sent.", ["help2"]),
    ("Build 420: Profile and settings", "Photo, phone, address, tax, income, occupation, passcode, devices, forgot password. Nothing was saved.", ["settings2", "pw_reset"]),
    ("Build 420: Recipients (move money)", "Contact menu, edit, delete (cancelled), create contact errors. Nothing was saved.", ["payees2"]),
    ("Build 420: Autodeposit (move money)", "Account picker, manage, remove (cancelled), add with errors.", ["autodeposit2"]),
]
SKIP_420 = re.compile(r"PII_|z_wrong_|MISSING|after_back")

# Build 420 onboarding (2026-12-04 and 05, Samsung SM-N960W, fresh app). Titles must
# contain "Onb" or "Business onb" to fit the onboarding and IDV decks in cov.py (AL).
ONBOARDING_420 = REPO / "results" / "tng-onboarding-420"
FLOWS_ONB_420: list[tuple[str, str, list[str]]] = [
    ("Onboarding build 420: personal, selfie ID check", "Alice Davis (Incode Quebec licence test ID). Every field with its error case, ID scan and selfie with forced failures, income, Autodeposit, legal, submitted. The admin cancelled it, and Apply Again then fails.",
     ["onboarding_en", "onboarding_en_outcome", "onboarding_qc_video"]),
    ("Onboarding build 420: personal, Quebec video ID check", "Same test ID, Verify Manually by Video. Screen recording permission, spoken terms, feedback and failures, verified, submitted. Waiting for approval.",
     ["onboarding_qc_video2"]),
    ("Business onboarding build 420: unregistered business", "Alicebiz Davis, sole proprietor. Eligibility, restricted activities, industry, foreign tax with TIN, ID scan and selfie, business questions with errors, document upload, legal, submitted.",
     ["business_en"]),
]


def _screen_text(xml: Path) -> str:
    try:
        return "|".join(sorted(set(re.findall(r'(?:text|content-desc)="([^"]+)"', xml.read_text(encoding="utf-8", errors="ignore")))))
    except OSError:
        return ""


def flows_420(src: Path, base: Path = CAPTURE_420, spec=None, prefix: str = "b420",
              dedupe: bool = False) -> list[tuple[str, str, list[tuple[str, str, str, str]]]]:
    """Copy capture screens into src as <prefix>_<folder>_<stem> and return their flows.
    With dedupe, a screen whose text matches one already taken is skipped (watcher snaps)."""
    out, seen = [], set()
    for title, intro, folders in (spec or FLOWS_420):
        shots = []
        for folder in folders:
            for png in sorted((base / folder).glob("*.png")):
                if SKIP_420.search(png.name):
                    continue
                if dedupe:
                    t = _screen_text(png.with_suffix(".xml"))
                    if not t or t in seen:
                        continue
                    seen.add(t)
                stem = f"{prefix}_{folder}_{png.stem}"
                for ext in (".png", ".xml"):
                    s, d = png.with_suffix(ext), src / f"{stem}{ext}"
                    if s.is_file() and not d.is_file():
                        shutil.copy2(s, d)
                name = re.sub(r"^\d+_", "", png.stem).replace("_", " ").strip().capitalize()
                shots.append((stem, H, f"{folder}: {name}", ""))
        if shots:
            out.append((title, intro, shots))
    return out


def main(argv: list[str]) -> int:
    dest = Path(argv[0]).expanduser() if argv else REPO / "results" / "tng-screen-catalog"
    extra = flows_420(SRC) if CAPTURE_420.is_dir() else []
    if ONBOARDING_420.is_dir():
        extra += flows_420(SRC, ONBOARDING_420, FLOWS_ONB_420, "o420", dedupe=True)
    return build(dest, SRC, FLOWS + extra, NOT_CAPTURED,
                 captured="2026-12-01 and 2026-12-03 (build 418), 2026-12-04 and 05 (build 420)")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
