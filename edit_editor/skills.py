SKILLS=[
    {
        "id": "explain",
        "name": "Explain Code",
        "description": "Explain what the selected code or document does, step by step.",
        "instruction": "Explain the following text/code clearly and concisely. Cover its purpose, structure, important logic, and any non-obvious details."
    },
    {
        "id": "review",
        "name": "Code Review",
        "description": "Review code for bugs, security issues, performance, and readability.",
        "instruction": "Review the following code like a senior engineer. Identify bugs, security issues, edge cases, performance problems and readability improvements. Give specific, actionable fixes."
    },
    {
        "id": "refactor",
        "name": "Refactor",
        "description": "Suggest a cleaner, safer refactoring.",
        "instruction": "Refactor the following code for clarity, maintainability and correctness while preserving behavior. Return the improved code in fenced blocks and explain the main changes."
    },
    {
        "id": "tests",
        "name": "Add Tests",
        "description": "Generate unit tests for the code.",
        "instruction": "Write thorough automated tests for the following code, covering normal cases, edge cases and errors. Return the test code in fenced blocks and explain how to run them."
    },
    {
        "id": "fix",
        "name": "Fix Bug",
        "description": "Diagnose and fix a bug in the code.",
        "instruction": "Find and fix the bug in the following code. Explain the root cause, provide the corrected code, and mention how to verify the fix."
    },
    {
        "id": "document",
        "name": "Document",
        "description": "Add clear documentation or docstrings.",
        "instruction": "Add clear, useful documentation and comments to the following code. Keep it accurate and concise, and return the documented code."
    },
    {
        "id": "summarize",
        "name": "Summarize",
        "description": "Summarize the selected text or document.",
        "instruction": "Summarize the following text concisely, highlighting the key points, decisions and any action items."
    },
    {
        "id": "improve_writing",
        "name": "Improve Writing",
        "description": "Improve grammar, clarity and tone of prose.",
        "instruction": "Improve the following writing for clarity, grammar, flow and tone while preserving the original meaning. Return the revised text and briefly list the main edits."
    }
]


def get_skill(skill_id):
    for skill in SKILLS:
        if skill["id"]==skill_id:
            return skill
    return None
