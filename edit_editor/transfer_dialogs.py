"""Dialogs for PIN (password) prompts, password changes and encrypted transfers."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout, QWidget
)


class PasswordPromptDialog(QDialog):
    """Ask for a PIN / password.  Optionally confirm it (for encryption)."""

    def __init__(self, parent=None, title="Password Required", message="", confirm=False,
                 accept_text="Unlock", allow_blank=False, min_length=0, hint_text=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.password=""
        self.confirm=confirm
        self.allow_blank=allow_blank
        self.min_length=min_length
        self._accept_text=accept_text
        root=QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)
        heading=QLabel(title)
        heading.setStyleSheet("font-size: 12pt; font-weight: bold;")
        root.addWidget(heading)
        if message:
            info=QLabel(message)
            info.setWordWrap(True)
            info.setObjectName("mutedLabel")
            root.addWidget(info)
        if hint_text:
            hint=QLabel("Hint: %s" % hint_text)
            hint.setWordWrap(True)
            hint.setObjectName("mutedLabel")
            root.addWidget(hint)
        form=QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.password_input=QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setMinimumWidth(240)
        self.password_input.setPlaceholderText("Enter password (PIN)" if not confirm else "Enter a password (PIN)")
        form.addRow("Password (PIN)", self.password_input)
        self.confirm_input=None
        if confirm:
            self.confirm_input=QLineEdit()
            self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.confirm_input.setPlaceholderText("Repeat the same password (PIN)")
            form.addRow("Confirm", self.confirm_input)
        root.addLayout(form)
        self.show_check=QCheckBox("Show password")
        self.show_check.toggled.connect(self._toggle_show)
        root.addWidget(self.show_check)
        self.error_label=QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #ff5c7a;")
        root.addWidget(self.error_label)
        buttons=QDialogButtonBox()
        self.ok_button=buttons.addButton(self._accept_text, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.password_input.returnPressed.connect(self._accept)
        if self.confirm_input is not None:
            self.confirm_input.returnPressed.connect(self._accept)
        self.password_input.setFocus()

    def _toggle_show(self, checked):
        mode=QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        self.password_input.setEchoMode(mode)
        if self.confirm_input is not None:
            self.confirm_input.setEchoMode(mode)

    def _accept(self):
        password=self.password_input.text()
        if not self.allow_blank and not password:
            self.error_label.setText("Enter a password (PIN).")
            return
        if self.min_length and password and len(password) < self.min_length:
            self.error_label.setText("Use at least %d characters." % self.min_length)
            return
        if self.confirm_input is not None:
            if password != self.confirm_input.text():
                self.error_label.setText("The two passwords do not match.")
                return
        self.password=password
        self.accept()


def ask_password(parent, title="Password Required", message="", hint_text="", accept_text="Unlock"):
    dialog=PasswordPromptDialog(parent=parent, title=title, message=message,
                                confirm=False, accept_text=accept_text, hint_text=hint_text)
    if dialog.exec()==QDialog.DialogCode.Accepted:
        return dialog.password
    return None


def ask_new_password(parent, title="Set Password (PIN)", message="", accept_text="Set Password",
                     min_length=0, allow_blank=False):
    dialog=PasswordPromptDialog(parent=parent, title=title, message=message, confirm=True,
                                accept_text=accept_text, min_length=min_length, allow_blank=allow_blank)
    if dialog.exec()==QDialog.DialogCode.Accepted:
        return dialog.password
    return None


class ChangePasswordDialog(QDialog):
    """Change the settings password.

    The current password is verified by comparing password hashes.  When
    ``verify`` is provided it is called with the old password and must return
    the decrypted data (or True) so the caller can re-encrypt with the new one.
    """

    def __init__(self, config, verify=None, parent=None):
        super().__init__(parent)
        self.config=config
        self.verify=verify
        self.changed=False
        self.setWindowTitle("Change Settings Password")
        self.setModal(True)
        root=QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)
        heading=QLabel("Change Settings Password")
        heading.setStyleSheet("font-size: 12pt; font-weight: bold;")
        root.addWidget(heading)
        has_password=bool((config.data.get("security", {}) or {}).get("password"))
        info=QLabel(
            "The current password is verified by comparing its stored salted hash with the hash of what you type. "
            "Your existing data is decrypted with the old password and immediately re-encrypted with the new one, "
            "so nothing is lost and nothing is re-entered. Only the new hash is stored."
            if has_password else
            "No password is set yet. Set one to protect exported settings, exported skills and encrypted bundles. "
            "Only a salted hash of the password is stored - never the password itself."
        )
        info.setWordWrap(True)
        info.setObjectName("mutedLabel")
        root.addWidget(info)
        form=QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.old_input=None
        if has_password:
            self.old_input=QLineEdit()
            self.old_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.old_input.setPlaceholderText("Current password (PIN)")
            form.addRow("Current", self.old_input)
        self.new_input=QLineEdit()
        self.new_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.new_input.setPlaceholderText("New password (PIN)")
        form.addRow("New", self.new_input)
        self.confirm_input=QLineEdit()
        self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_input.setPlaceholderText("Repeat the new password (PIN)")
        form.addRow("Confirm", self.confirm_input)
        self.hint_input=QLineEdit()
        self.hint_input.setPlaceholderText("Optional reminder (stored in plain text)")
        self.hint_input.setText(str((config.data.get("security", {}) or {}).get("password_hint") or ""))
        form.addRow("Hint", self.hint_input)
        root.addLayout(form)
        self.show_check=QCheckBox("Show passwords")
        self.show_check.toggled.connect(self._toggle_show)
        root.addWidget(self.show_check)
        self.error_label=QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #ff5c7a;")
        root.addWidget(self.error_label)
        buttons=QDialogButtonBox()
        self.ok_button=buttons.addButton("Change Password", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        (self.old_input or self.new_input).setFocus()

    def _toggle_show(self, checked):
        mode=QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        for widget in (self.old_input, self.new_input, self.confirm_input):
            if widget is not None:
                widget.setEchoMode(mode)

    def _accept(self):
        from . import secure
        security=self.config.data.setdefault("security", {})
        old_password=(self.old_input.text() if self.old_input is not None else "")
        new_password=self.new_input.text()
        if not new_password:
            self.error_label.setText("Enter a new password (PIN).")
            return
        if len(new_password) < secure.MIN_PASSWORD_LENGTH:
            self.error_label.setText("Use at least %d characters." % secure.MIN_PASSWORD_LENGTH)
            return
        if new_password != self.confirm_input.text():
            self.error_label.setText("The two new passwords do not match.")
            return
        record=security.get("password")
        if record:
            if not secure.verify_password(old_password, record):
                self.error_label.setText("The current password is incorrect.")
                return
            if self.verify is not None:
                try:
                    self.verify(old_password, new_password)
                except secure.WrongPassword:
                    self.error_label.setText("The current password is incorrect.")
                    return
                except secure.SecureError as exc:
                    self.error_label.setText(str(exc))
                    return
        elif self.verify is not None:
            try:
                self.verify("", new_password)
            except Exception:
                pass
        security["password"]=secure.hash_password(new_password)
        security["password_hint"]=self.hint_input.text().strip()
        security["password_set"]=True
        self.config.save()
        self.changed=True
        self.accept()

    @staticmethod
    def clear_password(config, parent=None):
        """Remove the stored password hash (password protection off)."""
        security=config.data.setdefault("security", {})
        if not security.get("password"):
            QMessageBox.information(parent, "Change Settings Password", "No password is set.")
            return False
        password=ask_password(
            parent, "Remove Settings Password",
            "Enter the current password to remove it. Only the salted hash is stored, so the password itself is needed to confirm.",
            hint_text=security.get("password_hint", ""), accept_text="Remove Password"
        )
        if password is None:
            return False
        from . import secure
        if not secure.verify_password(password, security.get("password")):
            QMessageBox.warning(parent, "Remove Settings Password", "Incorrect password.")
            return False
        security["password"]=None
        security["password_set"]=False
        config.save()
        return True


class EncryptToggle(QWidget):
    """Reusable checkbox that reveals a PIN field when encryption is enabled."""

    def __init__(self, label="Encrypt this file with a password (PIN)", parent=None):
        super().__init__(parent)
        self.check=QCheckBox(label)
        self.check.setToolTip("Encrypt the exported file with a password (PIN). The same password is required to import it again.")
        self.check.setChecked(False)
        self.check.toggled.connect(self._update_placeholder)
        self.pin_input=QLineEdit()
        self.pin_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.pin_input.setPlaceholderText("Leave blank to use the saved settings password")
        self.pin_input.setEnabled(False)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.check)
        layout.addWidget(self.pin_input)

    def _update_placeholder(self, checked):
        self.pin_input.setEnabled(checked)

    def is_encrypted(self):
        return bool(self.check.isChecked())

    def password(self):
        return self.pin_input.text()

    def set_encrypted(self, value):
        self.check.setChecked(bool(value))

    def set_password(self, text):
        self.pin_input.setText(str(text or ""))

    def clear(self):
        self.check.setChecked(False)
        self.pin_input.clear()

    def set_label(self, text):
        self.check.setText(text)

    def hint(self):
        """True when a password (PIN) is enabled for this export."""
        return self.is_encrypted()
