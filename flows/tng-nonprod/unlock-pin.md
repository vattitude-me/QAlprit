---
name: tng-nonprod/unlock-pin
platforms: [android]
steps:
  # tng-nonprod/debug-menu runs before this and opens the app.
  - if_visible:
      target: tng_pin.title
      timeout: 6
      then:
        - assert_text: {target: tng_pin.title, equals: "Enter your 4-digit passcode"}
        - assert_text: {target: tng_pin.reset_passcode_btn, equals: "Reset passcode"}
        # No screenshot: the last key pressed stays lit and shows a digit.
        - type: {target: tng_pin.key, value: "${TNG_PIN}", secret: true, keypad: true}
          capture: off
  # The Debug Menu can pop up after the passcode. Wait for it or for the app's own screens.
  - if_visible:
      target: tng_common.app_unlocked
      timeout: 30
      then:
        # Optional: only when the Debug Menu shows. Continues without changing any switch.
        - tap_if_visible: {target: tng_debug.apply_and_continue_btn, timeout: 3}
  # The app may resume on any screen. Go back until the tab bar shows, then open Home.
  # Back on the Debug Menu closes the app, so each round taps Apply and Continue instead when it shows.
  - repeat:
      until: tng_home.nav_home
      max: 6
      until_timeout: 10
      steps:
        - if_visible:
            target: tng_debug.apply_and_continue_btn
            timeout: 2
            then:
              - tap: tng_debug.apply_and_continue_btn
            else:
              - back: true
  - tap: tng_home.nav_home
  - wait_for_visible: {target: tng_home.personal_accounts_title, timeout: 20}
---

# Unlock the Tangerine non-prod app

Runs after tng-nonprod/debug-menu in every TNG journey. If the passcode screen shows, it checks
the copy and types `TNG_PIN` on the app's number pad, masked in reports. If the app
is already unlocked, both blocks are skipped. It then goes back to the Home tab
from whatever screen the app resumed on. Never logs in or resets the app.
