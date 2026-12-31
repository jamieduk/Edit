import uuid
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea,
    QSpinBox, QTabWidget, QTextBrowser, QToolButton, QVBoxLayout, QWidget
)

from .agent_tools import TOOL_DEFINITIONS
from .ai_client import APIWorker, fetch_models_request, start_worker
from .config import DEFAULT_AI, DEFAULT_AI_BASE, DEFAULT_SANDBOX, PROJECT_ROOT
from .skills import SkillStore
from .skills_tab import SkillsTab
from .theme import get_palette
from .transfer_tab import TransferTab
from .widgets import ToggleSwitch


def _scroll_page(widget):
    area=QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(widget)
    return area


class AISettingsWidget(QWidget):
    back_requested=pyqtSignal()
    open_standalone_requested=pyqtSignal()
    open_preferences_requested=pyqtSignal()
    applied=pyqtSignal()
    # Emitted when an import (settings or skills) changed the stored data, so
    # the surrounding window can reload the AI pane and re-apply settings.
    settings_imported=pyqtSignal()

    def __init__(self, config, embedded=True, parent=None):
        super().__init__(parent)
        self.config=config
        self.embedded=embedded
        self._palette=get_palette(config.data.get("theme", "dark"))
        self._fetch_worker=None
        self._build_ui()
        self.set_palette(self._palette)
        self.load_from_config()

    def _build_ui(self):
        root=QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        if self.embedded:
            links=QHBoxLayout()
            self.back_button=QPushButton("← Back to Preferences")
            self.back_button.setToolTip("Return to the Preferences overview tab")
            self.back_button.clicked.connect(self.back_requested.emit)
            self.standalone_button=QPushButton("Open Standalone AI Settings Window")
            self.standalone_button.setToolTip("Open the same AI settings in a separate window")
            self.standalone_button.clicked.connect(self.open_standalone_requested.emit)
            links.addWidget(self.back_button)
            links.addWidget(self.standalone_button)
            links.addStretch(1)
            root.addLayout(links)
        self.tabs=QTabWidget()
        self.tabs.addTab(_scroll_page(self._build_connection_page()), "Connection & Model")
        self.tabs.addTab(_scroll_page(self._build_agent_page()), "Agent & Sandbox")
        self.tabs.addTab(self._build_tools_page(), "Tools")
        self.skills_tab=SkillsTab(self.config)
        self.tabs.addTab(self.skills_tab, "Skills")
        self.transfer_tab=TransferTab(self.config)
        self.transfer_tab.settings_changed.connect(self._on_settings_imported)
        self.tabs.addTab(_scroll_page(self.transfer_tab), "Export / Import")
        root.addWidget(self.tabs, 1)

    def _skill_store(self):
        store=getattr(self, "_skills_store", None)
        if store is None:
            store=SkillStore(self.config)
            self._skills_store=store
        return store

    def _on_settings_imported(self):
        """An import changed config: refresh every page and notify the window."""
        self.load_from_config()
        self.settings_imported.emit()

    def refresh_skills(self):
        """Reload the skill list from config / the skills folder."""
        store=self._skill_store()
        store.reload()
        if getattr(self, "skills_tab", None) is not None:
            self.skills_tab.reload_skills()
        if getattr(self, "transfer_tab", None) is not None:
            self.transfer_tab.refresh()
        return store

    def _on_unlimited_toggled(self, checked):
        self.unlimited_steps_label.setText("Unlimited (no step limit)" if checked else "Limited")
        if hasattr(self, "agent_steps_spin"):
            self.agent_steps_spin.setEnabled(not checked)

    def _on_auto_grant_toggled(self, checked):
        self.auto_grant_label.setText("Auto grant: ON (no prompts)" if checked else "Ask each time")

    def _field_row(self, form, label, widget, tooltip=None):
        if tooltip:
            widget.setToolTip(tooltip)
        form.addRow(label, widget)

    def _build_connection_page(self):
        page=QWidget()
        layout=QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        form=QFormLayout()
        form.setSpacing(9)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.api_base_input=QLineEdit()
        self.api_base_input.setPlaceholderText(DEFAULT_AI_BASE)
        self._field_row(form, "API Base URL", self.api_base_input, "OpenAI-compatible base URL. Chat requests use <base>/chat/completions and model listing uses <base>/models.")
        key_wrap=QWidget()
        key_layout=QVBoxLayout(key_wrap)
        key_layout.setContentsMargins(0, 0, 0, 0)
        key_layout.setSpacing(4)
        key_row=QHBoxLayout()
        key_row.setSpacing(6)
        self.api_key_input=QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("Leave blank to use OPENCODE_API_KEY")
        self.show_key_button=QToolButton()
        self.show_key_button.setText("Show")
        self.show_key_button.setCheckable(True)
        self.show_key_button.setToolTip("Show or hide the API key")
        self.show_key_button.toggled.connect(self._toggle_key_visibility)
        self.clear_key_button=QPushButton("Clear")
        self.clear_key_button.setToolTip("Clear the locally stored API key")
        self.clear_key_button.clicked.connect(self.api_key_input.clear)
        key_row.addWidget(self.api_key_input, 1)
        key_row.addWidget(self.show_key_button)
        key_row.addWidget(self.clear_key_button)
        key_layout.addLayout(key_row)
        self.key_warning=QLabel()
        self.key_warning.setWordWrap(True)
        self.key_warning.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        key_layout.addWidget(self.key_warning)
        form.addRow("API Key", key_wrap)
        model_wrap=QWidget()
        model_layout=QVBoxLayout(model_wrap)
        model_layout.setContentsMargins(0, 0, 0, 0)
        model_layout.setSpacing(4)
        model_row=QHBoxLayout()
        model_row.setSpacing(6)
        self.model_combo=QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model_combo.setToolTip("Model ID. Click Fetch Models to load the list from the API, or type a model id.")
        self.fetch_button=QPushButton("Fetch Models")
        self.fetch_button.setToolTip("GET /v1/models using the values currently entered above")
        self.fetch_button.clicked.connect(self.fetch_models)
        model_row.addWidget(self.model_combo, 1)
        model_row.addWidget(self.fetch_button)
        model_layout.addLayout(model_row)
        self.fetch_status=QLabel("")
        self.fetch_status.setWordWrap(True)
        self.fetch_status.setObjectName("mutedLabel")
        model_layout.addWidget(self.fetch_status)
        form.addRow("Model", model_wrap)
        self.user_agent_input=QLineEdit()
        self._field_row(form, "User-Agent", self.user_agent_input, "Custom User-Agent header sent with API requests.")
        session_row=QWidget()
        session_layout=QHBoxLayout(session_row)
        session_layout.setContentsMargins(0, 0, 0, 0)
        session_layout.setSpacing(6)
        self.session_input=QLineEdit()
        self.session_input.setReadOnly(True)
        self.session_input.setToolTip("Stable x-opencode-session header sent with all requests.")
        self.regenerate_session_button=QPushButton("Regenerate")
        self.regenerate_session_button.setToolTip("Generate a new stable session id")
        self.regenerate_session_button.clicked.connect(self._regenerate_session)
        session_layout.addWidget(self.session_input, 1)
        session_layout.addWidget(self.regenerate_session_button)
        form.addRow("Session Header", session_row)
        self.redact_check=QCheckBox("Redact potential secrets before sending document context (API keys, passwords, tokens)")
        form.addRow("", self.redact_check)
        self.temperature_spin=QDoubleSpinBox()
        self.temperature_spin.setRange(0.0, 2.0)
        self.temperature_spin.setSingleStep(0.1)
        self.temperature_spin.setDecimals(1)
        self.temperature_spin.setToolTip("Sampling temperature. Lower is more deterministic.")
        form.addRow("Temperature", self.temperature_spin)
        self.max_tokens_spin=QSpinBox()
        self.max_tokens_spin.setRange(0, 262144)
        self.max_tokens_spin.setSingleStep(128)
        self.max_tokens_spin.setSpecialValueText("Auto")
        self.max_tokens_spin.setToolTip("Maximum response tokens. 0 means let the server decide.")
        form.addRow("Max Tokens", self.max_tokens_spin)
        self.system_extra_input=QPlainTextEdit()
        self.system_extra_input.setFixedHeight(72)
        self.system_extra_input.setPlaceholderText("Optional extra system instructions appended to the built-in assistant prompt...")
        form.addRow("Extra Instructions", self.system_extra_input)
        layout.addLayout(form)
        layout.addStretch(1)
        return page

    def _build_agent_page(self):
        page=QWidget()
        layout=QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        form=QFormLayout()
        form.setSpacing(9)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        agent_wrap=QWidget()
        agent_layout=QHBoxLayout(agent_wrap)
        agent_layout.setContentsMargins(0, 0, 0, 0)
        agent_layout.setSpacing(8)
        self.agent_switch=ToggleSwitch()
        self.agent_label=QLabel("Agent Mode: OFF")
        self.agent_switch.toggled.connect(self._on_agent_toggled)
        agent_layout.addWidget(self.agent_switch)
        agent_layout.addWidget(self.agent_label)
        agent_layout.addStretch(1)
        form.addRow("Agent Mode", agent_wrap)
        self.mode_combo=QComboBox()
        self.mode_combo.addItem("Chat / Ask", "chat")
        self.mode_combo.addItem("Planning", "planning")
        self.mode_combo.addItem("Build / Test", "build")
        self.mode_combo.setToolTip("Default operating mode used by the AI assistant pane.")
        form.addRow("Operating Mode", self.mode_combo)
        self.agent_steps_spin=QSpinBox()
        self.agent_steps_spin.setRange(1, 999)
        self.agent_steps_spin.setValue(50)
        self.agent_steps_spin.setToolTip("Maximum agent tool-calling rounds per request (1-999, default 50). Ignored while Unlimited agent steps is ON.")
        form.addRow("Max Agent Steps", self.agent_steps_spin)
        unlimited_wrap=QWidget()
        unlimited_layout=QHBoxLayout(unlimited_wrap)
        unlimited_layout.setContentsMargins(0, 0, 0, 0)
        unlimited_layout.setSpacing(8)
        self.unlimited_steps_switch=ToggleSwitch()
        self.unlimited_steps_switch.setToolTip("Remove the step limit entirely: the agent keeps working until it finishes, however many steps that takes.")
        self.unlimited_steps_switch.toggled.connect(self._on_unlimited_toggled)
        self.unlimited_steps_label=QLabel("Limited")
        unlimited_layout.addWidget(self.unlimited_steps_switch)
        unlimited_layout.addWidget(self.unlimited_steps_label)
        unlimited_layout.addStretch(1)
        form.addRow("Unlimited Agent Steps", unlimited_wrap)
        unlimited_note=QLabel("Unlimited steps lets the agent keep going until it is done, with no maximum round count. The Max Agent Steps value (1-999, default 50) applies while unlimited steps is OFF.")
        unlimited_note.setWordWrap(True)
        unlimited_note.setObjectName("mutedLabel")
        form.addRow("", unlimited_note)
        auto_grant_wrap=QWidget()
        auto_grant_layout=QHBoxLayout(auto_grant_wrap)
        auto_grant_layout.setContentsMargins(0, 0, 0, 0)
        auto_grant_layout.setSpacing(8)
        self.auto_grant_switch=ToggleSwitch()
        self.auto_grant_switch.setToolTip("Grant permission automatically instead of showing a confirmation prompt for every file write, command and test run.")
        self.auto_grant_switch.toggled.connect(self._on_auto_grant_toggled)
        self.auto_grant_label=QLabel("Ask each time")
        auto_grant_layout.addWidget(self.auto_grant_switch)
        auto_grant_layout.addWidget(self.auto_grant_label)
        auto_grant_layout.addStretch(1)
        form.addRow("Auto Grant Permissions", auto_grant_wrap)
        auto_grant_note=QLabel("When ON, the agent's file writes, shell commands and test runs are approved without a prompt (never while Agent Mode is off). The sandbox still enforces the timeout, output cap, allowlist and blocklist, so blocked commands are still rejected.")
        auto_grant_note.setWordWrap(True)
        auto_grant_note.setObjectName("mutedLabel")
        form.addRow("", auto_grant_note)
        workspace_row=QWidget()
        workspace_layout=QHBoxLayout(workspace_row)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(6)
        self.workspace_input=QLineEdit()
        self.workspace_input.setToolTip("Folder the AI file tools can read, search and write. Paths outside this folder are rejected.")
        self.workspace_browse=QPushButton("Browse...")
        self.workspace_browse.clicked.connect(self._browse_workspace)
        workspace_layout.addWidget(self.workspace_input, 1)
        workspace_layout.addWidget(self.workspace_browse)
        form.addRow("Workspace Folder", workspace_row)
        self.workdir_mode_combo=QComboBox()
        self.workdir_mode_combo.addItem("Project / workspace folder", "project")
        self.workdir_mode_combo.addItem("Isolated temp sandbox folder", "temp")
        self.workdir_mode_combo.setToolTip("Working directory isolation for AI-run commands and tests.")
        form.addRow("Sandbox Working Dir", self.workdir_mode_combo)
        temp_row=QWidget()
        temp_layout=QHBoxLayout(temp_row)
        temp_layout.setContentsMargins(0, 0, 0, 0)
        temp_layout.setSpacing(6)
        self.temp_dir_input=QLineEdit()
        self.temp_dir_input.setToolTip("Folder used when sandbox working dir mode is Isolated temp sandbox folder.")
        self.temp_browse=QPushButton("Browse...")
        self.temp_browse.clicked.connect(self._browse_temp_dir)
        temp_layout.addWidget(self.temp_dir_input, 1)
        temp_layout.addWidget(self.temp_browse)
        form.addRow("Temp Sandbox Folder", temp_row)
        self.timeout_spin=QSpinBox()
        self.timeout_spin.setRange(1, 3600)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setToolTip("Maximum runtime for sandbox commands before they are terminated.")
        form.addRow("Command Timeout", self.timeout_spin)
        self.output_cap_spin=QSpinBox()
        self.output_cap_spin.setRange(1000, 500000)
        self.output_cap_spin.setSingleStep(1000)
        self.output_cap_spin.setSuffix(" chars")
        self.output_cap_spin.setToolTip("Maximum captured stdout and stderr size.")
        form.addRow("Output Cap", self.output_cap_spin)
        self.test_command_input=QLineEdit()
        self.test_command_input.setPlaceholderText("pytest -q")
        self.test_command_input.setToolTip("Command used by the run_tests tool and the Build/Test 'Run Tests' button.")
        form.addRow("Test Command", self.test_command_input)
        self.test_timeout_spin=QSpinBox()
        self.test_timeout_spin.setRange(1, 3600)
        self.test_timeout_spin.setSuffix(" s")
        form.addRow("Test Timeout", self.test_timeout_spin)
        self.allowlist_enabled_check=QCheckBox("Enforce command allowlist (first token of each shell segment must be listed)")
        form.addRow("", self.allowlist_enabled_check)
        self.allowlist_input=QPlainTextEdit()
        self.allowlist_input.setFixedHeight(82)
        self.allowlist_input.setPlaceholderText("python\npytest\nnode\nnpm")
        form.addRow("Allowlist", self.allowlist_input)
        self.blocklist_input=QPlainTextEdit()
        self.blocklist_input.setFixedHeight(82)
        self.blocklist_input.setPlaceholderText("One regex per line")
        form.addRow("Blocklist (regex)", self.blocklist_input)
        self.whitelist_input=QPlainTextEdit()
        self.whitelist_input.setFixedHeight(64)
        self.whitelist_input.setPlaceholderText("pytest\npython -m pytest")
        self.whitelist_input.setToolTip("Command prefixes that are auto-approved without a confirmation prompt while Agent Mode is on.")
        form.addRow("Auto-approve Whitelist", self.whitelist_input)
        whitelist_note=QLabel("Whitelisted command prefixes run without confirmation when Agent Mode is on. File writes always require explicit confirmation. The sandbox still enforces timeout, output caps, allowlist and blocklist.")
        whitelist_note.setWordWrap(True)
        whitelist_note.setObjectName("mutedLabel")
        form.addRow("", whitelist_note)
        layout.addLayout(form)
        reset_row=QHBoxLayout()
        reset_button=QPushButton("Reset Sandbox Defaults")
        reset_button.setToolTip("Restore default timeout, output caps, allowlist, blocklist and test settings")
        reset_button.clicked.connect(self._reset_sandbox_defaults)
        reset_row.addWidget(reset_button)
        reset_row.addStretch(1)
        layout.addLayout(reset_row)
        layout.addStretch(1)
        return page

    def _build_tools_page(self):
        page=QWidget()
        layout=QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        note=QLabel("Agent tools are only available while Agent Mode is ON. Planning mode can use read-only tools; Chat and Build/Test modes can also propose edits, write files and run sandboxed commands with your confirmation. Skills are prompt presets selectable in the AI assistant pane.")
        note.setWordWrap(True)
        note.setObjectName("mutedLabel")
        layout.addWidget(note)
        browser=QTextBrowser()
        browser.setOpenExternalLinks(False)
        lines=[]
        lines.append("REGISTERED TOOLS (OpenAI function calling)")
        lines.append("")
        for definition in TOOL_DEFINITIONS:
            fn=definition["function"]
            params=fn.get("parameters", {}).get("properties", {})
            param_text=", ".join(params.keys()) if params else "none"
            lines.append("- %s" % fn["name"])
            lines.append("  %s" % fn.get("description", ""))
            lines.append("  arguments: %s" % param_text)
            lines.append("")
        lines.append("SKILLS")
        lines.append("")
        lines.append("Skills are managed on the Skills tab: upload readme.md style files, rename, edit, disable with the toggle, remove, and export or import them (optionally encrypted with a password).")
        lines.append("")
        for skill in self._skill_store().skills:
            state="enabled" if skill.get("enabled", True) else "disabled"
            lines.append("- %s [%s]" % (skill["name"], state))
            lines.append("  %s" % skill.get("description", ""))
            lines.append("")
        lines.append("SECURITY NOTES")
        lines.append("")
        lines.append("- Agent Mode is OFF by default.")
        lines.append("- Read-only workspace tools run without prompts; file writes and commands require confirmation unless the command matches the auto-approve whitelist.")
        lines.append("- Commands run inside the sandbox with timeout, output caps, allowlist/blocklist, sanitized environment and a locked working directory.")
        lines.append("- Secret redaction can be enabled under Connection & Model to scrub API keys, passwords and tokens from document context before it is sent.")
        browser.setPlainText("\n".join(lines))
        layout.addWidget(browser, 1)
        return page

    def set_palette(self, palette):
        self._palette=palette
        self.agent_switch.set_colors(palette["accent"], palette["border"], "#ffffff", palette["text_muted"])
        self.unlimited_steps_switch.set_colors(palette["accent"], palette["border"], "#ffffff", palette["text_muted"])
        self.auto_grant_switch.set_colors(palette["accent"], palette["border"], "#ffffff", palette["text_muted"])
        self._refresh_key_warning()
        if self.fetch_status.text():
            self._set_fetch_status(self.fetch_status.text(), self._fetch_status_kind if hasattr(self, "_fetch_status_kind") else "muted")

    def _refresh_key_warning(self):
        env_set=bool(self.config.env_api_key())
        if env_set:
            self.key_warning.setText("OPENCODE_API_KEY environment variable detected — it is used automatically and takes priority over any key stored here (recommended).")
            self.key_warning.setStyleSheet("color: %s;" % self._palette.get("success", "#4ade80"))
        else:
            self.key_warning.setText("No OPENCODE_API_KEY environment variable detected. A key entered here is stored locally in config.json with owner-only permissions where supported. Prefer the environment variable for better security.")
            self.key_warning.setStyleSheet("color: %s;" % self._palette.get("warning", "#fbbf24"))

    def _set_fetch_status(self, text, kind="muted"):
        self._fetch_status_kind=kind
        colors={
            "muted": self._palette.get("text_muted", "#8aa5c6"),
            "success": self._palette.get("success", "#4ade80"),
            "error": self._palette.get("danger", "#ff5c7a")
        }
        self.fetch_status.setText(text)
        self.fetch_status.setStyleSheet("color: %s;" % colors.get(kind, colors["muted"]))

    def _toggle_key_visibility(self, checked):
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password)
        self.show_key_button.setText("Hide" if checked else "Show")

    def _regenerate_session(self):
        self.session_input.setText(str(uuid.uuid4()))

    def _on_agent_toggled(self, checked):
        self.agent_label.setText("Agent Mode: ON" if checked else "Agent Mode: OFF")

    def _browse_workspace(self):
        start=self.workspace_input.text().strip() or str(PROJECT_ROOT)
        folder=QFileDialog.getExistingDirectory(self, "Select Workspace Folder", start)
        if folder:
            self.workspace_input.setText(folder)

    def _browse_temp_dir(self):
        start=self.temp_dir_input.text().strip() or str(Path.home())
        folder=QFileDialog.getExistingDirectory(self, "Select Temp Sandbox Folder", start)
        if folder:
            self.temp_dir_input.setText(folder)

    def _reset_sandbox_defaults(self):
        self.timeout_spin.setValue(int(DEFAULT_SANDBOX["timeout"]))
        self.output_cap_spin.setValue(int(DEFAULT_SANDBOX["output_cap"]))
        index=self.workdir_mode_combo.findData(DEFAULT_SANDBOX["workdir_mode"])
        if index>=0:
            self.workdir_mode_combo.setCurrentIndex(index)
        self.temp_dir_input.setText(DEFAULT_SANDBOX["temp_dir"])
        self.allowlist_enabled_check.setChecked(bool(DEFAULT_SANDBOX["allowlist_enabled"]))
        self.allowlist_input.setPlainText("\n".join(DEFAULT_SANDBOX["allowlist"]))
        self.blocklist_input.setPlainText("\n".join(DEFAULT_SANDBOX["blocklist"]))
        self.whitelist_input.setPlainText("\n".join(DEFAULT_SANDBOX["whitelist"]))
        self.test_command_input.setText(DEFAULT_SANDBOX["test_command"])
        self.test_timeout_spin.setValue(int(DEFAULT_SANDBOX["test_timeout"]))
        self._set_fetch_status("Sandbox defaults restored (not saved yet).", "muted")

    def load_from_config(self):
        ai=self.config.data.get("ai", {})
        sb=self.config.data.get("sandbox", {})
        if hasattr(self, "skills_tab"):
            self.skills_tab.reload_skills()
        if hasattr(self, "transfer_tab"):
            self.transfer_tab.refresh()
        self.api_base_input.setText(ai.get("api_base") or DEFAULT_AI_BASE)
        self.api_key_input.setText(ai.get("api_key") or "")
        self.show_key_button.setChecked(False)
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.show_key_button.setText("Show")
        model=ai.get("model") or ""
        self.model_combo.clear()
        if model:
            self.model_combo.addItem(model)
            self.model_combo.setCurrentText(model)
        else:
            self.model_combo.setEditText("")
        line_edit=self.model_combo.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("Click Fetch Models or type a model id")
        self.user_agent_input.setText(ai.get("user_agent") or DEFAULT_AI["user_agent"])
        self.session_input.setText(ai.get("session_id") or self.config.ensure_session_id())
        self.redact_check.setChecked(bool(ai.get("redact_secrets", True)))
        self.temperature_spin.setValue(float(ai.get("temperature", 0.2)))
        self.max_tokens_spin.setValue(int(ai.get("max_tokens", 0) or 0))
        self.system_extra_input.setPlainText(ai.get("system_prompt_extra") or "")
        self.agent_switch.blockSignals(True)
        self.agent_switch.setChecked(bool(ai.get("agent_mode", False)))
        self.agent_switch.blockSignals(False)
        self._on_agent_toggled(self.agent_switch.isChecked())
        mode_index=self.mode_combo.findData(ai.get("mode", "chat"))
        self.mode_combo.setCurrentIndex(mode_index if mode_index>=0 else 0)
        self.agent_steps_spin.setValue(max(1, min(999, int(ai.get("agent_max_steps", 50) or 50))))
        unlimited=bool(ai.get("unlimited_steps", False))
        self.unlimited_steps_switch.blockSignals(True)
        self.unlimited_steps_switch.setChecked(unlimited)
        self.unlimited_steps_switch.blockSignals(False)
        self._on_unlimited_toggled(unlimited)
        auto_grant=bool(ai.get("auto_grant_permissions", False))
        self.auto_grant_switch.blockSignals(True)
        self.auto_grant_switch.setChecked(auto_grant)
        self.auto_grant_switch.blockSignals(False)
        self._on_auto_grant_toggled(auto_grant)
        self.workspace_input.setText(ai.get("workspace") or str(PROJECT_ROOT))
        index=self.workdir_mode_combo.findData(sb.get("workdir_mode", "project"))
        self.workdir_mode_combo.setCurrentIndex(index if index>=0 else 0)
        self.temp_dir_input.setText(sb.get("temp_dir") or DEFAULT_SANDBOX["temp_dir"])
        self.timeout_spin.setValue(int(sb.get("timeout", 15) or 15))
        self.output_cap_spin.setValue(int(sb.get("output_cap", 20000) or 20000))
        self.test_command_input.setText(sb.get("test_command") or "pytest -q")
        self.test_timeout_spin.setValue(int(sb.get("test_timeout", 120) or 120))
        self.allowlist_enabled_check.setChecked(bool(sb.get("allowlist_enabled", True)))
        self.allowlist_input.setPlainText("\n".join(sb.get("allowlist", DEFAULT_SANDBOX["allowlist"]) or []))
        self.blocklist_input.setPlainText("\n".join(sb.get("blocklist", DEFAULT_SANDBOX["blocklist"]) or []))
        self.whitelist_input.setPlainText("\n".join(sb.get("whitelist", []) or []))
        self._refresh_key_warning()

    def apply_to_config(self):
        ai=self.config.data.setdefault("ai", {})
        sb=self.config.data.setdefault("sandbox", {})
        ai["api_base"]=self.api_base_input.text().strip() or DEFAULT_AI_BASE
        ai["api_key"]=self.api_key_input.text().strip()
        ai["model"]=self.model_combo.currentText().strip()
        ai["user_agent"]=self.user_agent_input.text().strip() or DEFAULT_AI["user_agent"]
        session_id=self.session_input.text().strip() or str(uuid.uuid4())
        ai["session_id"]=session_id
        ai["redact_secrets"]=bool(self.redact_check.isChecked())
        ai["temperature"]=float(self.temperature_spin.value())
        ai["max_tokens"]=int(self.max_tokens_spin.value())
        ai["system_prompt_extra"]=self.system_extra_input.toPlainText()
        ai["agent_mode"]=bool(self.agent_switch.isChecked())
        ai["mode"]=self.mode_combo.currentData() or "chat"
        ai["agent_max_steps"]=int(self.agent_steps_spin.value())
        ai["unlimited_steps"]=bool(self.unlimited_steps_switch.isChecked())
        ai["auto_grant_permissions"]=bool(self.auto_grant_switch.isChecked())
        workspace=self.workspace_input.text().strip()
        if not workspace or not Path(workspace).expanduser().is_dir():
            workspace=str(PROJECT_ROOT)
        ai["workspace"]=str(Path(workspace).expanduser())
        sb["workdir_mode"]=self.workdir_mode_combo.currentData() or "project"
        temp_dir=self.temp_dir_input.text().strip() or DEFAULT_SANDBOX["temp_dir"]
        sb["temp_dir"]=temp_dir
        sb["timeout"]=int(self.timeout_spin.value())
        sb["output_cap"]=int(self.output_cap_spin.value())
        sb["allowlist_enabled"]=bool(self.allowlist_enabled_check.isChecked())
        sb["allowlist"]=[line.strip() for line in self.allowlist_input.toPlainText().splitlines() if line.strip()]
        sb["blocklist"]=[line.strip() for line in self.blocklist_input.toPlainText().splitlines() if line.strip()]
        sb["whitelist"]=[line.strip() for line in self.whitelist_input.toPlainText().splitlines() if line.strip()]
        sb["test_command"]=self.test_command_input.text().strip() or "pytest -q"
        sb["test_timeout"]=int(self.test_timeout_spin.value())
        self.config.save()
        self._refresh_key_warning()
        self.applied.emit()

    def fetch_models(self):
        base=self.api_base_input.text().strip() or DEFAULT_AI_BASE
        key=self.api_key_input.text().strip() or self.config.env_api_key()
        user_agent=self.user_agent_input.text().strip() or DEFAULT_AI["user_agent"]
        session_id=self.session_input.text().strip() or self.config.ensure_session_id()
        if not key:
            self._set_fetch_status("Enter an API key or set OPENCODE_API_KEY first.", "error")
            return
        self.fetch_button.setEnabled(False)
        self._set_fetch_status("Fetching models...", "muted")
        worker=APIWorker(fetch_models_request, args=(base, key, user_agent, session_id))
        self._fetch_worker=worker
        worker.succeeded.connect(self._on_models_fetched)
        worker.failed.connect(self._on_models_failed)
        start_worker(worker)

    def _on_models_fetched(self, models):
        self.fetch_button.setEnabled(True)
        current=self.model_combo.currentText().strip()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(list(models))
        if current:
            if current not in models:
                self.model_combo.insertItem(0, current)
            self.model_combo.setCurrentText(current)
        elif models:
            self.model_combo.setCurrentText(models[0])
        self.model_combo.blockSignals(False)
        self._set_fetch_status("Loaded %d model%s." % (len(models), "" if len(models)==1 else "s"), "success")

    def _on_models_failed(self, message):
        self.fetch_button.setEnabled(True)
        self._set_fetch_status("Model fetch failed: %s" % message, "error")


class AISettingsDialog(QDialog):
    saved=pyqtSignal()
    applied=pyqtSignal()
    settings_imported=pyqtSignal()

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config=config
        self.open_preferences=False
        self.setWindowTitle("AI Settings — Edit-Editor")
        self.setModal(True)
        self.resize(800, 720)
        root=QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)
        title=QLabel("AI Settings")
        title.setStyleSheet("font-size: 14pt; font-weight: bold;")
        subtitle=QLabel("Configure the OpenCode Go-compatible AI endpoint, model, agent mode, sandbox and security. AI Settings is also available as a tab inside Preferences.")
        subtitle.setWordWrap(True)
        subtitle.setObjectName("mutedLabel")
        root.addWidget(title)
        root.addWidget(subtitle)
        self.widget=AISettingsWidget(config, embedded=False)
        self.widget.applied.connect(self.applied.emit)
        self.widget.settings_imported.connect(self.settings_imported.emit)
        root.addWidget(self.widget, 1)
        footer=QHBoxLayout()
        self.open_preferences_button=QPushButton("Open Preferences...")
        self.open_preferences_button.setToolTip("Open the normal Edit-Editor Preferences window")
        self.open_preferences_button.clicked.connect(self._open_preferences)
        footer.addWidget(self.open_preferences_button)
        footer.addStretch(1)
        cancel_button=QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        save_button=QPushButton("Save")
        save_button.setObjectName("primaryButton")
        save_button.setDefault(True)
        save_button.clicked.connect(self._save)
        footer.addWidget(cancel_button)
        footer.addWidget(save_button)
        root.addLayout(footer)

    def _open_preferences(self):
        self.open_preferences=True
        self.accept()

    def _save(self):
        self.widget.apply_to_config()
        self.saved.emit()
        self.accept()
