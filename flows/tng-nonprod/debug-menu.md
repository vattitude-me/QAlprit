---
name: tng-nonprod/debug-menu
platforms: [android]
steps:
  # Bring the installed, logged-in app to the front. This never clears data or logs out.
  # Appium does not do it on its own when the app is already running in the background.
  - launch: true
  # A cold start shows a splash, then the non-prod Debug Menu. Wait for the first known screen.
  - if_visible:
      target: tng_common.app_ready
      timeout: 25
      then:
        # Optional: only when the Debug Menu shows. Continues without changing any switch.
        - tap_if_visible: {target: tng_debug.apply_and_continue_btn, timeout: 3}
---

# Open the app and pass the Debug Menu

Runs first in every TNG journey. It brings the installed app to the front without
resetting it. If the non-prod Debug Menu shows (after a cold start), it taps
Apply and Continue and leaves every switch as it is. If the app was already open,
the Debug Menu step is skipped.
