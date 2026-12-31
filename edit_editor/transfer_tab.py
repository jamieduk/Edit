"""The Export / Import tab used inside AI Settings.

Central place for moving settings around:

* export **all settings** or only the **AI related settings**,
* optionally encrypt the file with a password (PIN) - the same password is
  needed to import it again,
* import an exported file (decrypting it with the same password when needed),
* set, change or remove the local settings password.  Only a salted
  PBKDF2-HMAC-SHA256 hash of the password is ever stored, and changing the
  password decrypts existing encrypted data with the old password and
  re-encrypts it with the new one, so nothing breaks.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QVBoxLayout, QWidget
)

from . import secure, transfer
from .transfer_dialogs import ChangePasswordDialog, EncryptToggle, ask_password


class TransferTab(QWidget):
    """Export / import of settings with optional PIN encryption."""

    settings_changed=pyqtSignal()
    status_message=pyqtSignal(str)

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config=config
        self._build_ui()
        self.refresh()

    # ------------------------------------------------------------------ UI ---
    def _build_ui(self):
        root=QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        note=QLabel(
            "Export your settings to a file and import them on this or another machine. "
            "You can export everything, or only the AI related settings (AI, sandbox and skills). "
            "Encryption is optional: if you turn it on, the very same password (PIN) is required to import the file again."
        )
        note.setWordWrap(True)
        note.setObjectName("mutedLabel")
        root.addWidget(note)

        # ------------------------------------------------------------ export ---
        export_group=QGroupBox("Export settings")
        export_layout=QVBoxLayout(export_group)
        export_layout.setSpacing(8)
        export_info=QLabel(
            "Skills are always included, so an exported file is a complete backup. "
            "The stored password hash and the window position are never exported."
        )
        export_info.setWordWrap(True)
        export_info.setObjectName("mutedLabel")
        export_layout.addWidget(export_info)

        self.encrypt_toggle=EncryptToggle("Encrypt the exported file with a password (PIN)")
        export_layout.addWidget(self.encrypt_toggle)

        self.remember_check=QCheckBox("Remember this choice: always encrypt exports (uses the saved settings password)")
        self.remember_check.setToolTip(
            "When ticked, exports default to encrypted. A settings password must be set for this to work."
        )
        export_layout.addWidget(self.remember_check)

        export_buttons=QHBoxLayout()
        export_buttons.setSpacing(6)
        self.export_all_button=QPushButton("Export All Settings...")
        self.export_all_button.setObjectName("primaryButton")
        self.export_all_button.setToolTip("Export every settings section in config.json, plus all skills")
        self.export_all_button.clicked.connect(lambda: self.export_settings("all"))
        self.export_ai_button=QPushButton("Export AI Settings Only...")
        self.export_ai_button.setToolTip("Export only the AI related settings: AI, sandbox and skills")
        self.export_ai_button.clicked.connect(lambda: self.export_settings("ai"))
        export_buttons.addWidget(self.export_all_button)
        export_buttons.addWidget(self.export_ai_button)
        export_buttons.addStretch(1)
        export_layout.addLayout(export_buttons)
        root.addWidget(export_group)

        # ------------------------------------------------------------ import ---
        import_group=QGroupBox("Import settings")
        import_layout=QVBoxLayout(import_group)
        import_layout.setSpacing(8)
        import_info=QLabel(
            "Import a file created by Export. If it is encrypted you are asked for the password used to encrypt it; "
            "the password is verified against the file's own key-check hash before anything is decrypted. "
            "Imported settings are merged over your current settings and your local password is never replaced."
        )
        import_info.setWordWrap(True)
        import_info.setObjectName("mutedLabel")
        import_layout.addWidget(import_info)
        import_buttons=QHBoxLayout()
        import_buttons.setSpacing(6)
        self.import_button=QPushButton("Import Settings...")
        self.import_button.setToolTip("Import settings from an exported file (all settings, AI settings or skills)")
        self.import_button.clicked.connect(self.import_settings)
        self.import_skills_only_button=QPushButton("Import Skills Only...")
        self.import_skills_only_button.setToolTip("Import only the skills from a bundle or a readme.md style skill file")
        self.import_skills_only_button.clicked.connect(self.import_skills_only)
        import_buttons.addWidget(self.import_button)
        import_buttons.addWidget(self.import_skills_only_button)
        import_buttons.addStretch(1)
        import_layout.addLayout(import_buttons)
        root.addWidget(import_group)

        # ---------------------------------------------------------- password ---
        password_group=QGroupBox("Settings password (PIN)")
        password_layout=QVBoxLayout(password_group)
        password_layout.setSpacing(8)
        self.password_info=QLabel("")
        self.password_info.setWordWrap(True)
        self.password_info.setObjectName("mutedLabel")
        password_layout.addWidget(self.password_info)
        password_note=QLabel(
            "Only a salted PBKDF2-HMAC-SHA256 hash of the password is stored in config.json - never the password itself. "
            "\"Check password\" compares the hash of what you type with the stored hash. Changing the password decrypts "
            "existing encrypted data with the old password and re-encrypts it with the new one, so nothing breaks."
        )
        password_note.setWordWrap(True)
        password_note.setObjectName("mutedLabel")
        password_layout.addWidget(password_note)
        password_buttons=QHBoxLayout()
        password_buttons.setSpacing(6)
        self.set_password_button=QPushButton("Set / Change Password...")
        self.set_password_button.setToolTip("Set a new settings password (PIN), or change the existing one")
        self.set_password_button.clicked.connect(self.change_password)
        self.verify_password_button=QPushButton("Check Password...")
        self.verify_password_button.setToolTip("Type a password and compare its hash with the stored hash")
        self.verify_password_button.clicked.connect(self.check_password)
        self.clear_password_button=QPushButton("Remove Password")
        self.clear_password_button.setToolTip("Remove the stored password hash so password protection is off")
        self.clear_password_button.clicked.connect(self.remove_password)
        password_buttons.addWidget(self.set_password_button)
        password_buttons.addWidget(self.verify_password_button)
        password_buttons.addWidget(self.clear_password_button)
        password_buttons.addStretch(1)
        password_layout.addLayout(password_buttons)
        root.addWidget(password_group)

        line=QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        root.addWidget(line)

        self.status_label=QLabel("")
        self.status_label.setObjectName("mutedLabel")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)
        root.addStretch(1)

    # -------------------------------------------------------------- helpers ---
    def _set_status(self, text, kind="muted"):
        palette={"muted": "#8aa5c6", "success": "#4ade80", "error": "#ff5c7a"}
        self.status_label.setText(text)
        self.status_label.setStyleSheet("color: %s;" % palette.get(kind, palette["muted"]))
        if kind in ("success", "error"):
            self.status_message.emit(text)

    def refresh(self):
        """Update the password summary and the encrypt defaults."""
        security=self.config.data.get("security", {}) or {}
        has_password=bool(security.get("password"))
        blob_count=len([1 for value in (security.get("encrypted_blobs") or {}).values()
                        if secure.is_envelope(value)])
        if has_password:
            hint=str(security.get("password_hint") or "")
            text="A settings password is set (stored as a salted hash)."
            if hint:
                text += " Hint: %s" % hint
            if blob_count:
                text += " %d encrypted item%s stored." % (blob_count, "" if blob_count==1 else "s")
        else:
            text=("No settings password is set. Set one to protect exported settings and skills, "
                  "or leave it unset and only tick encryption per export.")
        self.password_info.setText(text)
        self.verify_password_button.setEnabled(has_password)
        self.clear_password_button.setEnabled(has_password)
        self.remember_check.blockSignals(True)
        self.remember_check.setChecked(bool(security.get("encrypt_exports", False)))
        self.remember_check.setEnabled(has_password)
        self.remember_check.blockSignals(False)
        self.encrypt_toggle.set_encrypted(bool(security.get("encrypt_exports", False)) and has_password)
        self._update_pin_placeholder()

    def _update_pin_placeholder(self):
        if self.config.has_password():
            self.encrypt_toggle.pin_input.setPlaceholderText("Leave blank to be asked for the saved settings password")
        else:
            self.encrypt_toggle.pin_input.setPlaceholderText("Enter the password (PIN) to encrypt with")

    def _remember_choice(self):
        wanted=bool(self.remember_check.isChecked())
        security=self.config.data.setdefault("security", {})
        if wanted and not security.get("password"):
            self.remember_check.setChecked(False)
            self._set_status("Set a settings password first to remember encryption as the default.", "error")
            return
        if bool(security.get("encrypt_exports", False)) != wanted:
            security["encrypt_exports"]=wanted
            self.config.save()

    # --------------------------------------------------------------- export ---
    def _export_password(self, title="Encrypt Export"):
        """Return (password or None, cancelled).

        The typed password is verified against the stored hash when one is set,
        so the same password that was used to encrypt is also the one that
        decrypts later.
        """
        if not self.encrypt_toggle.is_encrypted():
            return None, False
        typed=self.encrypt_toggle.password().strip()
        if typed:
            if len(typed) < secure.MIN_PASSWORD_LENGTH:
                QMessageBox.warning(self, title, "Use at least %d characters for the password (PIN)."
                                    % secure.MIN_PASSWORD_LENGTH)
                return None, True
            if self.config.has_password() and not self.config.verify_password(typed):
                QMessageBox.warning(
                    self, title,
                    "That password does not match the stored settings password. "
                    "Type the correct password, or use Change Password first.")
                return None, True
            return typed, False
        hint=str((self.config.data.get("security", {}) or {}).get("password_hint") or "")
        password=ask_password(
            self, title,
            "Enter the password (PIN) used to encrypt this export. You need the same password to import it again.",
            hint_text=hint, accept_text="Encrypt"
        )
        if password is None:
            return None, True
        if len(password) < secure.MIN_PASSWORD_LENGTH:
            QMessageBox.warning(self, title, "Use at least %d characters for the password (PIN)."
                                % secure.MIN_PASSWORD_LENGTH)
            return None, True
        if self.config.has_password() and not self.config.verify_password(password):
            QMessageBox.warning(self, title, "Incorrect password - it does not match the stored settings password.")
            return None, True
        return password, False

    def export_settings(self, scope="all"):
        self._remember_choice()
        password, cancelled=self._export_password("Encrypt Settings Export")
        if cancelled:
            return None
        try:
            bundle=transfer.build_bundle(self.config, scope=scope, password=password, include_skills=True)
        except Exception as exc:
            QMessageBox.warning(self, "Export Settings", "Export failed: %s" % exc)
            return None
        label="AI settings" if scope=="ai" else "all settings"
        default_name=transfer.suggested_filename(scope, encrypted=bool(password))
        filters=("Encrypted settings bundle (*.enc);;JSON settings bundle (*.json);;All files (*)"
                 if password else
                 "JSON settings bundle (*.json);;Encrypted settings bundle (*.enc);;All files (*)")
        path, _filter=QFileDialog.getSaveFileName(self, "Export %s" % label.title(), default_name, filters)
        if not path:
            return None
        try:
            transfer.save_text(path, transfer.bundle_text(bundle))
        except OSError as exc:
            QMessageBox.warning(self, "Export Settings", "Could not write the file: %s" % exc)
            return None
        sections=len((bundle.get("data") or {}).get("settings") or {}) if not password else 0
        detail=" (%d section%s)" % (sections, "" if sections==1 else "s") if sections else ""
        self._set_status("Exported %s%s to %s%s." % (
            label, detail, path, " (encrypted)" if password else ""), "success")
        return path

    # --------------------------------------------------------------- import ---
    def import_settings(self, path=None):
        if path is None:
            path, _filter=QFileDialog.getOpenFileName(
                self, "Import Settings", "",
                "Settings bundle (*.json *.enc);;All files (*)")
        if not path:
            return None
        try:
            text=transfer.read_text(path)
        except OSError as exc:
            QMessageBox.warning(self, "Import Settings", "Could not read the file: %s" % exc)
            return None
        try:
            info=transfer.describe_bundle(text)
        except Exception:
            info={"valid": False, "encrypted": False, "scope": "", "skills": 0, "sections": []}
        if not info["valid"]:
            QMessageBox.warning(
                self, "Import Settings",
                "That file is not an Edit-Editor settings bundle. Use Import Skills Only for skill files.")
            return None
        password=None
        try:
            if info["encrypted"]:
                hint=str((self.config.data.get("security", {}) or {}).get("password_hint") or "")
                password=ask_password(
                    self, "Decrypt Settings",
                    "This settings file is encrypted. Enter the same password (PIN) used when it was exported.",
                    hint_text=hint, accept_text="Decrypt & Import"
                )
                if password is None:
                    return None
                _bundle, body=transfer.decrypt_bundle(text, password)
            else:
                _bundle, body=transfer.parse_bundle(text)
        except secure.WrongPassword:
            QMessageBox.warning(self, "Import Settings",
                                "Incorrect password for this file. Nothing was imported.")
            return None
        except secure.PasswordRequired:
            QMessageBox.warning(self, "Import Settings",
                                "A password (PIN) is required to decrypt this file.")
            return None
        except (transfer.TransferError, secure.CorruptData) as exc:
            QMessageBox.warning(self, "Import Settings", str(exc))
            return None
        except Exception as exc:
            QMessageBox.warning(self, "Import Settings", "Import failed: %s" % exc)
            return None
        scope=body.get("scope") or info.get("scope") or "all"
        summary=transfer.apply_import(self.config, body, scope_override=scope, include_skills=True)
        self.settings_changed.emit()
        self.refresh()
        sections=summary.get("sections") or []
        self._set_status("Imported %s settings (%s) and %d skill%s%s." % (
            "AI" if scope=="ai" else "all",
            ", ".join(sections) if sections else "no sections",
            summary.get("skills", 0), "" if summary.get("skills", 0)==1 else "s",
            " (decrypted)" if password else ""), "success")
        return summary

    def import_skills_only(self, path=None):
        if path is None:
            path, _filter=QFileDialog.getOpenFileName(
                self, "Import Skills Only", "",
                "Skill files (*.json *.md *.markdown *.txt *.skill *.enc);;All files (*)")
        if not path:
            return None
        try:
            text=transfer.read_text(path)
        except OSError as exc:
            QMessageBox.warning(self, "Import Skills Only", "Could not read the file: %s" % exc)
            return None
        password=None
        try:
            if secure.looks_encrypted(text):
                hint=str((self.config.data.get("security", {}) or {}).get("password_hint") or "")
                password=ask_password(
                    self, "Decrypt Skills",
                    "This skills file is encrypted. Enter the password (PIN) used when it was exported.",
                    hint_text=hint, accept_text="Decrypt & Import"
                )
                if password is None:
                    return None
            summary=transfer.import_skills_text(self.config, text, password=password)
        except secure.WrongPassword:
            QMessageBox.warning(self, "Import Skills Only", "Incorrect password. Nothing was imported.")
            return None
        except (transfer.TransferError, secure.CorruptData, secure.PasswordRequired) as exc:
            QMessageBox.warning(self, "Import Skills Only", str(exc))
            return None
        except Exception as exc:
            QMessageBox.warning(self, "Import Skills Only", "Import failed: %s" % exc)
            return None
        self.settings_changed.emit()
        self.refresh()
        self._set_status("Imported %d skill%s%s." % (
            summary.get("skills", 0), "" if summary.get("skills", 0)==1 else "s",
            " (decrypted)" if password else ""), "success")
        return summary

    # ------------------------------------------------------------- password ---
    def _rotate(self, old_password, new_password):
        """Decrypt with the old password and re-encrypt with the new one."""
        rotated=self.config.rotate_password(old_password, new_password)
        self._set_status("Password changed. %d encrypted item%s re-encrypted with the new password." % (
            rotated, "" if rotated==1 else "s"), "success")
        return rotated

    def change_password(self):
        dialog=ChangePasswordDialog(self.config, verify=self._rotate, parent=self)
        if dialog.exec():
            self.refresh()
            self._update_pin_placeholder()
            if dialog.changed:
                self.settings_changed.emit()

    def check_password(self):
        if not self.config.has_password():
            QMessageBox.information(self, "Check Password", "No settings password is set.")
            return
        hint=str((self.config.data.get("security", {}) or {}).get("password_hint") or "")
        password=ask_password(
            self, "Check Settings Password",
            "Type the password (PIN) to check it against the stored salted hash.",
            hint_text=hint, accept_text="Check"
        )
        if password is None:
            return
        if self.config.verify_password(password):
            self._set_status("Password is correct (hash matches the stored hash).", "success")
            QMessageBox.information(self, "Check Settings Password", "The password is correct.")
        else:
            self._set_status("Password is incorrect.", "error")
            QMessageBox.warning(self, "Check Settings Password", "The password is incorrect.")

    def remove_password(self):
        if ChangePasswordDialog.clear_password(self.config, self):
            self.refresh()
            self._update_pin_placeholder()
            self._set_status("Settings password removed. Exports are no longer protected by it.", "success")
            self.settings_changed.emit()
