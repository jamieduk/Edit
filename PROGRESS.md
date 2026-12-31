# Edit-Editor — Skills / Transfer / Agent limits progress

Legend: [x] done & verified by tests, [~] implemented but wiring incomplete, [ ] not started

Test command (PyQt6 lives in ./venv):

    ./venv/bin/python tests/test_skills_transfer.py

Last run: **91 passed, 0 failed (ALL TESTS PASSED)**

## 1. AI Settings > Skills tab
- [x] Skills tab inside AI Settings (also Preferences > AI Settings > Skills)
- [x] Upload skill files (readme.md style .md/.markdown/.txt/.skill)
- [x] Remove skill (file deleted from skills/ library)
- [x] Name a skill + edit description / instruction body, then save
- [x] Toggle a skill enabled/disabled without removing it (`enabled` front matter
      plus `ai.disabled_skills`)
- [x] Import skill files (single markdown, markdown bundle, JSON bundle, optional PIN)
- [x] Export one skill / all skills (JSON) / all skills as a markdown bundle
- [x] Disabled skills are hidden from the AI pane skill selector
- [x] Restore built-ins

## 2. Settings export / import
- [x] Export all settings (`scope="all"`)
- [x] Export AI settings only (`scope="ai"` = ai + sandbox + security prefs)
- [x] Import merges over current settings, never overwrites the local password hash
- [x] Window geometry and the password hash are never exported
- [x] Skills-only import / export (JSON bundle or plain markdown)
- [x] Round trip covered by tests (plain + encrypted, both scopes)

## 3. Optional PIN (password) encryption
- [x] Optional encryption on settings export / import
- [x] Optional encryption on skills export / import
- [x] Same password encrypts and decrypts
      (PBKDF2-HMAC-SHA256 -> HMAC-SHA256 CTR keystream, encrypt-then-MAC)
- [x] Passwords stored as salted hashes only, checked by hash comparison
      (`hmac.compare_digest`, never plaintext)
- [x] Change password: decrypts with the old password and re-encrypts with the new
      (`Config.rotate_password`, `secure.rotate_password`)
- [x] Set / check / remove password UI in the Export / Import tab
- [x] `encrypt_exports` preference ("always encrypt") + password hint

## 4. Agent limits
- [x] Unlimited steps toggle (no maximum round count)
- [x] Max agent steps 1-999, default 50
- [x] Unlimited steps disables the spin box and bypasses the round limit in the agent loop

## 5. Auto grant permissions
- [x] Toggle `ai.auto_grant_permissions` in AI Settings > Agent & Sandbox
- [x] `AIPane.auto_grant_enabled()` requires Agent Mode to be ON
- [x] All three permission prompts (write_file / run_command / run_tests) go through
      `_confirm_action`, so they are auto-approved when the toggle is on

## 6. Wiring / integration — completed in this pass
- [x] `TransferTab.settings_changed` had no listener; it now drives
      `AISettingsWidget._on_settings_imported`
- [x] New `AISettingsWidget.settings_imported` signal (relayed by `AISettingsDialog`
      and `PreferencesDialog`)
- [x] New `MainWindow.on_settings_imported` re-applies settings, reloads the AI pane
      settings and refreshes the skill selector
- [x] Regression tests for the import -> refresh wiring
- [x] Regression tests for password rotation keeping encrypted data readable

## 7. About dialog credit
- [x] Second line under the app title reads `Made by J~Net (c) 2026`
      (`MainWindow.show_about`, `edit_editor/window.py`)
- [x] Regression tests added (credit present, credit precedes the description)
- [x] Test suite re-run after the change: 91 passed, 0 failed

## Task checklist (all requests)
- [x] Skills tab in AI Settings (upload / remove / name / edit / enable toggle)
- [x] Skill import + export (single, JSON bundle, markdown bundle, optional PIN)
- [x] Export / import of all settings and AI-only settings
- [x] Optional PIN encryption + decryption on settings and skill transfers
- [x] Passwords stored as salted hashes; verify by hash, decrypt with the same password
- [x] Change password = decrypt with old, re-encrypt with new, nothing broken
- [x] Unlimited agent steps option + max steps 1-999 (default 50)
- [x] Auto grant permissions toggle
- [x] About dialog credit line

## 8. Ethical Hacking & PenTesting skill
- [x] New library skill file `skills/hacking.md` (markdown + front matter, auto loaded)
- [x] id `ethical_hacking_pentesting`, enabled by default, toggleable in the Skills tab
- [x] Covers scope/rules of engagement, passive recon, active enumeration,
      vulnerability analysis, controlled exploitation, post-exploitation and reporting
- [x] Safety rails: authorisation required, no out-of-scope targets, no destructive
      actions, rate limits, secret redaction, legal refusal + lab alternative
- [x] Automation: reproducible scripts, `set -euo pipefail`, rate-limited commands,
      `pentest-progress.md` checklist so a test resumes after interruption
- [x] Verified: loads via `load_user_skills`, appears in `merge_skills` /
      `enabled_skills`, resolves by id, markdown round trip stable
- [x] Full suite re-run: 91 passed, 0 failed
