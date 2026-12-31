"""The Skills tab used inside AI Settings.

Lets you upload readme.md style skill files, rename, edit, disable (toggle)
and remove them, and export / import single skills or the whole library -
optionally encrypted with a password (PIN).
"""

import copy

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget
)

from . import secure, transfer
from .skills import (
    SKILL_EXTENSIONS, merge_skills, normalise_skill, parse_skills_bundle,
    remove_skill_file, save_skill_file, skill_from_markdown, skill_to_markdown, slugify
)
from .transfer_dialogs import EncryptToggle, ask_password
from .widgets import ToggleSwitch


class SkillsTab(QWidget):
    """Manage AI skills: upload, edit, rename, enable/disable, remove, import/export."""

    skills_changed=pyqtSignal()
    status_message=pyqtSignal(str)

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config=config
        self._loading=False
        self._skills=[]
        self._build_ui()
        self.reload_skills()

    # ------------------------------------------------------------------ UI ---
    def _build_ui(self):
        root=QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        note=QLabel(
            "Skills are prompt presets. Upload readme.md style files (YAML front matter with name / description, "
            "then the instruction body), rename or edit them, and switch a skill off with its toggle instead of "
            "removing it. Disabled skills stay in the list but are never sent to the AI. "
            "Skills can be exported and imported on their own, and they are always included in AI and full settings export."
        )
        note.setWordWrap(True)
        note.setObjectName("mutedLabel")
        root.addWidget(note)

        upload_row=QHBoxLayout()
        upload_row.setSpacing(6)
        self.upload_button=QPushButton("Upload Skill File(s)...")
        self.upload_button.setToolTip("Upload readme.md style skill files (.md, .markdown, .txt, .skill)")
        self.upload_button.clicked.connect(self.upload_files)
        self.new_button=QPushButton("New Skill")
        self.new_button.setToolTip("Create a new empty skill")
        self.new_button.clicked.connect(self.new_skill)
        upload_row.addWidget(self.upload_button)
        upload_row.addWidget(self.new_button)
        upload_row.addStretch(1)
        self.count_label=QLabel("")
        self.count_label.setObjectName("mutedLabel")
        upload_row.addWidget(self.count_label)
        root.addLayout(upload_row)

        splitter=QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        left=QWidget()
        left_layout=QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)
        self.skill_list=QListWidget()
        self.skill_list.setMinimumWidth(210)
        self.skill_list.currentRowChanged.connect(self._on_selection_changed)
        left_layout.addWidget(self.skill_list, 1)
        left_buttons=QHBoxLayout()
        left_buttons.setSpacing(6)
        self.toggle_button=QPushButton("Disable")
        self.toggle_button.setToolTip("Enable or disable the selected skill without removing it")
        self.toggle_button.clicked.connect(self.toggle_selected)
        self.remove_button=QPushButton("Remove")
        self.remove_button.setToolTip("Remove the selected skill (built-in skills can be re-added with Restore Built-ins)")
        self.remove_button.clicked.connect(self.remove_selected)
        left_buttons.addWidget(self.toggle_button)
        left_buttons.addWidget(self.remove_button)
        left_layout.addLayout(left_buttons)
        splitter.addWidget(left)

        right=QWidget()
        right_layout=QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)
        form=QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.name_input=QLineEdit()
        self.name_input.setPlaceholderText("Skill name")
        self.name_input.setToolTip("Displayed in the AI pane skill selector. Renaming updates the list and the exported file name.")
        self.description_input=QLineEdit()
        self.description_input.setPlaceholderText("Short description shown in the selector tooltip")
        form.addRow("Name", self.name_input)
        form.addRow("Description", self.description_input)
        self.enabled_switch=ToggleSwitch()
        self.enabled_label=QLabel("Enabled")
        self.enabled_switch.toggled.connect(self._on_enabled_toggled)
        enabled_row=QWidget()
        enabled_layout=QHBoxLayout(enabled_row)
        enabled_layout.setContentsMargins(0, 0, 0, 0)
        enabled_layout.setSpacing(8)
        enabled_layout.addWidget(self.enabled_switch)
        enabled_layout.addWidget(self.enabled_label)
        enabled_layout.addStretch(1)
        form.addRow("Enabled", enabled_row)
        right_layout.addLayout(form)
        self.source_label=QLabel("")
        self.source_label.setObjectName("mutedLabel")
        self.source_label.setWordWrap(True)
        right_layout.addWidget(self.source_label)
        body_label=QLabel("Instruction (readme.md body — markdown is allowed):")
        body_label.setObjectName("mutedLabel")
        right_layout.addWidget(body_label)
        self.body_input=QPlainTextEdit()
        self.body_input.setPlaceholderText("# Skill Name\n\nExplain the purpose of the skill, then the instruction text sent to the AI...")
        mono=QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.TypeWriter)
        self.body_input.setFont(mono)
        right_layout.addWidget(self.body_input, 1)
        edit_buttons=QHBoxLayout()
        edit_buttons.setSpacing(6)
        self.save_button=QPushButton("Save Skill")
        self.save_button.setObjectName("primaryButton")
        self.save_button.setToolTip("Save changes to this skill (name, description, toggle and instruction)")
        self.save_button.clicked.connect(self.save_selected)
        self.revert_button=QPushButton("Revert")
        self.revert_button.setToolTip("Discard unsaved changes to this skill")
        self.revert_button.clicked.connect(self.reload_skills)
        self.export_one_button=QPushButton("Export Skill...")
        self.export_one_button.setToolTip("Export the selected skill as a readme.md style file (optionally encrypted)")
        self.export_one_button.clicked.connect(self.export_selected_skill)
        edit_buttons.addWidget(self.save_button)
        edit_buttons.addWidget(self.revert_button)
        edit_buttons.addWidget(self.export_one_button)
        edit_buttons.addStretch(1)
        right_layout.addLayout(edit_buttons)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([230, 520])
        root.addWidget(splitter, 1)

        line=QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        root.addWidget(line)

        self.encrypt_toggle=EncryptToggle("Encrypt skills on export with a password (PIN)")
        root.addWidget(self.encrypt_toggle)

        io_row=QHBoxLayout()
        io_row.setSpacing(6)
        self.export_all_button=QPushButton("Export All Skills...")
        self.export_all_button.setToolTip("Export every skill as a JSON bundle (or markdown library)")
        self.export_all_button.clicked.connect(self.export_all_skills)
        self.export_md_button=QPushButton("Export as Markdown...")
        self.export_md_button.setToolTip("Export every skill as one combined readme.md style document")
        self.export_md_button.clicked.connect(self.export_all_markdown)
        self.import_button=QPushButton("Import Skills...")
        self.import_button.setToolTip("Import a skills bundle (JSON or readme.md) - encrypted bundles prompt for the password")
        self.import_button.clicked.connect(self.import_skills)
        self.restore_button=QPushButton("Restore Built-ins")
        self.restore_button.setToolTip("Re-add any removed built-in skills and re-enable them")
        self.restore_button.clicked.connect(self.restore_builtins)
        for button in (self.export_all_button, self.export_md_button, self.import_button, self.restore_button):
            io_row.addWidget(button)
        io_row.addStretch(1)
        root.addLayout(io_row)
        self.status_label=QLabel("")
        self.status_label.setObjectName("mutedLabel")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

    # -------------------------------------------------------------- helpers ---
    def _set_status(self, text, kind="muted"):
        palette={"muted": "#8aa5c6", "success": "#4ade80", "error": "#ff5c7a"}
        self.status_label.setText(text)
        self.status_label.setStyleSheet("color: %s;" % palette.get(kind, palette["muted"]))
        if kind in ("success", "error"):
            self.status_message.emit(text)

    def _current_saved_password(self):
        security=self.config.data.get("security", {}) or {}
        record=security.get("password")
        if not record:
            return "", False
        return "", True

    def _selected_skill(self):
        row=self.skill_list.currentRow()
        if 0<=row<len(self._skills):
            return self._skills[row]
        return None

    def _persist_skill_list(self):
        """Write the working skill list into config and refresh the library files."""
        entries=[]
        for index, skill in enumerate(self._skills):
            entry=normalise_skill(skill, index) or {
                "id": "skill_%d" % index, "name": "Untitled Skill", "description": "",
                "instruction": "", "enabled": True, "builtin": False, "source": "user",
                "filename": "", "body": ""
            }
            entry["id"]=skill.get("id") or entry["id"]
            entries.append(entry)
        ai=self.config.data.setdefault("ai", {})
        ai["skills"]=entries
        ai["disabled_skills"]=[skill["id"] for skill in entries if not skill.get("enabled", True)]
        self.config.save()
        for skill in entries:
            if skill.get("filename") or not skill.get("builtin"):
                try:
                    path=save_skill_file(skill)
                    skill["filename"]=path.name
                except OSError as exc:
                    self._set_status("Could not write skill file: %s" % exc, "error")
        self._skills=entries
        self.skills_changed.emit()

    # --------------------------------------------------------------- loading ---
    def reload_skills(self, select_id=None):
        self._loading=True
        current=self._selected_skill()
        if select_id is None and current is not None:
            select_id=current.get("id")
        self._skills=merge_skills(self.config)
        self.skill_list.clear()
        for skill in self._skills:
            label=skill.get("name") or skill.get("id")
            if not skill.get("enabled", True):
                label="%s  (disabled)" % label
            item=QListWidgetItem(label)
            tip=skill.get("description") or skill.get("instruction") or ""
            item.setToolTip(tip)
            item.setData(Qt.ItemDataRole.UserRole, skill.get("id"))
            self.skill_list.addItem(item)
        enabled_count=len([s for s in self._skills if s.get("enabled", True)])
        self.count_label.setText("%d skill%s (%d enabled)" % (
            len(self._skills), "" if len(self._skills)==1 else "s", enabled_count))
        row=0
        if select_id:
            for index, skill in enumerate(self._skills):
                if skill.get("id")==select_id:
                    row=index
                    break
        self._loading=False
        if self._skills:
            self.skill_list.setCurrentRow(row)
            self._load_into_editor(self._skills[row])
        else:
            self._load_into_editor(None)
            self._set_status("No skills yet. Use Upload Skill File(s) or New Skill to add one.", "muted")

    def _load_into_editor(self, skill):
        self._loading=True
        enabled=bool(skill.get("enabled", True)) if skill else True
        self.name_input.setText(skill.get("name", "") if skill else "")
        self.description_input.setText(skill.get("description", "") if skill else "")
        self.body_input.setPlainText(skill.get("instruction", "") if skill else "")
        self.enabled_switch.blockSignals(True)
        self.enabled_switch.setChecked(enabled)
        self.enabled_switch.blockSignals(False)
        self.enabled_label.setText("Enabled" if enabled else "Disabled (not sent to the AI)")
        for widget in (self.name_input, self.description_input, self.body_input, self.enabled_switch,
                       self.save_button, self.revert_button, self.toggle_button, self.remove_button,
                       self.export_one_button):
            widget.setEnabled(skill is not None)
        if skill is None:
            self.source_label.setText("")
        else:
            source=skill.get("source") or ("builtin" if skill.get("builtin") else "user")
            filename=skill.get("filename") or "(not saved to disk)"
            self.source_label.setText("Source: %s · File: %s · Id: %s" % (source, filename, skill.get("id")))
        self._loading=False

    def _on_selection_changed(self, _row):
        if self._loading:
            return
        skill=self._selected_skill()
        self._load_into_editor(skill)
        if skill is not None:
            self._set_status("Editing '%s'." % (skill.get("name") or skill.get("id")), "muted")

    def _on_enabled_toggled(self, checked):
        if self._loading:
            return
        self.enabled_label.setText("Enabled" if checked else "Disabled (not sent to the AI)")
        skill=self._selected_skill()
        if skill is None:
            return
        skill["enabled"]=bool(checked)
        self._persist_skill_list()
        self.reload_skills(select_id=skill.get("id"))
        self._set_status("'%s' is now %s." % (skill.get("name"), "enabled" if checked else "disabled"),
                         "success" if checked else "muted")

    # ---------------------------------------------------------------- actions ---
    def new_skill(self):
        skill={
            "id": slugify("new_skill_%d" % (len(self._skills)+1)),
            "name": "New Skill %d" % (len(self._skills)+1),
            "description": "Describe what this skill does.",
            "instruction": "# New Skill\n\nWrite the instruction sent to the AI here.",
            "enabled": True, "builtin": False, "source": "user",
            "filename": "new_skill_%d.md" % (len(self._skills)+1), "body": ""
        }
        used={item.get("id") for item in self._skills}
        base=skill["id"]
        suffix=2
        while skill["id"] in used:
            skill["id"]="%s_%d" % (base, suffix)
            suffix += 1
        self._skills.append(skill)
        self._persist_skill_list()
        self.reload_skills(select_id=skill["id"])
        self.name_input.setFocus()
        self.name_input.selectAll()
        self._set_status("New skill created - give it a name and instruction, then click Save Skill.", "success")

    def upload_files(self, paths=None):
        if paths is None:
            filters="Skill files (%s);;Markdown (*.md *.markdown);;Text (*.txt);;All files (*)" % " ".join(
                "*%s" % ext for ext in SKILL_EXTENSIONS)
            paths, _filter=QFileDialog.getOpenFileNames(self, "Upload Skill File(s)", "", filters)
        if not paths:
            return 0
        added=0
        errors=[]
        for path in paths:
            try:
                text=transfer.read_text(path)
            except OSError as exc:
                errors.append("%s: %s" % (path, exc))
                continue
            incoming=parse_skills_bundle(text) if text.lstrip().startswith("# Edit-Editor Skills") else []
            if not incoming:
                skill=skill_from_markdown(text, source_path=path)
                if not skill.get("instruction"):
                    errors.append("%s: no instruction text found" % path)
                    continue
                incoming=[skill]
            for skill in incoming:
                normalised=normalise_skill(skill, len(self._skills))
                if normalised is None:
                    continue
                normalised["source"]="user"
                normalised["builtin"]=False
                normalised["filename"]="%s.md" % slugify(normalised.get("name") or normalised["id"])
                used={item.get("id") for item in self._skills}
                base=normalised["id"]
                suffix=2
                while normalised["id"] in used:
                    normalised["id"]="%s_%d" % (base, suffix)
                    suffix += 1
                self._skills.append(normalised)
                added += 1
        if added:
            self._persist_skill_list()
            self.reload_skills(select_id=self._skills[-1].get("id"))
            self._set_status("Uploaded %d skill%s from file%s." % (added, "" if added==1 else "s", "" if added==1 else "s"), "success")
        if errors:
            QMessageBox.warning(self, "Upload Skill File(s)", "Some files could not be read:\n\n%s" % "\n".join(errors[:10]))
        if not added and not errors:
            self._set_status("No skill files were selected.", "muted")
        return added

    def save_selected(self):
        skill=self._selected_skill()
        if skill is None:
            return
        name=self.name_input.text().strip()
        if not name:
            self._set_status("Give the skill a name before saving.", "error")
            return
        skill["name"]=name
        skill["description"]=self.description_input.text().strip()
        skill["instruction"]=self.body_input.toPlainText().strip()
        skill["enabled"]=bool(self.enabled_switch.isChecked())
        if not skill.get("instruction"):
            skill["instruction"]=skill["description"]
        if not skill.get("id"):
            skill["id"]=slugify(name)
        if not skill.get("filename"):
            skill["filename"]="%s.md" % slugify(name)
        self._persist_skill_list()
        self.reload_skills(select_id=skill["id"])
        self._set_status("Saved '%s'." % name, "success")

    def toggle_selected(self):
        skill=self._selected_skill()
        if skill is None:
            return
        self.enabled_switch.setChecked(not self.enabled_switch.isChecked())

    def remove_selected(self):
        skill=self._selected_skill()
        if skill is None:
            return
        name=skill.get("name") or skill.get("id")
        if skill.get("builtin"):
            question=("Remove the built-in skill '%s'?\n\nIt can be re-added later with Restore Built-ins." % name)
        else:
            question=("Remove the skill '%s'?\n\nIts skill file in the skills folder will also be deleted." % name)
        if QMessageBox.question(self, "Remove Skill", question)!=QMessageBox.StandardButton.Yes:
            return
        if not skill.get("builtin"):
            remove_skill_file(skill.get("filename"))
        self._skills=[item for item in self._skills if item.get("id")!=skill.get("id")]
        self._persist_skill_list()
        self.reload_skills()
        self._set_status("Removed '%s'." % name, "success")

    def restore_builtins(self):
        from .skills import default_builtin_entries
        existing={skill.get("id") for skill in self._skills}
        restored=0
        for entry in default_builtin_entries():
            if entry["id"] in existing:
                for skill in self._skills:
                    if skill.get("id")==entry["id"]:
                        skill["enabled"]=True
                        break
                continue
            self._skills.append(entry)
            restored += 1
        self._persist_skill_list()
        self.reload_skills()
        self._set_status("Built-in skills restored and re-enabled.", "success")

    # --------------------------------------------------------------- import/export ---
    def _export_password(self):
        """Return (password or None, cancelled)."""
        if not self.encrypt_toggle.is_encrypted():
            return None, False
        typed=self.encrypt_toggle.password()
        if typed:
            if len(typed) < secure.MIN_PASSWORD_LENGTH:
                QMessageBox.warning(self, "Encrypt Export",
                                    "Use at least %d characters for the password (PIN)." % secure.MIN_PASSWORD_LENGTH)
                return None, True
            return typed, False
        password=ask_password(
            self, "Encrypt Export",
            "Enter the password (PIN) used to encrypt this export. You need the same password to import it again.",
            accept_text="Encrypt"
        )
        if password is None:
            return None, True
        if len(password) < secure.MIN_PASSWORD_LENGTH:
            QMessageBox.warning(self, "Encrypt Export",
                                "Use at least %d characters for the password (PIN)." % secure.MIN_PASSWORD_LENGTH)
            return None, True
        return password, False

    def export_selected_skill(self):
        skill=self._selected_skill()
        if skill is None:
            return
        password, cancelled=self._export_password()
        if cancelled:
            return
        markdown=skill_to_markdown(skill)
        default_name=transfer.skill_filename(skill)
        filters="Markdown skill (*.md);;Encrypted skill (*.skillenc);;All files (*)"
        path, _filter=QFileDialog.getSaveFileName(self, "Export Skill", default_name, filters)
        if not path:
            return
        try:
            if password:
                envelope=secure.encrypt_json({"scope": "skill", "skill": skill}, password)
                payload={"format": transfer.BUNDLE_FORMAT, "version": transfer.BUNDLE_VERSION,
                         "scope": "skill", "encrypted": True, "crypto": envelope["crypto"],
                         "payload": {"ciphertext": envelope["ciphertext"], "tag": envelope["tag"]}}
                transfer.save_text(path, transfer.bundle_text(payload))
            else:
                transfer.save_text(path, markdown)
        except Exception as exc:
            QMessageBox.warning(self, "Export Skill", "Export failed: %s" % exc)
            return
        self._set_status("Exported '%s' to %s%s." % (
            skill.get("name"), path, " (encrypted)" if password else ""), "success")

    def export_all_skills(self):
        password, cancelled=self._export_password()
        if cancelled:
            return
        try:
            bundle=transfer.skills_export_json(self.config, password)
        except Exception as exc:
            QMessageBox.warning(self, "Export Skills", "Export failed: %s" % exc)
            return
        default_name=transfer.suggested_filename("skills" if False else "all", encrypted=bool(password))
        path, _filter=QFileDialog.getSaveFileName(
            self, "Export All Skills", default_name,
            "Skill bundle (*.json);;Encrypted skill bundle (*.enc);;All files (*)")
        if not path:
            return
        try:
            transfer.save_text(path, transfer.bundle_text(bundle))
        except OSError as exc:
            QMessageBox.warning(self, "Export Skills", "Could not write the file: %s" % exc)
            return
        self._set_status("Exported %d skill%s to %s%s." % (
            len(self._skills), "" if len(self._skills)==1 else "s", path,
            " (encrypted)" if password else ""), "success")

    def export_all_markdown(self):
        password, cancelled=self._export_password()
        if cancelled:
            return
        path, _filter=QFileDialog.getSaveFileName(
            self, "Export Skills as Markdown", "edit-editor-skills.md",
            "Markdown (*.md);;Encrypted file (*.enc);;All files (*)")
        if not path:
            return
        try:
            if password:
                envelope=secure.encrypt_json({"scope": "skills-md",
                                              "markdown": self.skills_markdown()}, password)
                payload={"format": transfer.BUNDLE_FORMAT, "version": transfer.BUNDLE_VERSION,
                         "scope": "skills", "encrypted": True, "crypto": envelope["crypto"],
                         "payload": {"ciphertext": envelope["ciphertext"], "tag": envelope["tag"]}}
                transfer.save_text(path, transfer.bundle_text(payload))
            else:
                transfer.save_text(path, self.skills_markdown())
        except Exception as exc:
            QMessageBox.warning(self, "Export Skills", "Export failed: %s" % exc)
            return
        self._set_status("Exported markdown skill library to %s%s." % (path, " (encrypted)" if password else ""), "success")

    def skills_markdown(self):
        from .skills import skills_to_markdown_bundle
        return skills_to_markdown_bundle(self.config)

    def import_skills(self, path=None):
        if path is None:
            path, _filter=QFileDialog.getOpenFileName(
                self, "Import Skills", "",
                "Skill files (*.json *.md *.markdown *.txt *.skill *.enc);;All files (*)")
        if not path:
            return
        try:
            text=transfer.read_text(path)
        except OSError as exc:
            QMessageBox.warning(self, "Import Skills", "Could not read the file: %s" % exc)
            return
        password=None
        try:
            info=transfer.describe_bundle(text)
            if info["encrypted"]:
                hint=str((self.config.data.get("security", {}) or {}).get("password_hint") or "")
                password=ask_password(
                    self, "Decrypt Skills",
                    "This skills file is encrypted. Enter the same password (PIN) used when it was exported.",
                    hint_text=hint, accept_text="Decrypt & Import"
                )
                if password is None:
                    return
                bundle, body=transfer.decrypt_bundle(text, password)
                if body.get("scope")=="skills-md" and body.get("markdown"):
                    skills=[normalise_skill(s, i) for i, s in enumerate(parse_skills_bundle(body["markdown"]))]
                    summary=transfer.apply_import(
                        self.config, {"scope": "skills", "settings": {}, "skills": [s for s in skills if s]},
                        scope_override="skills", include_skills=True)
                else:
                    summary=transfer.apply_import(
                        self.config, {"scope": "skills", "settings": {}, "skills": body.get("skills") or []},
                        scope_override="skills", include_skills=True)
            else:
                summary=transfer.import_skills_text(self.config, text)
        except secure.WrongPassword:
            QMessageBox.warning(self, "Import Skills", "Incorrect password. Nothing was imported.")
            return
        except secure.PasswordRequired as exc:
            QMessageBox.warning(self, "Import Skills", str(exc))
            return
        except (transfer.TransferError, secure.CorruptData) as exc:
            QMessageBox.warning(self, "Import Skills", str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, "Import Skills", "Import failed: %s" % exc)
            return
        self.reload_skills()
        self.skills_changed.emit()
        self._set_status("Imported %d skill%s%s." % (
            summary.get("skills", 0), "" if summary.get("skills", 0)==1 else "s",
            " (decrypted)" if password else ""), "success")

    def prompt_saved_password_hint(self):
        security=self.config.data.get("security", {}) or {}
        return str(security.get("password_hint") or "")
