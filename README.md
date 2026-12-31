Text & Code Editor With AI & Voice

https://github.com/jamieduk/Edit/

<img width="1679" height="911" alt="Screenshot From 2026-12-29 19-34-32" src="https://github.com/user-attachments/assets/a3263396-d54b-4df8-9657-4cb3990ffb06" />


python3.14 -m venv venv

chmod +x start.sh

pip install -r requirements.txt

./start.sh

For Windows
python main.py

Recent Files & Session Restore

- File > Recent Files lists the files you had open most recently (newest first).
- Every entry shows a Remove icon (x) before the filename - click it to drop that
  file from the list without opening it. "Clear Recent Files" empties the list.
- Click a filename to reopen it; entries whose file is gone are removed for you.
- Previously open files are reloaded automatically on start up, so you pick up
  where you left off. Toggle this in Preferences > Editor
  ("Reopen the files that were open when Edit-Editor last closed").
- Stored in config.json as recent_files / open_files (recent.max_items, default 15).
